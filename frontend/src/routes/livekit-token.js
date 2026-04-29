/**
 * src/routes/livekit-token.js
 *
 * Express route handler that mints a LiveKit access token for an authenticated
 * caller. Ported from api/livekit-token.mjs (Vercel serverless function) — same
 * contract, same response shape, so the frontend fetch() code is unchanged.
 *
 * Required env vars (set in .env):
 *   LIVEKIT_URL              wss://your-project.livekit.cloud
 *   LIVEKIT_API_KEY          API key from LiveKit Cloud
 *   LIVEKIT_API_SECRET       API secret (NEVER expose to the browser)
 *   SUPABASE_JWT_SECRET      HS256 signing secret (Supabase → Settings → API)
 *   AGENT_NAME               (optional) defaults to "voice-support"
 */

import jwt from 'jsonwebtoken';
import { randomBytes } from 'node:crypto';
import { RoomAgentDispatch, RoomConfiguration } from '@livekit/protocol';
import { AccessToken } from 'livekit-server-sdk';

const AGENT_NAME = process.env.AGENT_NAME || 'voice-support';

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

  // ---- Validate the bearer JWT minted by Supabase Auth ----
  const authHeader = req.headers.authorization || '';
  if (!authHeader.toLowerCase().startsWith('bearer ')) {
    return res.status(401).json({ detail: 'missing bearer token' });
  }
  const supabaseJwt = authHeader.slice(7).trim();

  const jwtSecret = process.env.SUPABASE_JWT_SECRET;
  if (!jwtSecret) {
    console.error('[livekit-token] SUPABASE_JWT_SECRET is not set');
    return res.status(500).json({ detail: 'auth not configured' });
  }

  let claims;
  try {
    claims = jwt.verify(supabaseJwt, jwtSecret, {
      algorithms: ['HS256'],
      audience: 'authenticated',
    });
  } catch (err) {
    console.warn('[livekit-token] invalid token:', err.message);
    return res.status(401).json({ detail: 'invalid token' });
  }

  const userId = claims && claims.sub;
  if (!userId) {
    return res.status(401).json({ detail: 'invalid token' });
  }

  // ---- Mint the LiveKit access token ----
  const apiKey = process.env.LIVEKIT_API_KEY;
  const apiSecret = process.env.LIVEKIT_API_SECRET;
  const wsUrl = process.env.LIVEKIT_URL;

  if (!apiKey || !apiSecret || !wsUrl) {
    console.error('[livekit-token] LiveKit env vars not configured');
    return res.status(500).json({ detail: 'livekit not configured' });
  }

  const roomName = `voice-support-${userId}-${randomBytes(4).toString('hex')}`;

  const at = new AccessToken(apiKey, apiSecret, { identity: userId });
  at.addGrant({ roomJoin: true, room: roomName });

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
