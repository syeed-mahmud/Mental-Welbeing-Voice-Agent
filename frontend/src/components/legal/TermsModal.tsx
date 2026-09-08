import { useEffect, useRef } from 'react';
import logo from '@/assets/kensho-logo.jpeg';
import { TERMS_SECTIONS, TERMS_SUMMARY, TERMS_UPDATED, TERMS_VERSION } from '@/content/terms';

/**
 * Floating Terms & Conditions dialog. Opened from the footer, the signup
 * checkbox, or by visiting /#terms (see Footer). Lazy-loaded: the text is a
 * few thousand words nobody needs until they ask for it.
 *
 * Accessibility: role=dialog + aria-modal, labelled by its heading, focus
 * moves to the close button on open and back to the opener on close, Escape
 * and backdrop click close it, body scroll is locked while open.
 */
export default function TermsModal({ onClose }: { onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const openerRef = useRef<Element | null>(null);

  useEffect(() => {
    openerRef.current = document.activeElement;
    closeRef.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = prev;
      (openerRef.current as HTMLElement | null)?.focus?.();
    };
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-[100] flex items-end sm:items-center justify-center p-0 sm:p-6" role="presentation">
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={onClose} aria-hidden="true" />

      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="terms-title"
        className="auth-mode-in relative w-full sm:max-w-[780px] max-h-[92vh] sm:max-h-[86vh] flex flex-col rounded-t-2xl sm:rounded-2xl border border-white/10 bg-[#0a0a0c] text-white shadow-[0_24px_80px_rgba(0,0,0,0.6),inset_0_1px_1px_rgba(255,255,255,0.06)] overflow-hidden"
      >
        {/* Header */}
        <header className="flex items-center justify-between gap-4 px-6 sm:px-8 py-5 border-b border-white/[0.08]">
          <div className="flex items-center gap-4 min-w-0">
            <img src={logo} alt="Kensho" width={1400} height={350} className="h-9 w-auto rounded-md shrink-0" />
            <div className="min-w-0">
              <h2 id="terms-title" className="text-[17px] font-medium leading-tight">Terms &amp; Conditions</h2>
              <p className="text-[12px] text-white/45 mt-0.5">Version {TERMS_VERSION} · Last updated {TERMS_UPDATED}</p>
            </div>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label="Close terms"
            className="shrink-0 w-9 h-9 rounded-full border border-white/10 bg-white/[0.03] hover:bg-white/[0.08] text-white/70 hover:text-white transition-colors flex items-center justify-center cursor-pointer"
          >
            <iconify-icon icon="solar:close-circle-linear" className="text-xl" />
          </button>
        </header>

        {/* Body */}
        <div className="overflow-y-auto px-6 sm:px-8 py-6 text-[15px] leading-[1.75] text-white/75">
          <section aria-label="Summary" className="rounded-xl border border-sage-400/25 bg-sage-400/[0.06] px-5 py-4 mb-8">
            <div className="text-[11px] tracking-[0.18em] uppercase text-sage-300 mb-2">The short version</div>
            <ul className="space-y-1.5 list-disc pl-5 text-white/80">
              {TERMS_SUMMARY.map((s, i) => <li key={i}>{s}</li>)}
            </ul>
            <p className="text-[12px] text-white/40 mt-3">This summary is for orientation only. The full Terms below are what applies.</p>
          </section>

          {TERMS_SECTIONS.map((sec) => (
            <section key={sec.id} id={`terms-${sec.id}`} className="mb-7">
              <h3 className="text-white text-[16px] font-medium mb-2.5">{sec.title}</h3>
              {sec.body.map((block, i) =>
                typeof block === 'string' ? (
                  <p key={i} className="mb-3">{block}</p>
                ) : (
                  <ul key={i} className="list-disc pl-5 space-y-1.5 mb-3">
                    {block.bullets.map((b, j) => <li key={j}>{b}</li>)}
                  </ul>
                ),
              )}
            </section>
          ))}
        </div>

        {/* Footer */}
        <footer className="flex items-center justify-between gap-4 px-6 sm:px-8 py-4 border-t border-white/[0.08] text-[13px] text-white/45">
          <span>Questions? See <a href="#maker" onClick={onClose} className="text-white/70 hover:text-white underline underline-offset-2">Contact</a>.</span>
          <button type="button" onClick={onClose} className="px-5 py-2.5 rounded-full bg-white text-[#050507] text-sm font-medium hover:bg-white/90 transition-colors cursor-pointer">
            Close
          </button>
        </footer>
      </div>
    </div>
  );
}
