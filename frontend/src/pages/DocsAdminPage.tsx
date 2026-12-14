import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { usePageMeta } from '@/lib/pageMeta';
import {
  docsClient,
  fetchStatus,
  GROUP_LABELS,
  orderSections,
  renderMarkdown,
  renderMermaidIn,
  STATUS_LABELS,
  uploadTeamPhoto,
  type ChangelogEntry,
  type DocsSection,
  type DocsStatus,
  type Feature,
  type FeatureStatus,
  type GroupKey,
  type SectionKind,
  type SectionVersion,
  type TeamMember,
} from '@/lib/docs';
import { Avatar, DocsMessage } from './DocsPage';
import '@/styles/docs.css';

type Tab = 'visibility' | 'sections' | 'team' | 'features' | 'changelog';
const TABS: { key: Tab; label: string }[] = [
  { key: 'visibility', label: 'Visibility' },
  { key: 'sections', label: 'Sections' },
  { key: 'team', label: 'Team' },
  { key: 'features', label: 'Features' },
  { key: 'changelog', label: 'Changelog' },
];

/** Shows an error from any async admin action instead of failing silently. */
function useAction() {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const run = useCallback(async (fn: () => Promise<void>, ok?: string) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      if (ok) setMsg({ kind: 'ok', text: ok });
    } catch (e) {
      setMsg({ kind: 'err', text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }, []);
  const node = msg ? <div className={`k-adm-msg ${msg.kind}`}>{msg.text}</div> : null;
  return { busy, run, node };
}

function check(res: { error: { message: string } | null }) {
  if (res.error) throw new Error(res.error.message);
}

export default function DocsAdminPage() {
  usePageMeta({ title: 'Docs admin' });
  const [status, setStatus] = useState<DocsStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('visibility');

  const reloadStatus = useCallback(() => fetchStatus().then(setStatus).catch((e: Error) => setError(e.message)), []);
  useEffect(() => {
    void reloadStatus();
  }, [reloadStatus]);

  if (error) return <DocsMessage code="Error" title="Admin panel could not load" body={error} />;
  if (!status) return <div className="k-docs-loading">Loading…</div>;
  if (!status.is_admin) return <DocsMessage title="Admins only" body="Your account does not have access to the docs admin panel." />;

  return (
    <div className="k-docs k-adm">
      <header className="k-docs-header">
        <Link to="/" className="k-docs-brand">Kensho</Link>
        <span className="k-docs-header-sub">Docs admin</span>
        <div className="k-docs-tools">
          <span className={`k-docs-status ${status.visible ? 'k-docs-status-live' : 'k-docs-status-planned'}`}>
            {status.visible ? 'Public now' : 'Hidden'}
          </span>
          <Link className="k-docs-admin-link" to="/docs">View /docs</Link>
        </div>
      </header>
      <div className="k-adm-tabs" role="tablist">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} className={tab === t.key ? 'is-active' : ''} onClick={() => setTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>
      <div className="k-adm-body">
        {tab === 'visibility' && <VisibilityTab status={status} onChange={reloadStatus} />}
        {tab === 'sections' && <SectionsTab />}
        {tab === 'team' && <TeamTab />}
        {tab === 'features' && <FeaturesTab />}
        {tab === 'changelog' && <ChangelogTab />}
      </div>
    </div>
  );
}

// ─── Visibility & scheduling ─────────────────────────────────────────────────

/** ISO → value for <input type="datetime-local"> in the browser's timezone. */
function toLocalInput(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
const fromLocalInput = (v: string) => (v ? new Date(v).toISOString() : null);

function VisibilityTab({ status, onChange }: { status: DocsStatus; onChange: () => Promise<unknown> }) {
  const [enabled, setEnabled] = useState(!!status.is_enabled);
  const [start, setStart] = useState(toLocalInput(status.starts_at));
  const [end, setEnd] = useState(toLocalInput(status.ends_at));
  const [teamName, setTeamName] = useState(status.team_name ?? '');
  const { busy, run, node } = useAction();
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;

  const save = (patch: { is_enabled: boolean; starts_at: string | null; ends_at: string | null }) =>
    run(async () => {
      if (patch.starts_at && patch.ends_at && patch.starts_at >= patch.ends_at) throw new Error('End must be after start.');
      const sb = await docsClient();
      const { data: u } = await sb.auth.getUser();
      const res = await sb
        .from('docs_settings')
        .update({ ...patch, team_name: teamName.trim() || null, updated_at: new Date().toISOString(), updated_by: u.user?.id ?? null })
        .eq('id', 1)
        .select('id');
      check(res);
      // RLS turns an unauthorised update into "0 rows", not an error.
      if (!res.data?.length) throw new Error('Not saved: the database did not accept the change (check your admin role).');
      setEnabled(patch.is_enabled);
      setStart(toLocalInput(patch.starts_at));
      setEnd(toLocalInput(patch.ends_at));
      await onChange();
    }, patch.is_enabled ? 'Saved. /docs is ON (public whenever the time is inside the window).' : 'Saved. /docs is OFF.');

  const publishFor = (hours: number) => {
    const now = new Date();
    void save({ is_enabled: true, starts_at: now.toISOString(), ends_at: new Date(now.getTime() + hours * 3600_000).toISOString() });
  };

  return (
    <div className="k-adm-panel">
      <h2>Visibility</h2>
      <p className="k-adm-hint">
        Currently <strong>{status.visible ? 'public' : 'hidden'}</strong>. /docs is public only when it is switched on
        <em> and</em> the current time is inside the window. Times are in your timezone ({tz}).
      </p>
      <label className="k-adm-switch">
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        <span>Published (ON)</span>
      </label>
      <div className="k-adm-row">
        <label>Start<input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} /></label>
        <label>End<input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} /></label>
      </div>
      <p className="k-adm-hint">Leave a field empty for no limit on that side.</p>
      <label className="k-adm-field">Team name (optional)<input value={teamName} onChange={(e) => setTeamName(e.target.value)} maxLength={80} /></label>
      <div className="k-adm-actions">
        <button className="primary" disabled={busy} onClick={() => save({ is_enabled: enabled, starts_at: fromLocalInput(start), ends_at: fromLocalInput(end) })}>
          Save
        </button>
        <button disabled={busy} onClick={() => save({ is_enabled: true, starts_at: null, ends_at: null })}>Turn on now (no end)</button>
        <button disabled={busy} onClick={() => publishFor(24)}>On for 24 h</button>
        <button disabled={busy} onClick={() => publishFor(72)}>On for 3 days</button>
        <button disabled={busy} onClick={() => publishFor(24 * 7)}>On for 7 days</button>
        <button className="danger" disabled={busy} onClick={() => save({ is_enabled: false, starts_at: fromLocalInput(start), ends_at: fromLocalInput(end) })}>
          Turn off now
        </button>
      </div>
      {node}
    </div>
  );
}

// ─── Sections ────────────────────────────────────────────────────────────────

const slugify = (s: string) => s.toLowerCase().trim().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60);

function SectionsTab() {
  const [sections, setSections] = useState<DocsSection[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [dragId, setDragId] = useState<string | null>(null);
  const { busy, run, node } = useAction();

  const load = useCallback(
    () =>
      run(async () => {
        const sb = await docsClient();
        const res = await sb.from('docs_sections').select('*');
        check(res);
        setSections(orderSections(res.data as DocsSection[]));
      }),
    [run],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const selected = sections.find((s) => s.id === selectedId) ?? null;

  /** Persist a new order for one group: positions 10, 20, 30… */
  const reorder = (group: GroupKey, ids: string[]) =>
    run(async () => {
      const sb = await docsClient();
      await Promise.all(ids.map((id, i) => sb.from('docs_sections').update({ position: (i + 1) * 10 }).eq('id', id).then(check)));
      await load();
    });

  const move = (s: DocsSection, dir: -1 | 1) => {
    const ids = sections.filter((x) => x.group_key === s.group_key).map((x) => x.id);
    const i = ids.indexOf(s.id);
    const j = i + dir;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j]!, ids[i]!];
    void reorder(s.group_key, ids);
  };

  const drop = (target: DocsSection) => {
    const src = sections.find((x) => x.id === dragId);
    setDragId(null);
    if (!src || src.id === target.id || src.group_key !== target.group_key) return;
    const ids = sections.filter((x) => x.group_key === target.group_key).map((x) => x.id).filter((id) => id !== src.id);
    ids.splice(ids.indexOf(target.id), 0, src.id);
    void reorder(target.group_key, ids);
  };

  const create = (group: GroupKey) =>
    run(async () => {
      const title = window.prompt('Section title?')?.trim();
      if (!title) return;
      const slug = slugify(title);
      if (!slug) throw new Error('Title needs letters or numbers.');
      const sb = await docsClient();
      const max = Math.max(0, ...sections.filter((s) => s.group_key === group).map((s) => s.position));
      const res = await sb
        .from('docs_sections')
        .insert({ slug, group_key: group, kind: 'markdown', title, body_md: '', draft_md: `## ${title}\n\n`, position: max + 10 })
        .select()
        .single();
      check(res);
      await load();
      setSelectedId((res.data as DocsSection).id);
    }, 'Section created as a draft.');

  return (
    <div className="k-adm-split">
      <aside className="k-adm-list">
        {(['pitch', 'tech'] as GroupKey[]).map((g) => (
          <div key={g}>
            <div className="k-docs-nav-label">{GROUP_LABELS[g]}</div>
            {sections
              .filter((s) => s.group_key === g)
              .map((s) => (
                <div
                  key={s.id}
                  className={`k-adm-item ${s.id === selectedId ? 'is-active' : ''} ${dragId === s.id ? 'is-drag' : ''}`}
                  draggable
                  onDragStart={() => setDragId(s.id)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => drop(s)}
                >
                  <span className="k-adm-grip" aria-hidden>⋮⋮</span>
                  <button className="k-adm-item-title" onClick={() => setSelectedId(s.id)}>
                    {s.title}
                    {s.draft_md != null && <span className="k-docs-pill">draft</span>}
                    {!s.is_visible && <span className="k-docs-pill">hidden</span>}
                  </button>
                  <button aria-label="Move up" disabled={busy} onClick={() => move(s, -1)}>↑</button>
                  <button aria-label="Move down" disabled={busy} onClick={() => move(s, 1)}>↓</button>
                </div>
              ))}
            <button className="k-adm-add" disabled={busy} onClick={() => create(g)}>+ Add section</button>
          </div>
        ))}
        {node}
      </aside>
      <div className="k-adm-editor">
        {selected ? (
          <SectionEditor key={selected.id} section={selected} onSaved={load} onDeleted={() => { setSelectedId(null); void load(); }} />
        ) : (
          <p className="k-adm-hint">Pick a section to edit. Drag sections, or use the arrows, to reorder them.</p>
        )}
      </div>
    </div>
  );
}

function SectionEditor({ section, onSaved, onDeleted }: { section: DocsSection; onSaved: () => Promise<void>; onDeleted: () => void }) {
  const [title, setTitle] = useState(section.draft_title ?? section.title);
  const [body, setBody] = useState(section.draft_md ?? section.body_md);
  const [versions, setVersions] = useState<SectionVersion[]>([]);
  const previewRef = useRef<HTMLDivElement>(null);
  const { busy, run, node } = useAction();
  const html = useMemo(() => renderMarkdown(body), [body]);
  const dirty = title !== (section.draft_title ?? section.title) || body !== (section.draft_md ?? section.body_md);

  useEffect(() => {
    const t = setTimeout(() => previewRef.current && void renderMermaidIn(previewRef.current), 400);
    return () => clearTimeout(t);
  }, [html]);

  const loadVersions = useCallback(async () => {
    const sb = await docsClient();
    const res = await sb.from('docs_section_versions').select('*').eq('section_id', section.id).order('published_at', { ascending: false }).limit(20);
    if (!res.error) setVersions(res.data as SectionVersion[]);
  }, [section.id]);
  useEffect(() => {
    void loadVersions();
  }, [loadVersions]);

  const saveDraft = () =>
    run(async () => {
      const sb = await docsClient();
      check(await sb.from('docs_sections').update({ draft_md: body, draft_title: title.trim() || section.title, updated_at: new Date().toISOString() }).eq('id', section.id));
      await onSaved();
    }, 'Draft saved. Not public until you publish.');

  const publish = () =>
    run(async () => {
      const sb = await docsClient();
      check(await sb.from('docs_sections').update({ draft_md: body, draft_title: title.trim() || section.title }).eq('id', section.id));
      check(await sb.rpc('docs_publish_section', { p_section_id: section.id }));
      await onSaved();
      await loadVersions();
    }, 'Published.');

  const discard = () =>
    run(async () => {
      const sb = await docsClient();
      check(await sb.from('docs_sections').update({ draft_md: null, draft_title: null }).eq('id', section.id));
      setTitle(section.title);
      setBody(section.body_md);
      await onSaved();
    }, 'Draft discarded.');

  const toggleVisible = () =>
    run(async () => {
      const sb = await docsClient();
      check(await sb.from('docs_sections').update({ is_visible: !section.is_visible }).eq('id', section.id));
      await onSaved();
    });

  const restore = (v: SectionVersion) =>
    run(async () => {
      const sb = await docsClient();
      check(await sb.rpc('docs_restore_version', { p_version_id: v.id }));
      setTitle(v.title);
      setBody(v.body_md);
      await onSaved();
    }, 'Version restored into the draft. Publish to make it live.');

  const remove = () =>
    run(async () => {
      if (!window.confirm(`Delete "${section.title}" and its version history? This cannot be undone.`)) return;
      const sb = await docsClient();
      check(await sb.from('docs_sections').delete().eq('id', section.id));
      onDeleted();
    });

  return (
    <div className="k-adm-panel">
      <div className="k-adm-row">
        <label className="k-adm-field grow">Title<input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} /></label>
        <div className="k-adm-meta">
          <span>/{section.slug}</span>
          <span>{kindLabel(section.kind)}</span>
        </div>
      </div>
      {section.kind !== 'markdown' && (
        <p className="k-adm-hint">This section also shows live content ({kindLabel(section.kind)}) below the text. Edit that in its own tab.</p>
      )}
      <div className="k-adm-md">
        <label className="k-adm-field">
          Markdown <span className="k-adm-hint">(tables, links and ```mermaid diagrams supported)</span>
          <textarea value={body} onChange={(e) => setBody(e.target.value)} spellCheck />
        </label>
        <div className="k-adm-preview">
          <div className="k-adm-hint">Preview</div>
          <div ref={previewRef} className="k-docs-prose" dangerouslySetInnerHTML={{ __html: html }} />
        </div>
      </div>
      <div className="k-adm-actions">
        <button disabled={busy || !dirty} onClick={saveDraft}>Save draft</button>
        <button className="primary" disabled={busy} onClick={publish}>Publish</button>
        <button disabled={busy || section.draft_md == null} onClick={discard}>Discard draft</button>
        <button disabled={busy} onClick={toggleVisible}>{section.is_visible ? 'Hide section' : 'Show section'}</button>
        <button className="danger" disabled={busy} onClick={remove}>Delete</button>
      </div>
      {node}
      <h3>Version history</h3>
      {versions.length ? (
        <ul className="k-adm-versions">
          {versions.map((v) => (
            <li key={v.id}>
              <span>{new Date(v.published_at).toLocaleString()}</span>
              <span className="k-adm-hint">{v.title}</span>
              <button disabled={busy} onClick={() => restore(v)}>Restore to draft</button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="k-adm-hint">No published versions yet.</p>
      )}
    </div>
  );
}

const kindLabel = (k: SectionKind) =>
  ({ markdown: 'Text', team: 'Team grid', features: 'Feature matrix', stats: 'Live stats', changelog: 'Changelog' })[k];

// ─── Team ────────────────────────────────────────────────────────────────────

function TeamTab() {
  const [team, setTeam] = useState<TeamMember[]>([]);
  const { busy, run, node } = useAction();

  const load = useCallback(
    () =>
      run(async () => {
        const sb = await docsClient();
        const res = await sb.from('docs_team_members').select('*').order('position');
        check(res);
        setTeam(res.data as TeamMember[]);
      }),
    [run],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const add = () =>
    run(async () => {
      const sb = await docsClient();
      const max = Math.max(0, ...team.map((m) => m.position));
      check(await sb.from('docs_team_members').insert({ full_name: 'New member', role: 'Role', position: max + 10 }));
      await load();
    });

  const move = (i: number, dir: -1 | 1) =>
    run(async () => {
      const j = i + dir;
      if (j < 0 || j >= team.length) return;
      const sb = await docsClient();
      const a = team[i]!;
      const b = team[j]!;
      check(await sb.from('docs_team_members').update({ position: b.position }).eq('id', a.id));
      check(await sb.from('docs_team_members').update({ position: a.position }).eq('id', b.id));
      await load();
    });

  return (
    <div className="k-adm-panel">
      <h2>Team</h2>
      <p className="k-adm-hint">Photos are centre-cropped and resized to 512 × 512 automatically. Members without a photo get initials.</p>
      <div className="k-adm-team">
        {team.map((m, i) => (
          <TeamEditor key={m.id} member={m} onSaved={load} onMove={(d) => move(i, d)} busyOuter={busy} />
        ))}
      </div>
      <button className="k-adm-add" disabled={busy} onClick={add}>+ Add member</button>
      {node}
    </div>
  );
}

function TeamEditor({ member, onSaved, onMove, busyOuter }: { member: TeamMember; onSaved: () => Promise<void>; onMove: (d: -1 | 1) => void; busyOuter: boolean }) {
  const [draft, setDraft] = useState(member);
  const { busy, run, node } = useAction();
  const fileRef = useRef<HTMLInputElement>(null);

  const save = (patch: Partial<TeamMember> = {}) =>
    run(async () => {
      const next = { ...draft, ...patch };
      const sb = await docsClient();
      check(
        await sb
          .from('docs_team_members')
          .update({ full_name: next.full_name.trim(), role: next.role.trim(), email: next.email?.trim() || null, photo_url: next.photo_url })
          .eq('id', member.id),
      );
      await onSaved();
    }, 'Saved.');

  const upload = (file: File | undefined) =>
    run(async () => {
      if (!file) return;
      if (!file.type.startsWith('image/')) throw new Error('Please choose an image.');
      const url = await uploadTeamPhoto(file);
      setDraft((d) => ({ ...d, photo_url: url }));
      const sb = await docsClient();
      check(await sb.from('docs_team_members').update({ photo_url: url }).eq('id', member.id));
      await onSaved();
    }, 'Photo updated.');

  const remove = () =>
    run(async () => {
      if (!window.confirm(`Remove ${member.full_name}?`)) return;
      const sb = await docsClient();
      check(await sb.from('docs_team_members').delete().eq('id', member.id));
      await onSaved();
    });

  const off = busy || busyOuter;
  return (
    <div className="k-docs-team-card k-adm-team-card">
      <Avatar member={draft} />
      <input ref={fileRef} type="file" accept="image/*" hidden onChange={(e) => upload(e.target.files?.[0])} />
      <div className="k-adm-actions tight">
        <button disabled={off} onClick={() => fileRef.current?.click()}>Photo</button>
        {draft.photo_url && <button disabled={off} onClick={() => { setDraft({ ...draft, photo_url: null }); void save({ photo_url: null }); }}>Remove photo</button>}
      </div>
      <label className="k-adm-field">Name<input value={draft.full_name} onChange={(e) => setDraft({ ...draft, full_name: e.target.value })} /></label>
      <label className="k-adm-field">Role<input value={draft.role} onChange={(e) => setDraft({ ...draft, role: e.target.value })} /></label>
      <label className="k-adm-field">Email<input type="email" value={draft.email ?? ''} onChange={(e) => setDraft({ ...draft, email: e.target.value })} /></label>
      <div className="k-adm-actions tight">
        <button className="primary" disabled={off} onClick={() => save()}>Save</button>
        <button aria-label="Move earlier" disabled={off} onClick={() => onMove(-1)}>←</button>
        <button aria-label="Move later" disabled={off} onClick={() => onMove(1)}>→</button>
        <button className="danger" disabled={off} onClick={remove}>Remove</button>
      </div>
      {node}
    </div>
  );
}

// ─── Features ────────────────────────────────────────────────────────────────

const STATUSES: FeatureStatus[] = ['live', 'beta', 'upcoming', 'planned'];

function FeaturesTab() {
  const [rows, setRows] = useState<Feature[]>([]);
  const { busy, run, node } = useAction();

  const load = useCallback(
    () =>
      run(async () => {
        const sb = await docsClient();
        const res = await sb.from('docs_features').select('*').order('position');
        check(res);
        setRows(res.data as Feature[]);
      }),
    [run],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const update = (id: string, patch: Partial<Feature>) => setRows((r) => r.map((f) => (f.id === id ? { ...f, ...patch } : f)));

  const saveAll = () =>
    run(async () => {
      const sb = await docsClient();
      await Promise.all(
        rows.map((f, i) =>
          sb
            .from('docs_features')
            .update({ name: f.name.trim(), category: f.category.trim(), status: f.status, description: f.description.trim(), position: (i + 1) * 10, updated_at: new Date().toISOString() })
            .eq('id', f.id)
            .then(check),
        ),
      );
      await load();
    }, 'Features saved.');

  const add = () =>
    run(async () => {
      const sb = await docsClient();
      check(await sb.from('docs_features').insert({ name: 'New feature', status: 'planned', position: (rows.length + 1) * 10 }));
      await load();
    });

  const remove = (f: Feature) =>
    run(async () => {
      if (!window.confirm(`Delete "${f.name}"?`)) return;
      const sb = await docsClient();
      check(await sb.from('docs_features').delete().eq('id', f.id));
      await load();
    });

  const move = (i: number, dir: -1 | 1) => {
    const j = i + dir;
    if (j < 0 || j >= rows.length) return;
    const next = [...rows];
    [next[i], next[j]] = [next[j]!, next[i]!];
    setRows(next);
  };

  return (
    <div className="k-adm-panel">
      <h2>Feature matrix</h2>
      <div className="k-docs-table-wrap">
        <table className="k-docs-table k-adm-table">
          <thead><tr><th>Feature</th><th>Category</th><th>Status</th><th>Description</th><th /></tr></thead>
          <tbody>
            {rows.map((f, i) => (
              <tr key={f.id}>
                <td><input value={f.name} onChange={(e) => update(f.id, { name: e.target.value })} /></td>
                <td><input value={f.category} onChange={(e) => update(f.id, { category: e.target.value })} /></td>
                <td>
                  <select value={f.status} onChange={(e) => update(f.id, { status: e.target.value as FeatureStatus })}>
                    {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}
                  </select>
                </td>
                <td><input value={f.description} onChange={(e) => update(f.id, { description: e.target.value })} /></td>
                <td className="k-adm-row-actions">
                  <button aria-label="Move up" onClick={() => move(i, -1)}>↑</button>
                  <button aria-label="Move down" onClick={() => move(i, 1)}>↓</button>
                  <button className="danger" disabled={busy} onClick={() => remove(f)}>✕</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="k-adm-actions">
        <button className="primary" disabled={busy} onClick={saveAll}>Save all</button>
        <button disabled={busy} onClick={add}>+ Add feature</button>
      </div>
      {node}
    </div>
  );
}

// ─── Changelog ───────────────────────────────────────────────────────────────

function ChangelogTab() {
  const [entries, setEntries] = useState<ChangelogEntry[]>([]);
  const [version, setVersion] = useState('');
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [notes, setNotes] = useState('');
  const { busy, run, node } = useAction();

  const load = useCallback(
    () =>
      run(async () => {
        const sb = await docsClient();
        const res = await sb.from('docs_changelog').select('*').order('released_on', { ascending: false });
        check(res);
        setEntries(res.data as ChangelogEntry[]);
      }),
    [run],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const add = () =>
    run(async () => {
      if (!version.trim()) throw new Error('Version is required.');
      const sb = await docsClient();
      check(await sb.from('docs_changelog').insert({ version: version.trim(), released_on: date, notes_md: notes }));
      setVersion('');
      setNotes('');
      await load();
    }, 'Entry added.');

  const remove = (c: ChangelogEntry) =>
    run(async () => {
      if (!window.confirm(`Delete ${c.version}?`)) return;
      const sb = await docsClient();
      check(await sb.from('docs_changelog').delete().eq('id', c.id));
      await load();
    });

  return (
    <div className="k-adm-panel">
      <h2>Changelog</h2>
      <div className="k-adm-row">
        <label className="k-adm-field">Version<input value={version} onChange={(e) => setVersion(e.target.value)} placeholder="2026.12.20" /></label>
        <label className="k-adm-field">Date<input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
      </div>
      <label className="k-adm-field">Notes (Markdown)<textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={4} /></label>
      <div className="k-adm-actions"><button className="primary" disabled={busy} onClick={add}>Add entry</button></div>
      {node}
      <ul className="k-adm-versions">
        {entries.map((c) => (
          <li key={c.id}>
            <strong>{c.version}</strong>
            <span className="k-adm-hint">{c.released_on}</span>
            <button className="danger" disabled={busy} onClick={() => remove(c)}>Delete</button>
          </li>
        ))}
      </ul>
    </div>
  );
}
