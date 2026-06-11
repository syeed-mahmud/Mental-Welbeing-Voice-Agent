/** Only allow same-app absolute paths: must start with exactly one "/".
 *  Rejects protocol-relative ("//evil.com"), absolute URLs, and backslash tricks. */
export function safeInternalPath(p: unknown, fallback = '/'): string {
  if (typeof p !== 'string') return fallback;
  if (!/^\/(?!\/)/.test(p)) return fallback;
  if (p.includes('\\')) return fallback;
  return p;
}
