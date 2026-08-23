"""Constants for the Shift Calendar integration."""
from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "shift_calendar"
PLATFORMS: Final = ["calendar", "sensor"]

MANIFEST_VERSION: Final = "1.0.0"

# --- Storage ---
STORAGE_VERSION: Final = 1
STORAGE_KEY_TEMPLATE: Final = f"{DOMAIN}_{{entry_id}}"

# --- Config keys (config entry data / options) ---
CONF_PERSON_ID: Final = "person_id"
CONF_PERSON_NAME: Final = "person_name"
CONF_COLOR: Final = "color"
CONF_ICON: Final = "icon"
CONF_TIME_ZONE: Final = "time_zone"
CONF_LOCATION: Final = "location"
CONF_CALENDAR_NAME: Final = "calendar_name"
CONF_ACTIVE: Final = "active"

CONF_SOURCES: Final = "sources"
CONF_SOURCE_ID: Final = "source_id"
CONF_SOURCE_TYPE: Final = "source_type"
CONF_SOURCE_URL: Final = "url"
CONF_SOURCE_FILE: Final = "file_path"
CONF_SOURCE_UPLOAD: Final = "ics_file"
CONF_SOURCE_TEXT: Final = "text_content"
CONF_SOURCE_UPDATE_INTERVAL: Final = "update_interval"
CONF_SOURCE_VERIFY_SSL: Final = "verify_ssl"
CONF_SOURCE_USERNAME: Final = "username"
CONF_SOURCE_PASSWORD: Final = "password"

CONF_SHIFT_TYPES: Final = "shift_types"

SOURCE_TYPE_FILE: Final = "file"
SOURCE_TYPE_URL: Final = "url"
SOURCE_TYPE_UPLOAD: Final = "upload"
SOURCE_TYPE_TEXT: Final = "text"
SOURCE_TYPE_NONE: Final = "none"

MANUAL_SOURCE_ID: Final = "manual"

DEFAULT_UPDATE_INTERVAL_MINUTES: Final = 30
MIN_UPDATE_INTERVAL_MINUTES: Final = 5
DEFAULT_UPDATE_INTERVAL: Final = timedelta(minutes=DEFAULT_UPDATE_INTERVAL_MINUTES)

DEFAULT_COLOR: Final = "#03a9f4"
DEFAULT_ICON: Final = "mdi:calendar-account"

# How far into the past/future events are expanded and cached.
EVENT_WINDOW_PAST_DAYS: Final = 60
EVENT_WINDOW_FUTURE_DAYS: Final = 365
# How far ahead we schedule point-in-time listeners for start/end events.
TRIGGER_LOOKAHEAD_DAYS: Final = 14

# --- Events ---
EVENT_SHIFT_STARTED: Final = f"{DOMAIN}_shift_started"
EVENT_SHIFT_ENDED: Final = f"{DOMAIN}_shift_ended"
EVENT_EVENT_STARTED: Final = f"{DOMAIN}_event_started"
EVENT_EVENT_ENDED: Final = f"{DOMAIN}_event_ended"
EVENT_EVENT_CHANGED: Final = f"{DOMAIN}_event_changed"
EVENT_EVENT_DELETED: Final = f"{DOMAIN}_event_deleted"
EVENT_SCHEDULE_UPDATED: Final = f"{DOMAIN}_schedule_updated"

# --- Shift categories (not tied to a specific work shift, but recognisable) ---
CATEGORY_WORK: Final = "work"
CATEGORY_ABSENCE: Final = "absence"
CATEGORY_FREE: Final = "free"
CATEGORY_OTHER: Final = "other"

STATE_UNKNOWN_SHIFT: Final = "unknown"
STATE_FREE: Final = "free"

# --- Built-in default shift types. Users can add/override via options flow. ---
DEFAULT_SHIFT_TYPES: Final = [
    {
        "id": "early",
        "name": "Frühschicht",
        "keywords": ["Frühschicht", "Früh", "F", "FS"],
        "icon": "mdi:weather-sunset-up",
        "color": "#ffb300",
        "default_start": "06:00",
        "default_end": "14:00",
        "category": CATEGORY_WORK,
    },
    {
        "id": "late",
        "name": "Spätschicht",
        "keywords": ["Spätschicht", "Spät", "S", "SS"],
        "icon": "mdi:weather-sunset-down",
        "color": "#fb8c00",
        "default_start": "14:00",
        "default_end": "22:00",
        "category": CATEGORY_WORK,
    },
    {
        "id": "night",
        "name": "Nachtschicht",
        "keywords": ["Nachtschicht", "Nacht", "N", "NS"],
        "icon": "mdi:weather-night",
        "color": "#3949ab",
        "default_start": "22:00",
        "default_end": "06:00",
        "category": CATEGORY_WORK,
    },
    {
        "id": "on_call",
        "name": "Bereitschaft",
        "keywords": ["Bereitschaft", "Bereitschaftsdienst", "Rufbereitschaft"],
        "icon": "mdi:phone-alert",
        "color": "#8e24aa",
        "default_start": None,
        "default_end": None,
        "category": CATEGORY_WORK,
    },
    {
        "id": "homeoffice",
        "name": "Homeoffice",
        "keywords": ["Homeoffice", "Home Office", "HO"],
        "icon": "mdi:home-account",
        "color": "#00897b",
        "default_start": None,
        "default_end": None,
        "category": CATEGORY_WORK,
    },
    {
        "id": "vacation",
        "name": "Urlaub",
        "keywords": ["Urlaub", "Ferien", "Vacation", "U"],
        "icon": "mdi:beach",
        "color": "#43a047",
        "default_start": None,
        "default_end": None,
        "category": CATEGORY_ABSENCE,
    },
    {
        "id": "sick",
        "name": "Krank",
        "keywords": ["Krank", "Krankheit", "Sick", "AU"],
        "icon": "mdi:emoticon-sick",
        "color": "#e53935",
        "default_start": None,
        "default_end": None,
        "category": CATEGORY_ABSENCE,
    },
    {
        "id": "off",
        "name": "Frei",
        "keywords": ["Frei", "Off", "X"],
        "icon": "mdi:sofa",
        "color": "#757575",
        "default_start": None,
        "default_end": None,
        "category": CATEGORY_FREE,
    },
]

ATTR_PERSON_ID: Final = "person_id"
ATTR_PERSON_NAME: Final = "person_name"
ATTR_SHIFT_ID: Final = "shift_id"
ATTR_SHIFT_NAME: Final = "shift_name"
ATTR_SHIFT_TYPE: Final = "shift_type"
ATTR_SOURCE: Final = "source"
ATTR_ORIGINAL_UID: Final = "original_uid"
ATTR_EVENT_UID: Final = "event_uid"
ATTR_SUMMARY: Final = "summary"
ATTR_DESCRIPTION: Final = "description"
ATTR_LOCATION: Final = "location"
ATTR_START: Final = "start"
ATTR_END: Final = "end"

SERVICE_REFRESH: Final = "refresh"
SERVICE_IMPORT: Final = "import"
SERVICE_CLEAR_OVERRIDES: Final = "clear_overrides"
SERVICE_SET_OVERRIDE: Final = "set_override"
SERVICE_ADD_MANUAL_EVENT: Final = "add_manual_event"
SERVICE_REMOVE_MANUAL_EVENT: Final = "remove_manual_event"

ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
