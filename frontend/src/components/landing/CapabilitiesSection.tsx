export default function CapabilitiesSection() {
  // Featured tiles (wider) lead each row; the rest are single-column.
  const featured = [
    {
      icon: 'solar:clipboard-check-linear',
      accent: 'from-teal-500 to-sage-600',
      name: 'Validated screeners',
      text: 'Runs the PHQ-9 and GAD-7 — the same depression and anxiety questionnaires clinicians use — only with your consent. Scores are explained in plain words and tracked so you can see how things shift between sessions.',
    },
    {
      icon: 'solar:shield-warning-linear',
      accent: 'from-coral-500 to-coral-600',
      name: 'A real safety net',
      text: 'If a moment turns dark, a crisis specialist steps in — offers the right hotline, builds a short safety plan with you, and can warm-transfer you to a human counselor on the line the moment you ask.',
    },
  ];

  const items = [
    { icon: 'solar:magnifer-linear', name: 'Real-time web search', text: 'Looks things up live — a therapist in your city, a current helpline number, an evidence-based technique — instead of guessing.' },
    { icon: 'solar:calendar-mark-linear', name: 'Book a real appointment', text: 'Found a provider you like? It sends a Google Calendar invite to your email, date and time confirmed out loud first.' },
    { icon: 'solar:global-linear', name: 'Multilingual support', text: 'Speak whichever language comes naturally — it works out which one you are using and can switch mid-conversation, while each specialist keeps its own natural voice.' },
    { icon: 'solar:heart-pulse-linear', name: 'Hears how you feel', text: 'Senses tone and distress in your voice in real time, so it can slow down and soften when you need it.' },
    { icon: 'solar:notebook-bookmark-linear', name: 'Remembers you', text: 'Opt in and it carries your history forward — the people you mention, what you worked on — so you never start from scratch.' },
    { icon: 'solar:map-point-wave-linear', name: 'Finds help nearby', text: 'From your location: the closest clinic, pharmacy, or a quiet green space — with real travel time and directions.' },
  ];

  return (
    <section id="capabilities" className="relative px-6 md:px-16 py-20 md:py-28 border-t border-paper-200/70">
      <div className="max-w-[1280px] mx-auto">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-end">
          <div className="lg:col-span-7">
            <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-6">
              <span className="w-6 h-[1px] bg-ink-300" /><span>What it can actually do</span>
            </div>
            <h2 className="font-serif text-3xl md:text-5xl text-ink-900 font-normal leading-[1.15] tracking-tight">
              More than a conversation.
            </h2>
          </div>
          <p className="lg:col-span-5 text-ink-500 text-[16px] leading-[1.7] font-normal">
            Kensho does the practical work a good session needs — screening, resources, referrals, and a way out to a human — without ever losing the thread of what you're feeling.
          </p>
        </div>

        {/* Featured row */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5 mt-14">
          {featured.map(f => (
            <div key={f.name} className="group relative overflow-hidden bg-white border border-paper-200 rounded-2xl p-8 transition-all duration-500 hover:border-sage-300 hover:shadow-[0_2px_4px_rgba(31,41,51,0.05),0_16px_40px_rgba(31,41,51,0.07)]">
              <div className={`absolute -top-16 -right-16 w-40 h-40 rounded-full bg-gradient-to-br ${f.accent} opacity-[0.06] blur-2xl group-hover:opacity-[0.12] transition-opacity duration-500`} />
              <div className={`relative w-12 h-12 rounded-full bg-gradient-to-br ${f.accent} flex items-center justify-center mb-6`}>
                <iconify-icon icon={f.icon} className="text-2xl text-white" />
              </div>
              <h3 className="relative font-serif text-2xl text-ink-900 mb-3">{f.name}</h3>
              <p className="relative text-ink-500 text-[15px] leading-[1.7] max-w-md">{f.text}</p>
            </div>
          ))}
        </div>

        {/* Supporting grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5 mt-5">
          {items.map(i => (
            <div key={i.name} className="group bg-white border border-paper-200 rounded-2xl p-7 transition-all duration-500 hover:border-sage-300 hover:-translate-y-0.5">
              <div className="w-11 h-11 rounded-full bg-sage-300/25 flex items-center justify-center mb-5 group-hover:bg-sage-300/40 transition-colors">
                <iconify-icon icon={i.icon} className="text-xl text-sage-600" />
              </div>
              <h3 className="text-ink-900 font-medium mb-2">{i.name}</h3>
              <p className="text-ink-500 text-[14px] leading-[1.65]">{i.text}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
