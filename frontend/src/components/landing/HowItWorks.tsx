export default function HowItWorks() {
  const steps = [
    { num: '01', icon: 'solar:hand-shake-linear', title: 'A soft hello', text: 'Sign in, then tap to begin. Kensho introduces itself, asks how you\'re feeling, and listens without rushing — no long forms, no waiting room.' },
    { num: '02', icon: 'solar:users-group-rounded-linear', title: 'The right agent finds you', text: 'Need to talk something through? Want a five-minute breath? In distress? Kensho hands you to the agent best suited — fading, not cutting.' },
    { num: '03', icon: 'solar:leaf-linear', title: 'You decide when to leave', text: 'Hang up any time. No "are you sure?" traps. Bangladesh crisis lines are one tap away before, during, and after every call.' },
  ];

  return (
    <section id="how" className="relative px-6 md:px-16 pt-28 md:pt-40 pb-20 md:pb-28">
      <div className="max-w-[1280px] mx-auto">
        <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-6">
          <span className="w-6 h-[1px] bg-ink-300" />
          <span>How does a session work?</span>
        </div>
        <h2 className="font-serif text-3xl md:text-5xl text-ink-900 font-normal leading-[1.15] tracking-tight max-w-3xl">
          Three quiet steps. No forms, no waiting room.
        </h2>
        <p className="text-ink-500 text-[17px] leading-[1.7] max-w-xl mt-6 font-normal">
          Therapy is paced. Kensho matches that pace — from the first hello to the moment you decide to hang up.
        </p>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 md:gap-8 mt-16">
          {steps.map(s => (
            <div key={s.num} className="bg-white border border-paper-200 rounded-2xl p-8 shadow-[0_1px_2px_rgba(31,41,51,0.04),0_8px_24px_rgba(31,41,51,0.04)] hover:shadow-[0_2px_4px_rgba(31,41,51,0.05),0_16px_40px_rgba(31,41,51,0.07)] hover:-translate-y-0.5 transition-all duration-500 ease-out">
              <div className="flex items-center justify-between mb-8">
                <span className="font-serif text-3xl text-sage-600">{s.num}</span>
                <span className="w-10 h-10 rounded-full bg-sage-300/30 flex items-center justify-center">
                  <iconify-icon icon={s.icon} className="text-xl text-sage-600" />
                </span>
              </div>
              <h3 className="font-serif text-xl text-ink-900 mb-3">{s.title}</h3>
              <p className="text-ink-500 text-[15px] leading-[1.7]">{s.text}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
