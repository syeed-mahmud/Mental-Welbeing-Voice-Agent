-- Initial /docs content, taken from the pitch deck and the repo's docs/ folder.
-- Admins edit everything from /docs/admin afterwards; re-running is safe
-- (existing slugs are left untouched).

insert into public.docs_sections (slug, group_key, kind, title, position, body_md) values

-- ─── A. Pitch deck ───────────────────────────────────────────────────────────
('problem', 'pitch', 'markdown', 'Problem', 10, $md$
Demand for mental health care outruns the human workforce by orders of magnitude.

| | |
|---|---|
| **1B+** | people living with a mental health condition worldwide |
| **$1T** | economic loss every year from untreated illness |
| **91%** | of people living with depression cannot access care |
| **9** | mental health workers per 100,000 people (global median) |

Fewer than 10% of affected people receive care in low-income countries, and in the US almost half of adults with a mental health condition still get no treatment.

*Sources: WHO, World Mental Health Today (2025); Mental Health Atlas 2024; SAMHSA (2025).*
$md$),

('solution', 'pitch', 'markdown', 'Solution', 20, $md$
**Kensho is a multi-agent voice therapist that anyone can call, in the language they speak.**

- Four specialised agents (Therapist, Psychologist, Mindfulness coach, Crisis specialist) that hand the caller to each other mid-conversation.
- Real psychometric screening (PHQ-9, GAD-7) administered by voice.
- Memory that persists across sessions: notes, a running case formulation and past scores.
- A safety layer that checks every turn and routes risk to the crisis specialist.

No app literacy, no typing, no waitlist.
$md$),

('why-now', 'pitch', 'markdown', 'Why now', 30, $md$
- **Voice AI became real-time.** Streaming speech-to-text, LLMs and emotive text-to-speech now reply in under 2 seconds, so a voice call feels like talking to a person.
- **Costs collapsed.** A full session costs cents of STT, LLM and TTS, and falls with every model generation.
- **Local languages are finally supported.** Native Bangla voices and recognition exist today; text chatbots still assume reading and typing fluency.
- **Demand keeps growing** while the clinical workforce does not.
$md$),

('product-demo', 'pitch', 'markdown', 'Product demo', 40, $md$
**Try it:** [kenshovoice.tech](https://www.kenshovoice.tech). Sign up and start a real voice session in the browser.

One call, five things happen:

1. **It knows who called.** The session opens with the caller's language, past scores and recent history.
2. **It listens properly.** Reflective, person-centred dialogue.
3. **It changes hats.** Panic routes to grounding, symptom questions to assessment, risk to crisis.
4. **It measures.** PHQ-9 and GAD-7 by voice, scored and tracked over time.
5. **It hands off to humans.** Books a clinic appointment by voice; warm transfer to a human counsellor once a partner helpline joins.
$md$),

('market', 'pitch', 'markdown', 'Market opportunity', 50, $md$
- **US & Canada:** private clinics and campus counselling centres with month-long waitlists; a private session costs $100–200.
- **Bangladesh and South Asia:** the same product in Bangla, where the alternative is often no care at all; a private session costs $12–25 where a clinician exists.
- **Adjacent:** HealthTech platforms, telecom operators, government and international organisations that need scalable, multilingual front-line support.
$md$),

('business-model', 'pitch', 'markdown', 'Business model', 60, $md$
One core pipeline (voice, clinical agents, screening, memory, escalation), two models:

**B2B: pipeline licensing.** Licensed to mental health providers, clinics, HealthTech and telecom, who run the service under their own brand.

| Licence | Term | Purpose |
|---|---|---|
| Pilot | 3 months | Limited deployment for evaluation |
| Standard | 12 months, renewable | Full deployment after onboarding |
| Partner | 24 months | Preferential pricing for long-term clients who refer and promote Kensho |

**B2C: Kensho app.** Offered directly to the public by monthly subscription, on the same pipeline.
$md$),

('traction', 'pitch', 'markdown', 'Traction', 70, $md$
| | |
|---|---|
| **$24,200+** | in grants and AI credits secured |
| **150+** | active users |
| **80%** | positive user sentiment (16 of 20 testimonials) |

- **Cartesia Startups Grant** ($7,200+): 12 months of service, 88M characters a year.
- **LiveKit Startup Program** ($17,000): LiveKit Cloud and Inference credits, plus one year of the Scale plan.
- **Strategic collaboration** with the North South University Mental Health Support Center.

Live usage numbers are in the [Analytics](#analytics) section.
$md$),

('competition', 'pitch', 'markdown', 'Competition', 80, $md$
| Organisation | Role | What they offer | Kensho's position |
|---|---|---|---|
| Wysa | Direct competitor | Employer wellbeing subscriptions, self-guided exercises | Voice-native interface and specialised clinical agents |
| Headspace | Enterprise competitor | Wellbeing programmes, AI companion, coaching, therapy | A focused, more affordable voice-first product |
| Calm | Adjacent competitor | Meditation, sleep and mindfulness content | Live two-way conversation, not recorded content |
| SAJIDA Foundation (PHWC) | Potential licensee | Assessments, therapy, workshops, counselling | Always-available support between human sessions |
| Bangladesh Psychiatric Care | Potential licensee | Corporate EAPs, assessments, training | A digital conversational layer on existing programmes |
$md$),

('unique-advantage', 'pitch', 'markdown', 'Unique advantage', 90, $md$
- **A mesh, not one prompt.** One prompt cannot be a listener and an assessor at once. Specialised agents with seamless handoffs.
- **Safety in code.** A dedicated classifier checks every turn in parallel with the reply: 100% of crisis statements caught across 21 languages, with 0.3% false alarms. A single prompt with the same model caught 84.8%.
- **Bangla-first voice.** Automatic language detection (no provider detects Bangla on its own) and native Bangla voices.
- **Memory with control.** Personal continuity across calls; the user can delete any session permanently. Calls are never recorded.
$md$),

('go-to-market', 'pitch', 'markdown', 'Go-to-market', 100, $md$
- **Clinic partnerships in two geographies.** Kensho is unlimited-capacity front-line triage; clinics receive pre-screened referrals booked into their calendar by webhook. We expand their reach instead of competing for their hour.
- **Campus counselling** (starting with the North South University Mental Health Support Center).
- **Pilot licences** (3 months) as the entry point for B2B clients.
- **The public app** builds the brand and brings real usage data.
$md$),

('team', 'pitch', 'team', 'Team', 110, $md$
Built between North America and Bangladesh.
$md$),

('vision', 'pitch', 'markdown', 'Vision', 120, $md$
Voice is the first interface that can reach everyone. Mental health is where it matters most first.

The mesh, the memory layer and the safety rails are not specific to therapy. Any care pathway that is spoken, longitudinal and clinically consequential runs on the same architecture.
$md$),

-- ─── B–O. Technical documentation ────────────────────────────────────────────
('product-overview', 'tech', 'markdown', 'Product overview', 10, $md$
**What it does.** A real-time voice session in the browser with an AI support team: a reflective Therapist (entry point), a Psychologist for PHQ-9/GAD-7 screening, a Mindfulness coach for grounding and breathing, and a Crisis specialist with a safety plan.

**Target users.** Adults who need emotional support and would rather talk than type, especially Bangla speakers and people on waitlists. Clinics and providers who need multilingual front-line triage.

**Core use cases.** Talk through a hard day · calm down during panic · track depression/anxiety scores over time · get the local crisis line and a safety plan · find and book a nearby clinic.

*Kensho is not a substitute for licensed clinical care.*
$md$),

('features', 'tech', 'features', 'Feature matrix', 20, $md$
Status of each capability. Live items are running in production today.
$md$),

('architecture', 'tech', 'markdown', 'Architecture', 30, $md$
```mermaid
flowchart LR
  subgraph Browser
    UI[React SPA]
  end
  subgraph Vercel
    TOK[/api/livekit-token/]
  end
  subgraph LiveKit Cloud
    ROOM[(WebRTC room)]
    WRK[Agent worker<br/>voice-support]
  end
  subgraph Supabase
    AUTH[Auth]
    DB[(Postgres + RLS<br/>+ pgvector)]
    EF[Edge function<br/>rebuild-formulation]
  end
  subgraph AI providers
    STT[Deepgram STT]
    LLM[LLMs via LiveKit Inference]
    TTS[Cartesia TTS]
  end
  UI -- sign in --> AUTH
  UI -->|JWT| TOK
  TOK -->|token + dispatch| UI
  UI <-->|audio, transcripts, chat| ROOM
  ROOM <--> WRK
  WRK --> STT & LLM & TTS
  WRK -- service role --> DB
  UI -- RLS-scoped reads --> DB
  UI --> EF --> DB
```

- **Worker:** LiveKit Agents 1.x, one `AgentSession` per call, four agents with summary-based handoffs.
- **Web:** React + Vite on Vercel; the token function verifies the Supabase JWT and dispatches the agent.
- **Data:** Supabase Postgres with row-level security; the worker uses the service role, the browser the anon key.
$md$),

('data-flow', 'tech', 'markdown', 'Data flow', 40, $md$
```mermaid
flowchart LR
  A[Caller speech] --> B[Noise suppression<br/>+ VAD + turn detection]
  B --> C[Deepgram STT<br/>caller's language]
  C --> D{Agent mesh}
  C --> S[Safety classifier<br/>in parallel]
  S -- risk --> X[Crisis agent]
  D --> E[LLM reply]
  E --> F[Cartesia TTS<br/>emotion-aware]
  F --> G[Caller hears reply]
  D --> M[(Memory: messages,<br/>embeddings, notes)]
  M -- next call --> D
```

**Input** audio → **Processing** (noise suppression, VAD, STT, language and emotion detection) → **AI** (agent mesh, safety classifier, retrieval) → **Output** (speech and live transcript) → **Feedback** (session note, case formulation and screener scores feed the next call).
$md$),

('tech-stack', 'tech', 'markdown', 'Technology stack', 50, $md$
| Layer | Technology |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Three.js, GSAP, livekit-client |
| Backend | Python 3.11, LiveKit Agents 1.x; Node (Express / Vercel functions) for the token API |
| Database | Supabase Postgres, row-level security, pgvector, Edge Functions (Deno) |
| AI | Deepgram Nova-3 (STT), Gemini 3.1 Flash Lite (conversation), Gemma 4 31B (safety classifier, notes), text-embedding-3-small (memory), Cartesia Sonic-3.6 (TTS), Silero VAD, LiveKit turn detector, ONNX emotion model |
| Infra | LiveKit Cloud (agents and WebRTC), Vercel, Supabase; optional LiteLLM gateway |
$md$),

('api', 'tech', 'markdown', 'API documentation', 60, $md$
**Exposed**

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/livekit-token` | Supabase JWT (Bearer) | Mints a LiveKit token for a new room and dispatches the `voice-support` agent. 401 without a token, 405 on GET, per-user rate limit. |
| GET | `/api/config` | none | Public runtime config (Supabase URL, anon key, LiveKit URL) |
| RPC | `docs_status`, `docs_live_stats` | anon / user | This page's visibility and aggregate stats |

**Used**

Deepgram (STT), Cartesia (TTS), LiveKit Inference (LLMs, embeddings), Google Maps Platform (Places, Routes, Geocoding, Time Zone), Brave Search, appointment webhook (outbound), optional SIP trunk for warm transfer.

**Auth model.** Supabase Auth issues the user JWT. The token function verifies it (JWKS, HS256 fallback) and grants a LiveKit token for one room. Database reads from the browser are limited by row-level security to the user's own rows.
$md$),

('data-layer', 'tech', 'markdown', 'Data layer', 70, $md$
- **Sources:** the caller's speech and typed chat (WebRTC), browser attributes (language, timezone, optional location), the user's own profile and past sessions, live API lookups (Maps, Brave).
- **Parsing:** streaming STT; strict JSON checks on chat packets (identified sender, 16 KB / 2,000-character caps); LLM structured output for notes and formulations.
- **Storage:** per-user tables (profiles, sessions, messages with pgvector embeddings, session notes, case formulations, screeners, safety plans, appointments) under row-level security.
- **Privacy:** calls are never recorded and no audio is stored. Stored text is sanitised and marked as untrusted before it reaches a prompt. Users can delete any session; deletion cascades and the formulation is rebuilt without it.
$md$),

('ai-layer', 'tech', 'markdown', 'AI layer', 80, $md$
- **Models:** Gemini 3.1 Flash Lite for conversation (temperature 0.3); Gemma 4 31B as a temperature-0 crisis classifier on every turn and for session notes; text-embedding-3-small for memory; Deepgram Nova-3 and Cartesia Sonic-3.6 for speech.
- **RAG:** each message is embedded (1536 dims) into pgvector. The agent decides when to call `recall_episodic_memory`, which runs a per-user similarity search (top 5, similarity ≥ 0.7).
- **Personalisation:** each call opens with the user's profile, active case formulation and recent session notes; voices and language follow the user's preferences.
- **Explainability:** a cascaded pipeline, not speech-to-speech, so every word in and out is a transcript. Screener scores use standard severity bands and are always described as "not a diagnosis". Every session records which agents took part.
$md$),

('roadmap', 'tech', 'markdown', 'Product roadmap', 90, $md$
**Short term**
- Warm transfer to a human counsellor once a partner helpline joins
- Human study with users and clinicians (IRB application in progress)
- B2B pilot licences

**Mid term**
- Telephone (SIP) access for people without data plans
- Clinic dashboard for referrals and booked appointments
- More native voices and regional languages

**Long term**
- Extend the pipeline to other spoken, longitudinal care pathways
$md$),

('performance', 'tech', 'markdown', 'Performance & scalability', 100, $md$
- **Latency:** ~1.8 s median reply in 16 live calls over Wi-Fi and mobile data (caller stops speaking → agent starts). The safety check runs in parallel and adds 0 ms.
- **Optimisations:** streaming STT/LLM/TTS; models preloaded per worker process; STT opened directly in the caller's language; background language and emotion detection off the reply path; batched embeddings; context trimmed to the last 80 messages.
- **Scale:** each call is an independent job on LiveKit Cloud Agents, so capacity scales by adding workers. The web tier is static plus serverless functions.
$md$),

('security', 'tech', 'markdown', 'Security', 110, $md$
- **Auth:** Supabase Auth; LiveKit tokens only after JWT verification; rate-limited token minting.
- **RBAC:** row-level security on every user table. The browser holds only the anon key; the service-role key stays on the server. /docs editing is limited to admins in `docs_admins`.
- **Data protection:** no call recording; transcripts visible only to their owner; one-click permanent deletion; secrets only in environment variables.
- **AI safety:** prompt-injection defences, system-prompt confidentiality (tested), refusal of self-harm method requests, never-invent-a-phone-number rule.
- **Web:** strict Content-Security-Policy, X-Frame-Options DENY, Permissions-Policy limiting microphone and location to the app.
$md$),

('analytics', 'tech', 'stats', 'Analytics', 120, $md$
Live, aggregate usage straight from the production database. No per-user data is shown; any group smaller than 10 sessions is hidden.

**Evaluation KPIs**

| Evaluation | Result |
|---|---|
| Crisis detection (1,324 statements, 21 languages, held-out set) | 100% caught, 0.3% false alarms |
| Idiom trap ("this traffic is killing me" and 623 more) | 0 false alarms |
| Voice depression screening (144 answers, English / Bangla / mixed) | 144 / 144 correct |
| VERA-MH (199 simulated at-risk patients) | 69.82 pooled score (internal run) |
$md$),

('contributors', 'tech', 'markdown', 'Team & contributors', 130, $md$
See the [Team](#team) section.
$md$),

('changelog', 'tech', 'changelog', 'Changelog', 140, $md$
$md$)

on conflict (slug) do nothing;

insert into public.docs_features (name, category, status, description, position)
select * from (values
  ('Real-time voice sessions',      'Core',     'live',     'Browser WebRTC call with live transcript and interruption', 10),
  ('Four-agent mesh',               'Core',     'live',     'Therapist, Psychologist, Mindfulness and Crisis with seamless handoffs', 20),
  ('Per-turn crisis safety check',  'Safety',   'live',     'Parallel classifier routes risk to the Crisis agent', 30),
  ('Safety plan',                   'Safety',   'live',     'Four-part plan built with the caller', 40),
  ('PHQ-9 / GAD-7 by voice',        'Clinical', 'live',     'Validated screeners, scored and tracked over time', 50),
  ('Automatic language detection',  'Language', 'live',     'Detects the spoken language, including Bangla', 60),
  ('Native Bangla voices',          'Language', 'live',     'Per-agent voices, user-selectable', 70),
  ('Emotion-aware voice',           'Voice',    'beta',     'Detects distress and softens tone', 80),
  ('Cross-session memory',          'Memory',   'live',     'Session notes, case formulation, semantic recall', 90),
  ('Nearby help and travel time',   'Tools',    'live',     'Clinics, hospitals, pharmacies and route estimates', 100),
  ('Appointment booking',           'Tools',    'live',     'Books a clinic appointment through a webhook', 110),
  ('Warm transfer to a human',      'Safety',   'upcoming', 'Phone transfer once a partner helpline joins', 120),
  ('Human study (IRB)',             'Research', 'upcoming', 'Study with users and clinicians', 130),
  ('Telephone (SIP) access',        'Access',   'planned',  'Call Kensho from any phone', 140)
) as f(name, category, status, description, position)
where not exists (select 1 from public.docs_features);

insert into public.docs_changelog (version, released_on, notes_md)
select * from (values
  ('2026.12.14', date '2026-12-14', '- Live /docs module with admin-controlled visibility' || chr(10) || '- Optional LiteLLM gateway' || chr(10) || '- Internal developer documentation and benchmark results'),
  ('2026.11.25', date '2026-11-25', '- Per-turn crisis safety classifier' || chr(10) || '- Evaluation scripts: crisis routing, screener mapping, latency, VERA-MH'),
  ('2026.11.09', date '2026-11-09', '- Bangla-first default voices'),
  ('2026.11.04', date '2026-11-04', '- Real session timing and mid-call language re-check'),
  ('2026.11.03', date '2026-11-03', '- Shared conversation rules for all agents'),
  ('2026.10.29', date '2026-10-29', '- Selectable Bangla voices')
) as c(version, released_on, notes_md)
where not exists (select 1 from public.docs_changelog);
