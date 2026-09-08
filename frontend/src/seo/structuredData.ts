/**
 * JSON-LD for the landing page.
 *
 * Emitted once, at build time, into the <head> of the prerendered "/"
 * (see entry-server.tsx → scripts/prerender.mjs). It never ships in the client
 * bundle: it is for crawlers and AI search engines, which read the raw HTML.
 *
 * Every string here comes from src/content/*, the same modules the visible
 * sections render from, so the page and its schema cannot drift apart.
 *
 * Kept honest on purpose: no aggregateRating, no review counts, no medical
 * claims. Kensho's own FAQ says it is not a replacement for therapy, and the
 * schema says the same.
 */
import { AGENTS } from '@/content/agents';
import { CAPABILITY_NAMES } from '@/content/capabilities';
import { FAQ_ITEMS } from '@/content/faq';
import { HERO_DESCRIPTION, HERO_EYEBROW, MAKER, SITE_DESCRIPTION, SITE_NAME, SITE_TITLE, SITE_URL } from '@/content/site';

type JsonLd = Record<string, unknown>;

const id = (fragment: string) => `${SITE_URL}/#${fragment}`;

export function landingStructuredData(): JsonLd {
  const maker: JsonLd = {
    '@type': 'Person',
    '@id': id('maker'),
    name: MAKER.name,
    jobTitle: MAKER.jobTitle,
    url: MAKER.linkedin,
    sameAs: [MAKER.linkedin],
    alumniOf: {
      '@type': 'CollegeOrUniversity',
      name: MAKER.university,
      address: { '@type': 'PostalAddress', addressCountry: MAKER.universityCountry },
    },
  };

  const organization: JsonLd = {
    '@type': 'Organization',
    '@id': id('organization'),
    name: SITE_NAME,
    url: SITE_URL,
    slogan: HERO_EYEBROW,
    description: SITE_DESCRIPTION,
    founder: { '@id': id('maker') },
  };

  const website: JsonLd = {
    '@type': 'WebSite',
    '@id': id('website'),
    url: SITE_URL,
    name: SITE_NAME,
    description: SITE_DESCRIPTION,
    publisher: { '@id': id('organization') },
    inLanguage: 'en',
  };

  const app: JsonLd = {
    '@type': ['SoftwareApplication', 'WebApplication'],
    '@id': id('app'),
    name: SITE_NAME,
    url: SITE_URL,
    description: HERO_DESCRIPTION,
    applicationCategory: 'HealthApplication',
    applicationSubCategory: 'Mental wellbeing voice assistant',
    operatingSystem: 'Any (web browser)',
    browserRequirements: 'Requires a modern browser with microphone access',
    offers: { '@type': 'Offer', price: '0', priceCurrency: 'USD' },
    featureList: [...CAPABILITY_NAMES],
    // The four voice agents, as named in "The team" section.
    hasPart: AGENTS.map((a) => ({
      '@type': 'SoftwareApplication',
      name: `${SITE_NAME} ${a.name}`,
      applicationCategory: 'HealthApplication',
      description: a.text,
    })),
    author: { '@id': id('maker') },
    publisher: { '@id': id('organization') },
  };

  const faq: JsonLd = {
    '@type': 'FAQPage',
    '@id': id('faq'),
    mainEntity: FAQ_ITEMS.map((f) => ({
      '@type': 'Question',
      name: f.q,
      acceptedAnswer: { '@type': 'Answer', text: f.a },
    })),
  };

  const webpage: JsonLd = {
    '@type': 'WebPage',
    '@id': id('webpage'),
    url: SITE_URL,
    name: SITE_TITLE,
    description: SITE_DESCRIPTION,
    isPartOf: { '@id': id('website') },
    about: { '@id': id('app') },
    mainEntity: { '@id': id('app') },
    inLanguage: 'en',
  };

  return {
    '@context': 'https://schema.org',
    '@graph': [organization, website, webpage, app, faq, maker],
  };
}

/**
 * Serialise for embedding in HTML. `<` is escaped so a string containing
 * "</script>" can never terminate the block. This is a data block, not an
 * executable script, so the site's CSP `script-src` does not apply to it.
 */
export function structuredDataScript(data: JsonLd): string {
  return `<script type="application/ld+json">${JSON.stringify(data).replace(/</g, '\\u003c')}</script>`;
}
