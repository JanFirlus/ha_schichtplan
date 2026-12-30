"""The Shift Calendar integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, PLATFORMS
from .coordinator import ShiftCalendarCoordinator
from .http_views import ShiftCalendarEventsView, ShiftCalendarPersonsView
from .models import ICSSourceConfig
from .services import async_register_services, async_unregister_services
from .storage import ShiftCalendarStore

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up is config-entry only; register the shared HTTP view once."""
    hass.http.register_view(ShiftCalendarEventsView())
    hass.http.register_view(ShiftCalendarPersonsView())
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})

    store = ShiftCalendarStore(hass, entry.entry_id)
    await store.async_load()

    # The source chosen during setup moves into the store once. Leaving it in the
    # entry would bring it back after the user has removed it.
    data = dict(entry.data)
    initial_source = data.pop("initial_source", None)
    if initial_source and not store.sources:
        await store.async_set_sources(
            [
                ICSSourceConfig(
                    source_id=initial_source["source_id"],
                    source_type=initial_source["source_type"],
                    value=initial_source["value"],
                    update_interval_minutes=initial_source.get("update_interval_minutes", 30),
                    username=initial_source.get("username"),
                    password=initial_source.get("password"),
                    content_b64=initial_source.get("content_b64"),
                )
            ]
        )

    if initial_source:
        hass.config_entries.async_update_entry(entry, data=data)

    coordinator = ShiftCalendarCoordinator(hass, entry, store)
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = {"coordinator": coordinator, "store": store}

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_register_services(hass)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry whenever its data or options change (config or options flow)."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        data = hass.data[DOMAIN].pop(entry.entry_id)
        await data["coordinator"].async_close()
        async_unregister_services(hass)
    return unload_ok
