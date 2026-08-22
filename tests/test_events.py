"""Tests for the bus event system: schedule_updated, shift_started, event_started."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.shift_calendar.const import DOMAIN, EVENT_SCHEDULE_UPDATED, EVENT_SHIFT_STARTED


@pytest.fixture
def near_future_ics_file(tmp_path: Path) -> Path:
    start = dt_util.utcnow() + timedelta(seconds=5)
    end = start + timedelta(hours=8)
    content = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:soon@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}\r\n"
        f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}\r\n"
        "SUMMARY:Frühschicht\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    path = tmp_path / "soon.ics"
    path.write_text(content, encoding="utf-8")
    return path


def _entry(ics_path: Path) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="jan",
        data={
            "person_id": "jan",
            "person_name": "Jan",
            "color": "#03a9f4",
            "icon": "mdi:calendar-account",
            "time_zone": "Europe/Berlin",
            "active": True,
            "initial_source": {
                "source_id": "source_1",
                "source_type": "file",
                "value": str(ics_path),
                "update_interval_minutes": 30,
            },
        },
    )


async def test_schedule_updated_event_fires_on_setup(hass, near_future_ics_file):
    events = []
    hass.bus.async_listen(EVENT_SCHEDULE_UPDATED, lambda event: events.append(event))

    entry = _entry(near_future_ics_file)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0].data["person_id"] == "jan"


async def test_shift_started_event_fires_at_start_time(hass, near_future_ics_file):
    shift_events = []
    hass.bus.async_listen(EVENT_SHIFT_STARTED, lambda event: shift_events.append(event))

    entry = _entry(near_future_ics_file)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10))
    await hass.async_block_till_done()

    assert len(shift_events) == 1
    assert shift_events[0].data["person_id"] == "jan"
    assert shift_events[0].data["shift_type"] == "early"
