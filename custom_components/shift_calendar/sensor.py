"""Sensors summarizing a person's current/next shift."""
from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import (
    CATEGORY_WORK,
    DOMAIN,
    STATE_FREE,
    STATE_UNKNOWN_SHIFT,
)
from .coordinator import ShiftCalendarCoordinator
from .entity import ShiftCalendarEntity
from .models import ShiftEvent


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator: ShiftCalendarCoordinator = data["coordinator"]
    async_add_entities(
        [
            CurrentShiftSensor(coordinator),
            NextShiftSensor(coordinator),
            NextShiftStartSensor(coordinator),
            ShiftTypeSensor(coordinator),
            WorkDaysThisWeekSensor(coordinator),
        ]
    )


def _event_attributes(event: ShiftEvent | None) -> dict[str, str | None]:
    if event is None:
        return {}
    return {
        "person": event.person_name,
        "shift_type": event.shift_id,
        "shift_name": event.shift_name,
        "start": event.start.isoformat(),
        "end": event.end.isoformat(),
        "location": event.location,
        "source_event": event.uid,
    }


class CurrentShiftSensor(ShiftCalendarEntity, SensorEntity):
    """sensor.<person>_aktuelle_schicht"""

    _attr_translation_key = "current_shift"
    _attr_icon = "mdi:account-clock"

    def __init__(self, coordinator: ShiftCalendarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.person_id}_current_shift"
        self._attr_suggested_object_id = f"{coordinator.person_id}_aktuelle_schicht"

    @property
    def _current(self) -> ShiftEvent | None:
        return self.coordinator.event_at(dt_util.utcnow())

    @property
    def native_value(self) -> str:
        event = self._current
        if event is None:
            return STATE_FREE
        return event.shift_name or event.summary or STATE_UNKNOWN_SHIFT

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        return _event_attributes(self._current)


class NextShiftSensor(ShiftCalendarEntity, SensorEntity):
    """sensor.<person>_naechste_schicht"""

    _attr_translation_key = "next_shift"
    _attr_icon = "mdi:calendar-arrow-right"

    def __init__(self, coordinator: ShiftCalendarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.person_id}_next_shift"
        self._attr_suggested_object_id = f"{coordinator.person_id}_naechste_schicht"

    @property
    def _next(self) -> ShiftEvent | None:
        now = dt_util.utcnow()
        for event in sorted(self.coordinator.data or [], key=lambda e: e.start):
            if event.start > now and event.shift_id:
                return event
        return None

    @property
    def native_value(self) -> str:
        event = self._next
        return event.shift_name if event else STATE_UNKNOWN_SHIFT

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        return _event_attributes(self._next)


class NextShiftStartSensor(ShiftCalendarEntity, SensorEntity):
    """sensor.<person>_naechster_schichtbeginn"""

    _attr_translation_key = "next_shift_start"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-start"

    def __init__(self, coordinator: ShiftCalendarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.person_id}_next_shift_start"
        self._attr_suggested_object_id = f"{coordinator.person_id}_naechster_schichtbeginn"

    @property
    def native_value(self) -> datetime | None:
        now = dt_util.utcnow()
        for event in sorted(self.coordinator.data or [], key=lambda e: e.start):
            if event.start > now and event.shift_id:
                return event.start
        return None


class ShiftTypeSensor(ShiftCalendarEntity, SensorEntity):
    """sensor.<person>_schichttyp"""

    _attr_translation_key = "shift_type"
    _attr_icon = "mdi:tag"

    def __init__(self, coordinator: ShiftCalendarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.person_id}_shift_type"
        self._attr_suggested_object_id = f"{coordinator.person_id}_schichttyp"

    @property
    def native_value(self) -> str:
        now = dt_util.utcnow()
        event = self.coordinator.event_at(now) or self.coordinator.next_event_after(now)
        if event is None or not event.shift_id:
            return STATE_UNKNOWN_SHIFT
        return event.shift_id


class WorkDaysThisWeekSensor(ShiftCalendarEntity, SensorEntity):
    """sensor.<person>_arbeitstage_diese_woche"""

    _attr_translation_key = "work_days_this_week"
    _attr_icon = "mdi:calendar-week"
    _attr_native_unit_of_measurement = "d"

    def __init__(self, coordinator: ShiftCalendarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.person_id}_work_days_this_week"
        self._attr_suggested_object_id = f"{coordinator.person_id}_arbeitstage_diese_woche"

    @property
    def native_value(self) -> int:
        now = dt_util.now()
        week_start = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        week_end = week_start + timedelta(days=7)
        work_days: set[str] = set()
        for event in self.coordinator.events_between(
            dt_util.as_utc(week_start), dt_util.as_utc(week_end)
        ):
            if event.shift_category == CATEGORY_WORK:
                work_days.add(dt_util.as_local(event.start).date().isoformat())
        return len(work_days)
