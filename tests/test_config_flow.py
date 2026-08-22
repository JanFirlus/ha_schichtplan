"""Tests for adding/editing persons via the config and options flow."""
from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shift_calendar.const import DOMAIN

_USER_INPUT = {
    "person_name": "Jan",
    "color": "#03a9f4",
    "icon": "mdi:calendar-account",
    "time_zone": "Europe/Berlin",
    "location": "",
    "calendar_name": "",
    "active": True,
}

_SOURCE_INPUT = {
    "source_type": "url",
    "url": "https://example.com/jan.ics",
    "username": "",
    "password": "",
    "update_interval": 30,
}


async def test_add_person_creates_entry(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], _USER_INPUT)
    assert result["step_id"] == "source"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], _SOURCE_INPUT)
    assert result["type"] == "create_entry"
    assert result["title"] == "Jan"
    assert result["data"]["person_id"] == "jan"
    assert result["data"]["initial_source"]["value"] == "https://example.com/jan.ics"


async def test_duplicate_person_name_aborts(hass):
    MockConfigEntry(
        domain=DOMAIN, unique_id="jan", data={"person_id": "jan", "person_name": "Jan"}
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], _USER_INPUT)

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"


async def test_no_import_source_type_creates_entry_without_source(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], _USER_INPUT)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**_SOURCE_INPUT, "source_type": "none", "url": ""}
    )
    assert result["type"] == "create_entry"
    assert "initial_source" not in result["data"]


async def test_empty_source_shows_error(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], _USER_INPUT)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**_SOURCE_INPUT, "url": ""}
    )
    assert result["type"] == "form"
    assert result["errors"]["base"] == "invalid_source"
