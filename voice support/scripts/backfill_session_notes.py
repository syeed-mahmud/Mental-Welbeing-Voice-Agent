"""One-off backfill: per-session notes for existing sessions, then rebuild
each caller's aggregate case formulation from those notes.

Before this change, case formulations were chained (each version built on
the previous one), so every version carried content from every earlier
session. This script moves existing data to the per-session layout:

  1. For every session that has stored messages and no session_notes row,
     generate a note from that session's transcript alone.
  2. For every caller whose sessions all have notes now, rebuild the
     aggregate from the notes. The guarded write deletes every chained
     version and stores the fresh one.

Callers with any note that failed to generate are skipped in step 2 and
reported, so a transient LLM failure never wipes their formulation. Re-run
the script to retry; it is idempotent.

Usage (from the `voice support` directory):
    .venv/bin/python scripts/backfill_session_notes.py --dry-run
    .venv/bin/python scripts/backfill_session_notes.py
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from config import load_environment  # noqa: E402

load_environment()

import storage  # noqa: E402
from agents import formulation, persistence  # noqa: E402
from storage.supabase import _get_client  # noqa: E402

CONCURRENCY = 4


async def _fetch_all(client, table: str, columns: str) -> list[dict]:
    rows: list[dict] = []
    page = 1000
    start = 0
    while True:
        resp = await client.table(table).select(columns).range(start, start + page - 1).execute()
        batch = resp.data or []
        rows.extend(batch)
        if len(batch) < page:
            return rows
        start += page


async def main(dry_run: bool) -> int:
    if not storage.is_enabled():
        print("storage disabled: set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
        return 1
    if not formulation.is_enabled():
        print("formulation disabled: set FORMULATION_API_KEY")
        return 1
    client = await _get_client()

    sessions = await _fetch_all(client, "sessions", "id,user_id,agents_traversed,started_at")
    noted = {r["session_id"] for r in await _fetch_all(client, "session_notes", "session_id")}
    msg_rows = await _fetch_all(client, "messages", "session_id,role,content,seq,created_at")

    by_session: dict[str, list[dict]] = defaultdict(list)
    for m in msg_rows:
        if m["role"] in ("user", "assistant") and (m.get("content") or "").strip():
            by_session[m["session_id"]].append(m)
    for rows in by_session.values():
        rows.sort(key=lambda m: (m.get("seq") is None, m.get("seq") or 0, m.get("created_at") or ""))

    with_msgs = [s for s in sessions if by_session.get(s["id"])]
    todo = [s for s in with_msgs if s["id"] not in noted]
    users = sorted({s["user_id"] for s in sessions})

    print(f"sessions: {len(sessions)} total, {len(with_msgs)} with messages, "
          f"{len(with_msgs) - len(todo)} already noted, {len(todo)} to generate")
    print(f"callers: {len(users)}")
    if dry_run:
        return 0

    sem = asyncio.Semaphore(CONCURRENCY)
    failed: set[str] = set()

    async def one(s: dict) -> None:
        rows = [{"role": m["role"], "content": m["content"]} for m in by_session[s["id"]]]
        async with sem:
            text, people = await asyncio.gather(
                formulation.generate_session_note(
                    messages=rows, agents_traversed=s.get("agents_traversed") or None
                ),
                formulation.extract_personal_facts(messages=rows, prior_known_people=[]),
            )
        if not text:
            failed.add(s["user_id"])
            print(f"  note FAILED  session={s['id']}")
            return
        note = await storage.insert_session_note(
            user_id=s["user_id"], session_id=s["id"], summary=text, people=people or []
        )
        if note is None:
            failed.add(s["user_id"])
            print(f"  write FAILED session={s['id']}")
            return
        print(f"  noted        session={s['id']} ({len(text)} chars)")

    await asyncio.gather(*(one(s) for s in todo))

    rebuilt = skipped = 0
    for uid in users:
        if uid in failed:
            skipped += 1
            print(f"  skip rebuild user={uid} (a note failed; old formulation kept)")
            continue
        ok = await persistence.rebuild_aggregate(uid)
        rebuilt += int(ok)
        print(f"  rebuild {'ok    ' if ok else 'FAILED'} user={uid}")

    print(f"done: {rebuilt} callers rebuilt, {skipped} skipped because a note failed")
    return 0 if not failed else 2


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    sys.exit(asyncio.run(main(ap.parse_args().dry_run)))
