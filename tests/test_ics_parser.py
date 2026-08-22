"""Tests for the tolerant ICS parser (no Home Assistant runtime required)."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from custom_components.shift_calendar.exceptions import ParsingError
from custom_components.shift_calendar.ics_parser import parse_ics

BERLIN = ZoneInfo("Europe/Berlin")
WINDOW_START = datetime(2020, 1, 1, tzinfo=timezone.utc)
WINDOW_END = datetime(2030, 1, 1, tzinfo=timezone.utc)


def _cal(body: str) -> bytes:
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n" + body + "END:VCALENDAR\r\n"
    ).encode("utf-8")


def test_normal_timed_event():
    ics = _cal(
        "BEGIN:VEVENT\r\n"
        "UID:e1@example.com\r\n"
        "DTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000Z\r\n"
        "DTEND:20260824T140000Z\r\n"
        "SUMMARY:Fruehschicht\r\n"
        "LOCATION:Werk 1\r\n"
        "END:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 1
    event = events[0]
    assert event.uid == "e1@example.com"
    assert event.summary == "Fruehschicht"
    assert event.location == "Werk 1"
    assert not event.all_day
    assert event.start == datetime(2026, 8, 24, 6, 0, tzinfo=timezone.utc)
    assert event.end == datetime(2026, 8, 24, 14, 0, tzinfo=timezone.utc)


def test_all_day_event():
    ics = _cal(
        "BEGIN:VEVENT\r\nUID:allday@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART;VALUE=DATE:20260824\r\nDTEND;VALUE=DATE:20260825\r\n"
        "SUMMARY:Urlaub\r\nEND:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 1
    assert events[0].all_day is True
    assert events[0].start.date().isoformat() == "2026-08-24"
    assert events[0].end.date().isoformat() == "2026-08-25"


def test_floating_local_time_uses_default_timezone():
    ics = _cal(
        "BEGIN:VEVENT\r\nUID:floating@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000\r\nDTEND:20260824T140000\r\n"
        "SUMMARY:Spaetschicht\r\nEND:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert events[0].start.tzinfo is not None
    assert events[0].start.utcoffset() == BERLIN.utcoffset(datetime(2026, 8, 24, 6, 0))


def test_missing_dtend_defaults_to_zero_length():
    ics = _cal(
        "BEGIN:VEVENT\r\nUID:nodtend@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000Z\r\nSUMMARY:Kurztermin\r\nEND:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert events[0].start == events[0].end


def test_rrule_expands_multiple_occurrences():
    ics = _cal(
        "BEGIN:VEVENT\r\nUID:rrule@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260803T060000Z\r\nDTEND:20260803T140000Z\r\n"
        "RRULE:FREQ=WEEKLY;COUNT=4\r\nSUMMARY:F\r\nEND:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 4
    starts = sorted(e.start for e in events)
    assert starts[1] - starts[0] == starts[2] - starts[1]


def test_exdate_removes_one_occurrence():
    ics = _cal(
        "BEGIN:VEVENT\r\nUID:exdate@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260803T060000Z\r\nDTEND:20260803T140000Z\r\n"
        "RRULE:FREQ=WEEKLY;COUNT=4\r\nEXDATE:20260810T060000Z\r\nSUMMARY:F\r\nEND:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 3
    assert all(e.start != datetime(2026, 8, 10, 6, 0, tzinfo=timezone.utc) for e in events)


def test_recurrence_id_overrides_single_instance():
    ics = _cal(
        "BEGIN:VEVENT\r\nUID:series@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260803T060000Z\r\nDTEND:20260803T140000Z\r\n"
        "RRULE:FREQ=WEEKLY;COUNT=3\r\nSUMMARY:F\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:series@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "RECURRENCE-ID:20260810T060000Z\r\n"
        "DTSTART:20260810T140000Z\r\nDTEND:20260810T220000Z\r\n"
        "SUMMARY:S\r\nEND:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 3
    changed = next(e for e in events if e.start.hour == 14)
    assert changed.summary == "S"
    assert changed.recurrence_id is not None


def test_folded_lines_are_unfolded():
    ics = _cal(
        "BEGIN:VEVENT\r\nUID:folded@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000Z\r\nDTEND:20260824T140000Z\r\n"
        "SUMMARY:Eine sehr lange Zusammenfassung die über\r\n mehrere Zeilen umgebrochen wird\r\n"
        "END:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert "umgebrochen wird" in events[0].summary


def test_special_characters_and_escaping():
    ics = _cal(
        "BEGIN:VEVENT\r\nUID:special@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000Z\r\nDTEND:20260824T140000Z\r\n"
        "SUMMARY:Früh\\, Spät \\; Nacht\r\nEND:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert events[0].summary == "Früh, Spät ; Nacht"


def test_lf_only_line_endings_are_tolerated():
    ics = (
        "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Test//EN\n"
        "BEGIN:VEVENT\nUID:lf@example.com\nDTSTAMP:20260101T000000Z\n"
        "DTSTART:20260824T060000Z\nDTEND:20260824T140000Z\nSUMMARY:LF\nEND:VEVENT\n"
        "END:VCALENDAR\n"
    ).encode("utf-8")
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 1


def test_duplicate_events_are_deduplicated():
    ics = _cal(
        "BEGIN:VEVENT\r\nUID:dup@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000Z\r\nDTEND:20260824T140000Z\r\nSUMMARY:F\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:dup@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000Z\r\nDTEND:20260824T140000Z\r\nSUMMARY:F\r\nEND:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 1


def test_malformed_ics_raises_parsing_error():
    with pytest.raises(ParsingError):
        parse_ics(b"not a calendar at all", WINDOW_START, WINDOW_END, BERLIN)


def test_event_without_uid_is_skipped():
    ics = _cal(
        "BEGIN:VEVENT\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000Z\r\nDTEND:20260824T140000Z\r\nSUMMARY:Ohne UID\r\nEND:VEVENT\r\n"
    )
    events = parse_ics(ics, WINDOW_START, WINDOW_END, BERLIN)
    assert events == []
