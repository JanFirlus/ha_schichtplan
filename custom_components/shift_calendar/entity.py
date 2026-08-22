"""Shared entity base: groups every person's entities under one HA device.

The device is what makes the person selectable as a unit in the
Automation UI's device trigger picker (see device_trigger.py).
"""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANIFEST_VERSION
from .coordinator import ShiftCalendarCoordinator


class ShiftCalendarEntity(CoordinatorEntity[ShiftCalendarCoordinator]):
    """Base entity for all Shift Calendar entities belonging to one person."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ShiftCalendarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.person_id)},
            name=coordinator.person_name,
            manufacturer="Shift Calendar",
            model="Person",
            sw_version=MANIFEST_VERSION,
        )
