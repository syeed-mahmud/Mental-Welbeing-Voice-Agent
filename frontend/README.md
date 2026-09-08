# Kensho Frontend

Vite + React single-page app, plus Vercel serverless functions for runtime
config and LiveKit token minting.

## Layout

```
index.html               HTML template (placeholders filled at build time)
src/entry-client.tsx     Browser entry — hydrates "/" or renders other routes
src/entry-server.tsx     Build-time entry — renders "/" to static HTML
src/pages/               Landing, Login, Signup, Profile, Session, ResetPassword
src/components/          Landing sections, auth card, voice modal, layout
src/content/             Landing copy as data (hero, agents, capabilities, FAQ, maker)
src/seo/                 JSON-LD + robots/sitemap/llms.txt builders — read src/content at build
src/content/terms.ts     Terms & Conditions text (versioned; TERMS_VERSION / TERMS_UPDATED)
src/components/legal/    TermsModal — opened from the footer, signup checkbox, or /#terms
src/lib/                 Supabase, auth, profile, language, config helpers
api/config.js            Serverless — runtime config JSON from env vars
api/livekit-token.js     Serverless — mints LiveKit tokens
scripts/prerender.mjs    Build step — writes dist/index.html + dist/app.html + crawler files
scripts/assets/          One-off renderers for og.png and PNG favicons (headless Chrome)
public/                  Favicon, apple-touch-icon, og.png, site.webmanifest (copied to dist/)
server.js                Express equivalent of the Vercel setup, for local runs
vercel.json              Rewrites, security headers, CSP
```

## Build and prerendering

```sh
npm run build
```

runs four steps: `tsc`, the client bundle, an SSR bundle of `src/entry-server.tsx`,
and `scripts/prerender.mjs`. The last step renders the landing route once in
Node and writes two documents:

- `dist/index.html` — the landing page with its full markup already in the
  HTML, so search engines and AI crawlers that do not execute JavaScript still
  read the copy, headings and FAQ. The browser hydrates it. Its `<head>` also
  carries a JSON-LD graph (Organization, WebSite, WebPage, SoftwareApplication,
  FAQPage, Person) built from `src/content/` — the same modules the sections
  render from, so schema and page text cannot drift. The build fails if a FAQ
  entry in the schema is missing from the rendered page.
- The landing `<head>` also gets a canonical URL, Open Graph and Twitter card
  tags (`src/seo/head.ts`); `app.html` gets `noindex, follow` instead. Each page
  sets its own `<title>` and robots meta through `usePageMeta` in `src/lib/pageMeta.ts`.
- `dist/robots.txt`, `dist/sitemap.xml`, `dist/llms.txt` — crawler files, also
  generated from `src/content/` (see `src/seo/files.ts`). Signed-in routes are
  disallowed and left out of the sitemap; the named AI crawlers are allowed.
- `dist/app.html` — the same template with an empty root. `vercel.json`
  rewrites every non-root, non-API path here, so `/login` and friends boot as
  a normal SPA instead of hydrating against landing markup.

Only `/` is prerendered on purpose: every other route is auth-gated or driven by
a URL token, and its first paint is a spinner. The prerender step fails the
build if the rendered page comes back under 600 words or without its `<h1>`,
so a regression cannot ship silently. `npm run build:client` skips prerendering
when you only need the bundle.

Static assets in `public/` (favicon, apple-touch icon, `og.png`, web manifest)
are copied into `dist/` by Vite. The PNGs are rendered from `public/favicon.svg`
and `scripts/assets/og-card.html` with headless Chrome — re-run
`bash scripts/assets/render.sh` if the headline or the mark changes. The card
copy mirrors `HERO_EYEBROW` / `HERO_HEADLINE` in `src/content/site.ts`.

## Bundle shape

Every route except `/` is code-split (`React.lazy` in `src/App.tsx`), and the
matched route's chunk is preloaded as soon as the URL matches so it downloads
while `AuthGate` checks the session. `livekit-client` ships only with the
session page and the call modal; `three` is its own chunk, loaded by the landing
background in idle time after first paint. React lives in a `react` vendor
chunk so it stays cached across deploys. Keep it that way: never import
`livekit-client` or `three` from anything the landing page renders eagerly.

The maker portrait is served as WebP (`src/assets/syeed-{520,1040}.webp`,
encoded from the original `syeed.png` by `scripts/assets/render.sh`). The PNG
stays in the repo as the master and is not imported anywhere.

Two rules keep hydration clean: never read `localStorage`, `navigator` or
`window` during render on the landing tree (do it in an effect), and anything
that hides content until JavaScript runs needs a `<noscript>` override in
`index.html` (see the maker section).

## Local development

Use the FastAPI service in `../voice support/`, which serves these files
and a dynamic `/config.js`:

```sh
cd "../voice support"
./run.sh
```

Open `http://localhost:8000`.

## Deploying to Vercel

The frontend and the token-mint endpoint deploy together — the
serverless function in `api/livekit-token.js` runs on the same Vercel
domain as the static site.

1. Project Settings → General → set **Root Directory** to `frontend`.
2. Project Settings → Environment Variables. See `.env.example` for the
   full list. Required:

   **Runtime (public — served by api/config.js):**
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `LIVEKIT_URL`

   **Serverless (secret — read by api/livekit-token.js):**
   - `LIVEKIT_API_KEY`
   - `LIVEKIT_API_SECRET`
   - `SUPABASE_JWT_SECRET`

3. Deploy. Vercel runs `npm run build` (client bundle + prerender) and
   detects the files in `api/` as serverless functions automatically.

After deploying:

- Confirm `curl -A GPTBot https://your-domain/` returns the landing copy in
  the HTML (not an empty `<div id="root">`), and `/login` returns the shell.
- Confirm `https://your-domain/api/config` returns JSON.
- Confirm sign-up creates a row in `auth.users` and `public.profiles`.
- Confirm starting a session reaches the agent worker (deployed
  separately to LiveKit Cloud — see `../voice support/README.md`).

## Security

- All versioned CDN scripts (Supabase, LiveKit, GSAP, ScrollTrigger,
  three.js, Iconify) carry SHA-384 SRI hashes — a compromised CDN can't
  substitute the file. Tailwind's runtime CDN intentionally has no SRI
  because that URL serves a dynamic build; for production-grade
  hardening, replace it with a precompiled Tailwind CSS file.
- Content-Security-Policy is enforced two ways: a `<meta>` tag in each
  HTML page (local dev) and HTTP headers in `vercel.json` (production,
  plus `frame-ancestors`, `upgrade-insecure-requests`, and hardening
  headers `Referrer-Policy`, `X-Content-Type-Options`, `X-Frame-Options`,
  `Permissions-Policy`).
- No server-side secret reaches the browser. `config.js` contains only
  Supabase URL + anon key (public by design — RLS protects data), the
  LiveKit wss URL, and the agent name. `LIVEKIT_API_SECRET` and
  `SUPABASE_JWT_SECRET` are read only by the serverless function at
  runtime.

## Tests

```sh
cd frontend
npm install
node --test api/livekit-token.test.mjs
```
