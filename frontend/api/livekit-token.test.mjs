// Smoke test for api/livekit-token.mjs.
// Run with: node --test api/livekit-token.test.mjs
//
// Imports the handler directly and feeds it req/res mocks. No HTTP server,
// no real Supabase, no real LiveKit network — only signature verification
// and token minting are exercised.

import { describe, it } from "node:test";
import assert from "node:assert/strict";
import jwt from "jsonwebtoken";

const JWT_SECRET = "fake-jwt-secret-thirty-two-bytes-min";

// Set required env BEFORE importing the handler.
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.LIVEKIT_URL = "wss://test.livekit.cloud";
process.env.LIVEKIT_API_KEY = "APItestKey";
process.env.LIVEKIT_API_SECRET = "test-secret-thirty-two-bytes-min";

const { default: handler } = await import("./livekit-token.mjs");

function makeReq({ method = "POST", auth } = {}) {
  return {
    method,
    headers: auth ? { authorization: `Bearer ${auth}` } : {},
  };
}

function makeRes() {
  const res = {
    statusCode: 200,
    body: undefined,
    status(code) {
      this.statusCode = code;
      return this;
    },
    json(body) {
      this.body = body;
      return this;
    },
  };
  return res;
}

function makeJwt({ sub = "11111111-2222-3333-4444-555555555555", aud = "authenticated", expOffset = 3600, secret = JWT_SECRET } = {}) {
  return jwt.sign(
    { sub, aud, exp: Math.floor(Date.now() / 1000) + expOffset },
    secret,
    { algorithm: "HS256" },
  );
}

describe("livekit-token serverless handler", () => {
  it("rejects non-POST methods with 405", async () => {
    const res = makeRes();
    await handler(makeReq({ method: "GET" }), res);
    assert.equal(res.statusCode, 405);
  });

  it("rejects requests with no Authorization header", async () => {
    const res = makeRes();
    await handler(makeReq(), res);
    assert.equal(res.statusCode, 401);
  });

  it("rejects malformed JWTs", async () => {
    const res = makeRes();
    await handler(makeReq({ auth: "not-a-jwt" }), res);
    assert.equal(res.statusCode, 401);
  });

  it("rejects JWTs signed with a different secret", async () => {
    const bad = makeJwt({ secret: "some-other-secret-also-32-bytes-min" });
    const res = makeRes();
    await handler(makeReq({ auth: bad }), res);
    assert.equal(res.statusCode, 401);
  });

  it("rejects expired JWTs", async () => {
    const expired = makeJwt({ expOffset: -60 });
    const res = makeRes();
    await handler(makeReq({ auth: expired }), res);
    assert.equal(res.statusCode, 401);
  });

  it("rejects JWTs with the wrong audience", async () => {
    const wrongAud = makeJwt({ aud: "anonymous" });
    const res = makeRes();
    await handler(makeReq({ auth: wrongAud }), res);
    assert.equal(res.statusCode, 401);
  });

  it("happy path: returns a token for a valid JWT, with correct identity and dispatch", async () => {
    const userId = "11111111-2222-3333-4444-555555555555";
    const good = makeJwt({ sub: userId });
    const res = makeRes();
    await handler(makeReq({ auth: good }), res);
    assert.equal(res.statusCode, 200);
    assert.ok(res.body);
    assert.equal(res.body.wsUrl, "wss://test.livekit.cloud");
    assert.equal(res.body.identity, userId);
    assert.equal(res.body.agentName, "voice-support");
    assert.match(res.body.roomName, new RegExp(`^voice-support-${userId}-`));
    assert.ok(res.body.token);

    // Decode the minted LiveKit token and verify structure.
    const decoded = jwt.decode(res.body.token);
    assert.equal(decoded.sub, userId);
    assert.equal(decoded.video && decoded.video.roomJoin, true);
    assert.equal(decoded.video.room, res.body.roomName);
    const agents = decoded.roomConfig && decoded.roomConfig.agents;
    assert.ok(Array.isArray(agents) && agents.length === 1);
    assert.equal(agents[0].agentName, "voice-support");
  });
});
