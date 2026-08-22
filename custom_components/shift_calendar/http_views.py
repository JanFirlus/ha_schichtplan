"""Authenticated REST view exposing structured shift events to the Lovelace card.

The built-in `/api/calendar/<entity>/events` endpoint only serializes the
generic CalendarEvent fields (summary/start/end/description/location/uid),
which drops shift-specific metadata (shift_id, category, color, icon).
The Lovelace card needs that metadata to render colored, typed shift
cells, so it is exposed here instead of being smuggled into the
description text.
"""
from __future__ import annotations

from datetime import timedelta

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_ACTIVE, CONF_COLOR, CONF_ICON, CONF_PERSON_NAME, DOMAIN


class ShiftCalendarPersonsView(HomeAssistantView):
    """GET /api/shift_calendar/persons — metadata for the Lovelace card."""

    url = "/api/shift_calendar/persons"
    name = "api:shift_calendar:persons"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        hass: HomeAssistant = request.app["hass"]
        persons = []
        for entry_data in hass.data.get(DOMAIN, {}).values():
            coordinator = entry_data["coordinator"]
            persons.append(
                {
                    "person_id": coordinator.person_id,
                    "person_name": coordinator.entry.data.get(
                        CONF_PERSON_NAME, coordinator.person_name
                    ),
                    "color": coordinator.entry.data.get(CONF_COLOR),
                    "icon": coordinator.entry.data.get(CONF_ICON),
                    "active": coordinator.entry.data.get(CONF_ACTIVE, True),
                    "entity_id": f"calendar.schichtplan_{coordinator.person_id}",
                }
            )
        return self.json(persons)


class ShiftCalendarEventsView(HomeAssistantView):
    """GET /api/shift_calendar/{person_id}/events?start=...&end=..."""

    url = "/api/shift_calendar/{person_id}/events"
    name = "api:shift_calendar:events"
    requires_auth = True

    async def get(self, request: web.Request, person_id: str) -> web.Response:
        hass: HomeAssistant = request.app["hass"]

        start_raw = request.query.get("start")
        end_raw = request.query.get("end")
        start_dt = dt_util.parse_datetime(start_raw) if start_raw else dt_util.utcnow()
        if start_dt is None:
            return self.json_message("Invalid start", 400)
        end_dt = dt_util.parse_datetime(end_raw) if end_raw else start_dt + timedelta(days=7)
        if end_dt is None:
            return self.json_message("Invalid end", 400)

        coordinator = None
        for entry_data in hass.data.get(DOMAIN, {}).values():
            if entry_data["coordinator"].person_id == person_id:
                coordinator = entry_data["coordinator"]
                break
        if coordinator is None:
            return self.json_message("Unknown person_id", 404)

        events = coordinator.events_between(dt_util.as_utc(start_dt), dt_util.as_utc(end_dt))
        return self.json([event.to_dict() for event in events])
