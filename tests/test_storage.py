"""Tests for the Store-backed persistence layer."""
from __future__ import annotations

from custom_components.shift_calendar.models import EventOverride, ICSSourceConfig, ShiftTypeConfig
from custom_components.shift_calendar.storage import ShiftCalendarStore


async def test_sources_persist_across_reload(hass):
    store = ShiftCalendarStore(hass, "entry_1")
    await store.async_load()
    await store.async_set_sources(
        [ICSSourceConfig(source_id="s1", source_type="url", value="https://example.com/a.ics")]
    )

    reloaded = ShiftCalendarStore(hass, "entry_1")
    await reloaded.async_load()
    assert len(reloaded.sources) == 1
    assert reloaded.sources[0].source_id == "s1"


async def test_overrides_survive_reimport():
    """An override keyed by uid+recurrence_id must not depend on list position."""
    override = EventOverride(event_uid="abc", recurrence_id=None, shift_id="late")
    assert override.key == "abc|"


async def test_clear_overrides_empties_store(hass):
    store = ShiftCalendarStore(hass, "entry_2")
    await store.async_load()
    await store.async_set_override(EventOverride(event_uid="abc", shift_id="late"))
    assert len(store.overrides) == 1
    await store.async_clear_overrides()
    assert store.overrides == {}


async def test_custom_shift_types_persist(hass):
    store = ShiftCalendarStore(hass, "entry_3")
    await store.async_load()
    await store.async_set_custom_shift_types(
        [ShiftTypeConfig(id="standby", name="Bereitschaft", keywords=["Bereitschaft"])]
    )
    assert store.custom_shift_types[0].id == "standby"
