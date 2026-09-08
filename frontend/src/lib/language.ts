/**
 * Caller language preference.
 *
 * Why this exists
 * ---------------
 * Deepgram's multilingual STT mode covers only 10 languages, and Bangla is not
 * one of them — Bangla speech transcribed in that mode comes back as Devanagari
 * nonsense at a confidence high enough that nothing flags it. The agent can
 * only recognise Bangla when the language is named explicitly, and no provider
 * auto-detects it.
 *
 * The agent does run a background detector on the caller's first seconds of
 * speech, but that costs one garbled turn. Telling it the language up front
 * skips that entirely, so this preference is worth collecting.
 *
 * Two delivery paths, both used:
 *   - `preferred_language` on the profile row, read at session start by the
 *     agent's hydration step (returning callers).
 *   - a `user_lang` LiveKit participant attribute, read at join (works for a
 *     first-time caller who has no profile row yet).
 *
 * The choice is mirrored to localStorage so it survives a signed-out visit and
 * is available before the profile query resolves.
 */

import { updateProfile } from '@/lib/profile';

export interface SupportedLanguage {
  /** Base BCP-47 subtag. Sent to the agent verbatim. */
  code: string;
  /** Short label for the picker button. */
  short: string;
  /** Endonym — shown in the caller's own language, not translated into English. */
  label: string;
}

/**
 * What we offer in the UI. Deliberately narrower than the ~59 languages
 * nova-3 can transcribe: these are the ones the landing copy promises and
 * the ones the agent's TTS voices handle well.
 *
 * `en` maps to Deepgram's multilingual mode agent-side, so an English speaker
 * still gets automatic code-switching across the other 9 languages in that set.
 */
export const SUPPORTED_LANGUAGES: readonly SupportedLanguage[] = [
  { code: 'en', short: 'EN', label: 'English' },
  { code: 'bn', short: 'BN', label: 'বাংলা' },
  { code: 'hi', short: 'HI', label: 'हिन्दी' },
  { code: 'ur', short: 'UR', label: 'اردو' },
  { code: 'ar', short: 'AR', label: 'العربية' },
  { code: 'ta', short: 'TA', label: 'தமிழ்' },
] as const;

export const DEFAULT_LANGUAGE = 'en';

const STORAGE_KEY = 'kensho.language';

/** Reduce a BCP-47 tag to a supported base code, or null. */
export function normalizeLanguage(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const base = raw.trim().toLowerCase().split('-')[0];
  return SUPPORTED_LANGUAGES.some((l) => l.code === base) ? base : null;
}

export function languageMeta(code: string | null | undefined): SupportedLanguage {
  return (
    SUPPORTED_LANGUAGES.find((l) => l.code === normalizeLanguage(code)) ??
    SUPPORTED_LANGUAGES[0]
  );
}

/**
 * The caller's chosen language. Falls back to the browser's own setting when
 * they have never chosen — better than assuming English for a Bangla speaker.
 * localStorage can throw in private-mode browsers, so every access is guarded.
 */
export function getLanguage(): string {
  try {
    const stored = normalizeLanguage(localStorage.getItem(STORAGE_KEY));
    if (stored) return stored;
  } catch {
    /* private mode / blocked storage — fall through */
  }
  try {
    for (const tag of navigator.languages ?? [navigator.language]) {
      const base = normalizeLanguage(tag);
      if (base) return base;
    }
  } catch {
    /* no navigator.languages */
  }
  return DEFAULT_LANGUAGE;
}

/** Persist locally. Safe to call before the user is signed in. */
export function setLanguageLocal(code: string): string {
  const base = normalizeLanguage(code) ?? DEFAULT_LANGUAGE;
  try {
    localStorage.setItem(STORAGE_KEY, base);
  } catch {
    /* non-fatal: the session attribute still carries the choice */
  }
  try {
    document.documentElement.lang = base;
  } catch {
    /* SSR / detached document */
  }
  return base;
}

/**
 * Persist locally and, when signed in, to the profile so the agent picks it up
 * at the start of the next session. Never throws — a failed profile write still
 * leaves the local preference in place.
 */
export async function setLanguage(
  code: string,
  userId?: string | null,
): Promise<string> {
  const base = setLanguageLocal(code);
  if (userId) {
    try {
      const res = await updateProfile(userId, { preferred_language: base });
      if (!res.ok) console.warn('[kensho] saving preferred_language failed:', res.error);
    } catch (e) {
      console.warn('[kensho] saving preferred_language threw:', e);
    }
  }
  return base;
}
