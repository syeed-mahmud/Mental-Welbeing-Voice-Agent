export interface Capability {
  icon: string;
  /** Gradient classes for the featured (wide) tiles only. */
  accent?: string;
  name: string;
  text: string;
}

/** Featured tiles (wider) lead each row of the capabilities grid. */
export const FEATURED_CAPABILITIES: readonly Capability[] = [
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

export const CAPABILITIES: readonly Capability[] = [
  { icon: 'solar:magnifer-linear', name: 'Real-time web search', text: 'Looks things up live — a therapist in your city, a current helpline number, an evidence-based technique — instead of guessing.' },
  { icon: 'solar:calendar-mark-linear', name: 'Book a real appointment', text: 'Found a provider you like? It sends a Google Calendar invite to your email, date and time confirmed out loud first.' },
  { icon: 'solar:global-linear', name: 'Multilingual support', text: 'Speak whichever language comes naturally — it works out which one you are using and can switch mid-conversation, while each specialist keeps its own natural voice.' },
  { icon: 'solar:heart-pulse-linear', name: 'Hears how you feel', text: 'Senses tone and distress in your voice in real time, so it can slow down and soften when you need it.' },
  { icon: 'solar:notebook-bookmark-linear', name: 'Remembers you', text: 'Opt in and it carries your history forward — the people you mention, what you worked on — so you never start from scratch.' },
  { icon: 'solar:map-point-wave-linear', name: 'Finds help nearby', text: 'From your location: the closest clinic, pharmacy, or a quiet green space — with real travel time and directions.' },
];

/** Flat list for `SoftwareApplication.featureList` in the structured data. */
export const CAPABILITY_NAMES: readonly string[] = [
  ...FEATURED_CAPABILITIES.map((c) => c.name),
  ...CAPABILITIES.map((c) => c.name),
];
