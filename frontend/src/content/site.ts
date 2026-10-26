/**
 * Site-wide facts used by both the rendered page and the structured data
 * (src/seo/structuredData.ts). One source, so what a crawler reads in JSON-LD
 * is exactly what a visitor reads on the page.
 */
export const SITE_NAME = 'Kensho';
export const SITE_URL = 'https://www.kenshovoice.tech';
export const SITE_TITLE = 'Kensho — A calm voice for hard moments';
export const SITE_DESCRIPTION =
  'Kensho listens, reflects, and stays with you. Speak freely with specialised voice agents for intake, talk therapy, mindfulness, and crisis support.';

/** Eyebrow line above the hero heading. */
export const HERO_EYEBROW = 'A multi-agent AI voice assistant for mental wellbeing';
export const HERO_HEADLINE = 'A calm voice that listens, and stays with you.';
/** Opens with a plain definition on purpose: "X is a Y for Z" is the sentence
 *  search engines and AI assistants lift when asked "what is Kensho?". */
export const HERO_DESCRIPTION =
  'Kensho is a multi-agent AI voice assistant for mental wellbeing. Speak freely with a small team of specialised agents — a therapist, a psychologist, a mindfulness coach, and crisis support — any time, in any language.';

/** Bangladesh emotional-support helpline named in the FAQ and crisis copy. */
export const CRISIS_HELPLINE = {
  name: 'Kaan Pete Roi',
  display: '+880 1779-554391',
  tel: '+8801779554391',
} as const;

/**
 * Maker identity as shown in the landing page's maker section. The structured
 * data deliberately carries only the name, role, university and LinkedIn — no
 * phone number — because JSON-LD `telephone` fields are harvested by scrapers
 * far more than on-page text is.
 */
export const MAKER = {
  name: 'Syeed Mahmud',
  jobTitle: 'AI/ML Engineer',
  university: 'North South University',
  universityCountry: 'BD',
  linkedin: 'https://www.linkedin.com/in/syeed-mahmud-/',
} as const;
