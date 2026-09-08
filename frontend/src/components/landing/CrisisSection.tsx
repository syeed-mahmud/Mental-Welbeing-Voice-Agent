export default function CrisisSection() {
  return (
    <section id="crisis" className="relative px-6 md:px-16 py-20 md:py-28 border-t border-paper-200/70">
      <div className="max-w-[1080px] mx-auto">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10">
          <div className="lg:col-span-7">
            <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-ink-400 mb-6">
              <span className="w-6 h-[1px] bg-ink-300" /><span>What if I need a human right now?</span>
            </div>
            <h2 className="font-serif text-3xl md:text-5xl text-ink-900 font-normal leading-[1.15] tracking-tight">
              Kensho is not a substitute for crisis care.
            </h2>
            <p className="text-ink-500 text-[17px] leading-[1.7] mt-6 max-w-lg">
              If you or someone you know is in danger, please reach out to a trained counselor immediately. Below are Bangladesh-specific helplines you can call right now.
            </p>
          </div>

          <div className="lg:col-span-5 flex flex-col gap-4">
            <a href="tel:+8801779554391" className="flex items-start gap-4 p-5 bg-coral-500/5 border border-coral-500/30 rounded-xl hover:bg-coral-500/10 transition-colors">
              <div className="w-10 h-10 shrink-0 rounded-full bg-coral-500/10 flex items-center justify-center">
                <iconify-icon icon="solar:phone-rounded-linear" className="text-lg text-coral-600" />
              </div>
              <div>
                <div className="font-medium text-ink-900">Kaan Pete Roi — +880 1779-554391</div>
                <div className="text-[14px] text-ink-500 mt-0.5">Bangladesh · 24/7 · free, anonymous counseling</div>
              </div>
            </a>
            <div className="flex items-start gap-4 p-5 bg-paper-50 rounded-xl border border-paper-200">
              <div className="w-10 h-10 shrink-0 rounded-full bg-coral-500/10 flex items-center justify-center">
                <iconify-icon icon="solar:phone-rounded-linear" className="text-lg text-coral-600" />
              </div>
              <div>
                <div className="font-medium text-ink-900">National Helpline — 109</div>
                <div className="text-[14px] text-ink-500 mt-0.5">Bangladesh · 24/7 · counselor support for women and children</div>
              </div>
            </div>
            <div className="flex items-start gap-4 p-5 bg-paper-50 rounded-xl border border-paper-200">
              <div className="w-10 h-10 shrink-0 rounded-full bg-coral-500/10 flex items-center justify-center">
                <iconify-icon icon="solar:chat-round-line-linear" className="text-lg text-coral-600" />
              </div>
              <div>
                <div className="font-medium text-ink-900">Vent by Mindspace — +880 9678-678778</div>
                <div className="text-[14px] text-ink-500 mt-0.5">Bangladesh · psychological crisis hotline run by trained psychology students</div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
