export interface AgentCard {
  icon: string;
  grad: string;
  name: string;
  /** One-line role under the name. */
  sub: string;
  badge?: string;
  badgeColor?: string;
  text: string;
  hoverBorder: string;
}

/** The four voice agents shown in "The team" — also listed in the structured data. */
export const AGENTS: readonly AgentCard[] = [
  { icon: 'solar:chat-round-line-linear', grad: 'from-teal-500 to-sage-600', name: 'Therapist', sub: 'The voice you start with', badge: 'Always on', badgeColor: 'text-sage-600 bg-sage-300/30', text: 'Reflective, paced, and CBT-informed. Asks the questions that help you hear yourself, stays in the silence between them, and brings in a specialist when you need one. Speaks in your detected language.', hoverBorder: 'hover:border-sage-300' },
  { icon: 'solar:clipboard-check-linear', grad: 'from-sage-300 to-sage-500', name: 'Psychologist', sub: 'For understanding where you are', text: 'Runs brief, opt-in check-ins — the PHQ-9 and GAD-7 — with your consent, explains what the results mean, and notes how things shift between sessions.', hoverBorder: 'hover:border-sage-300' },
  { icon: 'solar:leaf-linear', grad: 'from-sage-400 to-teal-500', name: 'Mindfulness Coach', sub: 'For settling the body', text: 'Box breathing, body scans, grounding, sleep wind-downs. Five minutes or twenty — guided at your tempo.', hoverBorder: 'hover:border-sage-300' },
  { icon: 'solar:shield-warning-linear', grad: 'from-coral-500 to-coral-600', name: 'Crisis Support', sub: 'When you need it now', badge: 'Helpline ready', badgeColor: 'text-coral-600 bg-coral-500/10', text: 'Stays calm, stays with you, and can connect you to a human counselor on a Bangladesh helpline the moment you ask.', hoverBorder: 'hover:border-coral-500/40 ring-coral-500/0 hover:ring-1 hover:ring-coral-500/20' },
];
