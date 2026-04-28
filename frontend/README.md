# Kensho Frontend

Static site for the voice-support agent. Plain HTML + CDN JS — no bundler.

## Layout

```
index.html         Marketing landing + voice-call modal
auth/              Sign Up, Log In, Profile
js/                Shared helpers (Supabase init, auth, agent labels)
scripts/           Vercel build script
vercel.json        Build command + rewrites
```

## Local development

The FastAPI service in `../voice support/` serves these files and a dynamic
`/config.js`. From the backend directory:

```sh
./run.sh
```

Open `http://localhost:8000`.

## Deploying to Vercel

The frontend is deployed as a static site. The backend (token-mint API)
must run elsewhere — Render, Fly.io, Railway, etc. — and its origin is set
on Vercel as `API_BASE_URL`.

1. Set the project root to `frontend/` (Project Settings → General → Root
   Directory).
2. Set environment variables (Project Settings → Environment Variables).
   See `.env.example` for the full list:
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `LIVEKIT_URL`
   - `API_BASE_URL`
3. Deploy. Vercel runs `node scripts/build-config.mjs`, which generates
   `config.js` from the env vars.

After deploying:

- On the backend, set `API_CORS_ORIGINS` to the Vercel domain
  (e.g. `https://kensho.vercel.app`) to lock CORS down.
- Add your backend's HTTPS origin (the value of `API_BASE_URL`) to the
  `connect-src` allow-list in `vercel.json` so the CSP allows the token
  fetch. Search for `connect-src` and append your origin, e.g.
  `connect-src 'self' … https://api.example.com`.
- Confirm `https://your-domain.vercel.app/config.js` returns the expected
  `window.KENSHO_CONFIG`.
- Confirm sign-up creates a row in `auth.users` and `public.profiles`.
- Confirm starting a session reaches the agent worker.

## Security

- All versioned CDN scripts (Supabase, LiveKit, GSAP, ScrollTrigger, three.js,
  Iconify) carry SHA-384 SRI hashes — a compromised CDN can't substitute
  the file. The Tailwind runtime CDN intentionally has no SRI because the
  URL serves a dynamic build; for production-grade hardening, replace it
  with a precompiled Tailwind CSS file.
- A Content-Security-Policy is enforced two ways: a `<meta>` tag in each
  HTML page (covers local dev) and HTTP headers in `vercel.json` (covers
  production, plus `frame-ancestors`, `upgrade-insecure-requests`, and
  hardening headers `Referrer-Policy`, `X-Content-Type-Options`,
  `X-Frame-Options`, `Permissions-Policy`).
- No server-side secret reaches the browser. `config.js` only contains
  Supabase URL + anon key (public by Supabase design — protected by RLS),
  the LiveKit wss URL, and the API origin.
