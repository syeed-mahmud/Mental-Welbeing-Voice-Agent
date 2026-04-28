// Vercel serverless function: mints a LiveKit access token for an
// authenticated caller. Mirrors voice support/src/api.py::livekit_token
// — same contract, same response shape, so the frontend code is the
// same in dev (FastAPI) and prod (this file).
//
// Env vars required (set in Vercel → Project Settings → Environment Variables):
//   LIVEKIT_URL              wss://your-project.livekit.cloud
//   LIVEKIT_API_KEY          API key from LiveKit Cloud
//   LIVEKIT_API_SECRET       API secret (NEVER expose to the browser)
//   SUPABASE_JWT_SECRET      HS256 signing secret (Supabase → Settings → API)
//   AGENT_NAME               (optional) defaults to "voice-support"

import jwt from "jsonwebtoken";
import { randomBytes } from "node:crypto";
import { RoomAgentDispatch, RoomConfiguration } from "@livekit/protocol";
import { AccessToken } from "livekit-server-sdk";

export const config = { runtime: "nodejs" };

const AGENT_NAME = process.env.AGENT_NAME || "voice-support";

function fail(res, status, detail) {
  res.status(status).json({ detail });
}

export default async function handler(req, res) {
  if (req.method !== "POST") {
    return fail(res, 405, "method not allowed");
  }

  // ---- Validate the bearer JWT minted by Supabase Auth ------------------
  const authHeader = req.headers.authorization || "";
  if (!authHeader.toLowerCase().startsWith("bearer ")) {
    return fail(res, 401, "missing bearer token");
  }
  const supabaseJwt = authHeader.slice(7).trim();

  const jwtSecret = process.env.SUPABASE_JWT_SECRET;
  if (!jwtSecret) {
    return fail(res, 500, "auth not configured");
  }

  let claims;
  try {
    claims = jwt.verify(supabaseJwt, jwtSecret, {
      algorithms: ["HS256"],
      audience: "authenticated",
    });
  } catch (_e) {
    return fail(res, 401, "invalid token");
  }
  const userId = claims && claims.sub;
  if (!userId) {
    return fail(res, 401, "invalid token");
  }

  // ---- Mint the LiveKit access token ----------------------------------
  const apiKey = process.env.LIVEKIT_API_KEY;
  const apiSecret = process.env.LIVEKIT_API_SECRET;
  const wsUrl = process.env.LIVEKIT_URL;
  if (!apiKey || !apiSecret || !wsUrl) {
    return fail(res, 500, "livekit not configured");
  }

  const roomName = `voice-support-${userId}-${randomBytes(4).toString("hex")}`;

  const at = new AccessToken(apiKey, apiSecret, { identity: userId });
  at.addGrant({ roomJoin: true, room: roomName });

  // Explicit agent dispatch — when the participant joins, LiveKit Cloud
  // dispatches the named agent into the new room. Matches the agent
  // worker's @server.rtc_session(agent_name=...) value.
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
