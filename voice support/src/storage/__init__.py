"""Supabase-backed persistence for the voice agent.

Phase 2a: typed CRUD wrappers. The agent's runtime code in src/agent.py and
src/agents/ uses these functions instead of touching supabase-py directly.

Phase 2b (next) wires these into agent.py's session lifecycle hooks.
"""

from .supabase import (
    audit,
    create_session,
    finalize_session,
    get_active_formulation,
    get_active_safety_plan,
    get_profile,
    insert_appointment,
    insert_formulation,
    set_formulation_if_current,
    insert_session_note,
    list_session_notes,
    insert_messages,
    insert_safety_plan,
    insert_screener,
    is_enabled,
    latest_screener,
    match_messages,
    recent_session_summaries,
    screener_history,
    update_message_embeddings,
    upsert_profile_fields,
)
from .types import (
    Appointment,
    CaseFormulation,
    Message,
    Profile,
    SafetyPlan,
    Screener,
    Session,
    SessionNote,
)

__all__ = [
    # types
    "Appointment",
    "CaseFormulation",
    "SessionNote",
    "Message",
    "Profile",
    "SafetyPlan",
    "Screener",
    "Session",
    # functions
    "audit",
    "create_session",
    "finalize_session",
    "get_active_formulation",
    "get_active_safety_plan",
    "get_profile",
    "insert_appointment",
    "insert_formulation",
    "set_formulation_if_current",
    "insert_session_note",
    "list_session_notes",
    "insert_messages",
    "insert_safety_plan",
    "insert_screener",
    "is_enabled",
    "latest_screener",
    "match_messages",
    "recent_session_summaries",
    "screener_history",
    "update_message_embeddings",
    "upsert_profile_fields",
]
