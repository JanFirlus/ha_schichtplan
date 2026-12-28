"""Tests for shift_calendar.* services: refresh, set_override, clear_overrides."""
from __future__ import annotations

import base64
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shift_calendar.const import DOMAIN

from .common import upcoming_shift_ics


@pytest.fixture
def ics_file(tmp_path: Path) -> Path:
    content = upcoming_shift_ics("e1@example.com", "Fruehschicht")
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

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    assert [event.summary for event in coordinator.data] == ["Vertretung"]


async def test_clear_overrides_service(hass, ics_file):
    entry = await _setup_entry(hass, ics_file)
    await hass.services.async_call(
        DOMAIN,
        "set_override",
        {"person_id": "jan", "event_uid": "e1@example.com", "label": "Vertretung"},
        blocking=True,
    )
    await hass.services.async_call(DOMAIN, "clear_overrides", {"person_id": "jan"}, blocking=True)
    store = hass.data[DOMAIN][entry.entry_id]["store"]
    assert store.overrides == {}

    # Both calls happen well within the refresh cooldown and must still show up.
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    assert [event.summary for event in coordinator.data] == ["Fruehschicht"]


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
    content = upcoming_shift_ics("upload-1@example.com", "Fruehschicht")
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
                "content_b64": base64.b64encode(content.encode()).decode("ascii"),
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
