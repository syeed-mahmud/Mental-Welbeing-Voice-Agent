-- Live /docs module: pitch deck + technical documentation + live stats,
-- with admin-controlled visibility and scheduling.
--
-- Visibility is enforced HERE, not in the browser: every public read goes
-- through RLS policies that call docs_is_public(). When /docs is off or outside
-- its window, anon and non-admin users get zero rows, whatever the page does.
--
-- Follows 20261023000000_lock_down_client_access.sql: new objects start with
-- no client access, so every grant below is explicit.

-- ─── Admins ──────────────────────────────────────────────────────────────────
create table if not exists public.docs_admins (
  user_id    uuid primary key references auth.users (id) on delete cascade,
  role       text not null default 'admin' check (role in ('admin', 'super_admin')),
  created_at timestamptz not null default now()
);
alter table public.docs_admins enable row level security;

create or replace function public.is_docs_admin()
returns boolean
language sql stable security definer set search_path = public
as $$
  select exists (select 1 from public.docs_admins where user_id = auth.uid());
$$;

create or replace function public.is_docs_super_admin()
returns boolean
language sql stable security definer set search_path = public
as $$
  select exists (
    select 1 from public.docs_admins where user_id = auth.uid() and role = 'super_admin'
  );
$$;

-- ─── Settings (single row) ───────────────────────────────────────────────────
create table if not exists public.docs_settings (
  id          int primary key default 1 check (id = 1),
  is_enabled  boolean not null default false,       -- ships OFF
  starts_at   timestamptz,                          -- null = no lower bound
  ends_at     timestamptz,                          -- null = no upper bound
  team_name   text,
  updated_at  timestamptz not null default now(),
  updated_by  uuid references auth.users (id) on delete set null,
  constraint docs_settings_window check (starts_at is null or ends_at is null or starts_at < ends_at)
);
insert into public.docs_settings (id) values (1) on conflict (id) do nothing;
alter table public.docs_settings enable row level security;

create or replace function public.docs_is_public()
returns boolean
language sql stable security definer set search_path = public
as $$
  select coalesce((
    select is_enabled
       and (starts_at is null or now() >= starts_at)
       and (ends_at   is null or now() <= ends_at)
    from public.docs_settings where id = 1
  ), false);
$$;

-- What the public page needs to decide what to render. Schedule details are
-- only returned to admins.
create or replace function public.docs_status()
returns jsonb
language sql stable security definer set search_path = public
as $$
  select jsonb_build_object(
    'visible',   public.docs_is_public(),
    'is_admin',  public.is_docs_admin(),
    'team_name', s.team_name,
    'is_enabled', case when public.is_docs_admin() then s.is_enabled end,
    'starts_at',  case when public.is_docs_admin() then s.starts_at end,
    'ends_at',    case when public.is_docs_admin() then s.ends_at end,
    'now', now()
  )
  from public.docs_settings s where s.id = 1;
$$;

-- ─── Content ─────────────────────────────────────────────────────────────────
create table if not exists public.docs_sections (
  id          uuid primary key default gen_random_uuid(),
  slug        text not null unique check (slug ~ '^[a-z0-9-]+$'),
  group_key   text not null check (group_key in ('pitch', 'tech')),
  kind        text not null default 'markdown'
              check (kind in ('markdown', 'team', 'features', 'stats', 'changelog')),
  title       text not null,
  body_md     text not null default '',   -- published
  draft_md    text,                       -- null = no unpublished changes
  draft_title text,
  position    int not null default 0,
  is_visible  boolean not null default true,
  updated_at  timestamptz not null default now(),
  updated_by  uuid references auth.users (id) on delete set null
);
create index if not exists docs_sections_order on public.docs_sections (group_key, position);
alter table public.docs_sections enable row level security;

create table if not exists public.docs_section_versions (
  id           uuid primary key default gen_random_uuid(),
  section_id   uuid not null references public.docs_sections (id) on delete cascade,
  title        text not null,
  body_md      text not null,
  published_at timestamptz not null default now(),
  published_by uuid references auth.users (id) on delete set null
);
create index if not exists docs_section_versions_section on public.docs_section_versions (section_id, published_at desc);
alter table public.docs_section_versions enable row level security;

create table if not exists public.docs_team_members (
  id         uuid primary key default gen_random_uuid(),
  full_name  text not null check (length(full_name) between 1 and 120),
  role       text not null check (length(role) between 1 and 120),
  email      text check (email is null or email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  photo_url  text,
  position   int not null default 0,
  created_at timestamptz not null default now()
);
alter table public.docs_team_members enable row level security;

create table if not exists public.docs_features (
  id          uuid primary key default gen_random_uuid(),
  name        text not null,
  category    text not null default 'Core',
  status      text not null default 'live' check (status in ('live', 'beta', 'upcoming', 'planned')),
  description text not null default '',
  position    int not null default 0,
  updated_at  timestamptz not null default now()
);
alter table public.docs_features enable row level security;

create table if not exists public.docs_changelog (
  id          uuid primary key default gen_random_uuid(),
  version     text not null,
  released_on date not null default current_date,
  notes_md    text not null default '',
  created_at  timestamptz not null default now()
);
alter table public.docs_changelog enable row level security;

-- ─── RLS policies ────────────────────────────────────────────────────────────
-- Public read when /docs is live; admins always (for preview and editing).
create policy "docs_sections: public or admin read" on public.docs_sections
  for select using ((public.docs_is_public() and is_visible) or public.is_docs_admin());
create policy "docs_team: public or admin read" on public.docs_team_members
  for select using (public.docs_is_public() or public.is_docs_admin());
create policy "docs_features: public or admin read" on public.docs_features
  for select using (public.docs_is_public() or public.is_docs_admin());
create policy "docs_changelog: public or admin read" on public.docs_changelog
  for select using (public.docs_is_public() or public.is_docs_admin());

create policy "docs_sections: admin write"  on public.docs_sections      for all using (public.is_docs_admin()) with check (public.is_docs_admin());
create policy "docs_team: admin write"      on public.docs_team_members  for all using (public.is_docs_admin()) with check (public.is_docs_admin());
create policy "docs_features: admin write"  on public.docs_features      for all using (public.is_docs_admin()) with check (public.is_docs_admin());
create policy "docs_changelog: admin write" on public.docs_changelog     for all using (public.is_docs_admin()) with check (public.is_docs_admin());
create policy "docs_versions: admin read"   on public.docs_section_versions for select using (public.is_docs_admin());
create policy "docs_settings: admin read"   on public.docs_settings for select using (public.is_docs_admin());
create policy "docs_settings: admin update" on public.docs_settings for update using (public.is_docs_admin()) with check (public.is_docs_admin());
create policy "docs_admins: admin read"     on public.docs_admins for select using (public.is_docs_admin());
create policy "docs_admins: super admin write" on public.docs_admins for all
  using (public.is_docs_super_admin()) with check (public.is_docs_super_admin());

-- ─── Publish / restore (versioned) ───────────────────────────────────────────
create or replace function public.docs_publish_section(p_section_id uuid)
returns void
language plpgsql security definer set search_path = public
as $$
declare s public.docs_sections;
begin
  if not public.is_docs_admin() then raise exception 'not authorized' using errcode = '42501'; end if;
  select * into s from public.docs_sections where id = p_section_id for update;
  if not found then raise exception 'section not found'; end if;
  update public.docs_sections
     set body_md = coalesce(s.draft_md, s.body_md),
         title = coalesce(s.draft_title, s.title),
         draft_md = null, draft_title = null,
         updated_at = now(), updated_by = auth.uid()
   where id = p_section_id;
  insert into public.docs_section_versions (section_id, title, body_md, published_by)
  values (p_section_id, coalesce(s.draft_title, s.title), coalesce(s.draft_md, s.body_md), auth.uid());
end;
$$;

-- Restore puts an old version into the DRAFT, so it is reviewed before publish.
create or replace function public.docs_restore_version(p_version_id uuid)
returns void
language plpgsql security definer set search_path = public
as $$
declare v public.docs_section_versions;
begin
  if not public.is_docs_admin() then raise exception 'not authorized' using errcode = '42501'; end if;
  select * into v from public.docs_section_versions where id = p_version_id;
  if not found then raise exception 'version not found'; end if;
  update public.docs_sections
     set draft_md = v.body_md, draft_title = v.title, updated_at = now(), updated_by = auth.uid()
   where id = v.section_id;
end;
$$;

-- ─── Live stats (aggregate only) ─────────────────────────────────────────────
-- Mental-health data: never per-user. Small cells can identify people, so any
-- breakdown bucket under 10 sessions is dropped and the user count is rounded
-- down to the nearest 10 (null below 10).
create or replace function public.docs_live_stats()
returns jsonb
language plpgsql stable security definer set search_path = public
as $$
declare result jsonb;
begin
  if not (public.docs_is_public() or public.is_docs_admin()) then
    return null;
  end if;

  select jsonb_build_object(
    'generated_at', now(),
    'total_sessions', (select count(*) from public.sessions where ended_at is not null),
    'sessions_30d',   (select count(*) from public.sessions where ended_at is not null and started_at > now() - interval '30 days'),
    'total_minutes',  (select coalesce(round(sum(duration_seconds) / 60.0), 0) from public.sessions),
    'avg_session_minutes', (select round(avg(duration_seconds) / 60.0, 1) from public.sessions where duration_seconds > 0),
    'registered_users', (select case when count(*) < 10 then null else (count(*) / 10) * 10 end from public.profiles),
    'screeners_completed', (select count(*) from public.screeners where completed),
    'languages', coalesce((
      select jsonb_agg(jsonb_build_object('code', lang, 'sessions', n) order by n desc)
      from (select detected_language as lang, count(*) as n from public.sessions
             where detected_language is not null group by 1 having count(*) >= 10) l
    ), '[]'::jsonb),
    'agents', coalesce((
      select jsonb_agg(jsonb_build_object('agent', agent, 'sessions', n) order by n desc)
      from (select a as agent, count(*) as n from public.sessions, unnest(agents_traversed) a
             group by 1 having count(*) >= 10) g
    ), '[]'::jsonb),
    'sessions_by_week', coalesce((
      select jsonb_agg(jsonb_build_object('week', wk, 'sessions', n) order by wk)
      from (select date_trunc('week', started_at)::date as wk, count(*) as n from public.sessions
             where started_at > now() - interval '12 weeks' group by 1) w
    ), '[]'::jsonb)
  ) into result;
  return result;
end;
$$;

-- ─── Grants ──────────────────────────────────────────────────────────────────
grant select on public.docs_sections, public.docs_team_members, public.docs_features, public.docs_changelog
  to anon, authenticated;
grant insert, update, delete on public.docs_sections, public.docs_team_members, public.docs_features, public.docs_changelog
  to authenticated;
grant select on public.docs_section_versions, public.docs_admins to authenticated;
grant insert, delete on public.docs_admins to authenticated;
grant select, update (is_enabled, starts_at, ends_at, team_name, updated_at, updated_by) on public.docs_settings to authenticated;

grant execute on function public.docs_is_public(), public.docs_status(), public.docs_live_stats() to anon, authenticated;
grant execute on function public.is_docs_admin(), public.is_docs_super_admin(),
                          public.docs_publish_section(uuid), public.docs_restore_version(uuid)
  to authenticated;

-- ─── Team photo storage ──────────────────────────────────────────────────────
-- Public-read bucket (photos are shown on a public page); only admins write.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('docs-team', 'docs-team', true, 1048576, array['image/webp', 'image/jpeg', 'image/png'])
on conflict (id) do nothing;

create policy "docs-team: admin insert" on storage.objects for insert to authenticated
  with check (bucket_id = 'docs-team' and public.is_docs_admin());
create policy "docs-team: admin update" on storage.objects for update to authenticated
  using (bucket_id = 'docs-team' and public.is_docs_admin());
create policy "docs-team: admin delete" on storage.objects for delete to authenticated
  using (bucket_id = 'docs-team' and public.is_docs_admin());

-- ─── Bootstrap ───────────────────────────────────────────────────────────────
-- Make yourself super admin once, after this migration (run in the SQL editor):
--   insert into public.docs_admins (user_id, role)
--   select id, 'super_admin' from auth.users where email = '<your-kensho-login-email>'
--   on conflict (user_id) do update set role = 'super_admin';
