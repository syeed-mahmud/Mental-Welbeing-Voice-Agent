/**
 * Prerender "/" to static HTML.
 *
 * Runs after the client build and the SSR build (see "build" in package.json):
 *
 *   dist/index.html          ← client template, with hashed <script>/<link> tags
 *   dist/server/entry-server.js ← Vite SSR bundle exporting render(url)
 *
 * and produces two documents:
 *
 *   dist/index.html  landing page with the full markup inside #root — what a
 *                    crawler (or a visitor with JavaScript off) actually reads
 *   dist/app.html    the same template with an EMPTY #root — the SPA shell that
 *                    vercel.json / server.js serve for every other route, so
 *                    /login never hydrates a login tree against landing markup
 *
 * The build fails loudly if the rendered page comes back thin: the whole point
 * is that the landing copy exists without JavaScript, and a silent regression
 * to an empty page is the one failure this script exists to prevent.
 */
import { readFile, writeFile, rm } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dist = path.join(root, 'dist');
const serverDir = path.join(dist, 'server');
const templatePath = path.join(dist, 'index.html');

const HTML_PLACEHOLDER = '<!--app-html-->';
const HEAD_PLACEHOLDER = '<!--app-head-->';

// Sanity floor for the rendered landing page. The real page is well above this;
// the number only needs to separate "rendered" from "blank or half-rendered".
const MIN_WORDS = 600;
// Strings that must appear in the output. Update if the copy changes.
const MUST_CONTAIN = ['<h1', 'Is Kensho a replacement for therapy?', 'Multilingual'];

function fail(msg) {
  console.error(`\n[prerender] ✗ ${msg}\n`);
  process.exit(1);
}

function wordCount(html) {
  const text = html
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&[a-z#0-9]+;/gi, ' ');
  return text.split(/\s+/).filter(Boolean).length;
}

const template = await readFile(templatePath, 'utf8');
if (!template.includes(HTML_PLACEHOLDER)) {
  fail(`${HTML_PLACEHOLDER} missing from dist/index.html — did index.html lose its placeholder?`);
}

const { render, seoFiles, landingHead, shellHead } = await import(pathToFileURL(path.join(serverDir, 'entry-server.js')).href);
const { html: appHtml, head: appHead } = render('/');

const words = wordCount(appHtml);
if (words < MIN_WORDS) fail(`"/" rendered only ${words} words (< ${MIN_WORDS}). The landing page is not being prerendered.`);
for (const needle of MUST_CONTAIN) {
  if (!appHtml.includes(needle)) fail(`rendered "/" does not contain ${JSON.stringify(needle)}`);
}

// Structured data: must be present, must be valid JSON, and its FAQ must match
// the questions actually rendered on the page (same source module, but check
// the output rather than trust the wiring).
const ldMatch = appHead.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/);
if (!ldMatch) fail('no JSON-LD block in rendered head');
let graph;
try {
  graph = JSON.parse(ldMatch[1]);
} catch (e) {
  fail(`JSON-LD does not parse: ${e.message}`);
}
const faq = (graph['@graph'] ?? []).find((n) => n['@type'] === 'FAQPage');
if (!faq || !faq.mainEntity?.length) fail('JSON-LD has no FAQPage with questions');
// React escapes ' " & < > as entities in markup; JSON-LD carries them raw.
// Tags are stripped too: the crisis answer wraps its helpline in a link.
const pageText = appHtml
  .replace(/<[^>]+>/g, '')
  .replace(/&#x27;|&#39;/g, "'").replace(/&quot;/g, '"')
  .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
for (const q of faq.mainEntity) {
  if (!pageText.includes(q.name)) fail(`FAQ question in JSON-LD is not on the page: ${JSON.stringify(q.name)}`);
  if (!pageText.includes(q.acceptedAnswer.text)) fail(`FAQ answer in JSON-LD is not on the page: ${JSON.stringify(q.name)}`);
}
if (!template.includes(HEAD_PLACEHOLDER)) fail(`${HEAD_PLACEHOLDER} missing from dist/index.html`);

const landing = template.replace(HEAD_PLACEHOLDER, `${landingHead()}\n  ${appHead}`).replace(HTML_PLACEHOLDER, appHtml);
const shell = template.replace(HEAD_PLACEHOLDER, shellHead()).replace(HTML_PLACEHOLDER, '');

if (!landing.includes('rel="canonical"') || !landing.includes('property="og:image"')) fail('landing head lacks canonical/og tags');
if (landing.includes('name="robots"')) fail('landing page must not carry a robots meta');
if (!shell.includes('content="noindex, follow"')) fail('app shell lacks noindex');
for (const asset of ['og.png', 'favicon.svg', 'favicon-32.png', 'apple-touch-icon.png', 'site.webmanifest']) {
  await readFile(path.join(dist, asset)).catch(() => fail(`public/${asset} missing from dist — run scripts/assets/render.sh`));
}

await writeFile(templatePath, landing, 'utf8');
await writeFile(path.join(dist, 'app.html'), shell, 'utf8');
// Same shell, served by the host with HTTP 404 for unknown paths; React's
// catch-all route renders the not-found page inside it.
await writeFile(path.join(dist, '404.html'), shell, 'utf8');

// robots.txt / sitemap.xml / llms.txt — same content modules as the page.
const files = seoFiles(new Date().toISOString().slice(0, 10));
if (!files['robots.txt'].includes('Sitemap: ')) fail('robots.txt has no Sitemap line');
if (!files['sitemap.xml'].includes('<loc>')) fail('sitemap.xml has no URLs');
for (const q of faq.mainEntity) {
  if (!files['llms.txt'].includes(q.name)) fail(`llms.txt is missing FAQ entry ${JSON.stringify(q.name)}`);
}
for (const [name, body] of Object.entries(files)) await writeFile(path.join(dist, name), body, 'utf8');

// The SSR bundle must not ship: it is publicly downloadable from dist/ and
// duplicates every asset. Only its output matters.
await rm(serverDir, { recursive: true, force: true });

console.log(`[prerender] ✓ dist/index.html  "/" prerendered (${words} words, ${(landing.length / 1024).toFixed(0)} KB)`);
console.log(`[prerender] ✓ JSON-LD          ${graph['@graph'].map((n) => [].concat(n['@type']).join('+')).join(', ')}; ${faq.mainEntity.length} FAQ entries`);
console.log(`[prerender] ✓ dist/app.html    empty SPA shell for the app routes`);
console.log(`[prerender] ✓ dist/404.html    same shell, served with HTTP 404 for unknown paths`);
console.log(`[prerender] ✓ ${Object.keys(files).join(', ')}`);
console.log(`[prerender] ✓ head: canonical + Open Graph + Twitter on "/", noindex on app shell`);
