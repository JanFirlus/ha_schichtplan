"""Tests for manual (no-ICS-import) calendars and events."""
from __future__ import annotations

from datetime import timedelta

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shift_calendar.const import DOMAIN
from homeassistant.util import dt as dt_util


async def _setup_manual_person(hass) -> MockConfigEntry:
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
            # No "initial_source" key: this person has no ICS source at all.
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_person_without_ics_source_sets_up_cleanly(hass):
    entry = await _setup_manual_person(hass)
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    assert coordinator.last_update_success is True
    assert coordinator.data == []
    assert hass.states.get("calendar.schichtplan_jan") is not None


async def test_add_manual_event_populates_calendar(hass):
    entry = await _setup_manual_person(hass)
    start = dt_util.utcnow() + timedelta(hours=1)
    end = start + timedelta(hours=8)

    result = await hass.services.async_call(
        DOMAIN,
        "add_manual_event",
        {
            "person_id": "jan",
            "summary": "Frühschicht",
            "shift_id": "early",
            "start": start.isoformat(),
            "end": end.isoformat(),
        },
        blocking=True,
        return_response=True,
    )
    assert "event_id" in result

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    assert len(coordinator.data) == 1
    event = coordinator.data[0]
    assert event.summary == "Frühschicht"
    assert event.shift_id == "early"
    assert event.source_id == "manual"


async def test_remove_manual_event(hass):
    await _setup_manual_person(hass)
    start = dt_util.utcnow() + timedelta(hours=1)
    end = start + timedelta(hours=8)

    result = await hass.services.async_call(
        DOMAIN,
        "add_manual_event",
        {
            "person_id": "jan",
            "summary": "Spätschicht",
            "start": start.isoformat(),
            "end": end.isoformat(),
        },
        blocking=True,
        return_response=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "remove_manual_event",
        {"person_id": "jan", "event_id": result["event_id"]},
        blocking=True,
    )

    coordinator = list(hass.data[DOMAIN].values())[0]["coordinator"]
    assert coordinator.data == []
