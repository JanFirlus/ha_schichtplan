"""Diagnostics support. No credentials, tokens or full authenticated URLs are exposed."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_ACTIVE, DOMAIN, MANIFEST_VERSION


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator = data["coordinator"]
    store = data["store"]

    sources = [
        {
            "source_id": source.source_id,
            "source_type": source.source_type,
            "value": source.redacted_value,
            "update_interval_minutes": source.update_interval_minutes,
        }
        for source in store.sources
    ]

    return {
        "integration_version": MANIFEST_VERSION,
        "persons": [
            {
                "person_id": coordinator.person_id,
                "person_name": coordinator.person_name,
                "active": entry.data.get(CONF_ACTIVE, True),
                "sources": sources,
            }
        ],
        "source_status": coordinator.source_status,
        "last_update": store.last_sync,
        "last_update_success": coordinator.last_update_success,
        "event_count": len(coordinator.data or []),
        "override_count": len(store.overrides),
        "parser_status": "ok" if coordinator.last_update_success else "error",
    }
