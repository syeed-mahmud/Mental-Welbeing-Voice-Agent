"""Real timing in the returning-caller context.

From a 2026-11-03 call: the last call had ended an hour earlier, but the agent
got only raw UTC timestamps and no current time, and said "over the last few
days". The date maths is now done in code; these pin what the agent is told.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agents.hydration import _ago, _format_sessions_summary, _when  # noqa: E402

NOW = datetime(2026, 11, 3, 14, 29, tzinfo=timezone.utc)  # 8:29 PM in Dhaka


def _s(started, ended, concern="financial windfall"):
    return SimpleNamespace(
        started_at=started, ended_at=ended, agents_traversed=["therapist"], top_concern=concern
    )


@pytest.mark.parametrize(
    "then, expected",
    [
        (datetime(2026, 11, 3, 14, 28, tzinfo=timezone.utc), "just now"),
        (datetime(2026, 11, 3, 14, 4, tzinfo=timezone.utc), "25 minutes ago"),
        (datetime(2026, 11, 3, 13, 29, tzinfo=timezone.utc), "about 1 hour ago"),
        (datetime(2026, 11, 3, 9, 29, tzinfo=timezone.utc), "about 5 hours ago"),
        (datetime(2026, 11, 2, 10, 0, tzinfo=timezone.utc), "1 day ago"),
        (datetime(2026, 10, 30, 10, 0, tzinfo=timezone.utc), "4 days ago"),
        (datetime(2026, 10, 13, 10, 0, tzinfo=timezone.utc), "3 weeks ago"),
        (datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc), "about 5 months ago"),
    ],
)
def test_ago(then, expected):
    assert _ago(then, NOW) == expected


def test_when_uses_today_and_yesterday():
    assert _when(datetime(2026, 11, 3, 13, 25, tzinfo=timezone.utc), NOW) == "today, 1:25 PM"
    assert _when(datetime(2026, 11, 2, 13, 25, tzinfo=timezone.utc), NOW) == "yesterday, 1:25 PM"
    assert _when(datetime(2026, 10, 27, 13, 25, tzinfo=timezone.utc), NOW) == "Tue 27 Oct, 1:25 PM"


def test_summary_states_now_and_last_call_gap_in_caller_timezone():
    out = _format_sessions_summary(
        [_s("2026-11-03T13:25:04.474952+00:00", "2026-11-03T13:29:23.131267+00:00")],
        now=NOW,
        tz_name="Asia/Dhaka",
    )
    assert "Right now it is Tuesday 3 November 2026, 8:29 PM (Asia/Dhaka)" in out
    assert "Their last call ended 59 minutes ago (today, 7:29 PM)" in out
    assert "today, 7:25 PM (about 1 hour ago): therapist; financial windfall" in out
    assert "never guess" in out


def test_summary_local_day_boundary():
    # 19:00 UTC on 2 Nov is 1:00 AM on 3 Nov in Dhaka: "today" locally.
    out = _format_sessions_summary(
        [_s("2026-11-02T19:00:00+00:00", "2026-11-02T19:10:00+00:00")],
        now=NOW,
        tz_name="Asia/Dhaka",
    )
    assert "today, 1:00 AM" in out


def test_summary_without_timezone_falls_back_to_utc_and_says_so():
    out = _format_sessions_summary(
        [_s("2026-11-03T13:25:04+00:00", "2026-11-03T13:29:23+00:00")], now=NOW
    )
    assert "(UTC — caller timezone unknown)" in out
    assert "about 1 hour ago" in out


def test_summary_survives_bad_timestamps_and_timezones():
    out = _format_sessions_summary(
        [_s("not a date", None)], now=NOW, tz_name="Mars/Olympus"
    )
    assert "unknown time" in out


def test_empty_sessions_is_none():
    assert _format_sessions_summary([], now=NOW) is None
