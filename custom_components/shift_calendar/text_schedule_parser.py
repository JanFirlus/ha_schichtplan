"""Tolerant parser for plain-text shift schedule exports.

Some shift-planning apps (e.g. the Android/iOS app "Arbeitsschicht
Kalender") only offer a text/WhatsApp-style share function, not an ICS
export. This parses that plain-text shape into the same `RawEvent`
structure the ICS parser produces, so it can flow through the same
shift-detection/override/coordinator pipeline.

Expected shape, one or more month blocks:

    Oktober 2026

    1 (DON): Urlaub
    2 (FRE): Urlaub
    ...
    31 (SAM): Freizeit

Every day becomes one all-day `RawEvent`. A day entry may pack more
than one thing separated by "/" (e.g. a shift plus an unrelated
appointment: "Vormittag / PA Treffen ab 14.30 Uhr") — each "/"-separated
segment becomes its own all-day `RawEvent` on that day, so a shift and
an appointment on the same day stay distinct events instead of being
merged into one summary. Lines that aren't a month header
("<Monatsname> <Jahr>") or a day entry (app branding, blank lines,
store links, ...) are ignored.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta, tzinfo

from .exceptions import ParsingError
from .ics_parser import RawEvent

_LOGGER = logging.getLogger(__name__)

_MONTHS = {
    "januar": 1,
    "februar": 2,
    "märz": 3,
    "maerz": 3,
    "april": 4,
    "mai": 5,
    "juni": 6,
    "juli": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "dezember": 12,
}

_MONTH_HEADER_RE = re.compile(r"^([A-Za-zÄÖÜäöüß]+)\s+(\d{4})$")
_DAY_LINE_RE = re.compile(r"^(\d{1,2})\.?\s*(?:\([^)]*\))?\s*:\s*(.+)$")


def parse_text_schedule(
    content: bytes | str,
    window_start: datetime,
    window_end: datetime,
    default_tzinfo: tzinfo,
) -> list[RawEvent]:
    """Parse a plain-text shift schedule and return all-day occurrences within the window."""
    text = content.decode("utf-8") if isinstance(content, bytes) else content

    current_year: int | None = None
    current_month: int | None = None
    events: list[RawEvent] = []
    seen: set[str] = set()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        header_match = _MONTH_HEADER_RE.match(line)
        if header_match:
            month = _MONTHS.get(header_match.group(1).lower())
            if month is not None:
                current_month = month
                current_year = int(header_match.group(2))
                continue

        if current_month is None or current_year is None:
            continue

        day_match = _DAY_LINE_RE.match(line)
        if not day_match:
            continue

        summary = day_match.group(2).strip()
        if not summary:
            continue

        try:
            day_date = date(current_year, current_month, int(day_match.group(1)))
        except ValueError:
            _LOGGER.warning(
                "Skipping invalid date '%s' in pasted text schedule", line
            )
            continue

        segments = [segment.strip() for segment in re.split(r"\s*/\s*", summary) if segment.strip()]
        start_dt = datetime.combine(day_date, time.min, tzinfo=default_tzinfo)
        end_dt = start_dt + timedelta(days=1)

        for index, segment in enumerate(segments):
            uid = f"text:{day_date.isoformat()}" if index == 0 else f"text:{day_date.isoformat()}:{index}"
            if uid in seen:
                continue
            seen.add(uid)
            events.append(
                RawEvent(
                    uid=uid,
                    recurrence_id=None,
                    summary=segment,
                    description=None,
                    location=None,
                    start=start_dt,
                    end=end_dt,
                    all_day=True,
                )
            )

    if not events:
        raise ParsingError("No shift entries found in the pasted text")

    events = [e for e in events if e.start < window_end and e.end > window_start]
    events.sort(key=lambda e: e.start)
    return events
