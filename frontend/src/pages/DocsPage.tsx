import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { usePageMeta } from '@/lib/pageMeta';
import {
  bundleToMarkdown,
  downloadText,
  fetchDocsBundle,
  GROUP_LABELS,
  initials,
  orderSections,
  plainText,
  renderMarkdown,
  renderMermaidIn,
  STATUS_LABELS,
  type DocsBundle,
  type DocsSection,
  type Feature,
  type FeatureStatus,
  type GroupKey,
  type LiveStats,
  type TeamMember,
  type ChangelogEntry,
} from '@/lib/docs';
import '@/styles/docs.css';

const AGENT_LABELS: Record<string, string> = {
  therapist: 'Therapist',
  psychologist: 'Psychologist',
  mindfulness: 'Mindfulness coach',
  crisis: 'Crisis specialist',
};

const languageName = (() => {
  try {
    const dn = new Intl.DisplayNames(['en'], { type: 'language' });
    return (code: string) => dn.of(code) ?? code;
  } catch {
    return (code: string) => code;
  }
})();

const fmt = (n: number | null | undefined) => (n == null ? '—' : n.toLocaleString('en-US'));

export default function DocsPage() {
  usePageMeta({ title: 'Docs', robots: 'index' });
  const [bundle, setBundle] = useState<DocsBundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [navOpen, setNavOpen] = useState(false);
  const [active, setActive] = useState<string>('');
  const [copied, setCopied] = useState(false);
  const mainRef = useRef<HTMLElement>(null);

  useEffect(() => {
    let alive = true;
    fetchDocsBundle()
      .then((b) => alive && setBundle(b))
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, []);

  const sections = useMemo(
    () => orderSections(bundle?.sections ?? []).filter((s) => s.is_visible || bundle?.status.is_admin),
    [bundle],
  );

  const q = query.trim().toLowerCase();
  const matches = useMemo(() => {
    if (!q) return null;
    const hit = new Set<string>();
    for (const s of sections) {
      const haystack = `${s.title} ${plainText(s.body_md)}`.toLowerCase();
      if (haystack.includes(q)) hit.add(s.slug);
    }
    if (bundle) {
      if (bundle.team.some((m) => `${m.full_name} ${m.role}`.toLowerCase().includes(q))) hit.add('team');
      if (bundle.features.some((f) => `${f.name} ${f.description} ${f.category}`.toLowerCase().includes(q))) hit.add('features');
    }
    return hit;
  }, [q, sections, bundle]);

  const shown = matches ? sections.filter((s) => matches.has(s.slug)) : sections;

  // Diagrams: render after the markdown is in the DOM.
  useEffect(() => {
    if (mainRef.current && shown.length) void renderMermaidIn(mainRef.current);
  }, [shown]);

  // Scroll-spy for the section nav.
  useEffect(() => {
    if (!mainRef.current) return;
    const obs = new IntersectionObserver(
      (entries) => {
        const top = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (top) setActive(top.target.id);
      },
      { rootMargin: '-15% 0px -70% 0px' },
    );
    mainRef.current.querySelectorAll('section[id]').forEach((el) => obs.observe(el));
    return () => obs.disconnect();
  }, [shown]);

  // Jump to #anchor once content has loaded.
  useEffect(() => {
    if (!bundle || !window.location.hash) return;
    const el = document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
    el?.scrollIntoView();
  }, [bundle]);

  if (error) return <DocsMessage code="Error" title="Docs could not load" body={error} />;
  if (!bundle) return <div className="k-docs-loading">Loading…</div>;
  if (!bundle.status.visible && !bundle.status.is_admin) {
    return (
      <DocsMessage
        title="Not available"
        body="This documentation is not published right now. Please check back during the published window."
      />
    );
  }

  const groups: GroupKey[] = ['pitch', 'tech'];

  const share = async () => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/docs`);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* clipboard blocked: ignore */
    }
  };

  return (
    <div className="k-docs">
      {bundle.status.is_admin && !bundle.status.visible && (
        <div className="k-docs-banner">
          Preview: /docs is hidden from the public right now.{' '}
          <Link to="/docs/admin">Open the admin panel</Link>
        </div>
      )}

      <header className="k-docs-header">
        <Link to="/" className="k-docs-brand">Kensho</Link>
        <span className="k-docs-header-sub">{bundle.status.team_name || 'Docs'}</span>
        <div className="k-docs-tools">
          <input
            type="search"
            className="k-docs-search"
            placeholder="Search docs…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search documentation"
          />
          <button type="button" onClick={share}>{copied ? 'Link copied' : 'Share'}</button>
          <button type="button" onClick={() => downloadText('kensho-docs.md', bundleToMarkdown(bundle))}>Markdown</button>
          <button type="button" onClick={() => window.print()}>PDF</button>
          {bundle.status.is_admin && <Link className="k-docs-admin-link" to="/docs/admin">Admin</Link>}
          <button type="button" className="k-docs-nav-toggle" onClick={() => setNavOpen((v) => !v)} aria-expanded={navOpen}>
            Sections
          </button>
        </div>
      </header>

      <div className="k-docs-layout">
        <nav className={`k-docs-nav ${navOpen ? 'is-open' : ''}`} aria-label="Sections">
          {groups.map((g) => {
            const items = shown.filter((s) => s.group_key === g);
            if (!items.length) return null;
            return (
              <div key={g} className="k-docs-nav-group">
                <div className="k-docs-nav-label">{GROUP_LABELS[g]}</div>
                {items.map((s) => (
                  <a
                    key={s.slug}
                    href={`#${s.slug}`}
                    className={active === s.slug ? 'is-active' : ''}
                    onClick={() => setNavOpen(false)}
                  >
                    {s.title}
                  </a>
                ))}
              </div>
            );
          })}
        </nav>

        <main ref={mainRef} className="k-docs-main">
          {matches && !shown.length && <p className="k-docs-empty">No sections match “{query}”.</p>}
          {groups.map((g) => {
            const items = shown.filter((s) => s.group_key === g);
            if (!items.length) return null;
            return (
              <div key={g} className="k-docs-group">
                <div className="k-docs-group-label">{GROUP_LABELS[g]}</div>
                {items.map((s) => (
                  <SectionView key={s.id} section={s} bundle={bundle} />
                ))}
              </div>
            );
          })}
          <footer className="k-docs-footer">
            Content is live from Kensho's database
            {bundle.stats ? ` · stats generated ${new Date(bundle.stats.generated_at).toLocaleString()}` : ''}
          </footer>
        </main>
      </div>
    </div>
  );
}

function SectionView({ section, bundle }: { section: DocsSection; bundle: DocsBundle }) {
  const html = useMemo(() => renderMarkdown(section.body_md), [section.body_md]);
  return (
    <section id={section.slug} className="k-docs-section">
      <h2>
        <a href={`#${section.slug}`} className="k-docs-anchor" aria-label={`Link to ${section.title}`}>#</a>
        {section.title}
        {!section.is_visible && <span className="k-docs-pill">hidden</span>}
      </h2>
      {section.body_md.trim() && <div className="k-docs-prose" dangerouslySetInnerHTML={{ __html: html }} />}
      {section.kind === 'team' && <TeamGrid team={bundle.team} />}
      {section.kind === 'features' && <FeatureMatrix features={bundle.features} />}
      {section.kind === 'stats' && <StatsPanel stats={bundle.stats} />}
      {section.kind === 'changelog' && <Changelog entries={bundle.changelog} />}
    </section>
  );
}

export function Avatar({ member }: { member: Pick<TeamMember, 'full_name' | 'photo_url'> }) {
  const [broken, setBroken] = useState(false);
  if (member.photo_url && !broken) {
    return <img className="k-docs-avatar" src={member.photo_url} alt={member.full_name} loading="lazy" onError={() => setBroken(true)} />;
  }
  return <div className="k-docs-avatar k-docs-avatar-fallback" aria-hidden>{initials(member.full_name) || '?'}</div>;
}

function TeamGrid({ team }: { team: TeamMember[] }) {
  if (!team.length) return <p className="k-docs-empty">Team members will appear here.</p>;
  return (
    <div className="k-docs-team">
      {team.map((m) => (
        <div key={m.id} className="k-docs-team-card">
          <Avatar member={m} />
          <div className="k-docs-team-name">{m.full_name}</div>
          <div className="k-docs-team-role">{m.role}</div>
          {m.email && <a className="k-docs-team-email" href={`mailto:${m.email}`}>{m.email}</a>}
        </div>
      ))}
    </div>
  );
}

const STATUS_ORDER: FeatureStatus[] = ['live', 'beta', 'upcoming', 'planned'];

function FeatureMatrix({ features }: { features: Feature[] }) {
  if (!features.length) return <p className="k-docs-empty">No features listed yet.</p>;
  const counts = STATUS_ORDER.map((s) => [s, features.filter((f) => f.status === s).length] as const);
  return (
    <>
      <div className="k-docs-status-summary">
        {counts.map(([s, n]) => (
          <span key={s} className={`k-docs-status k-docs-status-${s}`}>{STATUS_LABELS[s]} · {n}</span>
        ))}
      </div>
      <div className="k-docs-table-wrap">
        <table className="k-docs-table">
          <thead>
            <tr><th>Feature</th><th>Category</th><th>Status</th><th>Description</th></tr>
          </thead>
          <tbody>
            {features.map((f) => (
              <tr key={f.id}>
                <td>{f.name}</td>
                <td>{f.category}</td>
                <td><span className={`k-docs-status k-docs-status-${f.status}`}>{STATUS_LABELS[f.status]}</span></td>
                <td>{f.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function BarList({ rows }: { rows: { label: string; value: number }[] }) {
  if (!rows.length) return <p className="k-docs-empty">Not enough data yet (groups under 10 sessions are hidden).</p>;
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <div className="k-docs-bars">
      {rows.map((r) => (
        <div key={r.label} className="k-docs-bar-row">
          <span className="k-docs-bar-label">{r.label}</span>
          <span className="k-docs-bar-track"><span className="k-docs-bar-fill" style={{ width: `${(r.value / max) * 100}%` }} /></span>
          <span className="k-docs-bar-value">{fmt(r.value)}</span>
        </div>
      ))}
    </div>
  );
}

function StatsPanel({ stats }: { stats: LiveStats | null }) {
  if (!stats) return <p className="k-docs-empty">Live stats are unavailable right now.</p>;
  const weeks = stats.sessions_by_week ?? [];
  const maxWeek = Math.max(...weeks.map((w) => w.sessions), 1);
  return (
    <div className="k-docs-stats">
      <div className="k-docs-kpis">
        <Kpi label="Sessions" value={fmt(stats.total_sessions)} />
        <Kpi label="Last 30 days" value={fmt(stats.sessions_30d)} />
        <Kpi label="Minutes of conversation" value={fmt(stats.total_minutes)} />
        <Kpi label="Avg session (min)" value={stats.avg_session_minutes == null ? '—' : String(stats.avg_session_minutes)} />
        <Kpi label="Registered users" value={stats.registered_users == null ? '<10' : `${fmt(stats.registered_users)}+`} />
        <Kpi label="Screeners completed" value={fmt(stats.screeners_completed)} />
      </div>
      {weeks.length > 0 && (
        <div className="k-docs-card">
          <div className="k-docs-card-title">Sessions per week (last 12 weeks)</div>
          <div className="k-docs-weeks" role="img" aria-label="Sessions per week">
            {weeks.map((w) => (
              <span key={w.week} title={`${w.week}: ${w.sessions}`} style={{ height: `${Math.max(4, (w.sessions / maxWeek) * 100)}%` }} />
            ))}
          </div>
        </div>
      )}
      <div className="k-docs-two">
        <div className="k-docs-card">
          <div className="k-docs-card-title">Languages</div>
          <BarList rows={stats.languages.map((l) => ({ label: languageName(l.code), value: l.sessions }))} />
        </div>
        <div className="k-docs-card">
          <div className="k-docs-card-title">Agents used</div>
          <BarList rows={stats.agents.map((a) => ({ label: AGENT_LABELS[a.agent] ?? a.agent, value: a.sessions }))} />
        </div>
      </div>
    </div>
  );
}

function Kpi({ label, value }: { label: string; value: string }) {
  return (
    <div className="k-docs-kpi">
      <div className="k-docs-kpi-value">{value}</div>
      <div className="k-docs-kpi-label">{label}</div>
    </div>
  );
}

function Changelog({ entries }: { entries: ChangelogEntry[] }) {
  if (!entries.length) return <p className="k-docs-empty">No releases yet.</p>;
  return (
    <ol className="k-docs-changelog">
      {entries.map((c) => (
        <li key={c.id}>
          <div className="k-docs-change-head"><strong>{c.version}</strong> <time>{c.released_on}</time></div>
          <div className="k-docs-prose" dangerouslySetInnerHTML={{ __html: renderMarkdown(c.notes_md) }} />
        </li>
      ))}
    </ol>
  );
}

export function DocsMessage({ title, body, code = '403' }: { title: string; body: string; code?: string }) {
  return (
    <div className="k-docs-message">
      <div>
        <div className="k-docs-message-code">{code}</div>
        <h1>{title}</h1>
        <p>{body}</p>
        <Link to="/">Go to the home page</Link>
      </div>
    </div>
  );
}
