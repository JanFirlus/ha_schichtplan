"""Tolerant ICS/iCalendar parsing.

Parsing and recurrence expansion (RRULE/EXDATE/RECURRENCE-ID, VTIMEZONE,
UTC and floating times, DST) is delegated to the well-established
`icalendar` and `recurring_ical_events` libraries rather than hand-rolled,
so that quirky real-world ICS exports are handled correctly.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any

import icalendar
import recurring_ical_events

from .exceptions import ParsingError

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class RawEvent:
    """A single, timezone-aware occurrence extracted from an ICS source."""

    uid: str
    recurrence_id: str | None
    summary: str
    description: str | None
    location: str | None
    start: datetime
    end: datetime
    all_day: bool


def parse_ics(
    content: bytes,
    window_start: datetime,
    window_end: datetime,
    default_tzinfo: tzinfo,
) -> list[RawEvent]:
    """Parse ICS content and expand recurring events within a time window.

    `default_tzinfo` is used only for "floating" (timezone-less) date/time
    values, which RFC 5545 defines as local time in an unspecified zone.
    """
    text = _normalize_line_endings(content)

    try:
        calendar = icalendar.Calendar.from_ical(text)
    except Exception as err:  # icalendar raises different exception types
        raise ParsingError(f"Could not parse ICS content: {err}") from err

    try:
        occurrences = recurring_ical_events.of(
            calendar, keep_recurrence_attributes=True
        ).between(window_start, window_end)
    except Exception as err:
        raise ParsingError(f"Could not expand recurring events: {err}") from err

    events: list[RawEvent] = []
    seen: set[tuple[str, str]] = set()
    for component in occurrences:
        try:
            raw_event = _component_to_raw_event(component, default_tzinfo)
        except Exception as err:  # tolerate a single malformed VEVENT
            _LOGGER.warning("Skipping unparsable calendar event: %s", err)
            continue
        if raw_event is None:
            continue
        dedupe_key = (raw_event.uid, raw_event.recurrence_id or "")
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        events.append(raw_event)

    events.sort(key=lambda e: e.start)
    return events


def _normalize_line_endings(content: bytes) -> bytes:
    if isinstance(content, str):
        content = content.encode("utf-8")
    # icalendar handles line folding and CHARSET decoding itself; we only
    # normalise stray line endings some exporters emit inconsistently.
    return content.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def _component_to_raw_event(component: Any, default_tzinfo: tzinfo) -> RawEvent | None:
    uid = str(component.get("UID", "")).strip()
    if not uid:
        return None

    summary = str(component.get("SUMMARY", "")).strip()
    description_prop = component.get("DESCRIPTION")
    description = str(description_prop).strip() if description_prop is not None else None
    location_prop = component.get("LOCATION")
    location = str(location_prop).strip() if location_prop is not None else None

    dtstart_prop = component.get("DTSTART")
    if dtstart_prop is None:
        return None
    start_value = dtstart_prop.dt
    all_day = isinstance(start_value, date) and not isinstance(start_value, datetime)

    dtend_prop = component.get("DTEND")
    if dtend_prop is not None:
        end_value = dtend_prop.dt
    else:
        duration_prop = component.get("DURATION")
        if duration_prop is not None:
            end_value = start_value + duration_prop.dt
        elif all_day:
            end_value = start_value + timedelta(days=1)
        else:
            # RFC 5545: no DTEND/DURATION means a zero-length event.
            end_value = start_value

    start_dt = _to_aware_datetime(start_value, default_tzinfo)
    end_dt = _to_aware_datetime(end_value, default_tzinfo)
    if end_dt < start_dt:
        end_dt = start_dt

    recurrence_id_prop = component.get("RECURRENCE-ID")
    recurrence_id = (
        _to_aware_datetime(recurrence_id_prop.dt, default_tzinfo).isoformat()
        if recurrence_id_prop is not None
        else None
    )

    return RawEvent(
        uid=uid,
        recurrence_id=recurrence_id,
        summary=summary,
        description=description,
        location=location,
        start=start_dt,
        end=end_dt,
        all_day=all_day,
    )


def _to_aware_datetime(value: Any, default_tzinfo: tzinfo) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=default_tzinfo)
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=default_tzinfo)
    raise ParsingError(f"Unsupported date/time value: {value!r}")
