"""Shared test helpers."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util


def upcoming_shift_ics(uid: str, summary: str, location: str | None = None) -> str:
    """Return an ICS calendar with one 8-hour shift starting tomorrow.

    The coordinator only keeps events inside a window around "now", so a
    fixed date would make tests that go through it fail once it has passed.
    """
    start = dt_util.utcnow().replace(microsecond=0) + timedelta(days=1)
    end = start + timedelta(hours=8)
    location_line = f"LOCATION:{location}\r\n" if location else ""
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        f"BEGIN:VEVENT\r\nUID:{uid}\r\nDTSTAMP:20260101T000000Z\r\n"
        f"DTSTART:{start:%Y%m%dT%H%M%SZ}\r\nDTEND:{end:%Y%m%dT%H%M%SZ}\r\n"
        f"SUMMARY:{summary}\r\n{location_line}END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
