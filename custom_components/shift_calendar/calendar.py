"""Calendar entity: one per person, exposing their merged shift/event data."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.calendar import DOMAIN as CALENDAR_DOMAIN
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_ORIGINAL_UID,
    ATTR_PERSON_ID,
    ATTR_PERSON_NAME,
    ATTR_SHIFT_ID,
    ATTR_SHIFT_NAME,
    ATTR_SHIFT_TYPE,
    ATTR_SOURCE,
    DOMAIN,
)
from .coordinator import ShiftCalendarCoordinator
from .entity import ShiftCalendarEntity
from .models import ShiftEvent


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator: ShiftCalendarCoordinator = data["coordinator"]
    async_add_entities([ShiftCalendarCalendarEntity(coordinator)])


class ShiftCalendarCalendarEntity(ShiftCalendarEntity, CalendarEntity):
    """calendar.schichtplan_<person_id> — the person's merged shift calendar."""

    # This entity represents the whole person's calendar, not a single
    # feature of the device, so it keeps its own explicit name instead of
    # inheriting the device name (has_entity_name composition).
    _attr_has_entity_name = False

    def __init__(self, coordinator: ShiftCalendarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = f"Schichtplan {coordinator.person_name}"
        self._attr_unique_id = f"{DOMAIN}_{coordinator.person_id}_calendar"
        # The Lovelace card and /api/shift_calendar/persons rely on this exact ID.
        # Recent Home Assistant releases would otherwise prefix the device name.
        self.entity_id = f"{CALENDAR_DOMAIN}.schichtplan_{coordinator.person_id}"

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.utcnow()
        source_event = self.coordinator.event_at(now) or self.coordinator.next_event_after(now)
        return _to_calendar_event(source_event) if source_event else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        events = self.coordinator.events_between(start_date, end_date)
        return [_to_calendar_event(event) for event in events]

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        current = self.coordinator.event_at(dt_util.utcnow())
        if current is None:
            return {}
        return {
            ATTR_PERSON_ID: current.person_id,
            ATTR_PERSON_NAME: current.person_name,
            ATTR_SHIFT_ID: current.shift_id,
            ATTR_SHIFT_NAME: current.shift_name,
            ATTR_SHIFT_TYPE: current.shift_id,
            ATTR_SOURCE: current.source_id,
            ATTR_ORIGINAL_UID: current.original_uid,
        }


def _to_calendar_event(event: ShiftEvent) -> CalendarEvent:
    description_parts = [event.description] if event.description else []
    if event.shift_name:
        description_parts.append(f"Schicht: {event.shift_name}")

    return CalendarEvent(
        start=event.start.date() if event.all_day else event.start,
        end=event.end.date() if event.all_day else event.end,
        summary=event.summary or event.shift_name or "Termin",
        description="\n".join(description_parts) or None,
        location=event.location,
        uid=event.uid,
        recurrence_id=event.recurrence_id,
    )
