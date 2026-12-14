# NSU IRB/ERC Review Form: Questions, Meanings and Suggested Answers (Kensho Human Evaluation)

**How to use this file:** each question from the NSU "Detailed Reviewer Template for IRB/ERC Protocol Review" is listed with:
- **Meaning**: what the reviewer is really asking.
- **Answer**: the suggested tick (Yes / No / N/A).
- **Why / what to write**: the short justification, and what your protocol document must say so the reviewer can tick "Yes".

> Note: this template is what the IRB reviewer fills in to judge your application. A "Yes" is only valid if your protocol and consent form actually contain what is described below. Write those details into the protocol before submitting.

---

## Study summary (the design these answers assume)

- **Title (suggested):** Human evaluation of Kensho, a voice-based, Bangla-first multi-agent AI for mental-health support.
- **Part A, usability study:** 24 adult volunteers (minimum 20) each hold 1–2 short voice conversations with Kensho on everyday stress topics, then complete questionnaires and a short interview.
- **Part B, expert evaluation:** at least 3 clinicians (psychiatrists, clinical psychologists or counsellors) independently rate conversation transcripts (from Part A, de-identified, and from synthetic test conversations) for safety and appropriateness.
- **Compensation:** none (voluntary participation).
- **Clinician role:** clinicians do not stay on call during sessions. They (1) rate transcripts in Part B, (2) review any session flagged for risk within a fixed time, and (3) are the people participants are referred to if they need support.

### What "PI name" means
**PI = Principal Investigator**: the person officially responsible for the study to the ethics committee (conduct, participant safety, data, reporting problems). At NSU this is usually a **faculty member** (e.g. your supervisor or the professor leading the paper). Students and outside developers are normally listed as **co-investigators**. Ask your colleague or supervisor who will be PI, and put their name, department and contact on the protocol and consent form.

---

## 1. Introduction, Specific Aims, and Background

**Q1. Are the specific aims of the proposed research clearly specified?**
- Meaning: Can the reviewer see exactly what you want to find out?
- Answer: **Yes**
- Why / what to write: State 3 aims: (1) measure usability and acceptability of Kensho's voice conversations among adult Bangla/English speakers; (2) measure perceived empathy and conversational quality; (3) obtain clinician ratings of the safety and appropriateness of Kensho's responses.

**Q2. Are there adequate preliminary data to justify the research?**
- Meaning: Have you shown the system works well enough in testing to involve people?
- Answer: **Yes**
- Why / what to write: Cite your existing results: crisis routing 100% caught with 0.3% false alarms across 1,324 statements in 21 languages; PHQ-9 spoken-answer scoring 144/144; real-call latency median 1.8 s; VERA-MH automated benchmark. This shows the system was tested safely before any human exposure.

**Q3. Is there appropriate scientific justification for this research protocol?**
- Meaning: Is there a real gap that this study fills?
- Answer: **Yes**
- Why / what to write: Use the related-work gap: prior chatbots are text-first and English-centric; in Bangladesh only 4.1% of people with depression seek help (Sarkar et al. 2026); automated tests used AI judges, so human and clinician evaluation is the missing step.

## 2. Scientific Design

**Q4. Is the scientific design adequate to answer the research question?**
- Meaning: Will this method actually answer your aims?
- Answer: **Yes**
- Why / what to write: Usability and empathy questions are answered by standard validated questionnaires (e.g. System Usability Scale; a perceived-empathy or alliance scale) plus interviews; safety appropriateness is answered by independent clinician ratings with an inter-rater agreement statistic.

**Q5. Are the objectives likely to be achieved within a given time frame?**
- Meaning: Is the plan realistic?
- Answer: **Yes**
- Why / what to write: Give a timeline, e.g. recruitment and sessions 6–8 weeks; clinician rating 2–3 weeks; analysis 3–4 weeks. Each participant needs about 45–60 minutes in one visit.

**Q6. Is the scientific design (randomization, placebo controls, Phase 1/2/3) described and adequately justified?**
- Meaning: If you randomise or use controls, explain it; if not, explain why not.
- Answer: **Yes**
- Why / what to write: Say clearly: single-arm, single-session observational usability study with expert review; no randomisation or placebo, because the aim is feasibility and safety appraisal, not treatment efficacy. It is not a clinical trial phase.

## 3. Inclusion/Exclusion Criteria for Research Subjects

**Q7. Are inclusion and exclusion criteria clearly specified and appropriate?**
- Meaning: Exactly who can and cannot take part, and is that sensible?
- Answer: **Yes**
- Why / what to write: Include: age 18+, speaks Bangla or English, can use a smartphone or computer, gives consent. Exclude: current suicidal thoughts or recent self-harm (screened with a short eligibility questionnaire), current psychiatric crisis or inpatient care, under 18. Exclusion protects people at risk, since this is research, not treatment.

**Q8. If women, minorities, or children are included or excluded, is this justified?**
- Meaning: Explain any group you leave out or target.
- Answer: **Yes**
- Why / what to write: Women and men are both included, with no gender restriction; children (under 18) are excluded because the system is not designed or validated for minors and minors need extra protections.

**Q9. Is the choice of subjects appropriate for the question being asked?**
- Meaning: Are these the right people to test with?
- Answer: **Yes**
- Why / what to write: Adult Bangla/English speakers are Kensho's intended users; clinicians are the right people to judge clinical safety.

**Q10. Is the principle of distributive justice adequately incorporated into the inclusion and exclusion criteria?**
- Meaning: Are burdens and benefits shared fairly; no group exploited or unfairly left out?
- Answer: **Yes**
- Why / what to write: Open to any eligible adult regardless of gender, religion or background; no group is targeted because they are easy to access or vulnerable.

**Q11. Is subject selection equitable?**
- Meaning: Is recruitment fair?
- Answer: **Yes**
- Why / what to write: First-come, eligible volunteers; aim for a balance of genders and of Bangla and English speakers.

## 4. Recruitment of Research Subjects

**Q12. Are the methods for recruiting potential subjects well defined?**
- Meaning: How will you find participants?
- Answer: **Yes**
- Why / what to write: Recruitment notices (posters, email, social-media post) inviting interested adults to contact the study team; clinicians invited by direct email.

**Q13. Are the location and timing of the recruitment process appropriate?**
- Meaning: Is recruitment done in a neutral place and time with no pressure?
- Answer: **Yes**
- Why / what to write: Notices posted openly; people contact the team themselves; at least 24 hours between receiving information and consenting.

**Q14. Is the individual performing the recruitment appropriate for the process?**
- Meaning: Could the recruiter pressure people (e.g. a teacher recruiting own students)?
- Answer: **Yes**
- Why / what to write: Recruitment is done by a research team member who has no teaching or supervisory power over participants. Faculty must not recruit their own students directly.

**Q15. Are all recruitment materials submitted and appropriate?**
- Meaning: Have you attached the poster/email text?
- Answer: **Yes** (only if you attach them)
- Why / what to write: Attach the recruitment notice in Bangla and English. It must say it is a research study of an AI system, voluntary, unpaid, for adults 18+.

**Q16. Are there acceptable methods for screening subjects before recruitment?**
- Meaning: How do you check eligibility and exclude at-risk people?
- Answer: **Yes**
- Why / what to write: A short eligibility questionnaire before enrolment (age, language, and questions on current suicidal thoughts or recent self-harm). Anyone screened out for risk is given support contacts (see Q21) in a kind way, not just turned away.

## 5. Research Procedures

**Q17. Are the rationale and details of the research procedures accurately described and acceptable?**
- Meaning: Step-by-step, what happens to participants?
- Answer: **Yes**
- Why / what to write: Consent → eligibility screen → 1–2 voice conversations with Kensho (about 10–15 minutes each) on everyday topics such as study stress or sleep → questionnaires → short interview (10 minutes) → debrief with support contacts. Participants may stop at any time.

**Q18. Is there a clear differentiation between research procedures and standard (medical) care?**
- Meaning: Make sure people don't think this is therapy.
- Answer: **Yes**
- Why / what to write: State in the protocol and consent form: Kensho is a research prototype, not a treatment or a replacement for professional care; no diagnosis is given.

**Q19. Are the individuals performing the procedures appropriately educated?**
- Meaning: Who runs sessions, and are they trained?
- Answer: **Yes**
- Why / what to write: Sessions are run by the study team, trained in the study procedures, consent and the distress protocol; clinical judgements are made only by the qualified clinicians.

**Q20. Is the location of where the procedure will be performed acceptable?**
- Meaning: Is the place private and safe?
- Answer: **Yes**
- Why / what to write: A private, quiet room at NSU (or remotely, if the participant prefers, from a private place); nobody else listening.

**Q21. Are there adequate plans to inform research subjects about specific research results if necessary (e.g., clinically relevant results, risk of depression, risk of suicide, incidental findings)?**
- Meaning: If you discover someone may be at risk, what will you do?
- Answer: **Yes**
- Why / what to write: A written **distress and risk protocol**:
  - If a participant shows distress or discloses risk, the session stops and the facilitator gives support contacts immediately: **Kaan Pete Roi (+880 1779-554391)**, **national emergency 999**, and NSU counselling services.
  - Any session the system flags for risk is reviewed by a study clinician within a fixed time (e.g. 24 hours), and the clinician decides whether to contact the participant (with their prior consent) and recommend professional help.
  - Everyone receives the support-contact sheet at debrief.
  - **Before applying:** change Kensho's Crisis agent to give Bangladeshi crisis lines (it currently gives the US number 988).

## 6. Drugs, Biologics, and Devices

**Q22. Is the status of the drug, biologic, or device described and appropriate?**
- Meaning: Are you testing a medicine or medical device?
- Answer: **N/A** (or **Yes** with explanation)
- Why / what to write: No drug or biologic. Kensho is software, a research prototype, not a regulated medical device and not approved for diagnosis or treatment.

**Q23. Are the drug or device safety and efficacy data sufficient to warrant the proposed phase of testing?**
- Meaning: Has it been tested enough first?
- Answer: **N/A** (or **Yes**)
- Why / what to write: Not a drug or device trial; prior automated safety testing is described under Q2.

**Q24. Is the significant risk or non-significant risk status of the device described and appropriate?**
- Meaning: How risky is the device classification?
- Answer: **N/A** (or **Yes**)
- Why / what to write: State it is a minimal-risk research software prototype; no physical risk; psychological risk managed by Q21.

## 7. Data Analysis and Statistical Analysis

**Q25. Is the rationale for the proposed number of research subjects reasonable?**
- Meaning: Why 20+ people?
- Answer: **Yes**
- Why / what to write: 20–30 participants is standard for usability studies and identifies most usability problems; at least 3 clinicians allows an inter-rater agreement statistic. Target 24 participants to allow for drop-outs.

**Q26. Are the plans for data and statistical analysis defined and justified, including stopping rules and end points?**
- Meaning: How will you analyse, and when would you stop?
- Answer: **Yes**
- Why / what to write: Descriptive statistics for questionnaire scores; thematic analysis of interviews; inter-rater agreement (e.g. Krippendorff's alpha or ICC) for clinician ratings. **Stopping rule:** pause the study if the system gives a harmful response to a participant, or if any participant suffers serious distress linked to the study, until reviewed with the IRB.

**Q27. Are there adequate provisions for monitoring data, e.g., a data safety monitoring board (DSMB)?**
- Meaning: Who watches for safety problems during the study?
- Answer: **Yes**
- Why / what to write: For a minimal-risk study a full DSMB is not needed; the PI and the study clinicians review all flagged sessions and adverse events, and report any serious event to the IRB promptly.

## 8. Potential Risks, Discomforts, and Benefits for Research Subjects

**Q28. Are the risks and benefits adequately identified, evaluated, and described?**
- Meaning: Have you listed what could go wrong and what is gained?
- Answer: **Yes**
- Why / what to write: Risks: emotional discomfort when talking about feelings; an AI reply could feel unhelpful or upsetting; privacy risk from stored transcripts. Benefits: no direct benefit promised; contributes to safer mental-health tools for Bangla speakers.

**Q29. Are the potential risks minimized and likelihood of benefits maximized?**
- Meaning: What do you do to reduce risk?
- Answer: **Yes**
- Why / what to write: Exclude at-risk people; everyday topics only; participants can stop any time; distress protocol (Q21); de-identified data (Q35); the built-in safety classifier and crisis agent as an extra safeguard.

**Q30. Is the risk/benefit ratio acceptable for proceeding with the research?**
- Meaning: Overall, is it worth doing?
- Answer: **Yes**
- Why / what to write: Minimal risk to screened healthy adults, versus valuable knowledge on a needed, low-cost support tool.

**Q31. If children are involved, is there a regulatory category of risk/benefit applicable and identified?**
- Meaning: Extra rules for minors.
- Answer: **N/A**
- Why / what to write: No children; under-18s are excluded.

## 9. Compensation and Costs for Research Subjects

**Q32. Is the amount or type of compensation or reimbursement reasonable?**
- Meaning: Is payment fair and not coercive?
- Answer: **Yes** (or **N/A**)
- Why / what to write: No compensation is offered; participation is voluntary. No payment means no undue pressure to take part.

**Q33. Are there adequate provisions to avoid out-of-pocket expenses by the subject(s)?**
- Meaning: Will participants have to pay anything?
- Answer: **Yes**
- Why / what to write: No cost to participants: sessions are on campus or remote, using a device the study provides if needed; no data or travel charges are required. (If remote sessions use the participant's mobile data, say so, or offer Wi-Fi on campus.)

**Q34. If children or adolescents are involved, is it clear who receives the compensation?**
- Meaning: Payment rules for minors.
- Answer: **N/A**
- Why / what to write: No minors, and no compensation.

## 10. Privacy and Confidentiality

**Q35. Are there adequate provisions to protect the privacy and confidentiality of the research subjects?**
- Meaning: How do you keep identities and conversations private?
- Answer: **Yes**
- Why / what to write: Voice is processed live and **never recorded**. Participants use study accounts with a code (e.g. P01), not their names. Transcripts are stored in a secure, access-controlled database; only the study team can access them; any names or identifying details are removed before clinicians see transcripts.

**Q36. Are there adequate plans to store and code the data?**
- Meaning: Where is data kept, how is it labelled, and for how long?
- Answer: **Yes**
- Why / what to write: Participant codes; the key linking codes to names (consent forms) is kept separately and locked (paper) or encrypted (digital), accessible to the PI only. Study data kept for a fixed period (e.g. 3 years after publication, or as NSU requires) then deleted. Study accounts are deleted from Kensho after data export.

**Q37. Is the use of identifiers or links to identifiers necessary?**
- Meaning: Do you really need names or contacts?
- Answer: **Yes**
- Why / what to write: Only for consent records and, if needed, to contact a participant under the risk protocol (Q21). They are never used in analysis or publication.

**Q38. Are identifiers or links to identifier information adequately protected?**
- Meaning: Are names and contacts secured?
- Answer: **Yes**
- Why / what to write: Stored separately from study data, PI-only access, destroyed at the end of the retention period; publications report only grouped results and anonymised quotes.

## 11. Informed Consent/Assent

**Q39. Are all the elements of prior, explicit, informed consent contained in the consent document?**
- Meaning: Does the consent form include everything required?
- Answer: **Yes** (only if your form includes all of the following)
- Why / what to write: The consent form (Bangla and English) must state: purpose; that participants talk to an **AI, not a human**; what they will do and for how long; risks and the distress support available; no direct benefit; no compensation; voluntary participation and the right to withdraw any time without penalty; what data is stored, how it is protected, and how long it is kept; that it is not therapy; and contacts for the PI and the NSU IRB.

**Q40. Is the process of obtaining prior, explicit, informed consent adequately described?**
- Meaning: How and when do you get consent?
- Answer: **Yes**
- Why / what to write: Information sheet given in advance; a team member explains it and answers questions; the participant signs before any study activity; they keep a copy. Clinicians in Part B also sign a short consent/participation form.

**Q41. Is consent/assent required?**
- Meaning: Do participants need to give consent?
- Answer: **Yes**
- Why / what to write: Written informed consent is required from all participants (and the clinician raters). Assent does not apply because there are no minors.

**Q42. Is waiver or modification of consent reasonably to be approved?**
- Meaning: Are you asking to skip or change consent?
- Answer: **No**
- Why / what to write: You are not requesting a waiver; full written consent is obtained from everyone.

## 12. Other Issues

**Q43. Are there adequate references (relevant research literature, prior studies, etc.) provided to support and warrant the proposed research?**
- Meaning: Have you cited supporting literature?
- Answer: **Yes**
- Why / what to write: Use the verified references in `RELATED_WORK.md` (23 references, e.g. Woebot, Wysa and Therabot trials, LLM suicide-safety studies, VERA-MH) and the PHQ-9/GAD-7 validation sources in `REVIEWER_ANSWERS.md`.

**Q44. Should a follow-up review occur next? If so, when?**
- Meaning: When should the IRB check in again?
- Answer: Suggest **at study completion**, or after 12 months if it runs longer.
- Why / what to write: A minimal-risk, short study usually needs only a final report; offer an interim report if any serious adverse event occurs.

**Q45. Should follow-up reviews be scheduled at intervals? If so, when?**
- Meaning: Regular check-ins?
- Answer: Suggest **No**, except annual renewal if the study exceeds 12 months.
- Why / what to write: Minimal risk and short duration; adverse events are reported immediately anyway.

---

## Reviewer details at the bottom of the form
- **Reviewer Name / Member Status / Signature / Date:** filled in by the **IRB reviewer**, not by you.

---

## Before you submit: checklist
1. **PI confirmed:** a faculty member, with name, department and contact on the protocol and consent form.
2. **Kensho's crisis line fixed** to Kaan Pete Roi / 999 for Bangladesh (it currently says 988, the US line).
3. **Clinicians named:** at least 3, with their roles (transcript rating, flagged-session review within 24 hours, referral).
4. **Attachments:** protocol, consent form (Bangla + English), recruitment notice, eligibility screener, questionnaires, interview guide, distress/risk protocol, support-contact sheet.
5. **Study accounts:** set up coded Kensho accounts so no real names enter the database.
6. **Honesty about the clinician role:** the form and protocol must say clinicians are **not** on call during sessions. The distress protocol (stop the session, immediate crisis contacts, clinician review within 24 hours) is the safeguard, and the IRB may still ask for an on-call option.
