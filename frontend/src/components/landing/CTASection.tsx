import { useBeginSession } from '@/lib/useBeginSession';

export default function CTASection() {
  const beginSession = useBeginSession();
  return (
    <section className="relative px-6 md:px-16 py-20 md:py-28 border-t border-paper-200/70">
      <div className="max-w-[1080px] mx-auto text-center">
        <h2 className="font-serif text-3xl md:text-5xl text-ink-900 font-normal leading-[1.15] tracking-tight max-w-3xl mx-auto">
          When you're ready, Kensho is.
        </h2>
        <p className="text-ink-500 text-[17px] leading-[1.7] mt-6 max-w-xl mx-auto">
          No appointment, no email, no waiting. Just a quiet voice on the other end whenever you need one.
        </p>
        <div className="mt-10 flex items-center justify-center gap-3 flex-wrap">
          <button type="button" onClick={beginSession} className="inline-flex items-center gap-2.5 px-7 py-4 rounded-xl bg-ink-900 text-paper-50 font-medium hover:bg-ink-700 transition-colors shadow-[0_8px_24px_rgba(31,41,51,0.18)] cursor-pointer border-none">
            <iconify-icon icon="solar:phone-rounded-linear" className="text-lg" />
            Begin a session
          </button>
          <a href="#faq" className="inline-flex items-center gap-2.5 px-7 py-4 rounded-xl bg-white border border-paper-200 text-ink-700 font-medium hover:border-ink-300 transition-colors cursor-pointer">
            Read the FAQ
          </a>
        </div>
      </div>
    </section>
  );
}
