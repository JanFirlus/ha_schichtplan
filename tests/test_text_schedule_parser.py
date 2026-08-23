"""Tests for the plain-text shift schedule parser (no Home Assistant runtime required)."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from custom_components.shift_calendar.exceptions import ParsingError
from custom_components.shift_calendar.text_schedule_parser import parse_text_schedule

BERLIN = ZoneInfo("Europe/Berlin")
WINDOW_START = datetime(2020, 1, 1, tzinfo=timezone.utc)
WINDOW_END = datetime(2030, 1, 1, tzinfo=timezone.utc)

SAMPLE_TEXT = """Oktober 2026

1 (DON): Urlaub
2 (FRE): Urlaub
3 (SAM): Urlaub
4 (SON): Urlaub
5 (MON): Vormittag
6 (DIE): Vormittag
9 (FRE): WF
10 (SAM): Freizeit

Erstellt mit ARBEITSSCHICHT KALENDER
(Android) https://play.google.com/store/apps/details?id=com.lrhsoft.shiftercalendar
(iOS) https://apps.apple.com/app/id1523513035
"""


def test_parses_all_day_entries_for_every_listed_day():
    events = parse_text_schedule(SAMPLE_TEXT, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 8
    first = events[0]
    assert first.all_day is True
    assert first.summary == "Urlaub"
    assert first.start == datetime(2026, 10, 1, 0, 0, tzinfo=BERLIN)
    assert first.end == datetime(2026, 10, 2, 0, 0, tzinfo=BERLIN)


def test_trailing_whitespace_in_summary_is_stripped():
    events = parse_text_schedule(SAMPLE_TEXT, WINDOW_START, WINDOW_END, BERLIN)
    wf_event = next(e for e in events if e.start.day == 9)
    assert wf_event.summary == "WF"


def test_footer_lines_are_ignored():
    events = parse_text_schedule(SAMPLE_TEXT, WINDOW_START, WINDOW_END, BERLIN)
    assert all("KALENDER" not in e.summary for e in events)
    assert all("play.google.com" not in e.summary for e in events)


def test_bytes_input_is_accepted():
    events = parse_text_schedule(SAMPLE_TEXT.encode("utf-8"), WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 8


def test_stable_uid_per_calendar_day():
    events = parse_text_schedule(SAMPLE_TEXT, WINDOW_START, WINDOW_END, BERLIN)
    assert events[0].uid == "text:2026-10-01"


def test_multiple_month_blocks_in_one_paste():
    text = "September 2026\n\n30 (MIT): Frei\n\nOktober 2026\n\n1 (DON): Urlaub\n"
    events = parse_text_schedule(text, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 2
    assert events[0].start.month == 9
    assert events[1].start.month == 10


def test_window_filters_out_of_range_days():
    narrow_start = datetime(2026, 10, 5, tzinfo=BERLIN)
    narrow_end = datetime(2026, 10, 6, tzinfo=BERLIN)
    events = parse_text_schedule(SAMPLE_TEXT, narrow_start, narrow_end, BERLIN)
    assert len(events) == 1
    assert events[0].start.day == 5


def test_invalid_calendar_day_is_skipped_not_fatal():
    text = "Februar 2026\n\n30 (MON): Frei\n1 (SON): Frei\n"
    events = parse_text_schedule(text, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 1
    assert events[0].start.day == 1


def test_no_day_entries_raises_parsing_error():
    with pytest.raises(ParsingError):
        parse_text_schedule("Oktober 2026\n\nNo entries here.\n", WINDOW_START, WINDOW_END, BERLIN)


def test_completely_unrelated_text_raises_parsing_error():
    with pytest.raises(ParsingError):
        parse_text_schedule("Hello, this is not a schedule.", WINDOW_START, WINDOW_END, BERLIN)


def test_slash_separated_entry_becomes_two_events_on_same_day():
    text = "September 2026\n\n4 (FRE): Vormittag / PA Treffen Ab 14.30 Uhr\n"
    events = parse_text_schedule(text, WINDOW_START, WINDOW_END, BERLIN)
    assert len(events) == 2
    assert events[0].summary == "Vormittag"
    assert events[1].summary == "PA Treffen Ab 14.30 Uhr"
    assert events[0].start == events[1].start
    assert events[0].end == events[1].end
    assert events[0].uid != events[1].uid


def test_slash_separated_entry_uids_are_stable_across_reparse():
    text = "September 2026\n\n4 (FRE): Vormittag / PA Treffen Ab 14.30 Uhr\n"
    first = parse_text_schedule(text, WINDOW_START, WINDOW_END, BERLIN)
    second = parse_text_schedule(text, WINDOW_START, WINDOW_END, BERLIN)
    assert [e.uid for e in first] == [e.uid for e in second]


def test_single_entry_day_uid_unchanged_by_slash_support():
    events = parse_text_schedule(SAMPLE_TEXT, WINDOW_START, WINDOW_END, BERLIN)
    assert events[0].uid == "text:2026-10-01"
