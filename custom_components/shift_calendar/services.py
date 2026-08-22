"""Home Assistant services for Shift Calendar."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import (
    DOMAIN,
    SERVICE_CLEAR_OVERRIDES,
    SERVICE_IMPORT,
    SERVICE_REFRESH,
    SERVICE_SET_OVERRIDE,
)
from .coordinator import ShiftCalendarCoordinator
from .models import EventOverride

ATTR_PERSON_ID = "person_id"
ATTR_EVENT_UID = "event_uid"
ATTR_RECURRENCE_ID = "recurrence_id"

_REFRESH_SCHEMA = vol.Schema({vol.Optional(ATTR_PERSON_ID): cv.string})
_CLEAR_OVERRIDES_SCHEMA = vol.Schema({vol.Required(ATTR_PERSON_ID): cv.string})
_SET_OVERRIDE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_PERSON_ID): cv.string,
        vol.Required(ATTR_EVENT_UID): cv.string,
        vol.Optional(ATTR_RECURRENCE_ID): cv.string,
        vol.Optional("name"): cv.string,
        vol.Optional("shift_id"): cv.string,
        vol.Optional("start"): cv.string,
        vol.Optional("end"): cv.string,
        vol.Optional("color"): cv.string,
        vol.Optional("icon"): cv.string,
        vol.Optional("category"): cv.string,
        vol.Optional("ignored"): cv.boolean,
        vol.Optional("label"): cv.string,
    }
)


def _coordinators_for(hass: HomeAssistant, person_id: str | None) -> list[ShiftCalendarCoordinator]:
    domain_data = hass.data.get(DOMAIN, {})
    coordinators = [entry["coordinator"] for entry in domain_data.values() if "coordinator" in entry]
    if person_id is None:
        return coordinators
    matches = [coordinator for coordinator in coordinators if coordinator.person_id == person_id]
    if not matches:
        raise ServiceValidationError(f"Unknown person_id: {person_id}")
    return matches


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register domain services once, regardless of how many persons are configured."""
    if hass.services.has_service(DOMAIN, SERVICE_REFRESH):
        return

    async def _handle_refresh(call: ServiceCall) -> None:
        for coordinator in _coordinators_for(hass, call.data.get(ATTR_PERSON_ID)):
            await coordinator.async_request_refresh()

    async def _handle_clear_overrides(call: ServiceCall) -> None:
        for coordinator in _coordinators_for(hass, call.data[ATTR_PERSON_ID]):
            await coordinator.async_clear_overrides()

    async def _handle_set_override(call: ServiceCall) -> None:
        for coordinator in _coordinators_for(hass, call.data[ATTR_PERSON_ID]):
            override = EventOverride(
                event_uid=call.data[ATTR_EVENT_UID],
                recurrence_id=call.data.get(ATTR_RECURRENCE_ID),
                name=call.data.get("name"),
                shift_id=call.data.get("shift_id"),
                start=call.data.get("start"),
                end=call.data.get("end"),
                color=call.data.get("color"),
                icon=call.data.get("icon"),
                category=call.data.get("category"),
                ignored=call.data.get("ignored", False),
                label=call.data.get("label"),
            )
            await coordinator.async_set_override(override)

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, _handle_refresh, schema=_REFRESH_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_IMPORT, _handle_refresh, schema=_REFRESH_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_CLEAR_OVERRIDES, _handle_clear_overrides, schema=_CLEAR_OVERRIDES_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_OVERRIDE, _handle_set_override, schema=_SET_OVERRIDE_SCHEMA
    )


@callback
def async_unregister_services(hass: HomeAssistant) -> None:
    """Remove domain services once the last person has been unloaded."""
    if hass.data.get(DOMAIN):
        return
    for service in (SERVICE_REFRESH, SERVICE_IMPORT, SERVICE_CLEAR_OVERRIDES, SERVICE_SET_OVERRIDE):
        hass.services.async_remove(DOMAIN, service)
