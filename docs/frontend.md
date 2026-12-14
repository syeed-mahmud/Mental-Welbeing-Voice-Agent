# Frontend

`frontend/` is the Kensho web app: a Vite + React 18 + TypeScript single-page app with a prerendered landing page. It also contains a small Node tier (an Express server for local runs, and Vercel functions in production) that serves runtime config and mints LiveKit tokens. This document covers routing, code splitting, the auth gate, the Supabase client, the session page's LiveKit wiring, the profile page's data, the build and prerender pipeline, SEO, security headers, and local development. Everything here was checked against the code. Where `frontend/README.md` disagrees, the code wins; the differences are listed under [Gotchas](#gotchas-and-invariants).

## Overview

```
frontend/
  index.html                 template with <!--app-head--> and <!--app-html--> slots
  src/entry-client.tsx       browser entry: hydrateRoot if #root has an element child, else createRoot
  src/entry-server.tsx       build-time render("/") + re-exports of the SEO builders
  src/App.tsx                routes, lazy loaders, AuthGate, RecoveryRedirect
  src/pages/                 Landing, Login, Signup, ResetPassword, Profile, Session, NotFound
  src/components/            landing sections, layout (Navbar, Footer, WebGLBackground), auth, profile, legal
  src/content/               landing copy as data (site, agents, capabilities, faq, terms)
  src/seo/                   JSON-LD, <head> tags, robots/sitemap/llms.txt builders
  src/lib/                   config, supabase, auth, profile, language, pageMeta, safePath, useBeginSession
  src/routes/livekit-token.js  shared token handler (Express and Vercel)
  api/livekit-token.js       Vercel function; re-exports the shared handler
  server.js                  Express: /api/config, /api/livekit-token, dist/ static, SPA routes
  scripts/prerender.mjs      post-build: writes dist/index.html, app.html, 404.html, robots/sitemap/llms
  vercel.json                rewrites and security headers
```

Main dependencies (`frontend/package.json`): `react` and `react-dom` 18, `react-router-dom` 6, `@supabase/supabase-js` 2, `livekit-client` 2, `three`, `gsap`, plus `express`, `jose` and `livekit-server-sdk` for the server side. Styling uses Tailwind (`tailwind.config.ts`, `postcss.config.js`) and `src/styles/global.css` / `src/styles/auth.css`. Icons come from the `iconify-icon` web component, loaded from `code.iconify.design` in `index.html` with an SRI hash and declared for JSX in `src/vite-env.d.ts`.

## Routing

Routes are defined in `App` (`frontend/src/App.tsx`):

| Path | Component | Gate | Loading |
| --- | --- | --- | --- |
| `/` | `LandingPage` | none | static import (it must be renderable by `renderToString`) |
| `/login` | `LoginPage` | `AuthGate requireAuth={false}` | lazy |
| `/signup` | `SignupPage` | `AuthGate requireAuth={false}` | lazy |
| `/reset-password` | `ResetPasswordPage` | none, on purpose (see below) | lazy |
| `/profile` | `ProfilePage` | `AuthGate requireAuth={true}` | lazy |
| `/session` | `SessionPage` | `AuthGate requireAuth={true}` | lazy |
| `*` | `NotFoundPage` | none | lazy |

### Code splitting and preloading

Each lazy route has its loader in the `loaders` map. An effect in `App` calls the matching loader as soon as `location.pathname` changes, so the page chunk downloads while `AuthGate` is still checking the session instead of after it. `Suspense` falls back to `RouteFallback`, a blank `#050507` canvas.

Other splits:

- `vite.config.ts` `manualChunks` puts `react`, `react-dom`, `react-router`, `react-router-dom` and `scheduler` in a `react` chunk. The SSR build does not use `manualChunks`.
- `three` is loaded on the landing page with `import('three')` inside `whenIdle` (`requestIdleCallback`, or after 200 ms at most) in `src/components/layout/WebGLBackground.tsx`. `SessionPage` imports `three` statically, so it is also part of the session route's dependency graph.
- `livekit-client` is imported only by `src/pages/SessionPage.tsx`.
- `TermsModal` is lazy in both `Footer.tsx` and `SignupPage.tsx`.

Do not import `livekit-client` or `three` from anything the landing page renders eagerly.

### AuthGate

`AuthGate` (in `App.tsx`):

1. Gets the Supabase client (`getSupabase() ?? initSupabase()`). If there is none (missing config), the status becomes `guest`.
2. Subscribes to `onAuthStateChange` first, then reads `getSession()`, so a session that arrives during the read (for example right after login) is not missed.
3. While loading it renders "Checking authentication…".
4. With `requireAuth` and no session, it redirects to `/login?from=<pathname>`.
5. Without `requireAuth` and with a session (on login or signup pages), it redirects to `from`, after `safeInternalPath` sanitises it.

`safeInternalPath` (`src/lib/safePath.ts`) only accepts paths that start with a single `/` and contain no backslash. This blocks open redirects through `?from=`.

### Password recovery routing

`RecoveryRedirect` runs on every route. If the URL has `error_code` or `error_description` (in the query or the hash), or `type=recovery` in the hash, it moves the user to `/reset-password` and keeps the search and hash. It also listens for the `PASSWORD_RECOVERY` auth event. This handles Supabase falling back to the Site URL (`/`) when `redirectTo` is not on the project's Redirect URL allow-list.

`/reset-password` has no `AuthGate`, because a recovery link creates a session and `AuthGate requireAuth={false}` would redirect the user away before they could set a password. `AuthFlow` in recovery mode waits up to 8 seconds for a session, then switches to the `invalid` mode.

### Google OAuth return path

`signInWithGoogle` (`src/lib/auth.ts`) always redirects back to `${origin}/`. To land on the original target, `AuthFlow.handleGoogle` and `SignupPage.handleGoogleSignIn` store `from` in `sessionStorage['auth_return_to']`. `LandingPage` reads that key on mount and navigates there once a session exists, either right away or on `SIGNED_IN`.

## Runtime configuration

`loadConfig` (`src/lib/config.ts`) builds a `KenshoConfig`:

| Field | Build-time source (`import.meta.env`) | Default |
| --- | --- | --- |
| `supabaseUrl` | `VITE_SUPABASE_URL` | `''` |
| `supabaseAnonKey` | `VITE_SUPABASE_ANON_KEY` | `''` |
| `livekitUrl` | `VITE_LIVEKIT_URL` | `''` |
| `apiBaseUrl` | `VITE_API_BASE_URL` | `''` |
| `agentName` | `VITE_AGENT_NAME` | `voice-support` |

If `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` are both set at build time, those values are used and no request is made. Otherwise the app fetches `GET /api/config` and merges the JSON over the build-time values. The result is cached in a module variable. `getConfig()` returns the cached value, or `null` if `loadConfig` has not run yet.

Only `apiBaseUrl` is read after load, by `SessionPage` for the token call. `livekitUrl` and `agentName` from config are not used: the LiveKit URL comes from the token response (`wsUrl`), and the agent name is decided by the server.

`frontend/.env.example` lists server-side names (`SUPABASE_URL` and so on) and no `VITE_*` names. With that file as `.env`, Vite exposes nothing, and the app always goes through `/api/config`.

## Supabase client

`initSupabase` (`src/lib/supabase.ts`) creates a single client with:

- `persistSession: true`, `autoRefreshToken: true`;
- `detectSessionInUrl: true`, needed for the OAuth and email-link returns, which carry the session in the URL fragment;
- `flowType: 'implicit'`, chosen on purpose. With PKCE, a reset link opened on a different device from the one that requested it does not work.

If the config has no URL or anon key, it logs a warning and returns `null`. Every helper in `src/lib/auth.ts` and `src/lib/profile.ts` treats `null` as "auth not configured".

Auth helpers (`src/lib/auth.ts`): `signUp` (puts `full_name`, `age` and `gender` in user metadata), `signIn`, `signInWithGoogle`, `requestPasswordReset` (`redirectTo = origin + '/reset-password'`), `updatePassword`, `signOut`, `getSession`, `getJwt`, `requireAuth`, and `friendlyAuthError`, which turns Supabase rate-limit, network and credential errors into readable messages.

## Language preference

`src/lib/language.ts` holds `SUPPORTED_LANGUAGES` (`en, bn, hi, ur, ar, ta`) and `DEFAULT_LANGUAGE = 'en'`.

- `getLanguage()` checks `localStorage['kensho.language']`, then `navigator.languages`, then falls back to `en`.
- `setLanguage(code, userId)` writes to localStorage, sets `document.documentElement.lang`, and, when signed in, updates `profiles.preferred_language`.
- The Navbar language picker calls `setLanguage`. The profile settings pane saves `preferred_language` through `updateProfile` and mirrors it with `setLanguageLocal`.
- At call start, `SessionPage` sends `getLanguage()` as the `user_lang` participant attribute.

The Navbar starts with `DEFAULT_LANGUAGE` and applies `getLanguage()` in an effect, so the prerendered HTML and the first client render agree. See [Language](language.md) for what the agent does with this value.

## Session page

`src/pages/SessionPage.tsx` is a full-screen voice view: a Three.js particle field, a HUD with timer and status, a control row, and a transcript drawer.

### State

| State | Values | Meaning |
| --- | --- | --- |
| `sessionState` | `off`, `connecting`, `on` | Call lifecycle. The timer only runs while `on` |
| `agentState` | `idle`, `listening`, `speaking` | Drives `data-state` on the root and the status text |
| `transcriptState` | `closed`, `open` | Transcript drawer |
| `messages` | `{ id, role: 'user' or 'agent' or 'system', text, speaker }[]` | Local transcript. Not loaded from or saved to Supabase by this page |

Refs mirror state for the animation loop (`sessionStateRef`, `isMutedRef`, `speakingBurstRef`).

### Call start (`startCall`)

1. Resets state, then `getSession()`. With no session it navigates to `/login?from=/session`.
2. Calls `POST {apiBaseUrl}/api/livekit-token` with `Authorization: Bearer <access_token>`. Any status other than 2xx throws, which shows "Connection failed" and adds an agent line saying the room could not be joined.
3. Creates `new Room({ adaptiveStream: true, dynacast: true })` and registers handlers:
   - `TrackSubscribed`: remote audio tracks are attached to hidden `<audio>` elements on `document.body`.
   - `TrackUnsubscribed`: detaches the track and removes its elements.
   - `ParticipantAttributesChanged` and `ParticipantConnected`: `readAgentName` reads the remote `agent_name` attribute. A change from one real agent to another adds a system line, "Transferring call…".
   - `TranscriptionReceived`: only `final` segments are added. Segments from the local participant are labelled "You"; everything else gets the current `agentNameRef`.
   - `ActiveSpeakersChanged`: any non-local speaker sets the state to `speaking`, otherwise `listening`.
   - `Disconnected`: calls `endCall`.
4. `room.connect(wsUrl, token)`, then reads `agent_name` from any remote participant already in the room.
5. `setAttributes({ user_lang, user_tz })`. This is in its own try/catch so that a failure here, or a denied location prompt, does not block the call.
6. `setMicrophoneEnabled(true)`.
7. `shareDeviceLocation(room)`: a coarse `getCurrentPosition` (10 s timeout, 5 min max age), then a high-accuracy `watchPosition`. Each fix publishes `user_lat`, `user_lng`, `user_accuracy`. A fix more than 1.5 times worse than the best accuracy seen so far is ignored.
8. Attaches an `AnalyserNode` to the local mic track to drive the particle animation. Agent speech is simulated with a sine pulse, because the remote audio is not analysed.

### Other controls

- Mute: `setMicrophoneEnabled(!muted)`. Keyboard shortcut `M`, except while typing in the composer.
- End: `endCall` clears the geolocation watch, disconnects, removes audio elements, tears down the analyser, and navigates to `/session`. Messages stay visible until the next call starts. The `Escape` key also ends the call.
- Typed text: `sendUserText` publishes `{"type":"user_text","text":...}` on topic `lk.chat` (reliable) and adds the line to the local transcript right away.

The wire contract for attributes and data packets is in [API](api.md#browser-and-agent-room-contract).

## Profile page

`src/pages/ProfilePage.tsx` has six panes, selected by `activePane`: `overview`, `sessions`, `settings`, `reports`, `voices`, `crisis`. On mount it runs `loadConfig`, `initSupabase` and `getSession` (redirecting to `/login` if there is no session), then loads the following in parallel:

| Data | Function (`src/lib/profile.ts`) | Table and query |
| --- | --- | --- |
| Profile | `fetchProfile` | `profiles` where `id = user`, `select *` |
| Sessions | `fetchSessions(userId, 50)` | `sessions` where `user_id`, newest first, limit 50 |
| Safety plan | `fetchActiveSafetyPlan` | `safety_plans` where `is_active`, highest `version` |
| Latest screeners | `fetchLatestScreeners` | `screeners` where `completed`, newest PHQ-9 and GAD-7 |
| Screener history | `fetchAllScreeners` | `screeners` with per-item `responses` |

Writes:

- Settings pane: `updateProfile` with `full_name`, `phone` and `preferred_language`.
- Voices pane: `updateProfile` with `voice_preferences` (`{ therapist, crisis, mindfulness, psychologist }` mapped to Cartesia voice IDs from `AGENT_VOICES`, or `null`). See [Voice output](voice-output.md).

Computed values on the overview pane are total sessions, total time listened, streak, "calmest hour" and the last visit (`computeStreak`, `computeCalmestHour`).

`exportScreenerPdf` opens a print window from an HTML string. It calls `print()` from the opener because the inherited CSP blocks inline scripts.

`src/components/profile/SessionDetailModal.tsx` loads `fetchSessionMessages` (roles `user` and `assistant` only, ordered by `seq` then `created_at`) and `fetchSessionNote`. Delete, after a confirmation step, calls `deleteSession`, which runs `rpc('delete_session_cascade')` and then calls the `rebuild-formulation` Edge Function without waiting for it. After a delete, the page refetches screeners because the cascade removes that session's results.

## Build and prerender pipeline

`npm run build` runs `tsc && vite build && vite build --ssr src/entry-server.tsx --outDir dist/server && node scripts/prerender.mjs`:

1. `tsc` type-checks.
2. `vite build` builds the client into `dist/` with hashed assets and source maps (`build.sourcemap: true`). `dist/index.html` is the template with the asset tags.
3. The SSR build produces `dist/server/entry-server.js`, which exports `render`, `seoFiles`, `landingHead` and `shellHead`.
4. `scripts/prerender.mjs`:
   - calls `render('/')`, which uses `StaticRouter` and `App`, plus JSON-LD for `/`;
   - fails the build if the HTML has fewer than `MIN_WORDS` (600) words, lacks any of `MUST_CONTAIN` (`<h1`, `Is Kensho a replacement for therapy?`, `Multilingual`), has no JSON-LD, has no FAQPage, or has an FAQ question or answer that is missing from the rendered text;
   - writes `dist/index.html` (landing markup, `landingHead()`, JSON-LD), `dist/app.html` (empty root, `shellHead()` = `noindex, follow`) and `dist/404.html` (same as `app.html`);
   - checks that the landing page has canonical and `og:image` tags and no robots meta, that the shell has `noindex`, and that `og.png`, `favicon.svg`, `favicon-32.png`, `apple-touch-icon.png` and `site.webmanifest` exist in `dist/`;
   - writes `robots.txt`, `sitemap.xml` and `llms.txt` from `seoFiles(today)`;
   - deletes `dist/server/` so the SSR bundle is not deployed.

`npm run build:client` runs only `tsc && vite build`, without the prerender step.

`entry-client.tsx` hydrates when `#root` has an element child (the prerendered `/`) and otherwise does a fresh render (`app.html`, or `vite dev`, where the `<!--app-html-->` comment stays in place).

The PNG icons and `og.png` in `public/` are produced by `scripts/assets/render.sh` from the HTML frames in `scripts/assets/`. Open question: this was not run while writing these docs, so its tool requirements (a headless Chrome, per the README) are not confirmed here.

## SEO

| Item | Source |
| --- | --- |
| Site facts (`SITE_URL = https://www.kenshovoice.tech`, title, description, helpline, maker) | `src/content/site.ts` |
| JSON-LD graph: Organization, WebSite, WebPage, SoftwareApplication+WebApplication, FAQPage, Person | `src/seo/structuredData.ts` (`landingStructuredData`). `<` is escaped in `structuredDataScript` |
| Canonical, Open Graph, Twitter card on `/` | `src/seo/head.ts` (`landingHead`) |
| `noindex, follow` on the app shell | `src/seo/head.ts` (`shellHead`) |
| Per-route `<title>` and robots | `usePageMeta` in `src/lib/pageMeta.ts`. `/` uses `robots: 'index'`, which removes the meta; all other pages default to `noindex` |
| `robots.txt` | `robotsTxt`: `Disallow` for `/profile`, `/session`, `/reset-password`, `/api/`; named AI crawlers allowed; sitemap line |
| `sitemap.xml` | `sitemapXml`: only `/` |
| `llms.txt` | `llmsTxt`: built from agents, capabilities, FAQ and maker content |

The page text and JSON-LD come from the same `src/content/*` modules, and the prerender step checks that the FAQ entries match.

To keep hydration clean, the landing tree must not read `localStorage`, `navigator` or `window` during render; do it in an effect. Content that is hidden until JavaScript runs needs a `<noscript>` override in `index.html`, as the maker section has.

## Security headers and CSP

The same header set is defined in `frontend/vercel.json` (all paths) and in the first middleware in `frontend/server.js`:

| Header | Value |
| --- | --- |
| `Content-Security-Policy` | `default-src 'self'; script-src 'self' https://code.iconify.design; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob: https:; connect-src 'self' https://*.supabase.co wss://*.supabase.co https://*.livekit.cloud wss://*.livekit.cloud https://api.iconify.design https://api.simplesvg.com https://api.unisvg.com; media-src 'self' blob:; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'` |
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | `microphone=(self), camera=(), geolocation=(self), payment=()` |

`script-src` does not allow `'unsafe-inline'`. The JSON-LD block is allowed because it is a data block, not an executable script. The Vite dev server (`:5173`) does not send these headers, so CSP problems only show up behind Express (`npm start`) or on Vercel.

Server-side secrets (`LIVEKIT_API_SECRET`, `SUPABASE_JWT_SECRET`) are read only by the token handler. The browser receives the Supabase URL, the anon key and the LiveKit URL; data access is controlled by grants and RLS (see [Data model](data-model.md)).

## Running locally

From `frontend/`:

```sh
npm install
cp .env.example .env     # fill in Supabase and LiveKit values
npm run dev              # concurrently: node --watch server.js (:3000) and vite (:5173)
```

Open `http://localhost:5173`. Vite proxies `/api` to `http://localhost:3000` (`vite.config.ts`, `server.proxy`), so `/api/config` and `/api/livekit-token` are served by Express. `server.js` loads `.env` through `dotenv/config`.

To test the production build with headers and prerendered HTML:

```sh
npm run build
npm start                # node server.js, serves dist/ on :3000
```

A voice call also needs the agent worker running (`./run.sh agent` in `voice support/`) and registered with the same LiveKit project. See [Deployment](deployment.md#local-development).

## Extension points

### How to add a page

1. Create `src/pages/NewPage.tsx` with a default export, and call `usePageMeta({ title })` in it.
2. In `App.tsx`, add a loader to `loaders`, a `lazy()` wrapper, and a `<Route>`, wrapped in `AuthGate` if needed.
3. Add the path to the `rewrites` in `vercel.json` and to `APP_ROUTES` in `server.js`. Without that, the host returns `404.html` with status 404.
4. If the page is private, add it to `PRIVATE_ROUTES` in `src/seo/files.ts`.

### How to add a landing section

Put the copy in `src/content/` and render it from a component in `src/components/landing/`. If it should appear in structured data or `llms.txt`, read it from the same module in `src/seo/`. Update `MUST_CONTAIN` in `scripts/prerender.mjs` if you rely on a specific string being prerendered.

## Gotchas and invariants

- `frontend/README.md` is partly out of date:
  - It says `api/config.js` is a deployed serverless function. The file exists locally but is matched by `config.js` in `frontend/.gitignore` and is not tracked.
  - It says local development uses the FastAPI service (`./run.sh`, port 8000). FastAPI's static mount serves the source directory, whose `index.html` points at `/src/entry-client.tsx`, so the React app does not run that way. Use `npm run dev`.
  - It describes SRI on Supabase, LiveKit, GSAP, three.js and Tailwind CDN scripts. All of those are now npm dependencies; only Iconify comes from a CDN.
  - It says CSP is also set by a `<meta>` tag and that `vercel.json` adds `frame-ancestors` and `upgrade-insecure-requests`. Neither is true: `index.html` has no CSP meta, and `vercel.json` has neither directive.
  - It refers to a test, `node --test api/livekit-token.test.mjs`, but that file does not exist.
  - It mentions a "call modal" that ships `livekit-client`. There is no such component; only `SessionPage` imports it.
- Comments in `server.js` refer to `express.static('.')` and `api/livekit-token.mjs`. The code serves `dist/`, and the function file is `api/livekit-token.js`.
- `src/lib/agents.ts` (`AGENT_LABELS`, `labelFor`) is not imported anywhere. The profile UI uses the separate `AGENT_LABELS` and `primaryAgentLabel` in `src/lib/profile.ts`, and the session page shows the agent's `agent_name` attribute as-is.
- `/login` and `/signup` are not in `robots.txt` `Disallow`, but the shell they boot from has `noindex`.
- The session page transcript is local only. The saved transcript shown in the profile comes from the `messages` table, which the agent writes.
- `SessionPage` reads `getConfig()` without calling `loadConfig()`. It relies on `AuthGate` having initialised Supabase, which loads config. If you mount the page outside `AuthGate`, call `loadConfig()` first.

## Related docs

- [API](api.md)
- [Deployment](deployment.md)
- [Language](language.md)
- [Voice output](voice-output.md)
- [Data model](data-model.md)
- [Architecture](architecture.md)
