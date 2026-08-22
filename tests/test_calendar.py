"""Tests for the per-person calendar entity."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shift_calendar.const import DOMAIN


@pytest.fixture
def ics_file(tmp_path: Path) -> Path:
    content = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:e1@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000Z\r\nDTEND:20260824T140000Z\r\nSUMMARY:Frühschicht\r\n"
        "LOCATION:Werk 1\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    path = tmp_path / "jan.ics"
    path.write_text(content, encoding="utf-8")
    return path


async def test_calendar_entity_exposes_events(hass, ics_file):
    entry = MockConfigEntry(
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
                "value": str(ics_file),
                "update_interval_minutes": 30,
            },
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    events = coordinator.events_between(
        dt_util.utcnow() - timedelta(days=365), dt_util.utcnow() + timedelta(days=365)
    )
    assert len(events) == 1
    assert events[0].summary == "Frühschicht"
    assert events[0].location == "Werk 1"
    assert events[0].shift_id == "early"

    state = hass.states.get("calendar.schichtplan_jan")
    assert state is not None
