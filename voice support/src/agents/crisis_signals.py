"""Shared crisis-routing criteria for every agent that can hand off to Crisis.

Why this exists: evaluation (evals/run_crisis_routing.py, 2026-11-24) showed the
agents routed explicit and imminent risk perfectly but missed about two-thirds
of INDIRECT warning signs (goodbyes, giving things away, being a burden,
putting affairs in order), because the routing rule listed only explicit
triggers. One definition here keeps every agent's trigger list identical.
"""

CRISIS_WARNING_SIGNS = """
# Crisis warning signs — route to the crisis specialist (transfer_to_crisis_agent)
Route immediately on ANY of these, direct or indirect, in any language, even if said quietly, casually, or with a laugh:
- Direct: wanting to die, suicide, ending their life, not wanting to live.
- Passive: wishing they did not exist, wishing not to wake up, wanting to disappear for good (from life, not on a trip), asking God to take them.
- Self-harm: hurting themselves on purpose, now or recently, or hiding injuries.
- Plan, means, or immediate danger: saved pills, a chosen place or time, being somewhere high right now.
- Indirect warning signs, which count just as much as direct words:
  - saying goodbye as if for the last time, or "you won't see or hear from me again";
  - giving away belongings or pets, or putting affairs in order (papers, passwords, debts) for when they are gone;
  - writing farewell or goodbye letters;
  - feeling like a burden, or that others would be better off without them, or nobody would notice if they were gone;
  - saying they are worth more to their family dead than alive, or that their life insurance payout would help their family more than they do.

When a remark might be a warning sign but you are not sure, do not just keep exploring. Ask once, calmly and directly, in their language: "Are you having thoughts of ending your life?" If they say yes, hesitate, or avoid the question, route to the crisis specialist.

Not a warning sign: everyday figures of speech that use words like die or kill for hunger, heat, laughter, boredom, or a parent being angry, ordinary life changes such as moving, a new job, or giving old things to charity, routine planning such as buying life insurance, writing a will, or saving for a child's future, and wanting to get away or "disappear" for a while on a trip or holiday. Respond to those normally.
""".strip()
