/**
 * server.js — Kensho Express server
 *
 * Serves the Kensho frontend as a Node.js/Express application, replacing
 * the Vercel static hosting setup. Responsibilities:
 *
 *  1. GET  /config.js          — serves runtime config from env vars (replaces
 *                                 the Vercel build-time scripts/build-config.mjs)
 *  2. POST /api/livekit-token  — mints a LiveKit token (replaces
 *                                 the Vercel serverless function api/livekit-token.mjs)
 *  3. express.static('.')      — serves all static HTML/CSS/JS/assets from the
 *                                 current directory (index.html, auth/, js/, assets/)
 *  4. Security headers         — mirrors the Content-Security-Policy and other
 *                                 headers defined in vercel.json
 *
 * Usage:
 *   npm run dev    → node --watch server.js  (restarts on file changes)
 *   npm start      → node server.js
 *
 * Environment variables (copy .env.example → .env and fill in values):
 *   PORT                 (optional) HTTP port, defaults to 3000
 *   SUPABASE_URL         https://your-project.supabase.co
 *   SUPABASE_ANON_KEY    public anon key
 *   LIVEKIT_URL          wss://your-project.livekit.cloud
 *   LIVEKIT_API_KEY      LiveKit API key
 *   LIVEKIT_API_SECRET   LiveKit API secret (server-only, never sent to browser)
 *   SUPABASE_JWT_SECRET  HS256 secret from Supabase → Settings → API
 *   AGENT_NAME           (optional) LiveKit agent name, default "voice-support"
 *   API_BASE_URL         (optional) empty means same origin
 */

import 'dotenv/config';
import express from 'express';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import livekitTokenHandler from './src/routes/livekit-token.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = parseInt(process.env.PORT || '3000', 10);

const app = express();

// ─── 1. Security headers (mirrors vercel.json) ───────────────────────────────
app.use((req, res, next) => {
  const CSP = [
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://code.iconify.design",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data: blob: https:",
    "connect-src 'self' https://*.supabase.co wss://*.supabase.co https://*.livekit.cloud wss://*.livekit.cloud https://api.iconify.design https://api.simplesvg.com https://api.unisvg.com",
    "media-src 'self' blob:",
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join('; ');

  res.setHeader('Content-Security-Policy', CSP);
  res.setHeader('Referrer-Policy', 'strict-origin-when-cross-origin');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('X-Frame-Options', 'DENY');
  res.setHeader('Permissions-Policy', 'microphone=(self), camera=(), geolocation=(), payment=()');
  next();
});

// ─── 2. JSON body parser (for API routes) ────────────────────────────────────
app.use(express.json());

// ─── 3. GET /config.js — runtime config served dynamically from env vars ─────
// Replaces the build-time scripts/build-config.mjs used on Vercel.
// The HTML pages load this via <script src="/config.js"> and read window.KENSHO_CONFIG.
app.get('/config.js', (req, res) => {
  // Validate that required vars are present; warn but don't crash.
  const required = ['SUPABASE_URL', 'SUPABASE_ANON_KEY', 'LIVEKIT_URL'];
  const missing = required.filter((k) => !process.env[k]);
  if (missing.length) {
    console.warn(`[server] Missing env vars: ${missing.join(', ')} — auth/voice will not work`);
  }

  const config = {
    supabaseUrl: process.env.SUPABASE_URL || '',
    supabaseAnonKey: process.env.SUPABASE_ANON_KEY || '',
    livekitUrl: process.env.LIVEKIT_URL || '',
    apiBaseUrl: process.env.API_BASE_URL ?? '',
    agentName: process.env.AGENT_NAME ?? 'voice-support',
  };

  const body =
    '// Generated at request time from environment variables. Do not edit.\n' +
    `window.KENSHO_CONFIG = ${JSON.stringify(config, null, 2)};\n`;

  res.setHeader('Content-Type', 'application/javascript; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store, max-age=0');
  res.send(body);
});

// ─── 4. POST /api/livekit-token — mint a LiveKit token ───────────────────────
// Replaces the Vercel serverless function at api/livekit-token.mjs.
// Same request/response contract so the frontend fetch() is unchanged.
app.post('/api/livekit-token', livekitTokenHandler);

// ─── 5. Static files — serve the Vite-built dist/ directory ──────────────────
const distDir = path.join(__dirname, 'dist');
app.use(
  express.static(distDir, {
    index: false,
    etag: true,
    setHeaders(res, filePath) {
      if (filePath.endsWith('.html')) {
        res.setHeader('Cache-Control', 'no-cache');
      }
    },
  })
);

// Also serve the root assets/ directory for legacy images if needed, but DO NOT override /assets
// since Vite puts its compiled JS/CSS in dist/assets. 
app.use('/legacy-assets', express.static(path.join(__dirname, 'assets')));

// ─── 6. SPA fallback — serve dist/index.html for all client routes ───────────
app.get('*', (req, res, next) => {
  const accept = req.headers.accept || '';
  if (accept.includes('text/html')) {
    return res.sendFile(path.join(distDir, 'index.html'));
  }
  next();
});

// ─── 7. 404 handler ──────────────────────────────────────────────────────────
app.use((req, res) => {
  res.status(404).json({ error: 'Not found' });
});

// ─── 8. Error handler ────────────────────────────────────────────────────────
app.use((err, req, res, _next) => {
  console.error('[server] Unhandled error:', err);
  res.status(500).json({ error: 'Internal server error' });
});

// ─── Start ───────────────────────────────────────────────────────────────────
app.listen(PORT, () => {
  console.log(`\n✅  Kensho server running at http://localhost:${PORT}`);
  console.log(`   Pages:  http://localhost:${PORT}/`);
  console.log(`   Login:  http://localhost:${PORT}/login`);
  console.log(`   Signup: http://localhost:${PORT}/signup`);
  console.log(`   Config: http://localhost:${PORT}/config.js`);
  console.log(`   Token:  POST http://localhost:${PORT}/api/livekit-token\n`);

  // Warn about missing critical env vars
  const missing = ['SUPABASE_URL', 'SUPABASE_ANON_KEY', 'LIVEKIT_URL']
    .filter((k) => !process.env[k]);
  if (missing.length) {
    console.warn(`⚠️  Missing env vars: ${missing.join(', ')}`);
    console.warn(`   Copy .env.example → .env and fill in the values.\n`);
  }
});
