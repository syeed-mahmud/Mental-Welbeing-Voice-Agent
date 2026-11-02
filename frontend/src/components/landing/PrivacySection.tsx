export default function PrivacySection() {
  const items = [
    { icon: 'solar:shield-check-linear', title: 'Encrypted in transit', text: 'Every session is encrypted on the wire with DTLS-SRTP and TLS at every network hop.' },
    { icon: 'solar:database-linear', title: 'Your data, your call', text: 'Transcripts are saved to your private account so Kensho can remember you. Read or permanently delete any session from your profile, any time.' },
    { icon: 'solar:eye-closed-linear', title: 'Only what you choose to share', text: 'Sign in with just an email — nothing else is required. Your name, age and other profile details are optional.' },
    { icon: 'solar:lock-keyhole-minimalistic-linear', title: 'Held in confidence', text: 'Your conversations are treated with the discretion you\'d expect from a therapist\'s office — private to you, never sold, and shared only with the services needed to run Kensho.' },
  ];

  return (
    <section id="privacy" className="relative px-6 md:px-16 py-20 md:py-28 border-t border-paper-200/70">
      <div className="max-w-[1280px] mx-auto">
        <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-6">
          <span className="w-6 h-[1px] bg-ink-300" /><span>Is it private?</span>
        </div>
        <h2 className="font-serif text-3xl md:text-5xl text-ink-900 font-normal leading-[1.15] tracking-tight max-w-3xl">
          Privacy is not a feature. It's a prerequisite.
        </h2>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-5 mt-14">
          {items.map(i => (
            <div key={i.title} className="flex items-start gap-4 p-6 bg-white border border-paper-200 rounded-2xl">
              <div className="w-10 h-10 shrink-0 rounded-full bg-sage-300/30 flex items-center justify-center">
                <iconify-icon icon={i.icon} className="text-lg text-sage-600" />
              </div>
              <div>
                <div className="font-medium text-ink-900">{i.title}</div>
                <p className="text-ink-500 text-[15px] leading-[1.7] mt-1">{i.text}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
