"""Tests for shift_calendar.* services: refresh, set_override, clear_overrides."""
from __future__ import annotations

import base64
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shift_calendar.const import DOMAIN

_UPLOAD_ICS = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
    "BEGIN:VEVENT\r\nUID:upload-1@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
    "DTSTART:20260824T060000Z\r\nDTEND:20260824T140000Z\r\nSUMMARY:Fruehschicht\r\nEND:VEVENT\r\n"
    "END:VCALENDAR\r\n"
).encode("utf-8")


@pytest.fixture
def ics_file(tmp_path: Path) -> Path:
    content = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:e1@example.com\r\nDTSTAMP:20260101T000000Z\r\n"
        "DTSTART:20260824T060000Z\r\nDTEND:20260824T140000Z\r\nSUMMARY:Fruehschicht\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    path = tmp_path / "jan.ics"
    path.write_text(content, encoding="utf-8")
    return path


async def _setup_entry(hass, ics_file: Path) -> MockConfigEntry:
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
    return entry


async def test_import_creates_calendar_entity(hass, ics_file):
    await _setup_entry(hass, ics_file)
    assert hass.states.get("calendar.schichtplan_jan") is not None


async def test_set_override_service_persists(hass, ics_file):
    entry = await _setup_entry(hass, ics_file)
    await hass.services.async_call(
        DOMAIN,
        "set_override",
        {
            "person_id": "jan",
            "event_uid": "e1@example.com",
            "shift_id": "late",
            "label": "Vertretung",
        },
        blocking=True,
    )
    store = hass.data[DOMAIN][entry.entry_id]["store"]
    overrides = store.overrides
    assert len(overrides) == 1
    override = next(iter(overrides.values()))
    assert override.shift_id == "late"
    assert override.label == "Vertretung"


async def test_clear_overrides_service(hass, ics_file):
    entry = await _setup_entry(hass, ics_file)
    await hass.services.async_call(
        DOMAIN,
        "set_override",
        {"person_id": "jan", "event_uid": "e1@example.com", "shift_id": "late"},
        blocking=True,
    )
    await hass.services.async_call(DOMAIN, "clear_overrides", {"person_id": "jan"}, blocking=True)
    store = hass.data[DOMAIN][entry.entry_id]["store"]
    assert store.overrides == {}


async def test_refresh_service_does_not_raise(hass, ics_file):
    await _setup_entry(hass, ics_file)
    await hass.services.async_call(DOMAIN, "refresh", {"person_id": "jan"}, blocking=True)


async def test_service_unknown_person_raises(hass, ics_file):
    await _setup_entry(hass, ics_file)
    with pytest.raises(Exception):
        await hass.services.async_call(
            DOMAIN, "clear_overrides", {"person_id": "does-not-exist"}, blocking=True
        )


async def test_upload_source_produces_calendar_events(hass):
    """An "upload" source stores its content directly (no filesystem/network access)."""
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
                "source_type": "upload",
                "value": "jan.ics",
                "content_b64": base64.b64encode(_UPLOAD_ICS).decode("ascii"),
                "update_interval_minutes": 30,
            },
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("calendar.schichtplan_jan") is not None
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    assert any(event.original_uid == "upload-1@example.com" for event in coordinator.data)
