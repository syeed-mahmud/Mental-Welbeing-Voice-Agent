"""End-of-session persistence: flush in-memory userdata + chat history to Supabase.

Called from src/agent.py::_on_session_end after the voice pipeline has closed
and `session.history` is finalized. Anonymous calls (no session_id) are a
no-op. All storage failures are logged but never raised — the session is
already over and there's nothing the agent can do.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

# Alias so call sites read clearly
_asyncio_gather = asyncio.gather

if TYPE_CHECKING:
    from livekit.agents import ChatContext

    from config import SessionUserData

import embedding
import storage

from . import formulation
from .voice_tags import strip_emotion_tag

logger = logging.getLogger("voice-support.persistence")


def flatten_chat_history(
    chat_ctx: "ChatContext",
    *,
    session_id: str,
    user_id: str,
) -> list[dict[str, Any]]:
    """Convert a ChatContext into rows ready for the messages table.

    Keeps only user and assistant ChatMessage items with non-empty text.
    Drops:
      - system / developer messages (the seeded case-formulation context)
      - function calls and their outputs
      - agent_handoff / agent_config_update events
      - empty messages

    The agent_name column is left null — message-level agent attribution is
    a Phase 3 concern (the session row already carries `agents_traversed`
    for the journey-level view)."""
    rows: list[dict[str, Any]] = []
    for item in chat_ctx.items:
        if getattr(item, "type", None) != "message":
            continue
        role = getattr(item, "role", None)
        if role not in ("user", "assistant"):
            continue
        text = item.text_content
        if not text or not text.strip():
            continue
        # Drop the leading voice-emotion tag so it never reaches the messages
        # table, the case-formulation writer, or episodic recall.
        if role == "assistant":
            text = strip_emotion_tag(text)
            if not text.strip():
                continue
        rows.append(
            {
                "session_id": session_id,
                "user_id": user_id,
                "role": role,
                "content": text,
            }
        )
    return rows


def _safety_plan_has_content(plan: Any) -> bool:
    return bool(
        getattr(plan, "warning_signs", None)
        or getattr(plan, "coping_strategies", None)
        or getattr(plan, "people_to_contact", None)
        or getattr(plan, "means_to_remove", None)
    )


async def persist_session_end(
    *,
    userdata: "SessionUserData",
    chat_ctx: "ChatContext | None",
    duration_seconds: int | None,
    end_reason: str | None = None,
) -> None:
    """Flush everything we accumulated during a call into Supabase.

    Anonymous calls (no userdata.session_id) are a no-op. Each storage call
    handles its own errors and returns None on failure; the outer try is a
    final safety net so the on_session_end callback can never raise."""
    if not userdata.session_id or not userdata.user_id:
        logger.info(
            "skip persistence — no session_id or user_id (anonymous or storage disabled)"
        )
        return

    async def _audit(action: str, table: str, record_id: str | None = None, **meta: Any) -> None:
        """Append a forensic audit row for a PHI write. Best-effort —
        storage.audit never raises."""
        await storage.audit(
            action=action,
            user_id=userdata.user_id,
            actor_id=userdata.user_id,
            table_name=table,
            record_id=record_id,
            purpose="end-of-session persistence",
            metadata={
                "actor": "voice-agent",
                "session_id": userdata.session_id,
                **meta,
            },
        )

    rows: list[dict[str, Any]] = []
    try:
        # ---- messages -----------------------------------------------------
        if chat_ctx is not None:
            rows = flatten_chat_history(
                chat_ctx,
                session_id=userdata.session_id,
                user_id=userdata.user_id,
            )
            if rows:
                inserted = await storage.insert_messages(rows)
                logger.info(
                    "persisted messages",
                    extra={
                        "session_id": userdata.session_id,
                        "inserted": len(inserted),
                        "attempted": len(rows),
                    },
                )
                if inserted:
                    await _audit(
                        "messages.persisted", "messages", count=len(inserted)
                    )

                # Embed and backfill the vector column. If embedding is
                # disabled or fails, the rows stay unembedded — a future
                # backfill job can pick them up.
                if inserted and embedding.is_enabled():
                    vectors = await embedding.embed_texts(
                        [m.content for m in inserted]
                    )
                    if vectors is not None:
                        updated = await storage.update_message_embeddings(
                            list(zip([m.id for m in inserted], vectors))
                        )
                        logger.info(
                            "embedded messages",
                            extra={
                                "session_id": userdata.session_id,
                                "updated": updated,
                                "attempted": len(inserted),
                            },
                        )

        # ---- screeners ---------------------------------------------------
        phq9 = userdata.phq9_result
        if phq9 is not None and getattr(phq9, "responses", None):
            await storage.insert_screener(
                user_id=userdata.user_id,
                session_id=userdata.session_id,
                screener_type="phq9",
                responses={str(k): v for k, v in phq9.responses.items()},
                total_score=phq9.total if phq9.completed else None,
                severity=phq9.severity if phq9.completed else None,
                suicidal_ideation=getattr(phq9, "suicidal_ideation", None),
                completed=phq9.completed,
            )
            await _audit("screener.persisted", "screeners", screener_type="phq9")

        gad7 = userdata.gad7_result
        if gad7 is not None and getattr(gad7, "responses", None):
            await storage.insert_screener(
                user_id=userdata.user_id,
                session_id=userdata.session_id,
                screener_type="gad7",
                responses={str(k): v for k, v in gad7.responses.items()},
                total_score=gad7.total if gad7.completed else None,
                severity=gad7.severity if gad7.completed else None,
                completed=gad7.completed,
            )
            await _audit("screener.persisted", "screeners", screener_type="gad7")

        # ---- safety plan -------------------------------------------------
        plan = userdata.safety_plan
        if plan is not None and _safety_plan_has_content(plan):
            await storage.insert_safety_plan(
                user_id=userdata.user_id,
                session_id=userdata.session_id,
                warning_signs=list(plan.warning_signs),
                coping_strategies=list(plan.coping_strategies),
                people_to_contact=list(plan.people_to_contact),
                means_to_remove=list(plan.means_to_remove),
            )
            await _audit("safety_plan.persisted", "safety_plans")

        # ---- case formulation -------------------------------------------
        # Only attempt when there were real exchanges this session and the
        # extraction provider is configured.
        if rows and formulation.is_enabled():
            new_text, new_known_people = await _asyncio_gather(
                formulation.generate_case_formulation(
                    prior_formulation=userdata.case_formulation,
                    messages=rows,
                    phq9=userdata.phq9_result,
                    gad7=userdata.gad7_result,
                    agents_traversed=userdata.agents_traversed,
                ),
                formulation.extract_personal_facts(
                    messages=rows,
                    prior_known_people=userdata.known_people or [],
                ),
            )
            if new_text:
                await storage.insert_formulation(
                    user_id=userdata.user_id,
                    session_id=userdata.session_id,
                    text=new_text,
                    known_people=new_known_people or [],
                )
                await _audit("case_formulation.persisted", "case_formulations")
                logger.info(
                    "case formulation updated",
                    extra={
                        "session_id": userdata.session_id,
                        "user_id": userdata.user_id,
                        "chars": len(new_text),
                    },
                )

        # ---- top_concern (session title) ----------------------------------
        # Generate a short human-readable label for the profile page when the
        # agent didn't set one explicitly during the call.
        top_concern = userdata.top_concern
        if not top_concern:
            top_concern = await formulation.generate_top_concern(
                messages=rows,
                agents_traversed=userdata.agents_traversed,
                phq9=userdata.phq9_result,
                gad7=userdata.gad7_result,
            )
            if top_concern:
                # Log the fact, not the label — top_concern is clinically
                # descriptive content.
                logger.info(
                    "top_concern generated",
                    extra={
                        "session_id": userdata.session_id,
                        "chars": len(top_concern),
                    },
                )

        # ---- finalize the session row ------------------------------------
        await storage.finalize_session(
            userdata.session_id,
            duration_seconds=duration_seconds,
            agents_traversed=userdata.agents_traversed or None,
            detected_language=userdata.detected_language,
            end_reason=end_reason,
            mood_score=userdata.mood_score,
            top_concern=top_concern,
            preferred_provider=userdata.preferred_provider,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("persist_session_end failed: %s", exc, exc_info=True)
