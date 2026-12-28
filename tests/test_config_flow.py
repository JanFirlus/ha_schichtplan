"""Tests for adding/editing persons via the config and options flow."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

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


@contextmanager
def _fake_uploaded_file(path: Path):
    """Stand-in for `homeassistant.components.file_upload.process_uploaded_file`."""
    yield path


async def _setup_person_entry(hass) -> MockConfigEntry:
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
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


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


async def test_add_upload_source_via_options_flow(hass, tmp_path):
    entry = await _setup_person_entry(hass)

    ics_path = tmp_path / "roster.ics"
    ics_path.write_bytes(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n")

    with patch(
        "custom_components.shift_calendar.config_flow.process_uploaded_file",
        side_effect=lambda hass, file_id: _fake_uploaded_file(ics_path),
    ):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "add_source"}
        )
        assert result["step_id"] == "add_source"

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "source_type": "upload",
                "url": "",
                "ics_file": str(uuid4()),
                "username": "",
                "password": "",
                "update_interval": 30,
            },
        )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()

    store = hass.data[DOMAIN][entry.entry_id]["store"]
    sources = store.sources
    assert len(sources) == 1
    assert sources[0].source_type == "upload"
    assert sources[0].value == "roster.ics"
    assert sources[0].content_b64


async def test_update_upload_replaces_content(hass, tmp_path):
    entry = await _setup_person_entry(hass)

    old_path = tmp_path / "old.ics"
    old_path.write_bytes(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n")
    with patch(
        "custom_components.shift_calendar.config_flow.process_uploaded_file",
        side_effect=lambda hass, file_id: _fake_uploaded_file(old_path),
    ):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "add_source"}
        )
        await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "source_type": "upload",
                "url": "",
                "ics_file": str(uuid4()),
                "username": "",
                "password": "",
                "update_interval": 30,
            },
        )
    await hass.async_block_till_done()

    # Re-fetch: adding a source reloads the config entry, replacing the store instance.
    store = hass.data[DOMAIN][entry.entry_id]["store"]
    source_id = store.sources[0].source_id
    old_content_b64 = store.sources[0].content_b64

    new_path = tmp_path / "new.ics"
    new_path.write_bytes(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nX-NEW:1\r\nEND:VCALENDAR\r\n")
    with patch(
        "custom_components.shift_calendar.config_flow.process_uploaded_file",
        side_effect=lambda hass, file_id: _fake_uploaded_file(new_path),
    ):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "update_upload"}
        )
        assert result["step_id"] == "update_upload"

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {"source_id": source_id, "ics_file": str(uuid4())},
        )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()

    # Re-fetch again: the update also reloads the entry.
    sources = hass.data[DOMAIN][entry.entry_id]["store"].sources
    assert len(sources) == 1
    assert sources[0].source_id == source_id
    assert sources[0].value == "new.ics"
    assert sources[0].content_b64 != old_content_b64


async def test_update_upload_aborts_without_upload_sources(hass):
    entry = await _setup_person_entry(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "update_upload"}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "no_upload_sources"


async def test_add_text_source_via_options_flow(hass):
    entry = await _setup_person_entry(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_source"}
    )
    assert result["step_id"] == "add_source"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "source_type": "text",
            "url": "",
            "text_content": "Oktober 2026\n\n1 (DON): Urlaub\n",
            "username": "",
            "password": "",
            "update_interval": 30,
        },
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()

    store = hass.data[DOMAIN][entry.entry_id]["store"]
    sources = store.sources
    assert len(sources) == 1
    assert sources[0].source_type == "text"
    assert sources[0].value == "Oktober 2026"
    assert sources[0].content_b64


async def test_empty_text_shows_error(hass):
    entry = await _setup_person_entry(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_source"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "source_type": "text",
            "url": "",
            "text_content": "   ",
            "username": "",
            "password": "",
            "update_interval": 30,
        },
    )
    assert result["type"] == "form"
    assert result["errors"]["base"] == "invalid_text"


async def test_update_text_replaces_content(hass):
    entry = await _setup_person_entry(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_source"}
    )
    await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "source_type": "text",
            "url": "",
            "text_content": "Oktober 2026\n\n1 (DON): Urlaub\n",
            "username": "",
            "password": "",
            "update_interval": 30,
        },
    )
    await hass.async_block_till_done()

    store = hass.data[DOMAIN][entry.entry_id]["store"]
    source_id = store.sources[0].source_id
    old_content_b64 = store.sources[0].content_b64

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "update_text"}
    )
    assert result["step_id"] == "update_text"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"source_id": source_id, "text_content": "Oktober 2026\n\n1 (DON): Frei\n"},
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()

    sources = hass.data[DOMAIN][entry.entry_id]["store"].sources
    assert len(sources) == 1
    assert sources[0].source_id == source_id
    assert sources[0].content_b64 != old_content_b64


async def test_update_text_aborts_without_text_sources(hass):
    entry = await _setup_person_entry(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "update_text"}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "no_text_sources"
