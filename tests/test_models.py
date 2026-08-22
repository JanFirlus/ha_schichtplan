"""Tests for plain data models (no Home Assistant runtime required)."""
from __future__ import annotations

from datetime import datetime, timezone

from custom_components.shift_calendar.models import EventOverride, ICSSourceConfig, ShiftEvent


def test_override_key_is_stable_for_same_uid():
    override_a = EventOverride(event_uid="abc", recurrence_id=None, name="Custom")
    override_b = EventOverride(event_uid="abc", recurrence_id=None, shift_id="early")
    assert override_a.key == override_b.key


def test_override_key_differs_by_recurrence_id():
    a = EventOverride(event_uid="abc", recurrence_id="2026-08-24T06:00:00+00:00")
    b = EventOverride(event_uid="abc", recurrence_id="2026-08-31T06:00:00+00:00")
    assert a.key != b.key


def test_override_roundtrip_dict():
    override = EventOverride(event_uid="abc", recurrence_id=None, name="Frühschicht", ignored=True)
    restored = EventOverride.from_dict(override.to_dict())
    assert restored == override


def test_url_source_redacts_credentials_and_query():
    source = ICSSourceConfig(
        source_id="s1",
        source_type="url",
        value="https://user:secret@example.com/calendar.ics?token=xyz",
    )
    redacted = source.redacted_value
    assert "secret" not in redacted
    assert "token" not in redacted
    assert "example.com" in redacted


def test_file_source_value_is_not_redacted():
    source = ICSSourceConfig(source_id="s1", source_type="file", value="/config/shifts.ics")
    assert source.redacted_value == "/config/shifts.ics"


def test_shift_event_payload_shapes():
    event = ShiftEvent(
        person_id="jan",
        person_name="Jan",
        source_id="source_1",
        uid="source_1:e1:",
        original_uid="e1",
        recurrence_id=None,
        summary="Frühschicht",
        description=None,
        location="Werk 1",
        start=datetime(2026, 8, 24, 6, 0, tzinfo=timezone.utc),
        end=datetime(2026, 8, 24, 14, 0, tzinfo=timezone.utc),
        all_day=False,
        shift_id="early",
        shift_name="Frühschicht",
        shift_category="work",
        color="#ffb300",
        icon="mdi:weather-sunset-up",
    )
    shift_payload = event.shift_payload()
    assert shift_payload["person_id"] == "jan"
    assert shift_payload["shift_type"] == "early"
    assert shift_payload["uid"] == "source_1:e1:"

    event_payload = event.event_payload()
    assert event_payload["event_uid"] == "source_1:e1:"
    assert event_payload["original_uid"] == "e1"
