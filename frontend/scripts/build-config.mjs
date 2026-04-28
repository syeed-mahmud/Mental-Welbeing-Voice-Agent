// Generates frontend/config.js from environment variables at build time.
// Vercel runs this as the build command. Locally, the FastAPI service
// serves /config.js dynamically, so this script is not needed for dev.
//
// PUBLIC values only — these are visible in the browser. The serverless
// function in api/ reads its own env vars (LIVEKIT_API_SECRET,
// SUPABASE_JWT_SECRET, etc.), which never reach this file.

import { writeFileSync } from "node:fs";

const required = ["SUPABASE_URL", "SUPABASE_ANON_KEY", "LIVEKIT_URL"];
const missing = required.filter((k) => !process.env[k]);
if (missing.length) {
  console.error(
    `[build-config] Missing required env: ${missing.join(", ")}\n` +
      `Set these in your Vercel project settings (Settings → Environment Variables).`,
  );
  process.exit(1);
}

const config = {
  supabaseUrl: process.env.SUPABASE_URL,
  supabaseAnonKey: process.env.SUPABASE_ANON_KEY,
  livekitUrl: process.env.LIVEKIT_URL,
  // The token-mint endpoint lives on the same origin (Vercel serverless
  // function under /api/). Empty string = relative fetch.
  apiBaseUrl: process.env.API_BASE_URL ?? "",
  agentName: process.env.AGENT_NAME ?? "voice-support",
};

const body =
  "// Generated at build time from environment variables. Do not edit.\n" +
  `window.KENSHO_CONFIG = ${JSON.stringify(config, null, 2)};\n`;

writeFileSync("config.js", body);
console.log("[build-config] wrote config.js");
