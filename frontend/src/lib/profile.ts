import { getSupabase, initSupabase } from './supabase';

export interface ProfileRow {
  id: string;
  full_name: string | null;
  email: string | null;
  phone: string | null;
  preferred_language: string | null;
  timezone: string | null;
  age: number | null;
  gender: string | null;
  consent_screener_history: boolean;
  consent_family_extraction: boolean;
  voice_preferences: Record<string, string | null> | null;
  created_at: string;
  updated_at: string;
}

export interface SessionRow {
  id: string;
  started_at: string;
  ended_at: string | null;
  duration_seconds: number | null;
  agents_traversed: string[];
  detected_language: string;
  end_reason: string | null;
  top_concern: string | null;
  mood_score: number | null;
}

export interface SafetyPlanRow {
  id: string;
  version: number;
  is_active: boolean;
  warning_signs: string[];
  coping_strategies: string[];
  people_to_contact: string[];
  means_to_remove: string[];
  created_at: string;
}

export interface ScreenerRow {
  id: string;
  screener_type: 'phq9' | 'gad7';
  total_score: number | null;
  severity: string | null;
  suicidal_ideation: boolean | null;
  completed: boolean;
  administered_at: string;
  responses?: Record<string, number>;
}

async function sb() {
  return getSupabase() ?? (await initSupabase());
}

export async function fetchProfile(userId: string): Promise<ProfileRow | null> {
  const c = await sb();
  if (!c) return null;
  const { data, error } = await c
    .from('profiles')
    .select('*')
    .eq('id', userId)
    .maybeSingle();
  if (error) {
    console.warn('[kensho] fetchProfile failed:', error.message);
    return null;
  }
  return data as ProfileRow | null;
}

export async function fetchSessions(userId: string, limit = 50): Promise<SessionRow[]> {
  const c = await sb();
  if (!c) return [];
  const { data, error } = await c
    .from('sessions')
    .select('id, started_at, ended_at, duration_seconds, agents_traversed, detected_language, end_reason, top_concern, mood_score')
    .eq('user_id', userId)
    .order('started_at', { ascending: false })
    .limit(limit);
  if (error) {
    console.warn('[kensho] fetchSessions failed:', error.message);
    return [];
  }
  return (data ?? []) as SessionRow[];
}

export async function fetchActiveSafetyPlan(userId: string): Promise<SafetyPlanRow | null> {
  const c = await sb();
  if (!c) return null;
  const { data, error } = await c
    .from('safety_plans')
    .select('id, version, is_active, warning_signs, coping_strategies, people_to_contact, means_to_remove, created_at')
    .eq('user_id', userId)
    .eq('is_active', true)
    .order('version', { ascending: false })
    .limit(1)
    .maybeSingle();
  if (error) {
    console.warn('[kensho] fetchActiveSafetyPlan failed:', error.message);
    return null;
  }
  return data as SafetyPlanRow | null;
}

export async function fetchLatestScreeners(userId: string): Promise<{
  phq9: ScreenerRow | null;
  gad7: ScreenerRow | null;
}> {
  const c = await sb();
  if (!c) return { phq9: null, gad7: null };
  const { data, error } = await c
    .from('screeners')
    .select('id, screener_type, total_score, severity, suicidal_ideation, completed, administered_at')
    .eq('user_id', userId)
    .eq('completed', true)
    .order('administered_at', { ascending: false });
  if (error) {
    console.warn('[kensho] fetchLatestScreeners failed:', error.message);
    return { phq9: null, gad7: null };
  }
  const rows = (data ?? []) as ScreenerRow[];
  return {
    phq9: rows.find(r => r.screener_type === 'phq9') ?? null,
    gad7: rows.find(r => r.screener_type === 'gad7') ?? null,
  };
}

/** Full screener history including per-item responses, newest first. */
export async function fetchAllScreeners(userId: string): Promise<ScreenerRow[]> {
  const c = await sb();
  if (!c) return [];
  const { data, error } = await c
    .from('screeners')
    .select('id, screener_type, total_score, severity, suicidal_ideation, completed, administered_at, responses')
    .eq('user_id', userId)
    .order('administered_at', { ascending: false });
  if (error) {
    console.warn('[kensho] fetchAllScreeners failed:', error.message);
    return [];
  }
  return (data ?? []) as ScreenerRow[];
}

// ── Per-session detail: transcript + agent notes ─────────────────────────────

export interface MessageRow {
  id: string;
  role: 'user' | 'assistant' | 'system' | 'tool';
  content: string;
  seq: number | null;
  created_at: string;
}

export interface KnownPerson {
  name: string;
  relation?: string;
  notes?: string;
}

export interface SessionNoteRow {
  id: string;
  session_id: string;
  summary: string;
  people: KnownPerson[];
  created_at: string;
}

/** Full user/assistant transcript for one session, in turn order. */
export async function fetchSessionMessages(sessionId: string): Promise<MessageRow[]> {
  const c = await sb();
  if (!c) return [];
  const { data, error } = await c
    .from('messages')
    .select('id, role, content, seq, created_at')
    .eq('session_id', sessionId)
    .in('role', ['user', 'assistant'])
    .order('seq', { ascending: true, nullsFirst: false })
    .order('created_at', { ascending: true });
  if (error) {
    console.warn('[kensho] fetchSessionMessages failed:', error.message);
    return [];
  }
  return (data ?? []) as MessageRow[];
}

/** The note written from this session's transcript alone, or null. */
export async function fetchSessionNote(sessionId: string): Promise<SessionNoteRow | null> {
  const c = await sb();
  if (!c) return null;
  const { data, error } = await c
    .from('session_notes')
    .select('id, session_id, summary, people, created_at')
    .eq('session_id', sessionId)
    .maybeSingle();
  if (error) {
    console.warn('[kensho] fetchSessionNote failed:', error.message);
    return null;
  }
  return data as SessionNoteRow | null;
}

/**
 * Delete one session and everything derived from it: transcript, session
 * note, screener results from that call. Runs as one transaction in the
 * delete_session_cascade Postgres function, which checks ownership against
 * the caller's own login and also wipes the overall case formulation. The
 * rebuild-formulation Edge Function then rebuilds it from the remaining
 * notes in the background.
 * Throws on failure.
 */
export async function deleteSession(sessionId: string): Promise<void> {
  const c = await sb();
  if (!c) throw new Error('Not connected');
  const { data, error } = await c.rpc('delete_session_cascade', { p_session_id: sessionId });
  if (error) throw new Error(error.message || 'Delete failed');
  if (data !== true) throw new Error('Session not found');

  // Rebuild the overall picture from the remaining notes now, so the next
  // call starts with it. Fire-and-forget: the delete is already complete and
  // safe, and the voice agent rebuilds at call start if this didn't run.
  c.functions.invoke('rebuild-formulation', { method: 'POST' }).catch((err: unknown) => {
    console.warn('[kensho] rebuild-formulation failed:', err);
  });
}

// ── Screener metadata ────────────────────────────────────────────────────────

export const PHQ9_ITEMS: string[] = [
  'Little interest or pleasure in doing things',
  'Feeling down, depressed, or hopeless',
  'Trouble falling or staying asleep, or sleeping too much',
  'Feeling tired or having little energy',
  'Poor appetite or overeating',
  'Feeling bad about yourself — or that you are a failure or have let yourself or your family down',
  'Trouble concentrating on things, such as reading the newspaper or watching television',
  'Moving or speaking so slowly that other people could have noticed — or being so fidgety or restless that you have been moving around a lot more than usual',
  'Thoughts that you would be better off dead, or of hurting yourself in some way',
];

export const GAD7_ITEMS: string[] = [
  'Feeling nervous, anxious, or on edge',
  'Not being able to stop or control worrying',
  'Worrying too much about different things',
  'Trouble relaxing',
  'Being so restless that it is hard to sit still',
  'Becoming easily annoyed or irritable',
  'Feeling afraid as if something awful might happen',
];

export const RESPONSE_LABELS: Record<string, string> = {
  '0': 'Not at all',
  '1': 'Several days',
  '2': 'More than half the days',
  '3': 'Nearly every day',
};

export function screenerLabel(t: 'phq9' | 'gad7'): string {
  return t === 'phq9' ? 'PHQ-9 (Depression)' : 'GAD-7 (Anxiety)';
}

export function screenerItems(t: 'phq9' | 'gad7'): string[] {
  return t === 'phq9' ? PHQ9_ITEMS : GAD7_ITEMS;
}

export function severityTone(severity: string | null | undefined): string {
  switch ((severity || '').toLowerCase().replace(/\s+/g, '_')) {
    case 'minimal':            return '#9DBA9C';
    case 'mild':               return '#B8CDB6';
    case 'moderate':           return '#67e8f9';
    case 'moderately_severe':  return '#E07A5F';
    case 'severe':             return '#E07A5F';
    default:                   return '#94A0AE';
  }
}

// ── Print/PDF export ─────────────────────────────────────────────────────────

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function screenerToPrintableHtml(s: ScreenerRow, callerName: string): string {
  const items = screenerItems(s.screener_type);
  const label = screenerLabel(s.screener_type);
  const date = new Date(s.administered_at).toLocaleString();
  const total = s.total_score ?? '—';
  const severity = s.severity ? s.severity.replace(/_/g, ' ') : '—';
  const sui = s.suicidal_ideation === true ? 'Yes' : s.suicidal_ideation === false ? 'No' : 'Not assessed';
  const responses = s.responses ?? {};

  const rows = items
    .map((text, i) => {
      const key = String(i + 1);
      const score = responses[key];
      const scoreStr = typeof score === 'number' ? `${score} — ${RESPONSE_LABELS[String(score)] ?? ''}` : '—';
      return `
        <tr>
          <td class="num">${i + 1}</td>
          <td class="q">${escapeHtml(text)}</td>
          <td class="ans">${escapeHtml(scoreStr)}</td>
        </tr>`;
    })
    .join('');

  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>${escapeHtml(label)} — ${escapeHtml(callerName)}</title>
<style>
  * { box-sizing: border-box; }
  body { font-family: 'Inter', system-ui, -apple-system, sans-serif; color: #1F2933; max-width: 720px; margin: 32px auto; padding: 0 32px; line-height: 1.5; }
  h1 { font-family: 'Lora', Georgia, serif; font-weight: 400; font-size: 28px; margin: 0 0 4px; }
  .subtitle { color: #4A5568; font-size: 13px; margin-bottom: 24px; }
  .meta { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 24px; margin: 24px 0; padding: 16px; border: 1px solid #E8E5DD; border-radius: 8px; background: #FAF9F7; }
  .meta dt { font-size: 11px; letter-spacing: 0.18em; text-transform: uppercase; color: #6B7280; margin: 0 0 4px; }
  .meta dd { margin: 0; font-size: 15px; font-weight: 500; }
  table { width: 100%; border-collapse: collapse; margin: 16px 0 24px; }
  th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid #E8E5DD; font-size: 13px; vertical-align: top; }
  th { font-size: 11px; letter-spacing: 0.14em; text-transform: uppercase; color: #6B7280; font-weight: 600; }
  td.num { width: 32px; color: #94A0AE; font-variant-numeric: tabular-nums; }
  td.ans { width: 200px; font-variant-numeric: tabular-nums; }
  .footer { margin-top: 32px; font-size: 11px; color: #6B7280; line-height: 1.6; border-top: 1px solid #E8E5DD; padding-top: 16px; }
  .severity { display: inline-block; padding: 2px 8px; border-radius: 4px; background: #F4F2EE; font-size: 12px; font-weight: 500; text-transform: capitalize; }
  @media print { body { margin: 0; padding: 0 16mm; } }
</style>
</head>
<body>
  <h1>${escapeHtml(label)}</h1>
  <div class="subtitle">Self-administered screener result · Kensho</div>
  <dl class="meta">
    <div><dt>Caller</dt><dd>${escapeHtml(callerName || '—')}</dd></div>
    <div><dt>Administered</dt><dd>${escapeHtml(date)}</dd></div>
    <div><dt>Total score</dt><dd>${escapeHtml(String(total))}</dd></div>
    <div><dt>Severity</dt><dd><span class="severity">${escapeHtml(severity)}</span></dd></div>
    ${s.screener_type === 'phq9' ? `<div><dt>Self-harm ideation (item 9)</dt><dd>${escapeHtml(sui)}</dd></div>` : ''}
    <div><dt>Status</dt><dd>${s.completed ? 'Completed' : 'Incomplete'}</dd></div>
  </dl>
  <h2 style="font-size:16px;margin:24px 0 8px;font-weight:600;">Item-by-item responses</h2>
  <table>
    <thead><tr><th>#</th><th>Question</th><th>Response</th></tr></thead>
    <tbody>${rows}</tbody>
  </table>
  <p class="footer">
    Scores: 0 — Not at all · 1 — Several days · 2 — More than half the days · 3 — Nearly every day.<br />
    This is a self-administered screener, not a clinical diagnosis. Discuss with a licensed clinician for interpretation.
    If you are in crisis, please reach a local hotline or emergency service.
  </p>
</body>
</html>`;
}

/** Open a print-friendly window for a single screener result. User can save as PDF. */
export function exportScreenerPdf(s: ScreenerRow, callerName: string): void {
  const html = screenerToPrintableHtml(s, callerName);
  const w = window.open('', '_blank', 'width=820,height=1000');
  if (!w) {
    alert('Pop-up blocked. Allow pop-ups for this site to export.');
    return;
  }
  w.document.open();
  w.document.write(html);
  w.document.close();
  // Trigger print from the opener — an inline <script> in the new window would be
  // blocked by the inherited CSP (script-src has no 'unsafe-inline').
  setTimeout(() => {
    w.focus();
    w.print();
  }, 200);
}

export interface ProfileUpdate {
  full_name?: string | null;
  phone?: string | null;
  age?: number | null;
  gender?: string | null;
  preferred_language?: string | null;
  timezone?: string | null;
  consent_screener_history?: boolean;
  consent_family_extraction?: boolean;
  voice_preferences?: Record<string, string | null>;
}

// ── Curated TTS voice catalog ────────────────────────────────────────────────

export interface CuratedVoice {
  id: string;
  name: string;
  gender: 'F' | 'M';
}

// Voices sourced from Cartesia's official voice-agent recommendations.
// Stable voices (Katie, Jacqueline, Brooke · F; Ronald, Carson · M) are
// flagged ★ — best for production voice agents. Emotive voices (Tessa,
// Ariana · F; Kyle, Cory · M) are best for expressive / companion contexts.
// Each agent also offers the same five Bangla voices (Pooja, Ananya · F;
// Kian, Rupam, Rubel · M), verified against the Cartesia API.
export const AGENT_VOICES: Record<string, CuratedVoice[]> = {
  therapist: [
    { id: '9626c31c-bec5-4cca-baa8-f8ba9e84c8bc', name: 'Jacqueline ★', gender: 'F' },
    { id: 'f786b574-daa5-4673-aa0c-cbe3e8534c02', name: 'Katie ★',       gender: 'F' },
    { id: 'e07c00bc-4134-4eae-9ea4-1a55fb45746b', name: 'Brooke ★',      gender: 'F' },
    { id: '6ccbfb76-1fc6-48f7-b71d-91ac6298247b', name: 'Tessa',         gender: 'F' },
    { id: 'ec1e269e-9ca0-402f-8a18-58e0e022355a', name: 'Ariana',        gender: 'F' },
    { id: '5ee9feff-1265-424a-9d7f-8e4d431a12c7', name: 'Ronald ★',      gender: 'M' },
    { id: '86e30c1d-714b-4074-a1f2-1cb6b552fb49', name: 'Carson ★',      gender: 'M' },
    // Bangla voices (Cartesia public library, language bn).
    { id: '59ba7dee-8f9a-432f-a6c0-ffb33666b654', name: 'Pooja (Bangla)',  gender: 'F' },
    { id: '48b9e1de-e2fa-4914-8b32-31c437813548', name: 'Ananya (Bangla)', gender: 'F' },
    { id: '314be1d2-3d14-468d-be40-08a1af7df49d', name: 'Kian (Bangla)',   gender: 'M' },
    { id: 'ddf9ec71-3337-4a8a-a318-9a42f72433e2', name: 'Rupam (Bangla)',  gender: 'M' },
    { id: '2ba861ea-7cdc-43d1-8608-4045b5a41de5', name: 'Rubel (Bangla)',  gender: 'M' },
  ],
  crisis: [
    { id: '9626c31c-bec5-4cca-baa8-f8ba9e84c8bc', name: 'Jacqueline ★', gender: 'F' },
    { id: 'f786b574-daa5-4673-aa0c-cbe3e8534c02', name: 'Katie ★',       gender: 'F' },
    { id: 'e07c00bc-4134-4eae-9ea4-1a55fb45746b', name: 'Brooke ★',      gender: 'F' },
    { id: '5ee9feff-1265-424a-9d7f-8e4d431a12c7', name: 'Ronald ★',      gender: 'M' },
    { id: '86e30c1d-714b-4074-a1f2-1cb6b552fb49', name: 'Carson ★',      gender: 'M' },
    // Bangla voices (Cartesia public library, language bn).
    { id: '59ba7dee-8f9a-432f-a6c0-ffb33666b654', name: 'Pooja (Bangla)',  gender: 'F' },
    { id: '48b9e1de-e2fa-4914-8b32-31c437813548', name: 'Ananya (Bangla)', gender: 'F' },
    { id: '314be1d2-3d14-468d-be40-08a1af7df49d', name: 'Kian (Bangla)',   gender: 'M' },
    { id: 'ddf9ec71-3337-4a8a-a318-9a42f72433e2', name: 'Rupam (Bangla)',  gender: 'M' },
    { id: '2ba861ea-7cdc-43d1-8608-4045b5a41de5', name: 'Rubel (Bangla)',  gender: 'M' },
  ],
  mindfulness: [
    { id: '6ccbfb76-1fc6-48f7-b71d-91ac6298247b', name: 'Tessa',         gender: 'F' },
    { id: 'ec1e269e-9ca0-402f-8a18-58e0e022355a', name: 'Ariana',        gender: 'F' },
    { id: 'f786b574-daa5-4673-aa0c-cbe3e8534c02', name: 'Katie ★',       gender: 'F' },
    { id: '9626c31c-bec5-4cca-baa8-f8ba9e84c8bc', name: 'Jacqueline ★', gender: 'F' },
    { id: 'c961b81c-a935-4c17-bfb3-ba2239de8c2f', name: 'Kyle',          gender: 'M' },
    { id: '41468051-3a85-4b68-92ad-64add250d369', name: 'Cory',          gender: 'M' },
    { id: '5ee9feff-1265-424a-9d7f-8e4d431a12c7', name: 'Ronald ★',      gender: 'M' },
    // Bangla voices (Cartesia public library, language bn).
    { id: '59ba7dee-8f9a-432f-a6c0-ffb33666b654', name: 'Pooja (Bangla)',  gender: 'F' },
    { id: '48b9e1de-e2fa-4914-8b32-31c437813548', name: 'Ananya (Bangla)', gender: 'F' },
    { id: '314be1d2-3d14-468d-be40-08a1af7df49d', name: 'Kian (Bangla)',   gender: 'M' },
    { id: 'ddf9ec71-3337-4a8a-a318-9a42f72433e2', name: 'Rupam (Bangla)',  gender: 'M' },
    { id: '2ba861ea-7cdc-43d1-8608-4045b5a41de5', name: 'Rubel (Bangla)',  gender: 'M' },
  ],
  psychologist: [
    { id: 'e07c00bc-4134-4eae-9ea4-1a55fb45746b', name: 'Brooke ★',      gender: 'F' },
    { id: '9626c31c-bec5-4cca-baa8-f8ba9e84c8bc', name: 'Jacqueline ★', gender: 'F' },
    { id: 'f786b574-daa5-4673-aa0c-cbe3e8534c02', name: 'Katie ★',       gender: 'F' },
    { id: '5ee9feff-1265-424a-9d7f-8e4d431a12c7', name: 'Ronald ★',      gender: 'M' },
    { id: '86e30c1d-714b-4074-a1f2-1cb6b552fb49', name: 'Carson ★',      gender: 'M' },
    // Bangla voices (Cartesia public library, language bn).
    { id: '59ba7dee-8f9a-432f-a6c0-ffb33666b654', name: 'Pooja (Bangla)',  gender: 'F' },
    { id: '48b9e1de-e2fa-4914-8b32-31c437813548', name: 'Ananya (Bangla)', gender: 'F' },
    { id: '314be1d2-3d14-468d-be40-08a1af7df49d', name: 'Kian (Bangla)',   gender: 'M' },
    { id: 'ddf9ec71-3337-4a8a-a318-9a42f72433e2', name: 'Rupam (Bangla)',  gender: 'M' },
    { id: '2ba861ea-7cdc-43d1-8608-4045b5a41de5', name: 'Rubel (Bangla)',  gender: 'M' },
  ],
};

export async function updateProfile(userId: string, patch: ProfileUpdate): Promise<{ ok: boolean; error?: string }> {
  const c = await sb();
  if (!c) return { ok: false, error: 'auth not configured' };
  const { error } = await c.from('profiles').update(patch).eq('id', userId);
  if (error) return { ok: false, error: error.message };
  return { ok: true };
}

// ── Display helpers ──────────────────────────────────────────────────────────

export function formatDuration(seconds: number | null | undefined): string {
  if (!seconds || seconds <= 0) return '—';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m} min`;
  return `${seconds} sec`;
}

export function formatTotalListened(seconds: number): string {
  if (!seconds) return '0m';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function dayMonth(iso: string): { day: number; mo: string } {
  const d = new Date(iso);
  return { day: d.getDate(), mo: MONTHS[d.getMonth()] };
}

const AGENT_LABELS: Record<string, { label: string; tone: string }> = {
  therapist: { label: 'Talk', tone: '#67e8f9' },
  crisis: { label: 'Crisis', tone: '#E07A5F' },
  mindfulness: { label: 'Breath', tone: '#B8CDB6' },
  psychologist: { label: 'Screen', tone: '#9DBA9C' },
};

export function primaryAgentLabel(agentsTraversed: string[]): { label: string; tone: string } {
  const last = agentsTraversed?.[agentsTraversed.length - 1];
  return AGENT_LABELS[last] ?? { label: 'Talk', tone: '#67e8f9' };
}

export function sessionTitle(s: SessionRow): string {
  if (s.top_concern) return s.top_concern;
  const n = s.agents_traversed?.length ?? 0;
  if (n > 1) return `Talked through ${n} specialists`;
  return 'A quiet conversation';
}
