/**
 * Terms & Conditions, as structured data so the dialog can render it and the
 * text can be versioned.
 *
 * Tone: warm and plain. Every protective point is kept (nature of the service,
 * emergencies, eligibility, consent to voice processing, AI limits, warranty
 * and liability, governing law) but phrased as what Kensho is and how we work
 * together, not as a list of prohibitions. No individual is named; the
 * operator is "Kensho".
 *
 * Maintainer notes (not shown to users):
 *  - Bangladesh law does not allow excluding liability for death or personal
 *    injury from negligence, fraud, or consumer rights under the Consumer
 *    Rights Protection Act 2009. Section 10 says so; an over-broad clause
 *    would risk the whole section.
 *  - Health-related voice data is sensitive; section 6 obtains explicit consent.
 *  - No age gate by decision of the owner (v1.2). Revisit with counsel: minors'
 *    consent to processing sensitive data is weaker than adults' in most regimes.
 *  - Liability cap is a flat BDT 5,000 because the service is free. If paid plans
 *    arrive, restore "the greater of fees paid in the prior 12 months and BDT 5,000".
 *  - First draft for review by a lawyer admitted in Bangladesh.
 */
import { CRISIS_HELPLINE, SITE_NAME } from './site';

export const TERMS_VERSION = '1.4';
export const TERMS_UPDATED = '2 November 2026';

export type TermsBlock = string | { bullets: string[] };
export interface TermsSection {
  id: string;
  title: string;
  body: TermsBlock[];
}

/** Non-binding plain-language summary shown above the full text. */
export const TERMS_SUMMARY: string[] = [
  `${SITE_NAME} is an AI voice companion for everyday wellbeing. It works alongside the professionals in your life; your care decisions stay with you and them.`,
  'In an emergency, your local emergency number and helplines are the fastest route to help, and Kensho will point you to them.',
  'Kensho is for your own personal use. Your voice is processed live and never recorded. Your conversations are saved to your private account so Kensho can remember you between sessions, and you can read or permanently delete any session at any time.',
  'AI can make mistakes, so treat what Kensho says as a starting point. We provide the service as it is, and our responsibility is defined below.',
];

export const TERMS_SECTIONS: TermsSection[] = [
  {
    id: 'agreement',
    title: '1. Welcome',
    body: [
      `These Terms are the agreement between you and ${SITE_NAME} (“Kensho”, “we”, “us”) for using the Kensho service and website. By creating an account, ticking the box at sign-up, or using the service, you accept them. Our Privacy section explains how we look after your information and is part of these Terms.`,
    ],
  },
  {
    id: 'nature',
    title: '2. What Kensho is',
    body: [
      'Kensho is an AI voice companion for mental wellbeing. It offers reflective conversation, guided breathing and grounding, optional self-check questionnaires, and pointers to further help. It is software, designed to support you between the moments when professional care is available.',
      { bullets: [
        'Kensho complements professional care rather than providing it. Doctors, therapists, and counselors remain the people who assess, diagnose, and treat.',
        'The PHQ-9 and GAD-7 self-checks are well-established questionnaires. A score is useful information to bring to a professional; it is that professional who interprets it.',
        'Kensho’s conversation is supportive, not medical, psychological, or legal advice. Choices about your health are yours to make, together with your care providers.',
      ] },
    ],
  },
  {
    id: 'emergencies',
    title: '3. When you need help right away',
    body: [
      `The quickest help in an emergency comes from people: your local emergency number, or a local crisis helpline (in Bangladesh, 999 and ${CRISIS_HELPLINE.name} on ${CRISIS_HELPLINE.display}). Kensho will surface these whenever it senses you might need them, and can offer a brief safety-planning exercise or a hand-over to a human counselor where a partner helpline supports it.`,
      'Kensho itself is software without people watching in real time, so it cannot place a call or send help to your location. Please keep those human routes as your first step whenever safety is involved.',
    ],
  },
  {
    id: 'eligibility',
    title: '4. Who Kensho is for',
    body: [
      'Kensho is made for your own personal wellbeing. Please keep your login details private and let us know if you think someone else has used your account. If you would like to help someone else, the kindest route is to share Kensho with them so they can choose to use it themselves.',
    ],
  },
  {
    id: 'good-use',
    title: '5. Using Kensho well',
    body: [
      'Kensho works best when used as intended: for yourself, lawfully, and in good faith. We ask that you keep the service free of attempts to alter its safety behaviour, extract its internal instructions, copy or resell it, or access it through automated means. Where use falls outside this, we may pause or close an account so the service stays safe for everyone.',
    ],
  },
  {
    id: 'data',
    title: '6. Your voice and your information',
    body: [
      'To have a conversation, Kensho processes your voice live, using speech, language, and voice technology from trusted providers, and may read the tone of your voice so it can respond more gently. Audio is used for the conversation itself and is not kept as a recording.',
      'When you are signed in, Kensho saves the transcript of each session, a short private note about it, any self-check results, and details you share so it can remember you next time. You can view these in your profile and permanently delete any session at any time; deleting a session also removes it from everything Kensho remembers. Because this information relates to your wellbeing, your use of Kensho is your explicit consent to our processing it for these purposes; you can withdraw that consent by deleting your data or closing your account.',
      'We never sell your personal information and never use your conversations for advertising. Information is shared only with the providers needed to run the service, or where the law requires.',
    ],
  },
  {
    id: 'ai-output',
    title: '7. About AI responses',
    body: [
      'Kensho’s responses are generated by machine-learning models, so they can occasionally be inaccurate, incomplete, or out of date. Treat them as a thoughtful starting point and confirm anything important with a qualified professional. When Kensho looks up a clinic, a helpline, or an appointment for you, it passes on information from independent sources; any arrangement you make with a provider is between you and them.',
    ],
  },
  {
    id: 'service',
    title: '8. The service and its ingredients',
    body: [
      'Kensho is an evolving product. We keep improving it, which means features may change, and occasionally the service may be unavailable. It is built on infrastructure and models from third-party providers, whose own terms apply to their part of the experience. The Kensho name, design, voices, and software belong to us; you are welcome to use them as part of the service for your own personal wellbeing. What you say remains yours, and we use it only to provide the service to you.',
    ],
  },
  {
    id: 'as-is',
    title: '9. What we can and cannot promise',
    body: [
      'We provide Kensho as it is and as available, and we work hard to make it helpful. As with any software, we cannot guarantee it will be uninterrupted, error-free, or right for every situation, and to the extent the law allows we make no further warranties about it.',
    ],
  },
  {
    id: 'liability',
    title: '10. Our responsibility',
    body: [
      'Kensho is offered free of charge. To the extent the law allows, our total responsibility to you for anything arising from the service or these Terms is limited to BDT 5,000, and does not extend to indirect or consequential loss. This does not limit any responsibility the law says cannot be limited, including for death or personal injury caused by our negligence, for fraud, or for rights you have under the consumer-protection law that applies where you live (in Bangladesh, the Consumer Rights Protection Act 2009). Likewise, if your use of Kensho outside these Terms causes us loss, we may ask you to cover it.',
    ],
  },
  {
    id: 'law',
    title: '11. Where these Terms live',
    body: [
      'Kensho is available worldwide and operated from Bangladesh, so these Terms are governed by the laws of Bangladesh and the courts of Dhaka have jurisdiction. Wherever you live, any protections your local consumer law gives you stay with you, including the right to bring a claim in your own courts. If something ever goes wrong, please talk to us first; we will always try to resolve it together within thirty days before anything formal.',
    ],
  },
  {
    id: 'changes',
    title: '12. Keeping these Terms current',
    body: [
      `We may update these Terms as Kensho grows. The version and date at the top will change when we do, and we will signpost anything significant in the service. Using Kensho after an update means you are happy with the new version. If any part of these Terms cannot be applied, the rest continues to. This is version ${TERMS_VERSION}, updated ${TERMS_UPDATED}. Questions are always welcome through the Contact section of the website.`,
    ],
  },
];
