"""Tests for the guided setup and the options flow."""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shift_calendar.const import DOMAIN

from .common import upcoming_shift_ics

_MONTHS = (
    "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split()
)
_URL = "https://example.com/jan.ics"


def _schedule_text(*shifts: str) -> str:
    """One day per shift, starting tomorrow."""
    lines = []
    for offset, shift in enumerate(shifts, start=1):
        day = dt_util.now().date() + timedelta(days=offset)
        lines += [f"{_MONTHS[day.month - 1]} {day.year}", f"{day.day} (XXX): {shift}"]
    return "\n".join(lines)


@contextmanager
def _upload(path: Path, content: str):
    """Stand-in for a file uploaded through the frontend."""
    path.write_text(content, encoding="utf-8")

    @contextmanager
    def fake(_hass, _file_id):
        yield path

    with patch("custom_components.shift_calendar.config_flow.process_uploaded_file", fake):
        yield {"ics_file": str(uuid4())}


async def _to_source_menu(hass, name: str = "Jan"):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"person_name": name, "color": [18, 62, 64]}
    )


async def _choose(manager, result, step: str, user_input: dict | None = None):
    """Pick a menu entry and optionally submit the form behind it."""
    result = await manager.async_configure(result["flow_id"], {"next_step_id": step})
    if user_input is not None:
        assert result["step_id"] == step
        result = await manager.async_configure(result["flow_id"], user_input)
    return result


@pytest.fixture
async def entry(hass) -> MockConfigEntry:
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


def _data(hass, entry):
    return hass.data[DOMAIN][entry.entry_id]


def _summaries(hass, entry) -> list[str]:
    return [event.summary for event in _data(hass, entry)["coordinator"].data]


async def test_guided_setup_with_link(hass, aioclient_mock):
    aioclient_mock.get(_URL, text=upcoming_shift_ics("1", "Frühschicht"))
    flow = hass.config_entries.flow

    result = await _to_source_menu(hass)
    assert (result["type"], result["step_id"]) == ("menu", "source")

    result = await _choose(
        flow, result, "source_url", {"url": "webcal://example.com/jan.ics", "update_interval": 60}
    )
    assert (result["type"], result["step_id"]) == ("menu", "review_source")
    placeholders = result["description_placeholders"]
    assert placeholders["count"] == "1"
    assert placeholders["shifts"] == "- Frühschicht: 1"
    assert placeholders["unknown"] == "–"
    assert not hass.config_entries.async_entries(DOMAIN), "nothing is saved before confirming"

    result = await _choose(flow, result, "confirm_source")
    assert (result["type"], result["title"]) == ("create_entry", "Jan")
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.data["person_id"] == "jan"
    assert entry.data["color"] == "#123e40"
    assert "initial_source" not in entry.data
    (source,) = _data(hass, entry)["store"].sources
    assert (source.value, source.update_interval_minutes) == (_URL, 60)
    assert _summaries(hass, entry) == ["Frühschicht"]


@pytest.mark.parametrize(
    ("url", "response", "error"),
    [
        ("example.com/jan.ics", {}, "invalid_url"),
        (_URL, {"status": 401}, "invalid_auth"),
        (_URL, {"status": 404}, "cannot_connect"),
        (_URL, {"exc": TimeoutError}, "cannot_connect"),
        (_URL, {"text": "<!DOCTYPE html><html><body>Login</body></html>"}, "invalid_ics"),
        (_URL, {"text": ""}, "invalid_ics"),
    ],
)
async def test_link_errors_are_explained(hass, aioclient_mock, url, response, error):
    aioclient_mock.get(_URL, **response)
    result = await _choose(
        hass.config_entries.flow,
        await _to_source_menu(hass),
        "source_url",
        {"url": url, "update_interval": 30},
    )
    assert (result["type"], result["errors"]) == ("form", {"base": error})


async def test_review_leads_back_to_another_source(hass, tmp_path):
    flow = hass.config_entries.flow
    result = await _choose(
        flow,
        await _to_source_menu(hass),
        "source_text",
        {"text_content": _schedule_text("Frühschicht", "F2 *neu*", "F2 *neu*")},
    )
    assert result["description_placeholders"]["unknown"] == r"- F2 \*neu\*: 2"

    result = await _choose(flow, result, "source")
    assert result["step_id"] == "source"
    plan = tmp_path / "plan.ics"
    plan.write_text(upcoming_shift_ics("1", "Nachtschicht"), encoding="utf-8")
    result = await _choose(
        flow, result, "source_file", {"file_path": str(plan), "update_interval": 30}
    )
    result = await _choose(flow, result, "confirm_source")
    await hass.async_block_till_done()
    assert _summaries(hass, result["result"]) == ["Nachtschicht"]


async def test_missing_file(hass, tmp_path):
    result = await _choose(
        hass.config_entries.flow,
        await _to_source_menu(hass),
        "source_file",
        {"file_path": str(tmp_path / "nope.ics"), "update_interval": 30},
    )
    assert result["errors"] == {"base": "file_not_found"}


async def test_empty_calendar_needs_confirmation(hass, tmp_path):
    flow = hass.config_entries.flow
    with _upload(tmp_path / "empty.ics", "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n") as f:
        result = await _choose(flow, await _to_source_menu(hass), "source_upload", f)
    assert (result["type"], result["step_id"]) == ("menu", "empty_source")
    result = await _choose(flow, result, "confirm_source")
    assert result["type"] == "create_entry"


async def test_setup_without_source(hass):
    result = await _choose(hass.config_entries.flow, await _to_source_menu(hass), "no_source")
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert _data(hass, result["result"])["store"].sources == []


async def test_duplicate_person_name_aborts(hass, entry):
    result = await _to_source_menu(hass)
    assert (result["type"], result["reason"]) == ("abort", "already_configured")


async def test_abandoned_dialog_does_not_block_a_new_one(hass):
    await _to_source_menu(hass)
    assert (await _to_source_menu(hass))["step_id"] == "source"


async def test_entry_from_older_version_keeps_source_and_can_remove_it(hass, tmp_path):
    """Version 1.0.0 left the first source in the entry, which revived it after removal."""
    plan = tmp_path / "plan.ics"
    plan.write_text(upcoming_shift_ics("1", "Frühschicht"), encoding="utf-8")
    old = {"source_id": "s1", "source_type": "file", "value": str(plan)}
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="jan",
        data={"person_id": "jan", "person_name": "Jan", "color": "blue", "initial_source": old},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _summaries(hass, entry) == ["Frühschicht"]

    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    await _choose(options, result, "remove_source", {"source_ids": ["s1"]})
    await hass.async_block_till_done()
    assert _data(hass, entry)["store"].sources == []
    assert _summaries(hass, entry) == []

    # A color stored as free text must not break the form
    result = await _choose(options, await options.async_init(entry.entry_id), "basic_settings")
    assert result["type"] == "form"


async def test_options_menu_offers_only_what_applies(hass, entry):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["menu_options"] == [
        "add_source",
        "add_manual_event",
        "add_shift_type",
        "basic_settings",
    ]


async def test_basic_settings(hass, entry):
    options = hass.config_entries.options
    await _choose(
        options,
        await options.async_init(entry.entry_id),
        "basic_settings",
        {
            "person_name": "Jan F.",
            "color": [255, 0, 10],
            "icon": "mdi:account",
            "time_zone": "Europe/Vienna",
            "active": False,
        },
    )
    assert entry.data["color"] == "#ff000a"
    assert (entry.data["person_name"], entry.data["active"]) == ("Jan F.", False)


async def test_upload_and_replace(hass, entry, tmp_path):
    options = hass.config_entries.options
    with _upload(tmp_path / "old.ics", upcoming_shift_ics("1", "Frühschicht")) as file:
        result = await _choose(options, await options.async_init(entry.entry_id), "add_source")
        result = await _choose(options, result, "source_upload", file)
        result = await _choose(options, result, "confirm_source")
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert _summaries(hass, entry) == ["Frühschicht"], "visible without waiting for the interval"

    (source,) = _data(hass, entry)["store"].sources
    choice = {"source_id": source.source_id}

    # The wrong file must not destroy the working schedule
    with _upload(tmp_path / "wrong.ics", "no calendar") as file:
        result = await options.async_init(entry.entry_id)
        result = await _choose(options, result, "update_upload", {**choice, **file})
    assert result["errors"] == {"base": "invalid_ics"}
    assert _data(hass, entry)["store"].sources == [source]

    with _upload(tmp_path / "new.ics", upcoming_shift_ics("2", "Spätschicht")) as file:
        result = await options.async_configure(result["flow_id"], {**choice, **file})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    (replaced,) = _data(hass, entry)["store"].sources
    assert (replaced.source_id, replaced.value) == (source.source_id, "new.ics")
    assert _summaries(hass, entry) == ["Spätschicht"]


async def test_paste_and_replace_text(hass, entry):
    options = hass.config_entries.options
    result = await _choose(options, await options.async_init(entry.entry_id), "add_source")
    result = await _choose(options, result, "source_text", {"text_content": "   "})
    assert result["errors"] == {"base": "invalid_text"}
    result = await options.async_configure(
        result["flow_id"], {"text_content": _schedule_text("Urlaub")}
    )
    result = await _choose(options, result, "confirm_source")
    await hass.async_block_till_done()
    assert _summaries(hass, entry) == ["Urlaub"]

    (source,) = _data(hass, entry)["store"].sources
    await _choose(
        options,
        await options.async_init(entry.entry_id),
        "update_text",
        {"source_id": source.source_id, "text_content": _schedule_text("Frei")},
    )
    await hass.async_block_till_done()
    assert _summaries(hass, entry) == ["Frei"]


@pytest.mark.parametrize("language", ["en", "de"])
def test_translations_complete(language):
    base = Path(__file__).parent.parent / "custom_components" / DOMAIN

    def keys(node, prefix=""):
        if not isinstance(node, dict):
            return {prefix}
        return {k for key, value in node.items() for k in keys(value, f"{prefix}.{key}")}

    strings = json.loads((base / "strings.json").read_text(encoding="utf-8"))
    translated = json.loads(
        (base / "translations" / f"{language}.json").read_text(encoding="utf-8")
    )
    assert keys(translated) == keys(strings)
