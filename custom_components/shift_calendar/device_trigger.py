"""Device triggers so persons/events are selectable in the Automation UI.

Each person is exposed as one HA device (see entity.py). This wires four
trigger types (shift started/ended, calendar event started/ended) into
the standard event trigger platform, filtered to that device's person
and optionally a chosen shift type.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.components.homeassistant.triggers import event as event_trigger
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_PLATFORM, CONF_TYPE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo

from .const import (
    DOMAIN,
    EVENT_EVENT_ENDED,
    EVENT_EVENT_STARTED,
    EVENT_SHIFT_ENDED,
    EVENT_SHIFT_STARTED,
)

CONF_SHIFT_TYPE = "shift_type"

TRIGGER_TYPES = {"shift_started", "shift_ended", "event_started", "event_ended"}

_EVENT_TYPE_MAP = {
    "shift_started": EVENT_SHIFT_STARTED,
    "shift_ended": EVENT_SHIFT_ENDED,
    "event_started": EVENT_EVENT_STARTED,
    "event_ended": EVENT_EVENT_ENDED,
}

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {
        vol.Required(CONF_TYPE): vol.In(TRIGGER_TYPES),
        vol.Optional(CONF_SHIFT_TYPE): cv.string,
    }
)


async def async_get_triggers(hass: HomeAssistant, device_id: str) -> list[dict[str, Any]]:
    device_registry = dr.async_get(hass)
    device = device_registry.async_get(device_id)
    if device is None or not any(domain == DOMAIN for domain, _ in device.identifiers):
        return []
    return [
        {
            CONF_PLATFORM: "device",
            CONF_DEVICE_ID: device_id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: trigger_type,
        }
        for trigger_type in TRIGGER_TYPES
    ]


async def async_get_trigger_capabilities(hass: HomeAssistant, config: dict[str, Any]) -> dict[str, Any]:
    if config[CONF_TYPE] not in ("shift_started", "shift_ended"):
        return {}
    return {"extra_fields": vol.Schema({vol.Optional(CONF_SHIFT_TYPE): cv.string})}


async def async_attach_trigger(
    hass: HomeAssistant,
    config: dict[str, Any],
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    device_registry = dr.async_get(hass)
    device = device_registry.async_get(config[CONF_DEVICE_ID])
    person_id = None
    if device is not None:
        for domain, identifier in device.identifiers:
            if domain == DOMAIN:
                person_id = identifier
                break

    event_data: dict[str, Any] = {"person_id": person_id}
    if config.get(CONF_SHIFT_TYPE):
        event_data["shift_type"] = config[CONF_SHIFT_TYPE]

    event_config = event_trigger.TRIGGER_SCHEMA(
        {
            CONF_PLATFORM: "event",
            event_trigger.CONF_EVENT_TYPE: _EVENT_TYPE_MAP[config[CONF_TYPE]],
            event_trigger.CONF_EVENT_DATA: event_data,
        }
    )
    return await event_trigger.async_attach_trigger(
        hass, event_config, action, trigger_info, platform_type="device"
    )
