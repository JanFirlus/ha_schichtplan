"""Persistence for Shift Calendar using Home Assistant's Storage helper.

Each person (config entry) owns one store containing their ICS source
list, event overrides and the last successfully parsed event cache (so a
temporary source outage doesn't wipe previously imported data). Person
"identity" (name/color/icon/...) lives in the config entry itself, which
HA already persists and exposes to the options flow.
"""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, STORAGE_VERSION
from .models import EventOverride, ICSSourceConfig, ManualEvent, ShiftTypeConfig

_STORAGE_KEY_TEMPLATE = f"{DOMAIN}.{{entry_id}}"


async def _async_migrate(
    store: Store, old_version: int, old_data: dict[str, Any]
) -> dict[str, Any]:
    """Migrate older on-disk schemas to the current version.

    No migrations exist yet (schema version 1 is the first shipped
    version); this stub exists so future releases can add one without
    touching call sites.
    """
    return old_data


class ShiftCalendarStore:
    """Typed wrapper around a Home Assistant `Store` for one person."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store = Store(
            hass,
            STORAGE_VERSION,
            _STORAGE_KEY_TEMPLATE.format(entry_id=entry_id),
            minor_version=1,
        )
        self._data: dict[str, Any] | None = None

    async def async_load(self) -> None:
        raw = await self._store.async_load()
        self._data = raw or self._default_data()

    def _default_data(self) -> dict[str, Any]:
        return {
            "sources": [],
            "overrides": {},
            "shift_types": [],
            "manual_events": [],
            "event_cache": [],
            "last_sync": None,
        }

    async def async_save(self) -> None:
        if self._data is not None:
            await self._store.async_save(self._data)

    # --- Sources ---
    @property
    def sources(self) -> list[ICSSourceConfig]:
        assert self._data is not None
        return [ICSSourceConfig.from_dict(item) for item in self._data.get("sources", [])]

    async def async_set_sources(self, sources: list[ICSSourceConfig]) -> None:
        assert self._data is not None
        self._data["sources"] = [source.to_dict() for source in sources]
        await self.async_save()

    # --- Overrides ---
    @property
    def overrides(self) -> dict[str, EventOverride]:
        assert self._data is not None
        return {
            key: EventOverride.from_dict(value)
            for key, value in self._data.get("overrides", {}).items()
        }

    async def async_set_override(self, override: EventOverride) -> None:
        assert self._data is not None
        overrides = self._data.setdefault("overrides", {})
        overrides[override.key] = override.to_dict()
        await self.async_save()

    async def async_clear_overrides(self) -> None:
        assert self._data is not None
        self._data["overrides"] = {}
        await self.async_save()

    async def async_remove_override(self, key: str) -> None:
        assert self._data is not None
        self._data.get("overrides", {}).pop(key, None)
        await self.async_save()

    # --- Custom shift types (in addition to the global defaults) ---
    @property
    def custom_shift_types(self) -> list[ShiftTypeConfig]:
        assert self._data is not None
        return [ShiftTypeConfig.from_dict(item) for item in self._data.get("shift_types", [])]

    async def async_set_custom_shift_types(self, shift_types: list[ShiftTypeConfig]) -> None:
        assert self._data is not None
        self._data["shift_types"] = [shift_type.to_dict() for shift_type in shift_types]
        await self.async_save()

    # --- Manual events (person calendar with no ICS source, or extra ad-hoc entries) ---
    @property
    def manual_events(self) -> list[ManualEvent]:
        assert self._data is not None
        return [ManualEvent.from_dict(item) for item in self._data.get("manual_events", [])]

    async def async_add_manual_event(self, event: ManualEvent) -> None:
        assert self._data is not None
        events = self._data.setdefault("manual_events", [])
        events = [item for item in events if item["id"] != event.id]
        events.append(event.to_dict())
        self._data["manual_events"] = events
        await self.async_save()

    async def async_remove_manual_event(self, event_id: str) -> None:
        assert self._data is not None
        events = self._data.get("manual_events", [])
        self._data["manual_events"] = [item for item in events if item["id"] != event_id]
        await self.async_save()

    # --- Event cache (last successful sync, kept across source outages) ---
    @property
    def event_cache(self) -> list[dict[str, Any]]:
        assert self._data is not None
        return list(self._data.get("event_cache", []))

    async def async_set_event_cache(self, events: list[dict[str, Any]], last_sync: str) -> None:
        assert self._data is not None
        self._data["event_cache"] = events
        self._data["last_sync"] = last_sync
        await self.async_save()

    @property
    def last_sync(self) -> str | None:
        assert self._data is not None
        return self._data.get("last_sync")
