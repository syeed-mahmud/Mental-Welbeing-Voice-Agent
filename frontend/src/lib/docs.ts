/** Data access and rendering helpers for the live /docs module.
 *
 *  Visibility is enforced in Postgres (RLS + docs_is_public()), see
 *  supabase/migrations/20261214000000_docs_module.sql. This module only reads
 *  what the database returns; a hidden /docs simply returns no rows. */

import { marked } from 'marked';
import DOMPurify from 'dompurify';
import type { SupabaseClient } from '@supabase/supabase-js';
import { getSupabase, initSupabase } from './supabase';

export type SectionKind = 'markdown' | 'team' | 'features' | 'stats' | 'changelog';
export type GroupKey = 'pitch' | 'tech';
export type FeatureStatus = 'live' | 'beta' | 'upcoming' | 'planned';

export interface DocsStatus {
  visible: boolean;
  is_admin: boolean;
  team_name: string | null;
  is_enabled: boolean | null; // admin only
  starts_at: string | null;   // admin only
  ends_at: string | null;     // admin only
  now: string;
}

export interface DocsSection {
  id: string;
  slug: string;
  group_key: GroupKey;
  kind: SectionKind;
  title: string;
  body_md: string;
  draft_md: string | null;
  draft_title: string | null;
  position: number;
  is_visible: boolean;
  updated_at: string;
}

export interface TeamMember {
  id: string;
  full_name: string;
  role: string;
  email: string | null;
  photo_url: string | null;
  position: number;
}

export interface Feature {
  id: string;
  name: string;
  category: string;
  status: FeatureStatus;
  description: string;
  position: number;
}

export interface ChangelogEntry {
  id: string;
  version: string;
  released_on: string;
  notes_md: string;
}

export interface SectionVersion {
  id: string;
  section_id: string;
  title: string;
  body_md: string;
  published_at: string;
}

export interface LiveStats {
  generated_at: string;
  total_sessions: number;
  sessions_30d: number;
  total_minutes: number;
  avg_session_minutes: number | null;
  registered_users: number | null;
  screeners_completed: number;
  languages: { code: string; sessions: number }[];
  agents: { agent: string; sessions: number }[];
  sessions_by_week: { week: string; sessions: number }[];
}

export interface DocsBundle {
  status: DocsStatus;
  sections: DocsSection[];
  team: TeamMember[];
  features: Feature[];
  changelog: ChangelogEntry[];
  stats: LiveStats | null;
}

export const GROUP_LABELS: Record<GroupKey, string> = {
  pitch: 'Pitch deck',
  tech: 'Technical documentation',
};

export const STATUS_LABELS: Record<FeatureStatus, string> = {
  live: 'Live',
  beta: 'Beta',
  upcoming: 'Upcoming',
  planned: 'Planned',
};

export async function docsClient(): Promise<SupabaseClient> {
  const sb = getSupabase() ?? (await initSupabase());
  if (!sb) throw new Error('Supabase is not configured');
  return sb;
}

function must<T>(res: { data: T | null; error: { message: string } | null }): T {
  if (res.error) throw new Error(res.error.message);
  return res.data as T;
}

export async function fetchStatus(): Promise<DocsStatus> {
  const sb = await docsClient();
  return must(await sb.rpc('docs_status')) as DocsStatus;
}

/** Everything the page renders. Returns status only when hidden. */
export async function fetchDocsBundle(): Promise<DocsBundle> {
  const sb = await docsClient();
  const status = await fetchStatus();
  const empty = { sections: [], team: [], features: [], changelog: [], stats: null };
  if (!status.visible && !status.is_admin) return { status, ...empty };

  const [sections, team, features, changelog, stats] = await Promise.all([
    sb.from('docs_sections').select('*').order('group_key', { ascending: true }).order('position'),
    sb.from('docs_team_members').select('*').order('position'),
    sb.from('docs_features').select('*').order('position'),
    sb.from('docs_changelog').select('*').order('released_on', { ascending: false }),
    sb.rpc('docs_live_stats'),
  ]);

  return {
    status,
    sections: must(sections) as DocsSection[],
    team: must(team) as TeamMember[],
    features: must(features) as Feature[],
    changelog: must(changelog) as ChangelogEntry[],
    // Stats are best-effort: a failing aggregate must not take the page down.
    stats: stats.error ? null : (stats.data as LiveStats | null),
  };
}

/** Pitch first, then technical; each group by position. */
export function orderSections(sections: DocsSection[]): DocsSection[] {
  const groupRank: Record<GroupKey, number> = { pitch: 0, tech: 1 };
  return [...sections].sort(
    (a, b) => groupRank[a.group_key] - groupRank[b.group_key] || a.position - b.position,
  );
}

// ─── Markdown ────────────────────────────────────────────────────────────────

marked.setOptions({ gfm: true, breaks: false });

/** Markdown → sanitised HTML. Admin-authored, but sanitised anyway: the page
 *  is public and an admin account can be compromised. */
export function renderMarkdown(md: string): string {
  const html = marked.parse(md ?? '', { async: false }) as string;
  return DOMPurify.sanitize(html, { USE_PROFILES: { html: true } });
}

/** Plain text for search: strip markdown syntax and mermaid source. */
export function plainText(md: string): string {
  return (md ?? '')
    .replace(/```mermaid[\s\S]*?```/g, ' ')
    .replace(/[`*_>#|[\]()-]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();
}

let mermaidLoader: Promise<typeof import('mermaid')['default']> | null = null;

/** Render every ```mermaid block inside `root`. Mermaid is ~1 MB, so it is
 *  only downloaded when a diagram is actually on screen. */
export async function renderMermaidIn(root: HTMLElement): Promise<void> {
  const blocks = Array.from(root.querySelectorAll<HTMLElement>('pre > code.language-mermaid'));
  if (!blocks.length) return;
  mermaidLoader ??= import('mermaid').then((m) => {
    m.default.initialize({ startOnLoad: false, securityLevel: 'strict', theme: 'dark' });
    return m.default;
  });
  const mermaid = await mermaidLoader;
  for (const [i, code] of blocks.entries()) {
    const pre = code.parentElement;
    if (!pre) continue;
    try {
      const id = `k-mmd-${Date.now().toString(36)}-${i}`;
      const { svg } = await mermaid.render(id, code.textContent ?? '');
      const fig = document.createElement('figure');
      fig.className = 'k-docs-diagram';
      fig.innerHTML = svg; // mermaid sanitises with DOMPurify in strict mode
      pre.replaceWith(fig);
    } catch (err) {
      pre.classList.add('k-docs-diagram-error');
      console.warn('[docs] mermaid render failed', err);
    }
  }
}

// ─── Export ──────────────────────────────────────────────────────────────────

export function bundleToMarkdown(b: DocsBundle): string {
  const out: string[] = ['# Kensho', ''];
  for (const s of orderSections(b.sections)) {
    if (!s.is_visible) continue;
    out.push(`## ${s.title}`, '', s.body_md.trim(), '');
    if (s.kind === 'team') {
      for (const m of b.team) out.push(`- **${m.full_name}**, ${m.role}${m.email ? ` (${m.email})` : ''}`);
      out.push('');
    }
    if (s.kind === 'features') {
      out.push('| Feature | Category | Status | Description |', '|---|---|---|---|');
      for (const f of b.features) out.push(`| ${f.name} | ${f.category} | ${STATUS_LABELS[f.status]} | ${f.description} |`);
      out.push('');
    }
    if (s.kind === 'stats' && b.stats) {
      out.push(
        `- Sessions: ${b.stats.total_sessions} (last 30 days: ${b.stats.sessions_30d})`,
        `- Minutes of conversation: ${b.stats.total_minutes}`,
        `- Screeners completed: ${b.stats.screeners_completed}`,
        `- Generated: ${new Date(b.stats.generated_at).toISOString()}`,
        '',
      );
    }
    if (s.kind === 'changelog') {
      for (const c of b.changelog) out.push(`### ${c.version} (${c.released_on})`, '', c.notes_md, '');
    }
  }
  return out.join('\n');
}

export function downloadText(filename: string, text: string, type = 'text/markdown'): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ─── Team photos ─────────────────────────────────────────────────────────────

export const PHOTO_SIZE = 512;

/** Centre-crop to a square and resize to PHOTO_SIZE, as WebP. Keeps every
 *  card identical regardless of what was uploaded. */
export async function resizePhoto(file: File): Promise<Blob> {
  const bitmap = await createImageBitmap(file);
  const side = Math.min(bitmap.width, bitmap.height);
  const sx = (bitmap.width - side) / 2;
  const sy = (bitmap.height - side) / 2;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = PHOTO_SIZE;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Canvas not available');
  ctx.drawImage(bitmap, sx, sy, side, side, 0, 0, PHOTO_SIZE, PHOTO_SIZE);
  bitmap.close();
  const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, 'image/webp', 0.85));
  if (!blob) throw new Error('Could not encode image');
  return blob;
}

export async function uploadTeamPhoto(file: File): Promise<string> {
  const sb = await docsClient();
  const blob = await resizePhoto(file);
  const path = `${crypto.randomUUID()}.webp`;
  const { error } = await sb.storage.from('docs-team').upload(path, blob, {
    contentType: 'image/webp',
    upsert: false,
  });
  if (error) throw new Error(error.message);
  return sb.storage.from('docs-team').getPublicUrl(path).data.publicUrl;
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join('');
}
