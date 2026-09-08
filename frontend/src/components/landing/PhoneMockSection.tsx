import { useState } from 'react';

const STATES = [
  { label: 'Listening · Therapist', state: 'Listening', agent: 'Therapist', active: true },
  { label: 'Thinking', state: 'Thinking', agent: 'Therapist', active: false },
  { label: 'Speaking · Mindfulness', state: 'Speaking', agent: 'Mindfulness Coach', active: false },
  { label: 'Crisis support', state: 'Reconnecting', agent: 'Crisis support', active: false },
];

export default function PhoneMockSection() {
  const [activeIdx, setActiveIdx] = useState(0);
  const current = STATES[activeIdx];

  return (
    <section id="call" className="relative px-6 md:px-16 py-20 md:py-28 border-t border-paper-200/70">
      <div className="max-w-[1280px] mx-auto">

        {/* Section header */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-end">
          <div className="lg:col-span-7">
            <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-6">
              <span className="w-6 h-[1px] bg-ink-300" />
              <span>What does a session look like?</span>
            </div>
            <h2 className="font-serif text-3xl md:text-5xl text-ink-900 font-normal leading-[1.15] tracking-tight">
              What you see while talking.
            </h2>
          </div>
          <p className="lg:col-span-5 text-ink-500 text-[16px] leading-[1.7]">
            The screen does as little as possible — just enough to know you're heard,
            who you're talking to, and how to leave.
          </p>
        </div>

        {/* Phone + Annotations grid */}
        <div className="mt-16 grid grid-cols-1 lg:grid-cols-12 gap-12 items-center">

          {/* ── iPhone mock ── */}
          <div className="lg:col-span-7 flex justify-center lg:justify-start">
            <div className="relative k-phonemock">
              {/* Soft glow */}
              <div className="absolute -inset-10 bg-gradient-to-br from-sage-300/40 via-teal-500/10 to-transparent blur-3xl -z-10" />

              {/* iPhone frame */}
              <div className="k-phonemock-frame w-[360px] h-[760px] rounded-[52px] bg-[#0F1419] p-3 shadow-[0_30px_80px_rgba(31,41,51,0.25),0_8px_24px_rgba(31,41,51,0.12)] ring-1 ring-black/40">
                <div className="relative w-full h-full rounded-[42px] bg-[#1A1B1E] overflow-hidden flex flex-col">

                  {/* Status bar */}
                  <div className="flex items-center justify-between px-7 pt-3 pb-2 text-[12px] text-white/80 font-medium">
                    <span>9:41</span>
                    <div className="flex items-center gap-1.5">
                      <iconify-icon icon="solar:wi-fi-router-linear" className="text-sm" />
                      <iconify-icon icon="solar:battery-full-linear" className="text-sm" />
                    </div>
                  </div>

                  {/* Notch */}
                  <div className="absolute top-2 left-1/2 -translate-x-1/2 w-28 h-7 bg-black rounded-full" />

                  {/* Privacy + lang badges */}
                  <div className="flex items-center justify-between px-5 pt-4">
                    <div className="flex items-center gap-2 text-[10px] text-white/50">
                      <span className="flex items-center gap-1 px-2 py-1 rounded-full border border-white/10">
                        <iconify-icon icon="solar:lock-keyhole-minimalistic-linear" className="text-xs text-sage-400" />
                        E2E
                      </span>
                      <span className="flex items-center gap-1 px-2 py-1 rounded-full border border-white/10">
                        <iconify-icon icon="solar:microphone-slash-linear" className="text-xs text-white/50" />
                        Rec off
                      </span>
                    </div>
                    <button className="text-[11px] text-white/60 hover:text-white px-2.5 py-1 rounded-full border border-white/10 cursor-pointer flex items-center gap-1">
                      <iconify-icon icon="solar:global-linear" className="text-xs" />
                      EN
                    </button>
                  </div>

                  {/* Agent name + state */}
                  <div className="flex flex-col items-center mt-8 px-6 text-center">
                    <div className="flex items-center gap-2 mb-3">
                      <span className="w-1.5 h-1.5 rounded-full bg-sage-400 dot-blink" />
                      <span
                        className="text-[11px] tracking-[0.18em] uppercase text-white/50"
                        aria-live="polite"
                      >
                        {current.state}
                      </span>
                    </div>
                    <div className="text-white font-serif text-2xl">{current.agent}</div>
                    <div className="text-[12px] text-white/40 mt-1">Anonymous · 04:12</div>
                  </div>

                  {/* Breathing orb */}
                  <div className="relative flex items-center justify-center mt-7 mb-4 h-[200px]">
                    <span className="absolute w-44 h-44 rounded-full border border-sage-400/30 ring-pulse" />
                    <span className="absolute w-44 h-44 rounded-full border border-sage-400/20 ring-pulse" style={{ animationDelay: '1.2s' }} />
                    <div className="orb-breathe relative w-40 h-40 rounded-full bg-gradient-to-br from-sage-300 via-teal-500 to-sage-600 shadow-[0_0_60px_rgba(45,168,157,0.45)]">
                      <div className="absolute inset-0 rounded-full bg-gradient-to-tl from-white/30 to-transparent mix-blend-overlay" />
                      <div className="absolute inset-3 rounded-full border border-white/20" />
                      {/* Bar visualizer */}
                      <div className="absolute inset-0 flex items-center justify-center gap-[3px]">
                        {[{ h: 'h-6', d: '0s' }, { h: 'h-10', d: '0.15s' }, { h: 'h-14', d: '0.3s' }, { h: 'h-10', d: '0.45s' }, { h: 'h-6', d: '0.6s' }].map((b, i) => (
                          <span key={i} className={`bar w-[3px] ${b.h} bg-white/80 rounded-full`} style={{ animationDelay: b.d }} />
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* Live transcript */}
                  <div className="px-7 mt-2 flex-1 overflow-hidden">
                    <div className="text-[10px] tracking-[0.18em] uppercase text-white/30 mb-2">Live transcript</div>
                    <div className="space-y-2.5 text-[13px] leading-[1.6]">
                      <div className="text-white/30">
                        <span className="text-white/40 mr-1">You:</span> I keep replaying that conversation from yesterday.
                      </div>
                      <div className="text-white/40">
                        <span className="text-sage-400 mr-1">Therapist:</span> What part comes back the loudest?
                      </div>
                      <div className="text-white/70">
                        <span className="text-white/40 mr-1">You:</span> I think it's the silence after I spoke…
                      </div>
                    </div>
                  </div>

                  {/* Controls */}
                  <div className="px-6 pb-8 pt-4">
                    <div className="flex items-end justify-between">
                      {/* Captions */}
                      <button aria-label="Toggle captions" className="flex flex-col items-center gap-1.5 cursor-pointer group">
                        <span className="w-12 h-12 rounded-full border border-white/10 bg-white/[0.04] flex items-center justify-center group-hover:bg-white/[0.08] transition-colors">
                          <iconify-icon icon="solar:subtitles-linear" className="text-lg text-white/70" />
                        </span>
                        <span className="text-[10px] text-white/40">Captions</span>
                      </button>

                      {/* Mute — primary large */}
                      <button aria-label="Mute microphone" className="flex flex-col items-center gap-1.5 cursor-pointer group">
                        <span className="relative w-[72px] h-[72px] rounded-full bg-white text-ink-900 flex items-center justify-center shadow-[0_8px_24px_rgba(255,255,255,0.15)] group-hover:scale-[1.02] transition-transform duration-200">
                          <iconify-icon icon="solar:microphone-3-linear" className="text-2xl" />
                          <span className="absolute -top-0.5 -right-0.5 w-3 h-3 rounded-full bg-sage-400 border-2 border-[#1A1B1E] dot-blink" />
                        </span>
                        <span className="text-[10px] text-white/60">Mute · M</span>
                      </button>

                      {/* End call */}
                      <button aria-label="End call" className="flex flex-col items-center gap-1.5 cursor-pointer group">
                        <span className="w-12 h-12 rounded-full border border-coral-500/40 bg-coral-500/10 flex items-center justify-center group-hover:bg-coral-500/20 transition-colors">
                          <iconify-icon icon="solar:phone-linear" className="text-lg text-coral-500 rotate-[135deg]" />
                        </span>
                        <span className="text-[10px] text-white/40">End</span>
                      </button>
                    </div>

                    {/* Crisis link */}
                    <a href="#crisis" className="mt-5 flex items-center justify-center gap-2 text-[11px] text-white/50 hover:text-white transition-colors">
                      <iconify-icon icon="solar:heart-pulse-linear" className="text-sm text-coral-500" />
                      Need urgent help? Reach a human now
                    </a>
                  </div>

                  {/* Home indicator */}
                  <div className="absolute bottom-2 left-1/2 -translate-x-1/2 w-32 h-1 rounded-full bg-white/30" />
                </div>
              </div>
            </div>
          </div>

          {/* ── Annotations ── */}
          <div className="lg:col-span-5 space-y-7">
            {[
              {
                n: '01',
                title: 'Agent state, large and calm',
                body: '"Listening," "Thinking," "Speaking" — announced via aria-live and never alarming.',
              },
              {
                n: '02',
                title: 'A breathing orb, not a waveform',
                body: 'The orb expands at 4-second breath cycles. Reduced motion? It quiets to a static disc.',
              },
              {
                n: '03',
                title: 'Mute is the obvious one',
                body: 'Big, central, single-tap. The end-call button sits to the side — never adjacent — so you can\'t hang up by accident.',
              },
              {
                n: '04',
                title: 'A way out, always',
                body: 'The Bangladesh helpline link sits under every screen — including this call — reachable without login.',
              },
            ].map(item => (
              <div key={item.n} className="flex gap-4">
                <span className="font-serif text-2xl text-sage-600 leading-none w-8 shrink-0">{item.n}</span>
                <div>
                  <h4 className="text-ink-900 font-medium text-[17px] mb-1.5">{item.title}</h4>
                  <p className="text-ink-500 text-[15px] leading-[1.7]">{item.body}</p>
                </div>
              </div>
            ))}

            {/* State chips */}
            <div className="pt-4">
              <div className="text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-3">See another state</div>
              <div className="flex flex-wrap gap-2">
                {STATES.map((s, i) => (
                  <button
                    key={i}
                    onClick={() => setActiveIdx(i)}
                    className={`text-[13px] px-3.5 py-2 rounded-full border cursor-pointer transition-colors ${
                      activeIdx === i
                        ? 'bg-white border-sage-400 text-ink-900'
                        : 'bg-white border-paper-200 text-ink-500 hover:border-ink-300'
                    }`}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
