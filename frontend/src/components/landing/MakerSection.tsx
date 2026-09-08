import { useEffect, useRef } from 'react';
// Encoded from assets/syeed.png by scripts/assets/render.sh (4.4 MB PNG → 49 KB + 137 KB WebP).
import syeed520 from '@/assets/syeed-520.webp';
import syeed1040 from '@/assets/syeed-1040.webp';

export default function MakerSection() {
  const sectionRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const el = sectionRef.current;
    if (!el) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) el.classList.add('is-revealed');
    }, { threshold: 0.15 });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return (
    <section id="maker" ref={sectionRef} className="relative bg-[#050507] text-white overflow-hidden">
      {/* Frame corners */}
      <div className="pointer-events-none absolute inset-6 md:inset-10 border border-white/[0.06]" />
      <span className="pointer-events-none absolute top-6 left-6 md:top-10 md:left-10 w-4 h-4 border-t border-l border-white/30" />
      <span className="pointer-events-none absolute top-6 right-6 md:top-10 md:right-10 w-4 h-4 border-t border-r border-white/30" />
      <span className="pointer-events-none absolute bottom-6 left-6 md:bottom-10 md:left-10 w-4 h-4 border-b border-l border-white/30" />
      <span className="pointer-events-none absolute bottom-6 right-6 md:bottom-10 md:right-10 w-4 h-4 border-b border-r border-white/30" />

      {/* Background effects */}
      <div className="pointer-events-none absolute inset-0 opacity-50" style={{ background: 'radial-gradient(ellipse at 30% 70%, rgba(103,232,249,0.08) 0%, transparent 55%), radial-gradient(ellipse at 75% 30%, rgba(224,122,95,0.06) 0%, transparent 55%)' }} />
      <div className="pointer-events-none absolute inset-0 opacity-[0.04]" style={{ backgroundImage: 'radial-gradient(circle at 1px 1px, #fff 1px, transparent 0)', backgroundSize: '28px 28px' }} />

      <div className="relative max-w-[1280px] mx-auto px-6 md:px-16 py-24 md:py-32">
        <div data-reveal style={{ '--rd': '0ms' } as React.CSSProperties} className="flex items-center gap-3 text-[11px] tracking-[0.22em] uppercase text-white/45 mb-12 md:mb-16">
          <span className="w-6 h-[1px] bg-white/30" /><span>Made by</span><span className="text-white/30">— 01 / 01</span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-6 items-end">
          {/* Portrait */}
          <div data-reveal-x style={{ '--rd': '300ms' } as React.CSSProperties} className="lg:col-span-5 lg:order-2 relative">
            <div className="relative aspect-[3/4] max-w-[520px] mx-auto lg:mx-0 lg:ml-auto portrait-float">
              <div className="absolute inset-x-0 bottom-0 h-[88%] rounded-full blur-3xl halo-pulse" style={{ background: 'radial-gradient(ellipse at center, rgba(103,232,249,0.28) 0%, rgba(103,232,249,0.0) 60%)' }} />
              <div className="absolute right-[-5%] top-[15%] w-[55%] h-[55%] rounded-full blur-3xl warm-drift" style={{ background: 'radial-gradient(circle, rgba(224,122,95,0.4) 0%, transparent 65%)' }} />
              <div className="absolute top-0 left-0 text-[11px] tracking-[0.22em] uppercase text-white/40 z-[3] marker-blink">
                <div>SM_01</div>
                <div className="text-white/25 mt-1">Bangladesh · '26</div>
              </div>
              <img
                src={syeed1040}
                srcSet={`${syeed520} 520w, ${syeed1040} 1040w`}
                sizes="(max-width: 520px) 100vw, 520px"
                width={1040}
                height={1387}
                loading="lazy"
                decoding="async"
                alt="Syeed Mahmud, AI Engineer"
                className="relative z-[1] w-full h-full object-contain object-bottom"
              />
            </div>
          </div>

          {/* Info */}
          <div className="lg:col-span-7 lg:order-1">
            <p data-reveal style={{ '--rd': '100ms' } as React.CSSProperties} className="text-[11px] tracking-[0.22em] uppercase text-cyan-300/70 mb-5">AI Engineer</p>
            <h2 data-reveal style={{ '--rd': '200ms' } as React.CSSProperties} className="font-serif font-normal leading-[0.95] tracking-[-0.02em] text-[clamp(48px,7vw,104px)]">
              Syeed <br /><span className="italic name-shimmer">Mahmud</span>
            </h2>

            <figure data-reveal style={{ '--rd': '600ms' } as React.CSSProperties} className="mt-10 max-w-[540px] relative">
              <span aria-hidden="true" className="absolute -top-6 -left-2 font-serif italic text-white/[0.08] text-[120px] leading-none select-none">"</span>
              <blockquote className="relative font-serif italic text-white/85 text-[20px] md:text-[24px] leading-[1.45] tracking-[-0.005em]">
                The quietest technology listens before it speaks — and remembers we are human first.
              </blockquote>
              <figcaption data-reveal style={{ '--rd': '1600ms' } as React.CSSProperties} className="mt-5 flex items-center gap-3 text-[11px] tracking-[0.22em] uppercase text-white/40">
                <span className="w-6 h-[1px] bg-white/25" /><span>Syeed Mahmud · North South University, Bangladesh</span>
              </figcaption>
            </figure>

            {/* Detail grid */}
            <div data-reveal style={{ '--rd': '800ms' } as React.CSSProperties} className="mt-12 grid grid-cols-2 gap-x-10 gap-y-8 max-w-[560px]">
              <div className="detail-cell"><div className="text-[10px] tracking-[0.22em] uppercase text-white/35 mb-2">Role</div><div className="text-white/90 text-[15px]">AI Engineer</div></div>
              <div className="detail-cell"><div className="text-[10px] tracking-[0.22em] uppercase text-white/35 mb-2">Studied at</div><div className="text-white/90 text-[15px]">North South University<br /><span className="text-white/45 text-[13px]">Bangladesh</span></div></div>
              <div className="detail-cell"><div className="text-[10px] tracking-[0.22em] uppercase text-white/35 mb-2">Phone</div><a href="tel:+8801608239216" className="font-mono text-white/90 text-[14px] tracking-tight hover:text-cyan-300 transition-colors">+880 1608 239216</a></div>
              <div className="detail-cell"><div className="text-[10px] tracking-[0.22em] uppercase text-white/35 mb-2">Connect</div><a href="https://www.linkedin.com/in/syeed-mahmud-/" target="_blank" rel="noopener" className="inline-flex items-center gap-2 text-white/90 text-[14px] hover:text-cyan-300 transition-colors group"><iconify-icon icon="solar:link-linear" style={{ fontSize: '14px' }} className="text-white/45 group-hover:text-cyan-300 transition-colors" /><span>LinkedIn</span></a></div>
            </div>

            {/* CTAs */}
            <div data-reveal style={{ '--rd': '1000ms' } as React.CSSProperties} className="mt-14 flex flex-wrap items-center gap-3">
              <a href="tel:+8801608239216" className="cta-pill inline-flex items-center gap-2.5 px-6 py-3 rounded-full bg-white text-[#050507] text-sm font-medium hover:bg-white/90">
                <iconify-icon icon="solar:phone-linear" style={{ fontSize: '16px' }} />Call Syeed
              </a>
              <a href="https://www.linkedin.com/in/syeed-mahmud-/" target="_blank" rel="noopener" className="cta-pill inline-flex items-center gap-2.5 px-6 py-3 rounded-full bg-white/[0.04] border border-white/10 text-white/85 text-sm font-medium hover:bg-white/[0.08] hover:text-white backdrop-blur-md">
                <iconify-icon icon="solar:link-linear" style={{ fontSize: '16px' }} />Open LinkedIn
              </a>
            </div>
          </div>
        </div>

        {/* Bottom meta */}
        <div data-reveal style={{ '--rd': '1200ms' } as React.CSSProperties} className="mt-20 md:mt-28 pt-6 border-t border-white/[0.07] flex flex-wrap items-center justify-between gap-4 text-[11px] tracking-[0.22em] uppercase text-white/35">
          <div>Engineered with care</div>
          <div className="font-mono normal-case tracking-normal text-white/45">// Kensho · voice · agents</div>
        </div>
      </div>
    </section>
  );
}
