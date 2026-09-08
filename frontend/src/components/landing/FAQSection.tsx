import { FAQ_ITEMS } from '@/content/faq';
import { CRISIS_HELPLINE } from '@/content/site';

export default function FAQSection() {
  const faqs = FAQ_ITEMS;

  return (
    <section id="faq" className="relative px-6 md:px-16 py-20 md:py-28 border-t border-paper-200/70">
      <div className="max-w-[920px] mx-auto">
        <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-6">
          <span className="w-6 h-[1px] bg-ink-300" /><span>Honest answers</span>
        </div>
        <h2 className="font-serif text-3xl md:text-5xl text-ink-900 font-normal leading-[1.15] tracking-tight max-w-2xl">
          What people ask before they begin.
        </h2>
        <div className="mt-14 divide-y divide-paper-200 border-y border-paper-200">
          {faqs.map((f, i) => (
            <details key={i} className="group py-6 cursor-pointer" open={f.open ?? false}>
              <summary className="flex items-center justify-between gap-6 list-none [&::-webkit-details-marker]:hidden">
                <span className="text-ink-900 text-[18px] font-medium">{f.q}</span>
                <span className="w-8 h-8 shrink-0 rounded-full border border-paper-200 flex items-center justify-center group-open:rotate-45 transition-transform">
                  <iconify-icon icon="solar:add-circle-linear" className="text-base text-ink-500" />
                </span>
              </summary>
              {f.crisis ? (
                <p className="text-ink-500 text-[16px] leading-[1.75] mt-4 max-w-2xl">
                  Please call <a href={`tel:${CRISIS_HELPLINE.tel}`} className="text-coral-600 underline underline-offset-2">{CRISIS_HELPLINE.name} ({CRISIS_HELPLINE.display})</a> or your local emergency number.
                </p>
              ) : (
                <p className="text-ink-500 text-[16px] leading-[1.75] mt-4 max-w-2xl">{f.a}</p>
              )}
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}
