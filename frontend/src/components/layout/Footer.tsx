import { Suspense, lazy, useCallback, useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';

const TermsModal = lazy(() => import('@/components/legal/TermsModal'));

export default function Footer() {
  const [termsOpen, setTermsOpen] = useState(false);
  const { hash } = useLocation();

  // /#terms opens the dialog, so the Terms have a linkable URL (OAuth consent
  // screens and support replies need one). Read in an effect: the landing page
  // is prerendered, and the hash only exists in the browser.
  useEffect(() => {
    if (hash === '#terms') setTermsOpen(true);
  }, [hash]);

  const openTerms = (e: React.MouseEvent) => { e.preventDefault(); setTermsOpen(true); };
  const closeTerms = useCallback(() => {
    setTermsOpen(false);
    if (window.location.hash === '#terms') history.replaceState(null, '', window.location.pathname + window.location.search);
  }, []);

  return (
    <footer className="px-6 md:px-16 pt-12 pb-10 border-t border-paper-200/70">
      <div className="max-w-[1280px] mx-auto">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-10">
          <div className="md:col-span-5">
            <div className="flex items-center gap-2.5">
              <iconify-icon icon="solar:soundwave-circle-linear" className="text-2xl text-ink-700" />
              <span className="font-medium tracking-wide text-ink-900">Kensho</span>
            </div>
            <p className="text-ink-500 text-[14px] leading-[1.7] mt-4 max-w-sm">
              A small, calm voice agent for mental wellbeing — built with care, in collaboration with clinicians and crisis counselors.
            </p>
          </div>
          <div className="md:col-span-2">
            <div className="text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-4">Product</div>
            <ul className="space-y-2 text-[14px] text-ink-500">
              <li><a href="#how" className="hover:text-ink-900 transition-colors">How it works</a></li>
              <li><a href="#agents" className="hover:text-ink-900 transition-colors">The agents</a></li>
              <li><Link to="/session" className="hover:text-ink-900 transition-colors">A session</Link></li>
              <li><a href="#privacy" className="hover:text-ink-900 transition-colors">Privacy</a></li>
            </ul>
          </div>
          <div className="md:col-span-2">
            <div className="text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-4">Care</div>
            <ul className="space-y-2 text-[14px] text-ink-500">
              <li><a href="#crisis" className="hover:text-ink-900 transition-colors">Crisis resources</a></li>
            </ul>
          </div>
          <div className="md:col-span-3">
            <div className="text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-4">If you need urgent help</div>
            <a href="tel:+8801779554391" className="flex items-center gap-2.5 px-4 py-3 bg-coral-500/10 border border-coral-500/30 text-coral-600 rounded-xl font-medium hover:bg-coral-500/15 transition-colors cursor-pointer">
              <iconify-icon icon="solar:phone-linear" className="text-base" />
              Kaan Pete Roi · BD helplines
            </a>
          </div>
        </div>
        <div className="mt-12 pt-6 border-t border-paper-200 flex flex-col md:flex-row md:items-center md:justify-between gap-4 text-[12px] text-ink-400">
          <div>© 2026 Kensho · Built quietly</div>
          <div className="flex flex-wrap gap-6">
            <a href="#privacy" className="hover:text-ink-700 transition-colors">Privacy</a>
            {/* id="terms" gives the #terms fragment a real target in the prerendered
                HTML, so the link resolves for crawlers and link checkers; in the
                browser the click (or a visit to /#terms) still opens the dialog. */}
            <a id="terms" href="#terms" onClick={openTerms} className="hover:text-ink-700 transition-colors">Terms</a>
            <a href="#privacy" className="hover:text-ink-700 transition-colors">Trust &amp; safety</a>
            <a href="#maker" className="hover:text-ink-700 transition-colors">Contact</a>
          </div>
        </div>
      </div>
      {termsOpen && (
        <Suspense fallback={null}>
          <TermsModal onClose={closeTerms} />
        </Suspense>
      )}
    </footer>
  );
}
