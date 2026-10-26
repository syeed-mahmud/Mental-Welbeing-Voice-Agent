-- Least-privilege client access.
--
-- Clinical records (transcripts, screeners, sessions, notes, formulations,
-- safety plans, appointments) are written only by the backend: the voice
-- agent and the rebuild-formulation Edge Function, both using the service
-- role. The browser only reads its own rows and edits a few profile fields.
--
-- Before this migration, row-level security was the only barrier: anon had
-- SELECT and authenticated had INSERT/UPDATE/DELETE grants on every table,
-- and RLS policies let a signed-in user insert, update or delete their own
-- clinical rows directly (forging transcripts or screener scores, or
-- rewriting the formulation the agent reads into its prompt).

-- 1. Remove every table, sequence and function grant from client roles.
revoke all on all tables    in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke execute on all functions in schema public from public, anon, authenticated;

-- 2. Grant back exactly what the frontend uses (frontend/src/lib/profile.ts).
grant select on public.profiles, public.sessions, public.messages,
               public.session_notes, public.screeners, public.safety_plans
  to authenticated;

-- Profile settings page edits these columns only. id, email, created_at and
-- consent_recording are not client-editable.
grant update (full_name, phone, age, gender, preferred_language, timezone,
              consent_screener_history, consent_family_extraction, voice_preferences)
  on public.profiles to authenticated;

-- Session delete (ownership checked inside the function via auth.uid()).
grant execute on function public.delete_session_cascade(uuid) to authenticated;

-- 3. Drop RLS policies for access the client no longer has, so the policy
--    list matches the grants.
drop policy if exists "sessions: own insert"           on public.sessions;
drop policy if exists "sessions: own update"           on public.sessions;
drop policy if exists "messages: own insert"           on public.messages;
drop policy if exists "screeners: own insert"          on public.screeners;
drop policy if exists "safety_plans: own insert"       on public.safety_plans;
drop policy if exists "safety_plans: own update"       on public.safety_plans;
drop policy if exists "case_formulations: own insert"  on public.case_formulations;
drop policy if exists "case_formulations: own update"  on public.case_formulations;
drop policy if exists "case_formulations: own select"  on public.case_formulations;
drop policy if exists "appointments: own insert"       on public.appointments;
drop policy if exists "appointments: own update"       on public.appointments;
drop policy if exists "appointments: own delete"       on public.appointments;
drop policy if exists "appointments: own select"       on public.appointments;
drop policy if exists "profiles: own insert"           on public.profiles;  -- created by handle_new_user trigger
drop policy if exists "profiles: own delete"           on public.profiles;

-- 4. New objects in public start with no client access. Any future table or
--    function the browser needs must be granted explicitly.
alter default privileges for role postgres in schema public revoke all on tables    from anon, authenticated;
alter default privileges for role postgres in schema public revoke all on sequences from anon, authenticated;
alter default privileges for role postgres in schema public revoke execute on functions from public, anon, authenticated;
