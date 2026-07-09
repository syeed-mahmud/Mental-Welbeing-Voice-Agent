import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { getSession } from '@/lib/auth';

gsap.registerPlugin(ScrollTrigger);

export default function HeroSection({ onOpenAuth }: { onOpenAuth?: (v: 'login' | 'signup') => void }) {
  const headerRef = useRef<HTMLHeadingElement>(null);
  const navigate = useNavigate();

  const handleBeginSession = async () => {
    const session = await getSession();
    if (session) {
      navigate('/session');
    } else {
      onOpenAuth?.('login');
    }
  };

  useEffect(() => {
    if (!headerRef.current) return;

    const el = headerRef.current;
    const text = 'A calm voice that listens, and stays with you.';
    const words = text.split(' ');
    el.innerHTML = '';

    words.forEach(word => {
      const wrapper = document.createElement('span');
      wrapper.className = 'inline-flex overflow-hidden pb-1 -mb-1 mr-[0.25em] align-top';
      const inner = document.createElement('span');
      inner.className = 'reveal-word inline-block translate-y-[110%] opacity-0';
      inner.innerText = word;
      wrapper.appendChild(inner);
      el.appendChild(wrapper);
    });

    const ctx = gsap.context(() => {
      gsap.to('.reveal-word', {
        scrollTrigger: {
          trigger: el,
          start: 'top 95%',
        },
        y: '0%',
        opacity: 1,
        duration: 1.2,
        stagger: 0.04,
        ease: 'power4.out',
        delay: 0.2,
        immediateRender: false,
      });
      setTimeout(() => ScrollTrigger.refresh(), 100);
    }, el);

    return () => ctx.revert();
  }, []);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-16 lg:gap-8 items-end w-full pb-8 md:pb-12 mt-32 lg:mt-0">

      {/* Left: Hero Copy */}
      <div className="lg:col-span-6 xl:col-span-5 flex flex-col gap-6 md:gap-8">

        {/* Eyebrow label */}
        <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-white/50">
          <span className="w-6 h-[1px] bg-white/30" />
          <span>A multi-agent AI voice assistant for mental wellbeing</span>
        </div>

        {/* Masked Reveal Header */}
        <h1
          ref={headerRef}
          className="text-4xl md:text-5xl lg:text-[64px] leading-[1.05] text-white font-light tracking-tight"
        >
          A calm voice that listens, and stays with you.
        </h1>

        <p className="text-white/60 text-base max-w-md font-normal leading-[1.7]">
          Kensho listens, reflects, and stays with you. Speak freely with a small team of specialised
          agents — for intake, talk therapy, mindfulness, and crisis support — any time, any language.
        </p>

        <div className="flex flex-wrap items-center gap-4 pt-2">
          {/* Primary CTA — gradient border glass button */}
          <div
            className="relative p-[1px] inline-flex group rounded-lg overflow-hidden cursor-pointer"
            onClick={handleBeginSession}
          >
            <div className="absolute inset-0 bg-gradient-to-r from-white/30 via-white/5 to-white/30 group-hover:from-white/60 group-hover:via-white/20 group-hover:to-white/60 transition-all duration-500 rounded-lg" />
            <div className="relative bg-[#050507]/60 backdrop-blur-2xl px-6 py-3.5 text-sm font-medium text-white/90 group-hover:text-white transition-colors w-full flex items-center justify-center gap-2 rounded-lg shadow-[inset_0_1px_2px_rgba(255,255,255,0.15)]">
              <iconify-icon icon="solar:phone-rounded-linear" className="text-base" />
              Begin a session
            </div>
          </div>

          <a
            href="#how"
            className="px-6 py-3.5 text-sm font-medium text-white/60 hover:text-white transition-colors border border-white/5 hover:border-white/15 rounded-lg bg-white/[0.02] hover:bg-white/[0.05] shadow-[inset_0_1px_1px_rgba(255,255,255,0.05)] backdrop-blur-md cursor-pointer"
          >
            See how a session works
          </a>
        </div>

        {/* Trust microline */}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[11px] text-white/40 font-medium pt-2">
          <span className="flex items-center gap-1.5">
            <iconify-icon icon="solar:lock-keyhole-minimalistic-linear" className="text-sm text-white/50" />
            Encrypted in transit
          </span>
          <span className="flex items-center gap-1.5">
            <iconify-icon icon="solar:trash-bin-minimalistic-linear" className="text-sm text-white/50" />
            Yours to delete anytime
          </span>
          <span className="flex items-center gap-1.5">
            <iconify-icon icon="solar:microphone-slash-linear" className="text-sm text-white/50" />
            Recordings off by default
          </span>
        </div>
      </div>

      {/* Right: Quote Box */}
      <div className="lg:col-span-5 xl:col-span-4 lg:col-start-8 xl:col-start-9 w-full">
        <div className="relative p-8 border border-white/10 bg-white/[0.02] backdrop-blur-3xl shadow-[0_8px_32px_rgba(0,0,0,0.5),inset_0_1px_1px_rgba(255,255,255,0.15)] rounded-2xl overflow-hidden group">
          {/* Internal highlight */}
          <div className="absolute inset-0 bg-gradient-to-br from-white/[0.04] to-transparent pointer-events-none" />

          {/* Corner plus marks */}
          <span className="absolute top-2 left-2 text-white/30 text-xs font-mono group-hover:text-white/60 transition-colors">+</span>
          <span className="absolute top-2 right-2 text-white/30 text-xs font-mono group-hover:text-white/60 transition-colors">+</span>
          <span className="absolute bottom-2 left-2 text-white/30 text-xs font-mono group-hover:text-white/60 transition-colors">+</span>
          <span className="absolute bottom-2 right-2 text-white/30 text-xs font-mono group-hover:text-white/60 transition-colors">+</span>

          {/* Quote */}
          <p className="relative font-serif text-white/80 text-[17px] leading-[1.65] mb-6 z-10 italic">
            "Most nights I struggle with distress about my future and think too much about the past, sometimes feeling traumatized and sad. But Kensho's therapy helps me overcome these feelings and clears my vision. It doesn't judge me. Instead, it listens, offers guidance, and{' '}
            <span className="not-italic font-sans text-white font-medium drop-shadow-md">stays with me</span>
            {' '}until I feel happy again."
          </p>

          {/* Attribution */}
          <div className="relative flex items-center justify-between gap-3 z-10">
            <div className="flex items-center gap-2">
              <span className="w-7 h-7 rounded-full bg-gradient-to-br from-sage-400 to-teal-500" />
              <span className="text-xs text-white/40">Beta user, Dhaka</span>
            </div>
            <div className="flex flex-col text-right">
              <span className="text-xs text-white/90 font-medium">Lamia Rahman</span>
              <span className="text-xs text-white/40">7-days user</span>
            </div>
          </div>
        </div>

        {/* Scroll indicator */}
        <div className="hidden lg:flex items-center gap-2 text-[11px] tracking-[0.18em] uppercase text-white/40 mt-6 justify-end">
          <span>Scroll</span>
          <iconify-icon icon="solar:alt-arrow-down-linear" className="text-base" />
        </div>
      </div>

    </div>
  );
}
