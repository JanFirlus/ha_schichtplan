"""Home Assistant services for Shift Calendar."""
from __future__ import annotations

from uuid import uuid4

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import (
    DOMAIN,
    SERVICE_ADD_MANUAL_EVENT,
    SERVICE_CLEAR_OVERRIDES,
    SERVICE_IMPORT,
    SERVICE_REFRESH,
    SERVICE_REMOVE_MANUAL_EVENT,
    SERVICE_SET_OVERRIDE,
)
from .coordinator import ShiftCalendarCoordinator
from .models import EventOverride, ManualEvent

ATTR_PERSON_ID = "person_id"
ATTR_EVENT_UID = "event_uid"
ATTR_RECURRENCE_ID = "recurrence_id"
ATTR_EVENT_ID = "event_id"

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
_ADD_MANUAL_EVENT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_PERSON_ID): cv.string,
        vol.Required("summary"): cv.string,
        vol.Required("start"): cv.datetime,
        vol.Required("end"): cv.datetime,
        vol.Optional("all_day", default=False): cv.boolean,
        vol.Optional("shift_id"): cv.string,
        vol.Optional("location"): cv.string,
        vol.Optional("description"): cv.string,
        vol.Optional("color"): cv.string,
        vol.Optional("icon"): cv.string,
    }
)
_REMOVE_MANUAL_EVENT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_PERSON_ID): cv.string,
        vol.Required(ATTR_EVENT_ID): cv.string,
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

    async def _handle_add_manual_event(call: ServiceCall) -> ServiceResponse:
        event_id = uuid4().hex
        for coordinator in _coordinators_for(hass, call.data[ATTR_PERSON_ID]):
            start = call.data["start"]
            end = call.data["end"]
            if start.tzinfo is None:
                start = start.replace(tzinfo=coordinator.timezone)
            if end.tzinfo is None:
                end = end.replace(tzinfo=coordinator.timezone)
            event = ManualEvent(
                id=event_id,
                summary=call.data["summary"],
                start=start.isoformat(),
                end=end.isoformat(),
                all_day=call.data.get("all_day", False),
                location=call.data.get("location"),
                description=call.data.get("description"),
                shift_id=call.data.get("shift_id"),
                color=call.data.get("color"),
                icon=call.data.get("icon"),
            )
            await coordinator.async_add_manual_event(event)
        return {"event_id": event_id}

    async def _handle_remove_manual_event(call: ServiceCall) -> None:
        for coordinator in _coordinators_for(hass, call.data[ATTR_PERSON_ID]):
            await coordinator.async_remove_manual_event(call.data[ATTR_EVENT_ID])

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, _handle_refresh, schema=_REFRESH_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_IMPORT, _handle_refresh, schema=_REFRESH_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_CLEAR_OVERRIDES, _handle_clear_overrides, schema=_CLEAR_OVERRIDES_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_OVERRIDE, _handle_set_override, schema=_SET_OVERRIDE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_MANUAL_EVENT,
        _handle_add_manual_event,
        schema=_ADD_MANUAL_EVENT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REMOVE_MANUAL_EVENT,
        _handle_remove_manual_event,
        schema=_REMOVE_MANUAL_EVENT_SCHEMA,
    )


@callback
def async_unregister_services(hass: HomeAssistant) -> None:
    """Remove domain services once the last person has been unloaded."""
    if hass.data.get(DOMAIN):
        return
    for service in (
        SERVICE_REFRESH,
        SERVICE_IMPORT,
        SERVICE_CLEAR_OVERRIDES,
        SERVICE_SET_OVERRIDE,
        SERVICE_ADD_MANUAL_EVENT,
        SERVICE_REMOVE_MANUAL_EVENT,
    ):
        hass.services.async_remove(DOMAIN, service)
