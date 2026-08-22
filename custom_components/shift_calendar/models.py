"""Data models used across the Shift Calendar integration.

These are plain dataclasses so they can be freely passed between the
coordinator, entities, storage layer and diagnostics without depending on
Home Assistant internals. They are intentionally structured so future
source types (CalDAV, Google Calendar, REST APIs, ...) and future
derived features (statistics, working-time calculation, ...) can be
added without reshaping the core model.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


def _stable_override_key(event_uid: str, recurrence_id: str | None) -> str:
    """Build the stable key used to persist an override.

    Overrides must survive re-imports of the same ICS source, so they are
    keyed by the event UID (and recurrence id for a single changed
    instance of a recurring event) rather than any transient list index.
    """
    return f"{event_uid}|{recurrence_id or ''}"


@dataclass(slots=True)
class ShiftTypeConfig:
    """Definition of a shift type used for keyword based detection."""

    id: str
    name: str
    keywords: list[str] = field(default_factory=list)
    icon: str | None = None
    color: str | None = None
    default_start: str | None = None  # "HH:MM"
    default_end: str | None = None  # "HH:MM"
    category: str = "other"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "keywords": list(self.keywords),
            "icon": self.icon,
            "color": self.color,
            "default_start": self.default_start,
            "default_end": self.default_end,
            "category": self.category,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ShiftTypeConfig":
        return cls(
            id=data["id"],
            name=data.get("name", data["id"]),
            keywords=list(data.get("keywords", [])),
            icon=data.get("icon"),
            color=data.get("color"),
            default_start=data.get("default_start"),
            default_end=data.get("default_end"),
            category=data.get("category", "other"),
        )


@dataclass(slots=True)
class ICSSourceConfig:
    """A single ICS source belonging to a person.

    A person may have more than one source (e.g. shift plan + vacation
    calendar); their events are merged into one calendar entity.
    """

    source_id: str
    source_type: str  # "file" | "url" | "upload" (future: "caldav", "rest", ...)
    value: str  # file path, URL, or (for "upload") the uploaded file's name
    update_interval_minutes: int = 30
    verify_ssl: bool = True
    username: str | None = None
    password: str | None = None
    name: str | None = None
    content_b64: str | None = None  # "upload" only: base64-encoded ICS content

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "source_type": self.source_type,
            "value": self.value,
            "update_interval_minutes": self.update_interval_minutes,
            "verify_ssl": self.verify_ssl,
            "username": self.username,
            "password": self.password,
            "name": self.name,
            "content_b64": self.content_b64,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ICSSourceConfig":
        return cls(
            source_id=data["source_id"],
            source_type=data["source_type"],
            value=data["value"],
            update_interval_minutes=data.get("update_interval_minutes", 30),
            verify_ssl=data.get("verify_ssl", True),
            username=data.get("username"),
            password=data.get("password"),
            name=data.get("name"),
            content_b64=data.get("content_b64"),
        )

    @property
    def redacted_value(self) -> str:
        """Value safe to log/persist in diagnostics (no credentials, no query string)."""
        if self.source_type != "url":
            return self.value
        # Strip everything that could carry a token/credential.
        scheme_sep = self.value.find("://")
        if scheme_sep == -1:
            return "url"
        rest = self.value[scheme_sep + 3 :]
        # drop userinfo@ if present
        at = rest.find("@")
        if at != -1 and "/" not in rest[:at]:
            rest = rest[at + 1 :]
        host = rest.split("/", 1)[0].split("?", 1)[0]
        return f"{self.value[:scheme_sep]}://{host}/***"


@dataclass(slots=True)
class EventOverride:
    """User-defined override for a single imported event or instance."""

    event_uid: str
    recurrence_id: str | None = None
    name: str | None = None
    shift_id: str | None = None
    start: str | None = None  # ISO datetime, overrides parsed start
    end: str | None = None  # ISO datetime, overrides parsed end
    color: str | None = None
    icon: str | None = None
    category: str | None = None
    ignored: bool = False
    label: str | None = None

    @property
    def key(self) -> str:
        return _stable_override_key(self.event_uid, self.recurrence_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_uid": self.event_uid,
            "recurrence_id": self.recurrence_id,
            "name": self.name,
            "shift_id": self.shift_id,
            "start": self.start,
            "end": self.end,
            "color": self.color,
            "icon": self.icon,
            "category": self.category,
            "ignored": self.ignored,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EventOverride":
        return cls(
            event_uid=data["event_uid"],
            recurrence_id=data.get("recurrence_id"),
            name=data.get("name"),
            shift_id=data.get("shift_id"),
            start=data.get("start"),
            end=data.get("end"),
            color=data.get("color"),
            icon=data.get("icon"),
            category=data.get("category"),
            ignored=data.get("ignored", False),
            label=data.get("label"),
        )


@dataclass(slots=True)
class ManualEvent:
    """A shift/event entered directly in Home Assistant, with no ICS source.

    Lets a person's calendar be populated (fully, or in addition to an
    ICS import) without ever configuring an ICS source, e.g. for someone
    whose schedule isn't published anywhere machine-readable.
    """

    id: str
    summary: str
    start: str  # ISO datetime
    end: str  # ISO datetime
    all_day: bool = False
    description: str | None = None
    location: str | None = None
    shift_id: str | None = None
    color: str | None = None
    icon: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "summary": self.summary,
            "start": self.start,
            "end": self.end,
            "all_day": self.all_day,
            "description": self.description,
            "location": self.location,
            "shift_id": self.shift_id,
            "color": self.color,
            "icon": self.icon,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ManualEvent":
        return cls(
            id=data["id"],
            summary=data["summary"],
            start=data["start"],
            end=data["end"],
            all_day=data.get("all_day", False),
            description=data.get("description"),
            location=data.get("location"),
            shift_id=data.get("shift_id"),
            color=data.get("color"),
            icon=data.get("icon"),
        )


@dataclass(slots=True)
class ShiftEvent:
    """A single, fully resolved calendar/shift occurrence.

    This is the shape produced by the coordinator after parsing,
    shift-detection and override application. It is consumed by the
    calendar entity, sensors, the event system and the Lovelace card
    (via websocket/calendar API).
    """

    person_id: str
    person_name: str
    source_id: str
    uid: str  # stable, coordinator-wide unique id: f"{source_id}:{original_uid}:{recurrence_id or ''}"
    original_uid: str
    recurrence_id: str | None
    summary: str
    description: str | None
    location: str | None
    start: datetime
    end: datetime
    all_day: bool
    shift_id: str | None
    shift_name: str | None
    shift_category: str | None
    color: str | None
    icon: str | None
    ignored: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "person_id": self.person_id,
            "person_name": self.person_name,
            "source_id": self.source_id,
            "uid": self.uid,
            "original_uid": self.original_uid,
            "recurrence_id": self.recurrence_id,
            "summary": self.summary,
            "description": self.description,
            "location": self.location,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "all_day": self.all_day,
            "shift_id": self.shift_id,
            "shift_name": self.shift_name,
            "shift_category": self.shift_category,
            "color": self.color,
            "icon": self.icon,
            "ignored": self.ignored,
        }

    def event_payload(self) -> dict[str, Any]:
        """Payload shape used for bus events (shift_calendar_event_*)."""
        return {
            "person_id": self.person_id,
            "person_name": self.person_name,
            "event_uid": self.uid,
            "original_uid": self.original_uid,
            "summary": self.summary,
            "description": self.description,
            "location": self.location,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "shift_id": self.shift_id,
            "shift_type": self.shift_id,
            "shift_name": self.shift_name,
        }

    def shift_payload(self) -> dict[str, Any]:
        """Payload shape used for bus events (shift_calendar_shift_*)."""
        return {
            "person_id": self.person_id,
            "person_name": self.person_name,
            "shift_id": self.shift_id,
            "shift_type": self.shift_id,
            "shift_name": self.shift_name,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "uid": self.uid,
        }
