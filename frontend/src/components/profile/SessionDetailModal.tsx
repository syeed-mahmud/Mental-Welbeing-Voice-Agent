import { useEffect, useRef, useState } from 'react';
import {
  fetchSessionMessages,
  fetchSessionNote,
  deleteSession,
  formatDuration,
  primaryAgentLabel,
  sessionTitle,
  type SessionRow,
  type MessageRow,
  type SessionNoteRow,
} from '@/lib/profile';

type DetailTab = 'notes' | 'transcript';

interface Props {
  session: SessionRow;
  onClose: () => void;
  onDeleted: (sessionId: string) => void;
}

/**
 * Popup for one past session: the agent's end-of-session notes and the full
 * transcript, in two tabs. Same dialog conventions as TermsModal: focus moves
 * to the close button on open and back to the opener on close, Escape and
 * backdrop click close it, body scroll is locked while open.
 */
export default function SessionDetailModal({ session, onClose, onDeleted }: Props) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const openerRef = useRef<Element | null>(null);
  const deletingRef = useRef(false);
  const [tab, setTab] = useState<DetailTab>('notes');
  const [loading, setLoading] = useState(true);
  const [messages, setMessages] = useState<MessageRow[]>([]);
  const [note, setNote] = useState<SessionNoteRow | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const handleDelete = async () => {
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteSession(session.id);
      onDeleted(session.id);
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : 'Delete failed');
      setDeleting(false);
    }
  };

  useEffect(() => {
    openerRef.current = document.activeElement;
    closeRef.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' && !deletingRef.current) onClose(); };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = prev;
      (openerRef.current as HTMLElement | null)?.focus?.();
    };
  }, [onClose]);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    Promise.all([fetchSessionMessages(session.id), fetchSessionNote(session.id)]).then(
      ([msgs, n]) => {
        if (!mounted) return;
        setMessages(msgs);
        setNote(n);
        setLoading(false);
      },
    );
    return () => { mounted = false; };
  }, [session.id]);

  const ag = primaryAgentLabel(session.agents_traversed);
  const people = note?.people ?? [];
  deletingRef.current = deleting;
  const started = new Date(session.started_at);
  const dateStr = started.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'long', year: 'numeric' });
  const timeStr = started.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });

  return (
    <div className="fixed inset-0 z-[100] flex items-end sm:items-center justify-center p-0 sm:p-6" role="presentation">
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={() => { if (!deleting) onClose(); }} aria-hidden="true" />

      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="session-detail-title"
        className="auth-mode-in relative w-full sm:max-w-[760px] max-h-[92vh] sm:max-h-[84vh] flex flex-col rounded-t-2xl sm:rounded-2xl border border-white/10 bg-[#0a0a0c] text-white shadow-[0_24px_80px_rgba(0,0,0,0.6),inset_0_1px_1px_rgba(255,255,255,0.06)] overflow-hidden"
      >
        {/* Header */}
        <header className="flex items-start justify-between gap-4 px-6 sm:px-8 pt-5 pb-4 border-b border-white/[0.08]">
          <div className="min-w-0">
            <div className="text-[11px] tracking-[0.18em] uppercase text-white/45 mb-1.5">{dateStr} · {timeStr}</div>
            <h2 id="session-detail-title" className="text-[18px] font-medium leading-tight truncate">{sessionTitle(session)}</h2>
            <div className="k-session-body" style={{ marginTop: '6px' }}>
              <div className="meta">
                <span><iconify-icon icon="solar:clock-circle-linear" style={{ fontSize: '13px', verticalAlign: '-2px' }} /> {formatDuration(session.duration_seconds)}</span>
                <span className="agent" style={{ color: ag.tone }}>
                  <span className="dot" style={{ background: ag.tone }} /> {ag.label}
                </span>
                <span>{session.detected_language}</span>
                {session.agents_traversed.length > 1 && <span>{session.agents_traversed.join(' → ')}</span>}
              </div>
            </div>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label="Close session details"
            className="shrink-0 w-9 h-9 rounded-full border border-white/10 bg-white/[0.03] hover:bg-white/[0.08] text-white/70 hover:text-white transition-colors flex items-center justify-center cursor-pointer"
          >
            <iconify-icon icon="solar:close-circle-linear" className="text-xl" />
          </button>
        </header>

        {/* Tabs */}
        <div className="px-6 sm:px-8 pt-3">
          <div className="k-session-tabs" role="tablist" style={{ marginBottom: 0 }}>
            <button type="button" role="tab" aria-selected={tab === 'notes'} className={`k-session-tab ${tab === 'notes' ? 'is-active' : ''}`} onClick={() => setTab('notes')}>Notes</button>
            <button type="button" role="tab" aria-selected={tab === 'transcript'} className={`k-session-tab ${tab === 'transcript' ? 'is-active' : ''}`} onClick={() => setTab('transcript')}>
              Transcript{!loading ? ` · ${messages.length}` : ''}
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="overflow-y-auto px-6 sm:px-8 py-5">
          {loading ? (
            <div className="k-session-muted">Loading…</div>
          ) : tab === 'notes' ? (
            note ? (
              <div>
                <div className="k-notes-text">{note.summary}</div>
                {people.length > 0 && (
                  <div className="k-notes-people">
                    {people.map((p, i) => (
                      <span key={i} className="k-tag" title={p.notes || undefined}>
                        {p.name}{p.relation && p.relation.toLowerCase() !== 'unknown' ? ` · ${p.relation}` : ''}
                      </span>
                    ))}
                  </div>
                )}
                <div className="k-session-muted" style={{ marginTop: '14px', fontSize: '11px' }}>
                  Written by Kensho from this session only. Your overall picture is built from these notes.
                </div>
              </div>
            ) : (
              <div className="k-session-muted">No notes were written for this session.</div>
            )
          ) : messages.length === 0 ? (
            <div className="k-session-muted">No transcript saved for this session.</div>
          ) : (
            <div className="k-transcript" style={{ maxHeight: 'none', overflow: 'visible', paddingRight: 0 }}>
              {messages.map((m) => (
                <div key={m.id} className={`k-turn ${m.role}`}>
                  <div className="who">{m.role === 'user' ? 'You' : 'Kensho'}</div>
                  <div className="text">{m.content}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Footer: delete */}
        <footer className="px-6 sm:px-8 py-4 border-t border-white/[0.08]">
          {!confirming ? (
            <button
              type="button"
              className="k-btn-danger cursor-pointer"
              onClick={() => setConfirming(true)}
              style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
            >
              <iconify-icon icon="solar:trash-bin-trash-linear" style={{ fontSize: '15px' }} />
              <span>Delete this session</span>
            </button>
          ) : (
            <div role="alertdialog" aria-labelledby="session-delete-title" aria-describedby="session-delete-desc">
              <div id="session-delete-title" className="text-[14px] font-medium text-white mb-1">Delete this session permanently?</div>
              <p id="session-delete-desc" className="text-[13px] leading-relaxed text-white/60 mb-3 max-w-[560px]">
                The transcript, this session's note and any screener results from this call are removed and cannot be recovered.
                Kensho's overall picture of you is rebuilt from your remaining sessions, so nothing from this call carries into future conversations.
              </p>
              {deleteError && <div className="text-[13px] mb-3" style={{ color: '#E07A5F' }}>{deleteError}. Please try again.</div>}
              <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                <button type="button" className="k-btn-danger cursor-pointer" onClick={handleDelete} disabled={deleting}>
                  {deleting ? 'Deleting…' : 'Yes, delete permanently'}
                </button>
                <button type="button" className="k-btn-ghost cursor-pointer" onClick={() => { setConfirming(false); setDeleteError(null); }} disabled={deleting}>
                  Cancel
                </button>
              </div>
            </div>
          )}
        </footer>
      </div>
    </div>
  );
}
