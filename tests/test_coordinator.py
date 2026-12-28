"""Tests for coordinator merge logic: shift default times and overrides."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from custom_components.shift_calendar.coordinator import (
    _apply_override,
    _apply_shift_default_times,
    _find_override,
)
from custom_components.shift_calendar.models import EventOverride, ShiftEvent, ShiftTypeConfig


def _all_day_event() -> ShiftEvent:
    return ShiftEvent(
        person_id="jan",
        person_name="Jan",
        source_id="s1",
        uid="s1:e1:",
        original_uid="e1",
        recurrence_id=None,
        summary="N",
        description=None,
        location=None,
        start=datetime(2026, 8, 24, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 8, 25, 0, 0, tzinfo=timezone.utc),
        all_day=True,
        shift_id=None,
        shift_name=None,
        shift_category=None,
        color=None,
        icon=None,
    )


def test_all_day_event_gets_default_times_for_matched_shift():
    shift_type = ShiftTypeConfig(
        id="night", name="Nachtschicht", default_start="22:00", default_end="06:00"
    )
    event = _apply_shift_default_times(_all_day_event(), shift_type)
    assert event.all_day is False
    assert event.start.hour == 22
    assert event.end.hour == 6
    assert event.end.date() > event.start.date()  # crosses midnight


def test_timed_event_keeps_explicit_times():
    shift_type = ShiftTypeConfig(id="early", name="F", default_start="06:00", default_end="14:00")
    event = _all_day_event()
    event.all_day = False  # simulate an event that already carries real ICS times
    original_start = event.start
    result = _apply_shift_default_times(event, shift_type)
    assert result.start == original_start


def test_override_ignored_marks_event():
    event = _all_day_event()
    override = EventOverride(event_uid="e1", ignored=True)
    result = _apply_override(event, override)
    assert result.ignored is True


def test_override_label_wins_over_name():
    event = _all_day_event()
    override = EventOverride(event_uid="e1", name="Custom Name", label="Custom Label")
    result = _apply_override(event, override)
    assert result.summary == "Custom Label"


def test_override_shift_id_and_color():
    event = _all_day_event()
    override = EventOverride(event_uid="e1", shift_id="late", color="#000000")
    result = _apply_override(event, override)
    assert result.shift_id == "late"
    assert result.color == "#000000"


def test_no_override_is_noop():
    event = _all_day_event()
    result = _apply_override(event, None)
    assert result is event


def test_find_override_prefers_exact_instance_over_whole_uid():
    recurrence_id = "2026-08-24T06:00:00+00:00"
    whole = EventOverride(event_uid="e1", label="Whole")
    single = EventOverride(event_uid="e1", recurrence_id=recurrence_id, label="Single")
    overrides = {whole.key: whole, single.key: single}

    assert _find_override(overrides, "e1", recurrence_id) is single
    assert _find_override(overrides, "e1", "2026-08-25T06:00:00+00:00") is whole
    assert _find_override(overrides, "other", recurrence_id) is None
