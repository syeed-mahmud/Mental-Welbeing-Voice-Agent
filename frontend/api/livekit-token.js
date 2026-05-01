/** Vercel serverless function — POST /api/livekit-token
 *  Mints a LiveKit access token for an authenticated Supabase user.
 *  Delegates to the shared route handler (same logic used by Express in local dev). */
export { default } from '../src/routes/livekit-token.js';
