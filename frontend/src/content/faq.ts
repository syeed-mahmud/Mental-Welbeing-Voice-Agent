import { CRISIS_HELPLINE, HERO_EYEBROW, MAKER } from './site';

export interface FaqItem {
  q: string;
  /** Plain-text answer. Also what goes into the FAQPage structured data. */
  a: string;
  /** Render the helpline as a tel: link. Text stays identical to `a`. */
  crisis?: boolean;
  /** Expanded by default. */
  open?: boolean;
}

/**
 * Written as direct answers: the question is what someone types into a search
 * box or asks an assistant, and the first sentence answers it on its own.
 * These feed the FAQPage JSON-LD and llms.txt as well as the page.
 */
export const FAQ_ITEMS: readonly FaqItem[] = [
  {
    q: 'What is Kensho?',
    a: `Kensho is ${HERO_EYEBROW.replace(/^A /, 'a ')}. You talk; a therapist agent listens and, when it helps, brings in a psychologist for validated check-ins, a mindfulness coach for settling the body, or crisis support. It runs in the browser and follows the language you speak.`,
    open: true,
  },
  {
    q: 'Is Kensho a replacement for therapy?',
    a: "No, and we don't try to be. Kensho sits alongside a therapist or counselor for the moments in between — late nights, hard commutes, the spike before a difficult conversation.",
  },
  {
    q: 'Is my conversation private?',
    a: 'Every call is encrypted in transit with DTLS-SRTP and TLS, and calls are never recorded. Transcripts are saved to your private account so Kensho can remember you between sessions, and you can permanently delete any session from your profile at any time. Your data is never sold, and is shared only with the services needed to run Kensho. Signing in needs just an email.',
  },
  {
    q: 'What languages do you support?',
    a: 'Multilingual language support. The agent works out which language you are speaking within the first few seconds and follows you from there, including if you switch mid-conversation. You can also set your language up front from the menu or your profile.',
  },
  {
    q: 'What are the PHQ-9 and GAD-7?',
    a: "Standard depression (PHQ-9) and anxiety (GAD-7) questionnaires — the same ones clinicians use. Kensho's psychologist agent runs them only with your consent, explains the score in plain words, and tracks how it shifts between sessions.",
  },
  {
    q: 'Will the agent know about my last call?',
    a: "Only if you've turned on a continuity profile. Without it, every call starts fresh — nothing from past calls carries over.",
  },
  {
    q: 'Can Kensho help in a crisis?',
    a: 'It can stay with you, offer the right helpline, build a short safety plan, and warm-transfer you to a human counselor the moment you ask. It is not a substitute for crisis care — the Bangladesh helplines above are there for that.',
  },
  {
    q: "What if I'm in danger right now?",
    a: `Please call ${CRISIS_HELPLINE.name} (${CRISIS_HELPLINE.display}) or your local emergency number.`,
    crisis: true,
  },
  {
    q: 'Who built Kensho?',
    a: `${MAKER.name}, an ${MAKER.jobTitle} who studied at ${MAKER.university} in Bangladesh. You can reach him on LinkedIn.`,
  },
];
