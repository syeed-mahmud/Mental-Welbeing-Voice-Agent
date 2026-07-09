export default function AgentsSection() {
  const agents = [
    { icon: 'solar:chat-round-line-linear', grad: 'from-teal-500 to-sage-600', name: 'Therapist', sub: 'The voice you start with', badge: 'Always on', badgeColor: 'text-sage-600 bg-sage-300/30', text: 'Reflective, paced, and CBT-informed. Asks the questions that help you hear yourself, stays in the silence between them, and brings in a specialist when you need one. Speaks in your detected language.', hoverBorder: 'hover:border-sage-300' },
    { icon: 'solar:clipboard-check-linear', grad: 'from-sage-300 to-sage-500', name: 'Psychologist', sub: 'For understanding where you are', text: 'Runs brief, opt-in check-ins — the PHQ-9 and GAD-7 — with your consent, explains what the results mean, and notes how things shift between sessions.', hoverBorder: 'hover:border-sage-300' },
    { icon: 'solar:leaf-linear', grad: 'from-sage-400 to-teal-500', name: 'Mindfulness Coach', sub: 'For settling the body', text: 'Box breathing, body scans, grounding, sleep wind-downs. Five minutes or twenty — guided at your tempo.', hoverBorder: 'hover:border-sage-300' },
    { icon: 'solar:shield-warning-linear', grad: 'from-coral-500 to-coral-600', name: 'Crisis Support', sub: 'When you need it now', badge: 'Helpline ready', badgeColor: 'text-coral-600 bg-coral-500/10', text: 'Stays calm, stays with you, and can connect you to a human counselor on a Bangladesh helpline the moment you ask.', hoverBorder: 'hover:border-coral-500/40 ring-coral-500/0 hover:ring-1 hover:ring-coral-500/20' },
  ];

  return (
    <section id="agents" className="relative px-6 md:px-16 py-20 md:py-28 border-t border-paper-200/70">
      <div className="max-w-[1280px] mx-auto">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-end">
          <div className="lg:col-span-7">
            <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-6">
              <span className="w-6 h-[1px] bg-ink-300" /><span>The team behind the voice</span>
            </div>
            <h2 className="font-serif text-3xl md:text-5xl text-ink-900 font-normal leading-[1.15] tracking-tight">Four agents. One continuous conversation.</h2>
          </div>
          <p className="lg:col-span-5 text-ink-500 text-[16px] leading-[1.7] font-normal">
            Each agent has a single job — done well. Hand-offs feel like a friend introducing you to someone they trust, not a transfer line.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-5 mt-14">
          {agents.map(a => (
            <div key={a.name} className={`group bg-white border border-paper-200 rounded-2xl p-7 transition-all duration-500 ${a.hoverBorder}`}>
              <div className="flex items-start justify-between mb-6">
                <div className="flex items-center gap-3">
                  <div className={`relative w-11 h-11 rounded-full bg-gradient-to-br ${a.grad} flex items-center justify-center`}>
                    <iconify-icon icon={a.icon} className="text-xl text-white" />
                  </div>
                  <div>
                    <div className="text-ink-900 font-medium">{a.name}</div>
                    <div className="text-xs text-ink-400 mt-0.5">{a.sub}</div>
                  </div>
                </div>
                {a.badge && <span className={`text-[10px] tracking-[0.15em] uppercase ${a.badgeColor} px-2.5 py-1 rounded-full`}>{a.badge}</span>}
              </div>
              <p className="text-ink-500 text-[15px] leading-[1.7]">{a.text}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
