# Kensho Frontend

Static site + a Vercel serverless function for the voice-support agent.
Plain HTML + CDN JS — no bundler.

## Layout

```
index.html            Marketing landing + voice-call modal
auth/                 Sign Up, Log In, Profile
js/                   Shared helpers (Supabase init, auth, agent labels)
api/livekit-token.mjs Serverless function — mints LiveKit tokens
scripts/              Vercel build script
vercel.json           Build command, headers, CSP
package.json          Dependencies for the serverless function
```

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
serverless function in `api/livekit-token.mjs` runs on the same Vercel
domain as the static site.

1. Project Settings → General → set **Root Directory** to `frontend`.
2. Project Settings → Environment Variables. See `.env.example` for the
   full list. Required:

   **Build-time (public — written into config.js):**
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `LIVEKIT_URL`

   **Serverless (secret — read by api/livekit-token.mjs):**
   - `LIVEKIT_API_KEY`
   - `LIVEKIT_API_SECRET`
   - `SUPABASE_JWT_SECRET`

3. Deploy. Vercel runs `node scripts/build-config.mjs` which writes
   `config.js`, and detects `api/livekit-token.mjs` as a serverless
   function automatically.

After deploying:

- Confirm `https://your-domain.vercel.app/config.js` returns
  `window.KENSHO_CONFIG`.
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
