/**
 * Crawler-facing text files, generated at build time by scripts/prerender.mjs
 * into dist/. Built from src/content/* like the page and its JSON-LD, so all
 * three say the same thing.
 *
 *   robots.txt   who may crawl what, and where the sitemap is
 *   sitemap.xml  the one public content URL — auth-gated routes are left out
 *   llms.txt     a plain-text summary for AI assistants (llmstxt.org)
 */
import { AGENTS } from '@/content/agents';
import { CAPABILITIES, FEATURED_CAPABILITIES } from '@/content/capabilities';
import { FAQ_ITEMS } from '@/content/faq';
import { CRISIS_HELPLINE, HERO_DESCRIPTION, MAKER, SITE_DESCRIPTION, SITE_NAME, SITE_URL } from '@/content/site';

/** Routes that are public and hold content. Only these belong in the sitemap. */
const CONTENT_ROUTES = ['/'];

/** Signed-in or token-driven routes. Nothing for a crawler there. */
const PRIVATE_ROUTES = ['/profile', '/session', '/reset-password', '/docs/admin', '/api/'];

/** AI crawlers named explicitly so intent is unambiguous; `*` already covers them. */
const AI_CRAWLERS = ['GPTBot', 'OAI-SearchBot', 'ChatGPT-User', 'ClaudeBot', 'Claude-SearchBot', 'PerplexityBot', 'Google-Extended', 'Applebot-Extended', 'Bingbot'];

export function robotsTxt(): string {
  const lines = ['User-agent: *', 'Allow: /', ...PRIVATE_ROUTES.map((r) => `Disallow: ${r}`), ''];
  for (const bot of AI_CRAWLERS) lines.push(`User-agent: ${bot}`, 'Allow: /', '');
  lines.push(`Sitemap: ${SITE_URL}/sitemap.xml`, '');
  return lines.join('\n');
}

export function sitemapXml(lastmod: string): string {
  const urls = CONTENT_ROUTES.map(
    (r) => `  <url>\n    <loc>${SITE_URL}${r === '/' ? '/' : r}</loc>\n    <lastmod>${lastmod}</lastmod>\n    <changefreq>monthly</changefreq>\n    <priority>1.0</priority>\n  </url>`,
  );
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.join('\n')}\n</urlset>\n`;
}

export function llmsTxt(): string {
  const capabilities = [...FEATURED_CAPABILITIES, ...CAPABILITIES];
  const out: string[] = [
    `# ${SITE_NAME}`,
    '',
    `> ${SITE_DESCRIPTION}`,
    '',
    HERO_DESCRIPTION,
    '',
    `It is not a replacement for therapy or emergency care. It is built for the moments in between, and hands over to a human helpline (${CRISIS_HELPLINE.name}, ${CRISIS_HELPLINE.display}, Bangladesh) when someone is in danger.`,
    '',
    '## The agents',
    '',
    ...AGENTS.map((a) => `- ${a.name} (${a.sub.toLowerCase()}): ${a.text}`),
    '',
    '## Capabilities',
    '',
    ...capabilities.map((c) => `- ${c.name}: ${c.text}`),
    '',
    '## Frequently asked',
    '',
    ...FAQ_ITEMS.flatMap((f) => [`- ${f.q} ${f.a}`]),
    '',
    '## Who made it',
    '',
    `- ${MAKER.name}, ${MAKER.jobTitle}, ${MAKER.university}, Bangladesh. ${MAKER.linkedin}`,
    '',
    '## Links',
    '',
    `- [Home](${SITE_URL}/): landing page with how a session works, the agents, capabilities, privacy and FAQ`,
    `- [Sign up](${SITE_URL}/signup): create an account to start a voice session`,
    '',
  ];
  return out.join('\n');
}

/** Everything prerender writes next to index.html. */
export function seoFiles(lastmod: string): Record<string, string> {
  return {
    'robots.txt': robotsTxt(),
    'sitemap.xml': sitemapXml(lastmod),
    'llms.txt': llmsTxt(),
  };
}
