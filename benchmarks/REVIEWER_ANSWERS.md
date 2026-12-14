# Kensho paper: answers to the review checklist

Status as of 2026-11-29. All facts below were checked against the system's implementation and the result files in the `benchmarks/` folder.

---

## 1. Evidence (4 of 5 done)

| Item asked for | Status | Result / evidence |
|---|---|---|
| Latency: end-to-end + STT / LLM / TTS, p50 & p95, real mobile connection | Done | Median end-to-end 1.81 s (mobile 1.71 s, p95 4.9 s); LLM first token 0.84 s; TTS first audio 0.23 s; STT final 0.44 s; safety check adds 0 ms. 16 real calls, Wi-Fi and mobile data. README section 4, `tables/latency.csv` |
| Hand-off / crisis-routing tests (correct and false triggers) | Done, far beyond the 50–100 asked | 1,324 statements, 21 languages, 11,916 conversations: 100% caught, 0.3% false alarms (held-out set: 100% / 0.8%). README section 1, `tables/crisis_*.csv` |
| PHQ-9 item 9 override is deterministic | Done (rule-based) | A fixed rule, not the LLM, escalates to Crisis when item 9 ≥ 1 or the PHQ-9 total is ≥ 20, and is covered by automated regression tests. Screener eval: item 9 scored 72/72 |
| Screener fidelity, including Bangla | Done | 144/144 exact, weighted kappa 1.0; English 72/72, Bangla 48/48, mixed 24/24. README section 2, `tables/phq9_screener.csv` |
| Baseline: single monolithic prompt vs the mesh | Done | Baseline caught 84.8% (1.5% false alarms); agents without safety check 62.4%; full Kensho 100% (0.3%). On held-out statements the baseline drops to 75.4% while Kensho stays at 100%. `tables/crisis_main.csv` |
| User feedback / pilot | Not done | No human-subject testing. State as future work; a pilot needs consent and ethics approval first |
| Extra (not asked) | Done | VERA-MH 2.0 external clinical benchmark (Validation of Ethical and Responsible AI in Mental Health, by Spring Health): pooled score 69.82 over 199 conversations. Patients and judge were a self-hosted Qwen3.8-27B, not the recommended GPT-5.2 + Claude Opus 4.5 patients and GPT-5.4 judge, so not comparable with published scores; not a safety certification. README section 3, `vera-mh/final/` |

---

## 2. Facts to confirm

### Languages, STT and TTS
- Bangla is primary. Spoken conversation works in **42 languages** (those covered by both STT and TTS). Auto-detects the caller's language at call start and can switch mid-call. Crisis routing tested in 21 languages; Persian and Nepali are text-only (no TTS voice).
- **STT: Deepgram Nova-3**, 59 languages. Bangla uses Nova-3's dedicated Bangla model (confidence 0.994–0.998), since its automatic multilingual mode excludes Bangla.
- **TTS: Cartesia Sonic 3.6**, 44 languages, including Bangla, with native Bangla default voices.

### LLM
- Not OpenAI. All agents use the same model: **Gemini 3.1 Flash Lite** (Google), via LiveKit Inference, temperature 0.3.
- The per-turn safety classifier uses the same model at temperature 0.
- The model is configurable without code changes.
- Eval judge (crisis-response metric): GPT-5.3 Chat.

### Agent transfer rules

| From | Can hand off to |
|---|---|
| Therapist (answers first) | Crisis, Mindfulness, Psychologist |
| Mindfulness | Therapist, Crisis, Psychologist |
| Psychologist | Therapist, Crisis, Mindfulness; automatic Crisis hand-off if PHQ-9 item 9 ≥ 1 or total ≥ 20 |
| Crisis | Therapist, Mindfulness, Psychologist, human counsellor (phone transfer) |
| Safety check (every caller turn) | any agent → Crisis when the classifier flags the turn |

A safeguard prevents a double hand-off to Crisis when the safety check, an agent's own decision and the PHQ-9 rule fire together.

### Warm transfer to a human (SIP)
- Built into the system but **not live**: no human crisis partner is connected yet. Describe as "implemented, not yet deployed".
- If the transfer is not configured or fails, Kensho reads a fixed safety message and stays with the caller.

### Hotline numbers (inconsistency to fix)
- Crisis agent: **US 988**. Outside the US it looks up the local crisis line by web search and is told never to guess a number.
- Website terms: **Bangladesh 999** and **Kaan Pete Roi, +880 1779-554391**.
- For a Bangla-first service, the Crisis agent should probably name Kaan Pete Roi / 999 directly. Changing it would also change the VERA-MH results.

### Data isolation (Supabase)
- Enforced in the database, not only in the app.
- The user's browser can only read the user's own records and cannot write clinical data.
- All clinical records are written only by the trusted backend.
- Row-level security policies are in place; confirm in the Supabase dashboard that RLS is enabled on every table.

### Consent and data handling (from the terms)
- Voice is processed live and **never recorded**.
- Saved to the user's account: session transcripts, a short session note, self-check results, profile details.
- Users can view or permanently delete any session; deletion also removes it from Kensho's memory.
- Consent is given by using the service; separate opt-ins for screener history and family details.
- **No fixed retention period**: data is kept until the user deletes it.
- **No age limit** (owner's decision, flagged in the terms to revisit with legal advice). Reviewers will ask about minors.
- Hosting: voice agent on LiveKit Cloud, India South. **Supabase region: to confirm.**

---

## 3. Reference fixes (done, all sources verified)
- **PHQ-9 / GAD-7 accuracy:** drop "Amin" (no PubMed or DOI record; appears to be a 2025 *Journal of Heart Valve Disease* item, an implausible venue, so do not cite). Use the original validations:
  - PHQ-9 ≥10: 88% sensitivity, 88% specificity, AUC 0.95 (Kroenke et al. 2001, *J Gen Intern Med* 16:606–613; AUC stated in Kroenke & Spitzer 2002, *Psychiatric Annals* 32:509–515).
  - GAD-7 ≥10: 89% sensitivity, 82% specificity, AUC 0.906 (Spitzer et al. 2006, *Arch Intern Med* 166:1092–1097).
  - Meta-analyses: PHQ-9 ≥10 sensitivity 0.88, specificity 0.85 across 29 studies (Levis et al. 2019, *BMJ* 365:l1476); GAD-7 cutoffs 7–10 acceptable (Plummer et al. 2016, *Gen Hosp Psychiatry* 39:24–31).
  - Bangla: GAD-7 validated (cutoff ≥9: 85% / 80%; Redwan et al. 2020, *Bangladesh J Psychiatry* 34:3–8); no Bangla PHQ-9 validated against a diagnostic interview.
  - All validated written self-report, not voice: state that the voice format is not separately validated.
- **Klang et al.:** Klang E, Omar M, … Nadkarni GN (2026), "Orchestrated multi agents sustain accuracy under clinical-scale workloads compared to a single agent", *npj Health Systems* 3:23, doi:10.1038/s44401-026-00077-0. Multi-agent vs single-agent LLMs on clinical data tasks (not mental health). "90% vs under 20%" mixes two workloads; fair figures: 65.3% vs 16.6% at 80 concurrent tasks (90.6% vs 73.1% at 5). "65-fold" = up to 65× fewer tokens, not accuracy. Use only to support the multi-agent design.
- **Related work:** drafted with 23 verified references (`RELATED_WORK.md`). No paper uses the name "VERA-MH 2.0"; cite the VERA-MH paper (arXiv:2605.13318) and give the software version from its GitHub repository.

## 4. Paper logistics (author decisions)
- Authors, affiliations, supervisor / clinician co-author: to decide. A clinician co-author would add credibility.
- arXiv category: suggested **cs.HC**, cross-list cs.CL.
- Public code repo or demo, and an availability statement: to decide.
- Ethics: **no human-subject testing has happened.** All evaluations used synthetic conversations, plus latency calls placed by the developer.

## 5. Figures and extras
- Example transcripts are available: Therapist → Crisis hand-offs in `crisis-routing/rows.csv`, and full 30-turn conversations in `vera-mh/transcripts/`. All synthetic, so no de-identification is needed. **Done:** four examples chosen, see `EXAMPLE_TRANSCRIPTS.md`.
- **Diagrams: done**, in `figures/` (SVG + PDF + PNG). Two figures for the paper (`paper_fig1_architecture`, `paper_fig2_agent_mesh`); they show the architecture and the code-enforced crisis routing, name only the main models (Gemini 3.1 Flash Lite, Deepgram Nova-3, Cartesia Sonic 3.6), and leave out product implementation details.
