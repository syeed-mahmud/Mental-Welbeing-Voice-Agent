/**
 * src/routes/livekit-token.js
 *
 * Express route handler that mints a LiveKit access token for an authenticated
 * caller. Same response shape as the original Vercel/FastAPI implementations.
 *
 * JWT verification handles both:
 *   - HS256 (legacy SUPABASE_JWT_SECRET path), and
 *   - ES256/RS256 etc. via the project's JWKS endpoint
 *     (Supabase's modern asymmetric signing keys).
 *
 * Required env vars:
 *   SUPABASE_URL             https://your-project.supabase.co  (used for JWKS)
 *   SUPABASE_JWT_SECRET      legacy HS256 fallback (optional once migrated)
 *   LIVEKIT_URL              wss://your-project.livekit.cloud
 *   LIVEKIT_API_KEY          API key
 *   LIVEKIT_API_SECRET       API secret (NEVER exposed to the browser)
 *   AGENT_NAME               (optional) defaults to "voice-support"
 */

import { randomBytes } from 'node:crypto';
import { createRemoteJWKSet, decodeProtectedHeader, jwtVerify } from 'jose';
import { RoomAgentDispatch, RoomConfiguration } from '@livekit/protocol';
import { AccessToken } from 'livekit-server-sdk';

const AGENT_NAME = process.env.AGENT_NAME || 'voice-support';

// In-memory rate limit: max 3 token mints per user per hour.
// Resets on process restart — good enough to stop casual abuse.
const _rateLimitMap = new Map(); // userId -> { count, windowStart }
const RATE_LIMIT_MAX = 10;
const RATE_LIMIT_WINDOW_MS = 60 * 60 * 1000; // 1 hour

function checkRateLimit(userId) {
  const now = Date.now();
  const entry = _rateLimitMap.get(userId);
  if (!entry || now - entry.windowStart > RATE_LIMIT_WINDOW_MS) {
    _rateLimitMap.set(userId, { count: 1, windowStart: now });
    return true;
  }
  if (entry.count >= RATE_LIMIT_MAX) return false;
  entry.count += 1;
  return true;
}

// Cached JWKS fetcher — built lazily once SUPABASE_URL is known.
// `createRemoteJWKSet` handles caching, refresh-on-kid-miss, and retries.
let _jwks = null;
function getJwks() {
  if (_jwks) return _jwks;
  const supabaseUrl = process.env.SUPABASE_URL;
  if (!supabaseUrl) return null;
  _jwks = createRemoteJWKSet(
    new URL(`${supabaseUrl.replace(/\/$/, '')}/auth/v1/.well-known/jwks.json`)
  );
  return _jwks;
}

async function verifySupabaseJwt(token) {
  // Inspect the header to decide which key path to use.
  let header;
  try {
    header = decodeProtectedHeader(token);
  } catch {
    throw new Error('malformed token');
  }

  // Legacy symmetric path. Used when the project still issues HS256 tokens.
  if (header.alg === 'HS256') {
    const secret = process.env.SUPABASE_JWT_SECRET;
    if (!secret) throw new Error('SUPABASE_JWT_SECRET not configured');
    const { payload } = await jwtVerify(
      token,
      new TextEncoder().encode(secret),
      { algorithms: ['HS256'], audience: 'authenticated' }
    );
    return payload;
  }

  // Modern asymmetric path. Project has been migrated to JWT signing keys
  // (ES256 / RS256 / EdDSA). Verify against the public JWKS.
  const jwks = getJwks();
  if (!jwks) throw new Error('SUPABASE_URL not configured');
  const { payload } = await jwtVerify(token, jwks, {
    audience: 'authenticated',
  });
  return payload;
}

/**
 * POST /api/livekit-token
 * Authorization: Bearer <supabase-access-token>
 *
 * Returns: { wsUrl, token, identity, roomName, agentName }
 */
export default async function livekitTokenHandler(req, res) {
  if (req.method !== 'POST') {
    return res.status(405).json({ detail: 'method not allowed' });
  }

  const authHeader = req.headers.authorization || '';
  if (!authHeader.toLowerCase().startsWith('bearer ')) {
    return res.status(401).json({ detail: 'missing bearer token' });
  }
  const supabaseJwt = authHeader.slice(7).trim();

  let claims;
  try {
    claims = await verifySupabaseJwt(supabaseJwt);
  } catch (err) {
    console.warn('[livekit-token] invalid token:', err.message);
    return res.status(401).json({ detail: 'invalid token' });
  }

  const userId = claims && claims.sub;
  if (!userId) {
    return res.status(401).json({ detail: 'invalid token' });
  }

  if (!checkRateLimit(userId)) {
    return res.status(429).json({ detail: 'too many sessions — try again later' });
  }

  const apiKey = process.env.LIVEKIT_API_KEY;
  const apiSecret = process.env.LIVEKIT_API_SECRET;
  const wsUrl = process.env.LIVEKIT_URL;

  if (!apiKey || !apiSecret || !wsUrl) {
    console.error('[livekit-token] LiveKit env vars not configured');
    return res.status(500).json({ detail: 'livekit not configured' });
  }

  const roomName = `voice-support-${userId}-${randomBytes(4).toString('hex')}`;

  const at = new AccessToken(apiKey, apiSecret, { identity: userId });
  // canUpdateOwnMetadata is REQUIRED for the browser to publish participant
  // attributes (setAttributes). The agent reads the caller's live GPS from
  // those attributes; without this grant the server rejects the update and
  // the agent never receives any location.
  at.addGrant({ roomJoin: true, room: roomName, canUpdateOwnMetadata: true });

  // Explicit agent dispatch — when the participant joins, LiveKit Cloud
  // dispatches the named agent into the new room.
  at.roomConfig = new RoomConfiguration({
    agents: [new RoomAgentDispatch({ agentName: AGENT_NAME })],
  });

  const lkToken = await at.toJwt();

  return res.status(200).json({
    wsUrl,
    token: lkToken,
    identity: userId,
    roomName,
    agentName: AGENT_NAME,
  });
}
