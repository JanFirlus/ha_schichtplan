"""Data update coordinator for a single person's shift calendar.

Responsibilities (see docs/architecture.md):
  fetch each configured ICS source -> parse -> detect shift types ->
  apply stored overrides -> diff against the previous state -> update
  entities -> fire bus events for automations -> schedule point-in-time
  triggers for future shift/event start & end.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import logging
import zoneinfo
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_PERSON_ID,
    CONF_PERSON_NAME,
    CONF_TIME_ZONE,
    DEFAULT_SHIFT_TYPES,
    EVENT_EVENT_CHANGED,
    EVENT_EVENT_DELETED,
    EVENT_EVENT_ENDED,
    EVENT_EVENT_STARTED,
    EVENT_SCHEDULE_UPDATED,
    EVENT_SHIFT_ENDED,
    EVENT_SHIFT_STARTED,
    EVENT_WINDOW_FUTURE_DAYS,
    EVENT_WINDOW_PAST_DAYS,
    MANUAL_SOURCE_ID,
    MIN_UPDATE_INTERVAL_MINUTES,
    SOURCE_TYPE_FILE,
    SOURCE_TYPE_TEXT,
    SOURCE_TYPE_UPLOAD,
    TRIGGER_LOOKAHEAD_DAYS,
)
from .exceptions import AuthenticationError, ParsingError, SourceUnavailableError
from .ics_parser import parse_ics
from .models import EventOverride, ICSSourceConfig, ManualEvent, ShiftEvent, ShiftTypeConfig
from .shift_detection import build_keyword_rules, detect_shift
from .storage import ShiftCalendarStore
from .text_schedule_parser import parse_text_schedule

_LOGGER = logging.getLogger(__name__)

_REQUEST_TIMEOUT = 30


class ShiftCalendarCoordinator(DataUpdateCoordinator[list[ShiftEvent]]):
    """Coordinates ICS fetch/parse/merge for one person."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: ShiftCalendarStore
    ) -> None:
        self.entry = entry
        self.store = store
        self.person_id: str = entry.data[CONF_PERSON_ID]
        self.person_name: str = entry.data.get(CONF_PERSON_NAME, self.person_id)
        self.source_status: dict[str, dict[str, Any]] = {}
        self._unsub_triggers: list[Any] = []
        self._events_by_uid: dict[str, ShiftEvent] = {}

        super().__init__(
            hass,
            _LOGGER,
            name=f"shift_calendar_{self.person_id}",
            update_interval=self._compute_update_interval(),
        )

    def _compute_update_interval(self) -> timedelta:
        sources = self.store.sources
        if not sources:
            return timedelta(minutes=30)
        minutes = min(source.update_interval_minutes for source in sources)
        return timedelta(minutes=max(minutes, MIN_UPDATE_INTERVAL_MINUTES))

    @property
    def timezone(self) -> tzinfo:
        tz_name = self.entry.data.get(CONF_TIME_ZONE) or self.hass.config.time_zone
        try:
            return zoneinfo.ZoneInfo(tz_name)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError, TypeError):
            return dt_util.DEFAULT_TIME_ZONE

    def _all_shift_types(self) -> list[ShiftTypeConfig]:
        shift_types = [ShiftTypeConfig.from_dict(item) for item in DEFAULT_SHIFT_TYPES]
        shift_types.extend(self.store.custom_shift_types)
        return shift_types

    def _shift_type_rules(self):
        return build_keyword_rules(self._all_shift_types())

    async def _async_update_data(self) -> list[ShiftEvent]:
        sources = self.store.sources

        now = dt_util.utcnow()
        window_start = now - timedelta(days=EVENT_WINDOW_PAST_DAYS)
        window_end = now + timedelta(days=EVENT_WINDOW_FUTURE_DAYS)
        rules = self._shift_type_rules()
        overrides = self.store.overrides

        all_events: list[ShiftEvent] = []
        any_success = not sources  # nothing to fail if there are no ICS sources at all
        errors: list[str] = []

        for source in sources:
            parser = parse_text_schedule if source.source_type == SOURCE_TYPE_TEXT else parse_ics
            try:
                content = await self._async_fetch_source(source)
                raw_events = await self.hass.async_add_executor_job(
                    parser, content, window_start, window_end, self.timezone
                )
            except (SourceUnavailableError, AuthenticationError, ParsingError) as err:
                _LOGGER.warning(
                    "Shift calendar source '%s' for person '%s' failed: %s",
                    source.source_id,
                    self.person_id,
                    err,
                )
                self.source_status[source.source_id] = {
                    "status": "error",
                    "error": str(err),
                }
                errors.append(str(err))
                continue
            except Exception as err:  # defensive: never let one source crash the update
                _LOGGER.exception(
                    "Unexpected error updating shift calendar source '%s'", source.source_id
                )
                self.source_status[source.source_id] = {"status": "error", "error": str(err)}
                errors.append(str(err))
                continue

            any_success = True
            self.source_status[source.source_id] = {
                "status": "ok",
                "event_count": len(raw_events),
                "last_success": dt_util.utcnow().isoformat(),
            }

            for raw in raw_events:
                shift_type = detect_shift(raw.summary, raw.description, rules)
                stable_uid = f"{source.source_id}:{raw.uid}:{raw.recurrence_id or ''}"
                event = ShiftEvent(
                    person_id=self.person_id,
                    person_name=self.person_name,
                    source_id=source.source_id,
                    uid=stable_uid,
                    original_uid=raw.uid,
                    recurrence_id=raw.recurrence_id,
                    summary=raw.summary,
                    description=raw.description,
                    location=raw.location,
                    start=raw.start,
                    end=raw.end,
                    all_day=raw.all_day,
                    shift_id=shift_type.id if shift_type else None,
                    shift_name=shift_type.name if shift_type else None,
                    shift_category=shift_type.category if shift_type else None,
                    color=shift_type.color if shift_type else None,
                    icon=shift_type.icon if shift_type else None,
                )
                event = _apply_shift_default_times(event, shift_type)
                event = _apply_override(
                    event, _find_override(overrides, raw.uid, raw.recurrence_id)
                )
                all_events.append(event)

        if not any_success:
            raise UpdateFailed("; ".join(errors) or "All ICS sources unavailable")

        shift_types_by_id = {shift_type.id: shift_type for shift_type in self._all_shift_types()}
        for manual in self.store.manual_events:
            shift_type = shift_types_by_id.get(manual.shift_id) if manual.shift_id else None
            all_events.append(
                ShiftEvent(
                    person_id=self.person_id,
                    person_name=self.person_name,
                    source_id=MANUAL_SOURCE_ID,
                    uid=f"{MANUAL_SOURCE_ID}:{manual.id}",
                    original_uid=manual.id,
                    recurrence_id=None,
                    summary=manual.summary,
                    description=manual.description,
                    location=manual.location,
                    start=datetime.fromisoformat(manual.start),
                    end=datetime.fromisoformat(manual.end),
                    all_day=manual.all_day,
                    shift_id=manual.shift_id,
                    shift_name=shift_type.name if shift_type else None,
                    shift_category=shift_type.category if shift_type else None,
                    color=manual.color or (shift_type.color if shift_type else None),
                    icon=manual.icon or (shift_type.icon if shift_type else None),
                )
            )

        all_events = [event for event in all_events if not event.ignored]
        all_events.sort(key=lambda event: event.start)

        previous_by_uid = self._events_by_uid
        new_by_uid = {event.uid: event for event in all_events}
        self._fire_diff_events(previous_by_uid, new_by_uid)
        self._events_by_uid = new_by_uid

        await self.store.async_set_event_cache(
            [event.to_dict() for event in all_events], dt_util.utcnow().isoformat()
        )

        self._schedule_time_triggers(all_events)
        self.hass.bus.async_fire(
            EVENT_SCHEDULE_UPDATED,
            {
                "person_id": self.person_id,
                "person_name": self.person_name,
                "event_count": len(all_events),
            },
        )
        return all_events

    async def _async_fetch_source(self, source: ICSSourceConfig) -> bytes:
        if source.source_type in (SOURCE_TYPE_UPLOAD, SOURCE_TYPE_TEXT):
            if not source.content_b64:
                raise SourceUnavailableError("ICS source unavailable")
            try:
                return base64.b64decode(source.content_b64)
            except (binascii.Error, ValueError) as err:
                raise SourceUnavailableError("ICS source unavailable") from err

        if source.source_type == SOURCE_TYPE_FILE:
            path = Path(source.value)
            exists = await self.hass.async_add_executor_job(path.is_file)
            if not exists:
                raise SourceUnavailableError("ICS source unavailable")
            try:
                return await self.hass.async_add_executor_job(path.read_bytes)
            except OSError as err:
                raise SourceUnavailableError("ICS source unavailable") from err

        session = async_get_clientsession(self.hass)
        auth = None
        if source.username:
            auth = aiohttp.BasicAuth(source.username, source.password or "")
        try:
            async with asyncio.timeout(_REQUEST_TIMEOUT):
                async with session.get(source.value, auth=auth) as response:
                    if response.status in (401, 403):
                        raise AuthenticationError("Authentication failed")
                    if response.status >= 400:
                        raise SourceUnavailableError(f"ICS source returned HTTP {response.status}")
                    return await response.read()
        except TimeoutError as err:
            raise SourceUnavailableError("Timeout while fetching ICS source") from err
        except aiohttp.ClientError as err:
            raise SourceUnavailableError("ICS source unavailable") from err

    def _fire_diff_events(
        self, previous: dict[str, ShiftEvent], new: dict[str, ShiftEvent]
    ) -> None:
        if not previous:
            return  # first sync after (re)start: nothing to diff against
        for uid, old_event in previous.items():
            new_event = new.get(uid)
            if new_event is None:
                self.hass.bus.async_fire(EVENT_EVENT_DELETED, old_event.event_payload())
            elif new_event.to_dict() != old_event.to_dict():
                self.hass.bus.async_fire(EVENT_EVENT_CHANGED, new_event.event_payload())

    @callback
    def _schedule_time_triggers(self, events: list[ShiftEvent]) -> None:
        for unsub in self._unsub_triggers:
            unsub()
        self._unsub_triggers = []

        now = dt_util.utcnow()
        horizon = now + timedelta(days=TRIGGER_LOOKAHEAD_DAYS)

        for event in events:
            if now <= event.start <= horizon:
                self._unsub_triggers.append(
                    async_track_point_in_time(
                        self.hass, self._make_handler(event, started=True), event.start
                    )
                )
            if now <= event.end <= horizon:
                self._unsub_triggers.append(
                    async_track_point_in_time(
                        self.hass, self._make_handler(event, started=False), event.end
                    )
                )

    def _make_handler(self, event: ShiftEvent, *, started: bool):
        @callback
        def _handler(_now: datetime) -> None:
            self.hass.bus.async_fire(
                EVENT_EVENT_STARTED if started else EVENT_EVENT_ENDED, event.event_payload()
            )
            if event.shift_id:
                self.hass.bus.async_fire(
                    EVENT_SHIFT_STARTED if started else EVENT_SHIFT_ENDED, event.shift_payload()
                )
            self.async_update_listeners()

        return _handler

    async def async_close(self) -> None:
        """Cancel scheduled point-in-time triggers on unload."""
        for unsub in self._unsub_triggers:
            unsub()
        self._unsub_triggers = []

    # --- helpers used by sensors / calendar entity ---
    def events_between(self, start: datetime, end: datetime) -> list[ShiftEvent]:
        return [event for event in (self.data or []) if event.start < end and event.end > start]

    def event_at(self, moment: datetime) -> ShiftEvent | None:
        for event in self.data or []:
            if event.start <= moment < event.end:
                return event
        return None

    def next_event_after(self, moment: datetime) -> ShiftEvent | None:
        upcoming = [event for event in (self.data or []) if event.start > moment]
        return min(upcoming, key=lambda event: event.start) if upcoming else None

    # --- helpers used by services ---
    # These use async_refresh() rather than async_request_refresh(): the latter
    # is debounced, so a second change within 10 seconds would stay invisible
    # until the cooldown has elapsed.
    async def async_set_override(self, override: EventOverride) -> None:
        await self.store.async_set_override(override)
        await self.async_refresh()

    async def async_clear_overrides(self) -> None:
        await self.store.async_clear_overrides()
        await self.async_refresh()

    async def async_add_manual_event(self, event: ManualEvent) -> None:
        await self.store.async_add_manual_event(event)
        await self.async_refresh()

    async def async_remove_manual_event(self, event_id: str) -> None:
        await self.store.async_remove_manual_event(event_id)
        await self.async_refresh()


def _apply_shift_default_times(
    event: ShiftEvent, shift_type: ShiftTypeConfig | None
) -> ShiftEvent:
    """Turn an all-day event into a timed one using the shift type's default times.

    Only applies when the ICS event itself carries no explicit time
    (all-day) — events with real DTSTART/DTEND times always keep those,
    per the requirement that actual ICS times take priority.
    """
    if not event.all_day or shift_type is None:
        return event
    if not shift_type.default_start or not shift_type.default_end:
        return event
    try:
        start_h, start_m = (int(part) for part in shift_type.default_start.split(":"))
        end_h, end_m = (int(part) for part in shift_type.default_end.split(":"))
    except ValueError:
        return event

    new_start = event.start.replace(hour=start_h, minute=start_m, second=0, microsecond=0)
    new_end = event.start.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
    if (end_h, end_m) <= (start_h, start_m):
        new_end += timedelta(days=1)  # overnight shift, e.g. 22:00-06:00

    event.start = new_start
    event.end = new_end
    event.all_day = False
    return event


def _find_override(
    overrides: dict[str, EventOverride], uid: str, recurrence_id: str | None
) -> EventOverride | None:
    """Return the override for this exact instance, else the one for the whole UID.

    recurring_ical_events sets a RECURRENCE-ID on every occurrence, even for
    events that don't recur, so an override stored without one would never
    match on the exact key alone.
    """
    return overrides.get(f"{uid}|{recurrence_id or ''}") or overrides.get(f"{uid}|")


def _apply_override(event: ShiftEvent, override: EventOverride | None) -> ShiftEvent:
    if override is None:
        return event
    if override.ignored:
        event.ignored = True
        return event
    if override.label:
        event.summary = override.label
    elif override.name:
        event.summary = override.name
    if override.shift_id:
        event.shift_id = override.shift_id
    if override.start:
        event.start = datetime.fromisoformat(override.start)
    if override.end:
        event.end = datetime.fromisoformat(override.end)
    if override.color:
        event.color = override.color
    if override.icon:
        event.icon = override.icon
    if override.category:
        event.shift_category = override.category
    return event
