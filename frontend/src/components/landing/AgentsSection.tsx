import { AGENTS } from '@/content/agents';

export default function AgentsSection() {
  const agents = AGENTS;

  return (
    <section id="agents" className="relative px-6 md:px-16 py-20 md:py-28 border-t border-paper-200/70">
      <div className="max-w-[1280px] mx-auto">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-end">
          <div className="lg:col-span-7">
            <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-6">
              <span className="w-6 h-[1px] bg-ink-300" /><span>Who am I talking to?</span>
            </div>
            <h2 className="font-serif text-3xl md:text-5xl text-ink-900 font-normal leading-[1.15] tracking-tight">Four agents. One continuous conversation.</h2>
          </div>
          <p className="lg:col-span-5 text-ink-500 text-[16px] leading-[1.7] font-normal">
            Kensho is four specialised agents in one continuous call: a therapist, a psychologist, a mindfulness coach, and crisis support. Each has a single job — done well. Hand-offs feel like a friend introducing you to someone they trust, not a transfer line.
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
                    <h3 className="text-ink-900 font-medium text-base">{a.name}</h3>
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
