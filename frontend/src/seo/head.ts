/**
 * <head> tags injected at build time (scripts/prerender.mjs) through the
 * <!--app-head--> slot in index.html.
 *
 *   landingHead()  canonical + Open Graph + Twitter card for the prerendered "/"
 *   shellHead()    noindex for dist/app.html — the SPA shell every signed-in or
 *                  token-driven route boots from. robots.txt keeps crawlers out
 *                  of those routes, but only a noindex meta keeps a linked URL
 *                  out of the index.
 *
 * Favicon, manifest and theme-color are static in index.html so `vite dev`
 * gets them too. Per-route <title> is handled client-side by lib/pageMeta.ts.
 */
import { HERO_HEADLINE, SITE_DESCRIPTION, SITE_NAME, SITE_TITLE, SITE_URL } from '@/content/site';

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
const meta = (attr: 'property' | 'name', key: string, value: string) => `<meta ${attr}="${key}" content="${esc(value)}">`;

/** The card shows the wordmark and the hero headline on a dark background. */
export const OG_IMAGE = { path: '/og.png', width: 1200, height: 630, alt: `${SITE_NAME} wordmark with the headline “${HERO_HEADLINE}”` };

export function landingHead(): string {
  const canonical = `${SITE_URL}/`;
  const image = `${SITE_URL}${OG_IMAGE.path}`;
  return [
    `<link rel="canonical" href="${canonical}">`,
    meta('property', 'og:type', 'website'),
    meta('property', 'og:site_name', SITE_NAME),
    meta('property', 'og:url', canonical),
    meta('property', 'og:title', SITE_TITLE),
    meta('property', 'og:description', SITE_DESCRIPTION),
    meta('property', 'og:image', image),
    meta('property', 'og:image:width', String(OG_IMAGE.width)),
    meta('property', 'og:image:height', String(OG_IMAGE.height)),
    meta('property', 'og:image:alt', OG_IMAGE.alt),
    meta('property', 'og:locale', 'en_US'),
    meta('name', 'twitter:card', 'summary_large_image'),
    meta('name', 'twitter:title', SITE_TITLE),
    meta('name', 'twitter:description', SITE_DESCRIPTION),
    meta('name', 'twitter:image', image),
    meta('name', 'twitter:image:alt', OG_IMAGE.alt),
  ].join('\n  ');
}

export function shellHead(): string {
  return meta('name', 'robots', 'noindex, follow');
}
