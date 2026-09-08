import React, { useState, useEffect, useMemo, useCallback } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { initSupabase } from '@/lib/supabase';
import { loadConfig } from '@/lib/config';
import { getSession, signOut } from '@/lib/auth';
import KenshoLogo from '@/components/KenshoLogo';
import {
  fetchProfile,
  fetchSessions,
  fetchActiveSafetyPlan,
  fetchLatestScreeners,
  fetchAllScreeners,
  updateProfile,
  formatDuration,
  formatTotalListened,
  dayMonth,
  primaryAgentLabel,
  sessionTitle,
  screenerLabel,
  screenerItems,
  severityTone,
  exportScreenerPdf,
  exportScreenerJson,
  RESPONSE_LABELS,
  AGENT_VOICES,
  type ProfileRow,
  type SessionRow,
  type SafetyPlanRow,
  type ScreenerRow,
} from '@/lib/profile';
import { SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE, normalizeLanguage, setLanguageLocal } from '@/lib/language';
import '@/styles/auth.css';

interface SettingsDraft {
  firstName: string;
  lastName: string;
  phone: string;
  preferred_language: string;
  consent_recording: boolean;
}

interface VoiceDraft {
  therapist: string;
  crisis: string;
  mindfulness: string;
  psychologist: string;
}

function splitName(fullName: string | null | undefined): { firstName: string; lastName: string } {
  const parts = (fullName || '').trim().split(/\s+/);
  return { firstName: parts[0] || '', lastName: parts.slice(1).join(' ') || '' };
}

function joinName(firstName: string, lastName: string): string {
  return [firstName.trim(), lastName.trim()].filter(Boolean).join(' ');
}

function daysSince(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const ms = Date.now() - new Date(iso).getTime();
  return Math.max(0, Math.floor(ms / (1000 * 60 * 60 * 24)));
}

function relativeTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = daysSince(iso);
  if (d === null) return '—';
  if (d === 0) return 'today';
  if (d === 1) return 'yesterday';
  return `${d} days ago`;
}

/** Count consecutive days with at least one session, ending today or yesterday. */
function computeStreak(sessions: SessionRow[]): number {
  if (!sessions.length) return 0;
  const dayKeys = new Set(
    sessions.map((s) => new Date(s.started_at).toDateString())
  );
  let streak = 0;
  const cursor = new Date();
  // If there's no session today, streak still counts if yesterday had one.
  if (!dayKeys.has(cursor.toDateString())) {
    cursor.setDate(cursor.getDate() - 1);
    if (!dayKeys.has(cursor.toDateString())) return 0;
  }
  while (dayKeys.has(cursor.toDateString())) {
    streak++;
    cursor.setDate(cursor.getDate() - 1);
  }
  return streak;
}

/** Hour-of-day with the most session starts. Returns 0–23 or null. */
function computeCalmestHour(sessions: SessionRow[]): number | null {
  if (!sessions.length) return null;
  const counts = new Array(24).fill(0);
  for (const s of sessions) counts[new Date(s.started_at).getHours()]++;
  let best = 0;
  for (let h = 1; h < 24; h++) if (counts[h] > counts[best]) best = h;
  return counts[best] > 0 ? best : null;
}

function formatHour(h: number | null): string {
  if (h === null) return '—';
  if (h === 0) return '12am';
  if (h < 12) return `${h}am`;
  if (h === 12) return '12pm';
  return `${h - 12}pm`;
}

export default function ProfilePage() {
  const navigate = useNavigate();
  const [authUser, setAuthUser] = useState<any>(null);
  const [profile, setProfile] = useState<ProfileRow | null>(null);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [safetyPlan, setSafetyPlan] = useState<SafetyPlanRow | null>(null);
  const [screeners, setScreeners] = useState<{ phq9: ScreenerRow | null; gad7: ScreenerRow | null }>({ phq9: null, gad7: null });
  const [screenerHistory, setScreenerHistory] = useState<ScreenerRow[]>([]);
  const [expandedScreener, setExpandedScreener] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [activePane, setActivePane] = useState('overview');

  const [draft, setDraft] = useState<SettingsDraft | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  const [voiceDraft, setVoiceDraft] = useState<VoiceDraft>({ therapist: '', crisis: '', mindfulness: '', psychologist: '' });
  const [voiceSaving, setVoiceSaving] = useState(false);
  const [voiceSaveMsg, setVoiceSaveMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  // ── Initial load: auth + profile + sessions + safety plan + screeners ──────
  useEffect(() => {
    let mounted = true;
    (async () => {
      await loadConfig();
      await initSupabase();
      const session = await getSession();
      if (!session) {
        navigate('/login');
        return;
      }
      if (!mounted) return;
      setAuthUser(session.user);

      const [prof, sess, plan, scr, scrAll] = await Promise.all([
        fetchProfile(session.user.id),
        fetchSessions(session.user.id),
        fetchActiveSafetyPlan(session.user.id),
        fetchLatestScreeners(session.user.id),
        fetchAllScreeners(session.user.id),
      ]);
      if (!mounted) return;
      setProfile(prof);
      setSessions(sess);
      setSafetyPlan(plan);
      setScreeners(scr);
      setScreenerHistory(scrAll);
      const { firstName, lastName } = splitName(prof?.full_name ?? session.user.user_metadata?.full_name);
      setDraft({
        firstName,
        lastName,
        phone: prof?.phone ?? '',
        preferred_language: normalizeLanguage(prof?.preferred_language) ?? DEFAULT_LANGUAGE,
        consent_recording: prof?.consent_recording ?? false,
      });
      const vp = prof?.voice_preferences ?? {};
      setVoiceDraft({
        therapist: vp['therapist'] ?? '',
        crisis: vp['crisis'] ?? '',
        mindfulness: vp['mindfulness'] ?? '',
        psychologist: vp['psychologist'] ?? '',
      });
      setLoading(false);
    })();
    return () => { mounted = false; };
  }, [navigate]);

  // ── Reveal-on-scroll for elements with .k-reveal ────────────────────────────
  useEffect(() => {
    if (loading) return;
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) entry.target.classList.add('is-in');
      });
    }, { threshold: 0.1 });
    const timeout = setTimeout(() => {
      document.querySelectorAll('.k-reveal').forEach((el) => observer.observe(el));
    }, 50);
    return () => { clearTimeout(timeout); observer.disconnect(); };
  }, [loading, activePane]);

  // ── Handlers ────────────────────────────────────────────────────────────────
  const handleSignOut = (e: React.MouseEvent) => {
    e.preventDefault();
    void (async () => {
      await signOut();
      navigate('/', { replace: true });
    })();
  };

  const handleSaveSettings = useCallback(async () => {
    if (!authUser || !draft) return;
    setSaving(true);
    setSaveMsg(null);
    const result = await updateProfile(authUser.id, {
      full_name: joinName(draft.firstName, draft.lastName) || null,
      phone: draft.phone.trim() || null,
      preferred_language: draft.preferred_language || DEFAULT_LANGUAGE,
      consent_recording: draft.consent_recording,
    });
    // Mirror locally so the session page can pass it to the agent as a
    // participant attribute before the profile query resolves.
    setLanguageLocal(draft.preferred_language || DEFAULT_LANGUAGE);
    setSaving(false);
    if (!result.ok) {
      setSaveMsg({ kind: 'err', text: result.error || 'Save failed' });
      return;
    }
    setSaveMsg({ kind: 'ok', text: 'Saved' });
    // Refresh profile so name in sidebar updates
    const fresh = await fetchProfile(authUser.id);
    if (fresh) setProfile(fresh);
    setTimeout(() => setSaveMsg(null), 2500);
  }, [authUser, draft]);

  const handleSaveVoices = useCallback(async () => {
    if (!authUser) return;
    setVoiceSaving(true);
    setVoiceSaveMsg(null);
    const prefs: Record<string, string | null> = {
      therapist: voiceDraft.therapist || null,
      crisis: voiceDraft.crisis || null,
      mindfulness: voiceDraft.mindfulness || null,
      psychologist: voiceDraft.psychologist || null,
    };
    const result = await updateProfile(authUser.id, { voice_preferences: prefs });
    setVoiceSaving(false);
    if (!result.ok) {
      setVoiceSaveMsg({ kind: 'err', text: result.error || 'Save failed' });
      return;
    }
    setVoiceSaveMsg({ kind: 'ok', text: 'Saved' });
    setTimeout(() => setVoiceSaveMsg(null), 2500);
  }, [authUser, voiceDraft]);

  // ── Computed display data ──────────────────────────────────────────────────
  const stats = useMemo(() => {
    const totalSeconds = sessions.reduce((sum, s) => sum + (s.duration_seconds ?? 0), 0);
    return {
      totalSessions: sessions.length,
      totalListened: formatTotalListened(totalSeconds),
      streak: computeStreak(sessions),
      calmestHour: computeCalmestHour(sessions),
      lastVisit: sessions[0]?.started_at ?? null,
    };
  }, [sessions]);

  const recentBlurb = useMemo(() => {
    const last = sessions[0];
    if (!last) return null;
    const agent = primaryAgentLabel(last.agents_traversed).label;
    const dur = formatDuration(last.duration_seconds);
    const when = relativeTime(last.started_at);
    return `You spoke with ${agent} ${when}${dur !== '—' ? ` for ${dur}` : ''}.`;
  }, [sessions]);

  const greetingHour = useMemo(() => new Date().getHours(), []);
  const greeting = greetingHour < 12 ? 'Good morning' : greetingHour < 17 ? 'Good afternoon' : 'Good evening';

  // ── Render ─────────────────────────────────────────────────────────────────
  if (loading || !draft || !authUser) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '100vh', background: '#050507', color: '#fff' }}>
        <p>Loading your space…</p>
      </div>
    );
  }

  const fullName = profile?.full_name || authUser.user_metadata?.full_name || authUser.email || 'You';
  const { firstName: shownFirst } = splitName(fullName);
  const email = profile?.email ?? authUser.email ?? '';
  const handle = (shownFirst || 'you').toLowerCase().replace(/\s+/g, '');

  return (
    <div className="min-h-screen bg-[#050507] text-white relative overflow-x-hidden flex flex-col font-sans">
      <div className="kensho-ambient" />
      <div className="kensho-grid" />

      <header className="k-topbar">
        <KenshoLogo size="md" />
        <div className="k-topbar-meta">
          <span className="k-status-pill"><span className="pulse" /> Available</span>
          <button onClick={handleSignOut} className="hover:text-[#67e8f9] transition-colors cursor-pointer bg-transparent border-0 text-inherit font-inherit uppercase tracking-[0.22em]">Sign out</button>
        </div>
      </header>

      <div className="k-profile-shell">
        {/* Welcome heading */}
        <div className="k-reveal" style={{ '--rd': '0ms' } as React.CSSProperties}>
          <div className="k-section-eyebrow">
            <span className="line" />
            <span>{stats.totalSessions} session{stats.totalSessions === 1 ? '' : 's'} on file</span>
          </div>
          <h1 style={{ fontFamily: "'Lora', serif", fontSize: 'clamp(34px,4.5vw,52px)', lineHeight: 1.05, letterSpacing: '-0.02em', fontWeight: 400, marginTop: '8px' }}>
            {greeting}, <span style={{ fontStyle: 'italic', color: '#67e8f9' }}>{shownFirst || 'friend'}</span>.
          </h1>
          <p style={{ color: 'rgba(255,255,255,0.55)', fontSize: '15px', lineHeight: 1.7, maxWidth: '560px', marginTop: '12px' }}>
            {recentBlurb ? `${recentBlurb} ` : 'No sessions yet — '}
            <Link to="/session" style={{ color: '#67e8f9', textDecoration: 'underline', textUnderlineOffset: '3px' }}>begin a new session</Link>.
          </p>
        </div>

        <div className="k-profile-grid">
          {/* SIDEBAR */}
          <aside className="k-side k-reveal" style={{ '--rd': '120ms' } as React.CSSProperties}>
            <div className="k-side-card">
              <div className="k-avatar">{(shownFirst[0] || '?').toUpperCase()}</div>
              <div className="k-side-name">{fullName}</div>
              <div className="k-side-handle">@{handle}</div>
              <div className="k-side-stats">
                <div>
                  <div className="k-stat-num">{stats.totalSessions}</div>
                  <div className="k-stat-label">Sessions</div>
                </div>
                <div>
                  <div className="k-stat-num">{stats.totalListened}</div>
                  <div className="k-stat-label">Listened</div>
                </div>
              </div>
            </div>

            <nav className="k-nav" id="profileNav">
              <button className={`k-nav-item ${activePane === 'overview' ? 'is-active' : ''}`} onClick={() => setActivePane('overview')}>
                <iconify-icon icon="solar:chart-square-linear" />
                <span>Overview</span>
              </button>
              <button className={`k-nav-item ${activePane === 'sessions' ? 'is-active' : ''}`} onClick={() => setActivePane('sessions')}>
                <iconify-icon icon="solar:history-linear" />
                <span>Session history</span>
              </button>
              <button className={`k-nav-item ${activePane === 'settings' ? 'is-active' : ''}`} onClick={() => setActivePane('settings')}>
                <iconify-icon icon="solar:settings-linear" />
                <span>Privacy & settings</span>
              </button>
              <button className={`k-nav-item ${activePane === 'reports' ? 'is-active' : ''}`} onClick={() => setActivePane('reports')}>
                <iconify-icon icon="solar:document-medicine-linear" />
                <span>Medical reports</span>
              </button>
              <button className={`k-nav-item ${activePane === 'voices' ? 'is-active' : ''}`} onClick={() => setActivePane('voices')}>
                <iconify-icon icon="solar:microphone-linear" />
                <span>Agent voices</span>
              </button>
              <button className={`k-nav-item ${activePane === 'crisis' ? 'is-active' : ''}`} onClick={() => setActivePane('crisis')}>
                <iconify-icon icon="solar:heart-pulse-linear" />
                <span>Crisis plan</span>
              </button>
            </nav>
          </aside>

          {/* MAIN */}
          <div>
            {/* ============ OVERVIEW ============ */}
            <div className={`k-pane ${activePane === 'overview' ? 'is-active' : ''}`}>
              <div className="k-tile-grid">
                <div className="k-tile k-reveal" style={{ '--rd': '180ms' } as React.CSSProperties}>
                  <div className="k-tile-eyebrow"><span style={{ width: '6px', height: '6px', borderRadius: '50%', background: '#67e8f9', display: 'inline-block' }} />Streak</div>
                  <div className="k-tile-num">{stats.streak}<span className="unit">day{stats.streak === 1 ? '' : 's'}</span></div>
                  <div className="k-tile-sub">{stats.streak > 0 ? 'Consecutive days with a session.' : 'Start a session to begin a streak.'}</div>
                </div>
                <div className="k-tile k-reveal" style={{ '--rd': '240ms' } as React.CSSProperties}>
                  <div className="k-tile-eyebrow"><span style={{ width: '6px', height: '6px', borderRadius: '50%', background: '#B8CDB6', display: 'inline-block' }} />Calmest hour</div>
                  <div className="k-tile-num">{formatHour(stats.calmestHour)}</div>
                  <div className="k-tile-sub">{stats.calmestHour !== null ? 'When you usually settle in.' : 'No pattern yet.'}</div>
                </div>
                <div className="k-tile k-reveal" style={{ '--rd': '300ms' } as React.CSSProperties}>
                  <div className="k-tile-eyebrow"><span style={{ width: '6px', height: '6px', borderRadius: '50%', background: '#E07A5F', display: 'inline-block' }} />Last visit</div>
                  <div className="k-tile-num">{relativeTime(stats.lastVisit)}</div>
                  <div className="k-tile-sub">{stats.lastVisit ? 'Most recent session.' : 'No sessions yet.'}</div>
                </div>
              </div>

              <section className="k-section k-reveal" style={{ '--rd': '420ms' } as React.CSSProperties}>
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>Recent</span></div>
                    <div className="k-section-title">Last three sessions</div>
                  </div>
                  {sessions.length > 3 && (
                    <button className="k-btn-ghost cursor-pointer" onClick={() => setActivePane('sessions')}>See all {sessions.length}</button>
                  )}
                </div>

                <div>
                  {sessions.length === 0 ? (
                    <div style={{ color: 'rgba(255,255,255,0.5)', padding: '24px 0', fontSize: '14px' }}>
                      No sessions yet. <Link to="/session" style={{ color: '#67e8f9', textDecoration: 'underline' }}>Start your first one.</Link>
                    </div>
                  ) : (
                    sessions.slice(0, 3).map((s) => {
                      const dm = dayMonth(s.started_at);
                      const ag = primaryAgentLabel(s.agents_traversed);
                      return (
                        <div key={s.id} className="k-session">
                          <div className="k-session-date">
                            <div className="day">{dm.day}</div>
                            <div className="month">{dm.mo}</div>
                          </div>
                          <div className="k-session-body">
                            <div className="title">{sessionTitle(s)}</div>
                            <div className="meta">
                              <span><iconify-icon icon="solar:clock-circle-linear" style={{ fontSize: '13px', verticalAlign: '-2px' }} /> {formatDuration(s.duration_seconds)}</span>
                              <span className="agent" style={{ color: ag.tone }}>
                                <span className="dot" style={{ background: ag.tone }} /> {ag.label}
                              </span>
                              <span>{s.detected_language}</span>
                            </div>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </section>
            </div>

            {/* ============ SESSIONS ============ */}
            <div className={`k-pane ${activePane === 'sessions' ? 'is-active' : ''}`}>
              <section className="k-section">
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>All time · {stats.totalSessions} session{stats.totalSessions === 1 ? '' : 's'}</span></div>
                    <div className="k-section-title">Session history</div>
                  </div>
                </div>

                <div>
                  {sessions.length === 0 ? (
                    <div style={{ color: 'rgba(255,255,255,0.5)', padding: '24px 0', fontSize: '14px' }}>
                      Nothing here yet. Sessions will appear after your first call.
                    </div>
                  ) : (
                    sessions.map((s) => {
                      const dm = dayMonth(s.started_at);
                      const ag = primaryAgentLabel(s.agents_traversed);
                      return (
                        <div key={s.id} className="k-session">
                          <div className="k-session-date">
                            <div className="day">{dm.day}</div>
                            <div className="month">{dm.mo}</div>
                          </div>
                          <div className="k-session-body">
                            <div className="title">{sessionTitle(s)}</div>
                            <div className="meta">
                              <span><iconify-icon icon="solar:clock-circle-linear" style={{ fontSize: '13px', verticalAlign: '-2px' }} /> {formatDuration(s.duration_seconds)}</span>
                              <span className="agent" style={{ color: ag.tone }}>
                                <span className="dot" style={{ background: ag.tone }} /> {ag.label}
                              </span>
                              <span>{s.detected_language}</span>
                            </div>
                          </div>
                          <div className="k-session-tags">
                            {s.agents_traversed.length > 1 && (
                              <span className="k-tag">{s.agents_traversed.length} specialists</span>
                            )}
                            {s.end_reason && s.end_reason !== 'completed' && (
                              <span className="k-tag coral">{s.end_reason}</span>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </section>

              <section className="k-section">
                <div className="k-section-eyebrow" style={{ marginBottom: '10px' }}><span className="line" /><span>What we keep</span></div>
                <p style={{ color: 'rgba(255,255,255,0.6)', fontSize: '14px', lineHeight: 1.7, maxWidth: '600px' }}>
                  Recordings are off by default. We store the conversation transcript, the agent path,
                  and timing — nothing more. Latest screener results: {screeners.phq9 ? `PHQ-9 ${screeners.phq9.severity}` : 'no PHQ-9'} · {screeners.gad7 ? `GAD-7 ${screeners.gad7.severity}` : 'no GAD-7'}.
                </p>
              </section>
            </div>

            {/* ============ SETTINGS ============ */}
            <div className={`k-pane ${activePane === 'settings' ? 'is-active' : ''}`}>
              <section className="k-section">
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>Account</span></div>
                    <div className="k-section-title">Your details</div>
                  </div>
                </div>

                <div className="k-field-row">
                  <div className="k-field" style={{ margin: 0 }}>
                    <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>First name</label>
                    <input
                      className="k-input"
                      value={draft.firstName}
                      onChange={(e) => setDraft({ ...draft, firstName: e.target.value })}
                    />
                  </div>
                  <div className="k-field" style={{ margin: 0 }}>
                    <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>Last name</label>
                    <input
                      className="k-input"
                      value={draft.lastName}
                      onChange={(e) => setDraft({ ...draft, lastName: e.target.value })}
                    />
                  </div>
                </div>
                <div className="k-field">
                  <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>Email</label>
                  <input className="k-input" value={email} readOnly />
                  <div style={{ marginTop: '6px', fontSize: '11px', color: 'rgba(255,255,255,0.35)' }}>Email is managed by your sign-in provider.</div>
                </div>
                <div className="k-field">
                  <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>Phone</label>
                  <input
                    className="k-input"
                    placeholder="+880 …"
                    value={draft.phone}
                    onChange={(e) => setDraft({ ...draft, phone: e.target.value })}
                  />
                </div>
                <div className="k-field" style={{ marginBottom: 0 }}>
                  <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>Spoken language</label>
                  <select
                    className="k-input"
                    value={draft.preferred_language}
                    onChange={(e) => setDraft({ ...draft, preferred_language: e.target.value })}
                  >
                    {SUPPORTED_LANGUAGES.map((l) => (
                      <option key={l.code} value={l.code}>{l.label}</option>
                    ))}
                  </select>
                  <div style={{ marginTop: '6px', fontSize: '11px', color: 'rgba(255,255,255,0.35)' }}>
                    Sets the language your sessions start in. You can still switch mid-conversation just by speaking.
                  </div>
                </div>
              </section>

              <section className="k-section">
                <div className="k-section-eyebrow" style={{ marginBottom: '10px' }}><span className="line" /><span>Privacy</span></div>
                <div className="k-row">
                  <div className="k-row-label">
                    <div className="ttl">Record sessions</div>
                    <div className="des">Off by default. When on, recordings stay on your device — never our servers.</div>
                  </div>
                  <label className="k-toggle">
                    <input
                      type="checkbox"
                      checked={draft.consent_recording}
                      onChange={(e) => setDraft({ ...draft, consent_recording: e.target.checked })}
                    />
                    <span className="track" />
                    <span className="thumb" />
                  </label>
                </div>
              </section>

              <div style={{ display: 'flex', alignItems: 'center', gap: '14px', marginTop: '8px' }}>
                <button
                  className="k-btn-primary cursor-pointer"
                  onClick={() => void handleSaveSettings()}
                  disabled={saving}
                  style={{ background: '#fff', color: '#050507', border: 'none', padding: '12px 20px', borderRadius: '10px', fontSize: '13px', fontWeight: 500, cursor: saving ? 'not-allowed' : 'pointer', opacity: saving ? 0.6 : 1 }}
                >
                  {saving ? 'Saving…' : 'Save changes'}
                </button>
                {saveMsg && (
                  <span style={{ fontSize: '13px', color: saveMsg.kind === 'ok' ? '#9DBA9C' : '#E07A5F' }}>
                    {saveMsg.text}
                  </span>
                )}
              </div>
            </div>

            {/* ============ MEDICAL REPORTS ============ */}
            <div className={`k-pane ${activePane === 'reports' ? 'is-active' : ''}`}>
              <section className="k-section">
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>Self-administered screeners</span></div>
                    <div className="k-section-title">Medical reports</div>
                  </div>
                </div>

                <p style={{ color: 'rgba(255,255,255,0.6)', fontSize: '14px', lineHeight: 1.7, maxWidth: '600px', marginBottom: '20px' }}>
                  Results from PHQ-9 (depression) and GAD-7 (anxiety) screeners taken with Kensho.
                  Tap a row for the full breakdown, or export as PDF / JSON to share with a clinician.
                </p>

                {screenerHistory.length === 0 ? (
                  <div style={{ color: 'rgba(255,255,255,0.5)', fontSize: '14px', padding: '12px 0' }}>
                    No screeners on file yet. The Psychologist agent can administer one in a session.
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                    {screenerHistory.map((s) => {
                      const tone = severityTone(s.severity);
                      const dateStr = new Date(s.administered_at).toLocaleString();
                      const isOpen = expandedScreener === s.id;
                      const items = screenerItems(s.screener_type);
                      return (
                        <div
                          key={s.id}
                          style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.06)', borderRadius: '12px', overflow: 'hidden' }}
                        >
                          <button
                            type="button"
                            onClick={() => setExpandedScreener(isOpen ? null : s.id)}
                            style={{ width: '100%', textAlign: 'left', background: 'transparent', border: 0, color: 'inherit', cursor: 'pointer', padding: '14px 16px', display: 'grid', gridTemplateColumns: '1fr auto', gap: '8px', alignItems: 'center' }}
                          >
                            <div>
                              <div style={{ display: 'flex', gap: '10px', alignItems: 'center', marginBottom: '4px' }}>
                                <span style={{ fontWeight: 500, fontSize: '15px' }}>{screenerLabel(s.screener_type)}</span>
                                {!s.completed && (
                                  <span style={{ fontSize: '11px', color: '#94A0AE', textTransform: 'uppercase', letterSpacing: '0.14em' }}>Incomplete</span>
                                )}
                              </div>
                              <div style={{ fontSize: '12px', color: 'rgba(255,255,255,0.5)' }}>{dateStr}</div>
                            </div>
                            <div style={{ display: 'flex', gap: '14px', alignItems: 'center' }}>
                              <div style={{ textAlign: 'right' }}>
                                <div style={{ fontSize: '20px', fontWeight: 500, fontVariantNumeric: 'tabular-nums' }}>
                                  {s.total_score ?? '—'}
                                </div>
                                <div style={{ fontSize: '11px', color: tone, textTransform: 'capitalize', letterSpacing: '0.06em' }}>
                                  {s.severity ? s.severity.replace(/_/g, ' ') : 'no severity'}
                                </div>
                              </div>
                              <iconify-icon
                                icon="solar:alt-arrow-down-linear"
                                style={{ fontSize: '18px', color: 'rgba(255,255,255,0.4)', transform: isOpen ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.18s ease' }}
                              />
                            </div>
                          </button>

                          {isOpen && (
                            <div style={{ padding: '0 16px 16px', borderTop: '1px solid rgba(255,255,255,0.06)' }}>
                              {s.screener_type === 'phq9' && s.suicidal_ideation === true && (
                                <div style={{ margin: '14px 0', padding: '12px 14px', borderRadius: '8px', background: 'rgba(224,122,95,0.08)', border: '1px solid rgba(224,122,95,0.25)', color: '#E07A5F', fontSize: '13px' }}>
                                  Item 9 (self-harm ideation) was endorsed. If you are in crisis, please reach a local hotline.
                                </div>
                              )}

                              <div style={{ display: 'grid', gridTemplateColumns: '32px 1fr 200px', gap: '8px 12px', fontSize: '13px', marginTop: '14px' }}>
                                {items.map((text, i) => {
                                  const key = String(i + 1);
                                  const score = s.responses?.[key];
                                  const scoreLabel = typeof score === 'number'
                                    ? `${score} — ${RESPONSE_LABELS[String(score)] ?? ''}`
                                    : '—';
                                  return (
                                    <React.Fragment key={i}>
                                      <div style={{ color: 'rgba(255,255,255,0.4)', fontVariantNumeric: 'tabular-nums', paddingTop: '4px' }}>{i + 1}</div>
                                      <div style={{ color: 'rgba(255,255,255,0.85)', lineHeight: 1.5 }}>{text}</div>
                                      <div style={{ color: typeof score === 'number' ? '#fff' : 'rgba(255,255,255,0.4)', fontVariantNumeric: 'tabular-nums', paddingTop: '4px' }}>{scoreLabel}</div>
                                    </React.Fragment>
                                  );
                                })}
                              </div>

                              <div style={{ display: 'flex', gap: '10px', marginTop: '18px', flexWrap: 'wrap' }}>
                                <button
                                  type="button"
                                  className="k-btn-ghost cursor-pointer"
                                  onClick={() => exportScreenerPdf(s, profile?.full_name ?? authUser?.email ?? '')}
                                  style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
                                >
                                  <iconify-icon icon="solar:printer-linear" style={{ fontSize: '15px' }} />
                                  <span>Export PDF</span>
                                </button>
                                <button
                                  type="button"
                                  className="k-btn-ghost cursor-pointer"
                                  onClick={() => exportScreenerJson(s)}
                                  style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
                                >
                                  <iconify-icon icon="solar:download-linear" style={{ fontSize: '15px' }} />
                                  <span>Export JSON</span>
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              <section className="k-section">
                <div className="k-section-eyebrow" style={{ marginBottom: '10px' }}><span className="line" /><span>About these screeners</span></div>
                <p style={{ color: 'rgba(255,255,255,0.55)', fontSize: '13px', lineHeight: 1.7, maxWidth: '600px' }}>
                  PHQ-9 and GAD-7 are widely used self-report instruments for depression and anxiety severity.
                  They are <em>not</em> diagnostic on their own — the result is meant to inform a conversation with a licensed clinician.
                  Severity bands: PHQ-9 (0–4 minimal · 5–9 mild · 10–14 moderate · 15–19 moderately severe · 20–27 severe).
                  GAD-7 (0–4 minimal · 5–9 mild · 10–14 moderate · 15–21 severe).
                </p>
              </section>
            </div>

            {/* ============ AGENT VOICES ============ */}
            <div className={`k-pane ${activePane === 'voices' ? 'is-active' : ''}`}>
              <section className="k-section">
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>Personalise</span></div>
                    <div className="k-section-title">Agent voices</div>
                  </div>
                </div>
                <p style={{ color: 'rgba(255,255,255,0.6)', fontSize: '14px', lineHeight: 1.7, maxWidth: '600px', marginBottom: '24px' }}>
                  Choose the voice character for each specialist. Changes take effect at the start of your next session.
                </p>

                {(['therapist', 'crisis', 'mindfulness', 'psychologist'] as const).map((role) => {
                  const labels: Record<string, string> = {
                    therapist: 'Therapist',
                    crisis: 'Crisis specialist',
                    mindfulness: 'Mindfulness coach',
                    psychologist: 'Psychologist',
                  };
                  const voices = AGENT_VOICES[role];
                  const current = voiceDraft[role];
                  return (
                    <div key={role} className="k-field" style={{ marginBottom: '18px' }}>
                      <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>
                        {labels[role]}
                      </label>
                      <select
                        className="k-input"
                        value={current}
                        onChange={(e) => setVoiceDraft({ ...voiceDraft, [role]: e.target.value })}
                        style={{ appearance: 'auto' }}
                      >
                        <option value="">Default</option>
                        {voices.map((v) => (
                          <option key={v.id} value={v.id}>
                            {v.name} · {v.gender}
                          </option>
                        ))}
                      </select>
                    </div>
                  );
                })}

                <div style={{ display: 'flex', alignItems: 'center', gap: '14px', marginTop: '8px' }}>
                  <button
                    className="k-btn-primary cursor-pointer"
                    onClick={() => void handleSaveVoices()}
                    disabled={voiceSaving}
                    style={{ background: '#fff', color: '#050507', border: 'none', padding: '12px 20px', borderRadius: '10px', fontSize: '13px', fontWeight: 500, cursor: voiceSaving ? 'not-allowed' : 'pointer', opacity: voiceSaving ? 0.6 : 1 }}
                  >
                    {voiceSaving ? 'Saving…' : 'Save voices'}
                  </button>
                  {voiceSaveMsg && (
                    <span style={{ fontSize: '13px', color: voiceSaveMsg.kind === 'ok' ? '#9DBA9C' : '#E07A5F' }}>
                      {voiceSaveMsg.text}
                    </span>
                  )}
                </div>
              </section>
            </div>

            {/* ============ CRISIS PLAN ============ */}
            <div className={`k-pane ${activePane === 'crisis' ? 'is-active' : ''}`}>
              <section className="k-section">
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow" style={{ color: '#E07A5F' }}><span className="line" style={{ background: '#E07A5F' }} /><span>Always one tap away</span></div>
                    <div className="k-section-title">Your crisis plan</div>
                  </div>
                </div>

                {safetyPlan ? (
                  <>
                    <p style={{ color: 'rgba(255,255,255,0.6)', fontSize: '14px', lineHeight: 1.7, maxWidth: '600px', marginBottom: '18px' }}>
                      Saved on {new Date(safetyPlan.created_at).toLocaleDateString()}. Version {safetyPlan.version}.
                    </p>
                    <CrisisList title="Warning signs" items={safetyPlan.warning_signs} accent="#67e8f9" />
                    <CrisisList title="Coping strategies" items={safetyPlan.coping_strategies} accent="#B8CDB6" />
                    <CrisisList title="People to contact" items={safetyPlan.people_to_contact} accent="#9DBA9C" />
                    <CrisisList title="Means to remove" items={safetyPlan.means_to_remove} accent="#E07A5F" />
                  </>
                ) : (
                  <p style={{ color: 'rgba(255,255,255,0.55)', fontSize: '14px', lineHeight: 1.7, maxWidth: '600px', marginBottom: '18px' }}>
                    No safety plan saved yet. Talk to the Crisis specialist in a session and you'll be guided
                    through building one.
                  </p>
                )}

                <a href="tel:9612119911" className="k-btn-primary" style={{ marginTop: '24px', background: '#E07A5F', color: '#fff', textDecoration: 'none' }}>
                  <iconify-icon icon="solar:phone-linear" style={{ fontSize: '16px' }} />
                  Call Kaan Pete Roi now
                </a>
              </section>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function CrisisList({ title, items, accent }: { title: string; items: string[]; accent: string }) {
  if (!items || items.length === 0) return null;
  return (
    <section style={{ marginBottom: '18px' }}>
      <div className="k-section-eyebrow" style={{ marginBottom: '10px', color: accent }}>
        <span className="line" style={{ background: accent }} />
        <span>{title}</span>
      </div>
      <ol style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: '10px' }}>
        {items.map((item, i) => (
          <li key={i} style={{ display: 'flex', gap: '14px', padding: '14px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid rgba(255,255,255,0.06)' }}>
            <span style={{ fontFamily: "'Lora', serif", fontSize: '22px', color: accent, lineHeight: 1, flexShrink: 0, width: '32px' }}>
              {String(i + 1).padStart(2, '0')}
            </span>
            <div style={{ color: '#fff', fontSize: '14px', lineHeight: 1.6 }}>{item}</div>
          </li>
        ))}
      </ol>
    </section>
  );
}
