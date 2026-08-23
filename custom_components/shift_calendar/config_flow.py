"""Config and options flow: add/edit/remove persons via the HA UI.

Each person is one config entry (unique_id = person_id), so persons can
be added, edited and removed independently through
Settings -> Devices & Services -> Shift Calendar, with no YAML required.
"""
from __future__ import annotations

import base64
import zoneinfo
from dataclasses import replace
from datetime import datetime
from typing import Any
from uuid import uuid4

import voluptuous as vol

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from homeassistant.helpers.selector import SelectOptionDict
from homeassistant.util import slugify

from .const import (
    CONF_ACTIVE,
    CONF_CALENDAR_NAME,
    CONF_COLOR,
    CONF_ICON,
    CONF_LOCATION,
    CONF_PERSON_ID,
    CONF_PERSON_NAME,
    CONF_SOURCE_FILE,
    CONF_SOURCE_ID,
    CONF_SOURCE_TEXT,
    CONF_SOURCE_TYPE,
    CONF_SOURCE_UPDATE_INTERVAL,
    CONF_SOURCE_UPLOAD,
    CONF_SOURCE_URL,
    CONF_SOURCE_USERNAME,
    CONF_SOURCE_PASSWORD,
    CONF_TIME_ZONE,
    DEFAULT_COLOR,
    DEFAULT_ICON,
    DEFAULT_SHIFT_TYPES,
    DEFAULT_UPDATE_INTERVAL_MINUTES,
    DOMAIN,
    MIN_UPDATE_INTERVAL_MINUTES,
    SOURCE_TYPE_FILE,
    SOURCE_TYPE_NONE,
    SOURCE_TYPE_TEXT,
    SOURCE_TYPE_UPLOAD,
    SOURCE_TYPE_URL,
)
from .models import EventOverride, ICSSourceConfig, ManualEvent, ShiftTypeConfig
from .storage import ShiftCalendarStore

_TIMEZONE_OPTIONS = [
    SelectOptionDict(value=tz, label=tz) for tz in sorted(zoneinfo.available_timezones())
]


def _localize_naive(value: str, tz_name: str | None) -> str:
    """Interpret a DateTimeSelector value (usually timezone-less) in the person's timezone."""
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is not None:
        return parsed.isoformat()
    try:
        tz = zoneinfo.ZoneInfo(tz_name) if tz_name else zoneinfo.ZoneInfo("UTC")
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, TypeError):
        tz = zoneinfo.ZoneInfo("UTC")
    return parsed.replace(tzinfo=tz).isoformat()


def _read_uploaded_ics(hass: HomeAssistant, file_id: str) -> tuple[str, bytes]:
    """Read an uploaded file's name and content. Runs `process_uploaded_file`'s
    blocking cleanup, so this must be called via `async_add_executor_job`."""
    with process_uploaded_file(hass, file_id) as path:
        return path.name, path.read_bytes()


def _text_source_label(text: str) -> str:
    """First non-empty line of a pasted schedule, used as the source's display value."""
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:100]
    return "Text-Import"


def _encode_text_content(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _person_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_PERSON_NAME, default=defaults.get(CONF_PERSON_NAME, "")): str,
            vol.Required(CONF_COLOR, default=defaults.get(CONF_COLOR, DEFAULT_COLOR)): str,
            vol.Required(CONF_ICON, default=defaults.get(CONF_ICON, DEFAULT_ICON)): selector.IconSelector(),
            vol.Required(
                CONF_TIME_ZONE, default=defaults.get(CONF_TIME_ZONE, "Europe/Berlin")
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(options=_TIMEZONE_OPTIONS, mode=selector.SelectSelectorMode.DROPDOWN)
            ),
            vol.Optional(CONF_LOCATION, default=defaults.get(CONF_LOCATION, "")): str,
            vol.Optional(CONF_CALENDAR_NAME, default=defaults.get(CONF_CALENDAR_NAME, "")): str,
            vol.Required(CONF_ACTIVE, default=defaults.get(CONF_ACTIVE, True)): selector.BooleanSelector(),
        }
    )


def _source_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(
                CONF_SOURCE_TYPE, default=defaults.get(CONF_SOURCE_TYPE, SOURCE_TYPE_URL)
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value=SOURCE_TYPE_URL, label="URL (HTTP/HTTPS)"),
                        SelectOptionDict(value=SOURCE_TYPE_FILE, label="Lokaler Dateipfad"),
                        SelectOptionDict(value=SOURCE_TYPE_UPLOAD, label="Datei hochladen"),
                        SelectOptionDict(value=SOURCE_TYPE_TEXT, label="Text einfügen"),
                        SelectOptionDict(
                            value=SOURCE_TYPE_NONE, label="Kein Import (manueller Kalender)"
                        ),
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(CONF_SOURCE_URL, default=defaults.get(CONF_SOURCE_URL, "")): str,
            vol.Optional(CONF_SOURCE_UPLOAD): selector.FileSelector(
                selector.FileSelectorConfig(accept=".ics,text/calendar")
            ),
            vol.Optional(CONF_SOURCE_TEXT, default=defaults.get(CONF_SOURCE_TEXT, "")): selector.TextSelector(
                selector.TextSelectorConfig(multiline=True)
            ),
            vol.Optional(CONF_SOURCE_USERNAME, default=defaults.get(CONF_SOURCE_USERNAME, "")): str,
            vol.Optional(CONF_SOURCE_PASSWORD, default=""): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
            vol.Required(
                CONF_SOURCE_UPDATE_INTERVAL,
                default=defaults.get(CONF_SOURCE_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_UPDATE_INTERVAL_MINUTES, max=1440, step=5, unit_of_measurement="min"
                )
            ),
        }
    )


class ShiftCalendarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle adding a new person."""

    VERSION = 1

    def __init__(self) -> None:
        self._person_data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            person_id = slugify(user_input[CONF_PERSON_NAME])
            if not person_id:
                errors["base"] = "invalid_name"
            else:
                await self.async_set_unique_id(person_id)
                self._abort_if_unique_id_configured()
                self._person_data = {**user_input, CONF_PERSON_ID: person_id}
                return await self.async_step_source()

        return self.async_show_form(step_id="user", data_schema=_person_schema(), errors=errors)

    async def async_step_source(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            source_type = user_input[CONF_SOURCE_TYPE]
            title = self._person_data[CONF_PERSON_NAME]

            if source_type == SOURCE_TYPE_NONE:
                # Manual calendar: no ICS source configured now. One can
                # always be added later via the options flow, and shifts
                # can be entered directly with shift_calendar.add_manual_event.
                return self.async_create_entry(title=title, data=self._person_data)

            if source_type == SOURCE_TYPE_UPLOAD:
                uploaded_file_id = user_input.get(CONF_SOURCE_UPLOAD)
                if not uploaded_file_id:
                    errors["base"] = "invalid_upload"
                else:
                    try:
                        filename, content = await self.hass.async_add_executor_job(
                            _read_uploaded_ics, self.hass, uploaded_file_id
                        )
                    except ValueError:
                        errors["base"] = "invalid_upload"
                    else:
                        self._person_data["initial_source"] = {
                            CONF_SOURCE_ID: f"source_{uuid4().hex[:8]}",
                            CONF_SOURCE_TYPE: source_type,
                            "value": filename,
                            "content_b64": base64.b64encode(content).decode("ascii"),
                            "update_interval_minutes": int(
                                user_input.get(
                                    CONF_SOURCE_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES
                                )
                            ),
                            CONF_SOURCE_USERNAME: None,
                            CONF_SOURCE_PASSWORD: None,
                        }
                        return self.async_create_entry(title=title, data=self._person_data)
            elif source_type == SOURCE_TYPE_TEXT:
                text = user_input.get(CONF_SOURCE_TEXT, "").strip()
                if not text:
                    errors["base"] = "invalid_text"
                else:
                    self._person_data["initial_source"] = {
                        CONF_SOURCE_ID: f"source_{uuid4().hex[:8]}",
                        CONF_SOURCE_TYPE: source_type,
                        "value": _text_source_label(text),
                        "content_b64": _encode_text_content(text),
                        "update_interval_minutes": int(
                            user_input.get(CONF_SOURCE_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES)
                        ),
                        CONF_SOURCE_USERNAME: None,
                        CONF_SOURCE_PASSWORD: None,
                    }
                    return self.async_create_entry(title=title, data=self._person_data)
            else:
                value = user_input.get(CONF_SOURCE_URL, "").strip()
                if not value:
                    errors["base"] = "invalid_source"
                else:
                    if source_type == SOURCE_TYPE_FILE:
                        value = user_input.get(CONF_SOURCE_FILE) or value

                    self._person_data["initial_source"] = {
                        CONF_SOURCE_ID: f"source_{uuid4().hex[:8]}",
                        CONF_SOURCE_TYPE: source_type,
                        "value": value,
                        "update_interval_minutes": int(
                            user_input.get(CONF_SOURCE_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES)
                        ),
                        CONF_SOURCE_USERNAME: user_input.get(CONF_SOURCE_USERNAME) or None,
                        CONF_SOURCE_PASSWORD: user_input.get(CONF_SOURCE_PASSWORD) or None,
                    }
                    return self.async_create_entry(title=title, data=self._person_data)

        return self.async_show_form(step_id="source", data_schema=_source_schema(), errors=errors)

    @staticmethod
    def async_get_options_flow(config_entry: ConfigEntry) -> "ShiftCalendarOptionsFlow":
        return ShiftCalendarOptionsFlow()


class ShiftCalendarOptionsFlow(OptionsFlow):
    """Edit an existing person: basic settings, sources, shift types, overrides."""

    async def _get_store(self) -> ShiftCalendarStore:
        return self.hass.data[DOMAIN][self.config_entry.entry_id]["store"]

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "basic_settings",
                "add_source",
                "remove_source",
                "update_upload",
                "update_text",
                "add_shift_type",
                "add_manual_event",
                "remove_manual_event",
                "clear_overrides",
            ],
        )

    async def async_step_basic_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            new_data = {**self.config_entry.data, **user_input}
            self.hass.config_entries.async_update_entry(self.config_entry, data=new_data)
            return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="basic_settings", data_schema=_person_schema(dict(self.config_entry.data))
        )

    async def async_step_add_source(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            source_type = user_input[CONF_SOURCE_TYPE]
            if source_type == SOURCE_TYPE_UPLOAD:
                uploaded_file_id = user_input.get(CONF_SOURCE_UPLOAD)
                if not uploaded_file_id:
                    errors["base"] = "invalid_upload"
                else:
                    try:
                        filename, content = await self.hass.async_add_executor_job(
                            _read_uploaded_ics, self.hass, uploaded_file_id
                        )
                    except ValueError:
                        errors["base"] = "invalid_upload"
                    else:
                        store = await self._get_store()
                        sources = store.sources
                        sources.append(
                            ICSSourceConfig(
                                source_id=f"source_{uuid4().hex[:8]}",
                                source_type=source_type,
                                value=filename,
                                content_b64=base64.b64encode(content).decode("ascii"),
                                update_interval_minutes=int(
                                    user_input.get(
                                        CONF_SOURCE_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES
                                    )
                                ),
                            )
                        )
                        await store.async_set_sources(sources)
                        return self.async_create_entry(title="", data={})
            elif source_type == SOURCE_TYPE_TEXT:
                text = user_input.get(CONF_SOURCE_TEXT, "").strip()
                if not text:
                    errors["base"] = "invalid_text"
                else:
                    store = await self._get_store()
                    sources = store.sources
                    sources.append(
                        ICSSourceConfig(
                            source_id=f"source_{uuid4().hex[:8]}",
                            source_type=source_type,
                            value=_text_source_label(text),
                            content_b64=_encode_text_content(text),
                            update_interval_minutes=int(
                                user_input.get(CONF_SOURCE_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES)
                            ),
                        )
                    )
                    await store.async_set_sources(sources)
                    return self.async_create_entry(title="", data={})
            else:
                value = user_input.get(CONF_SOURCE_URL, "").strip()
                if not value:
                    errors["base"] = "invalid_source"
                else:
                    store = await self._get_store()
                    sources = store.sources
                    sources.append(
                        ICSSourceConfig(
                            source_id=f"source_{uuid4().hex[:8]}",
                            source_type=source_type,
                            value=value,
                            update_interval_minutes=int(
                                user_input.get(CONF_SOURCE_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES)
                            ),
                            username=user_input.get(CONF_SOURCE_USERNAME) or None,
                            password=user_input.get(CONF_SOURCE_PASSWORD) or None,
                        )
                    )
                    await store.async_set_sources(sources)
                    return self.async_create_entry(title="", data={})

        return self.async_show_form(step_id="add_source", data_schema=_source_schema(), errors=errors)

    async def async_step_update_text(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Replace a previously pasted text schedule with newly pasted text."""
        store = await self._get_store()
        sources = store.sources
        text_sources = [source for source in sources if source.source_type == SOURCE_TYPE_TEXT]
        if not text_sources:
            return self.async_abort(reason="no_text_sources")

        errors: dict[str, str] = {}
        if user_input is not None:
            text = user_input.get(CONF_SOURCE_TEXT, "").strip()
            if not text:
                errors["base"] = "invalid_text"
            else:
                source_id = user_input["source_id"]
                sources = [
                    replace(
                        source,
                        value=_text_source_label(text),
                        content_b64=_encode_text_content(text),
                    )
                    if source.source_id == source_id
                    else source
                    for source in sources
                ]
                await store.async_set_sources(sources)
                return self.async_create_entry(title="", data={})

        options = [
            SelectOptionDict(value=source.source_id, label=f"{source.source_id} ({source.redacted_value})")
            for source in text_sources
        ]
        schema = vol.Schema(
            {
                vol.Required("source_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options)
                ),
                vol.Required(CONF_SOURCE_TEXT): selector.TextSelector(
                    selector.TextSelectorConfig(multiline=True)
                ),
            }
        )
        return self.async_show_form(step_id="update_text", data_schema=schema, errors=errors)

    async def async_step_update_upload(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Replace a previously uploaded ICS file with a newly uploaded one."""
        store = await self._get_store()
        sources = store.sources
        upload_sources = [source for source in sources if source.source_type == SOURCE_TYPE_UPLOAD]
        if not upload_sources:
            return self.async_abort(reason="no_upload_sources")

        errors: dict[str, str] = {}
        if user_input is not None:
            uploaded_file_id = user_input[CONF_SOURCE_UPLOAD]
            try:
                filename, content = await self.hass.async_add_executor_job(
                    _read_uploaded_ics, self.hass, uploaded_file_id
                )
            except ValueError:
                errors["base"] = "invalid_upload"
            else:
                source_id = user_input["source_id"]
                content_b64 = base64.b64encode(content).decode("ascii")
                sources = [
                    replace(source, value=filename, content_b64=content_b64)
                    if source.source_id == source_id
                    else source
                    for source in sources
                ]
                await store.async_set_sources(sources)
                return self.async_create_entry(title="", data={})

        options = [
            SelectOptionDict(value=source.source_id, label=f"{source.source_id} ({source.redacted_value})")
            for source in upload_sources
        ]
        schema = vol.Schema(
            {
                vol.Required("source_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options)
                ),
                vol.Required(CONF_SOURCE_UPLOAD): selector.FileSelector(
                    selector.FileSelectorConfig(accept=".ics,text/calendar")
                ),
            }
        )
        return self.async_show_form(step_id="update_upload", data_schema=schema, errors=errors)

    async def async_step_remove_source(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        store = await self._get_store()
        sources = store.sources
        if not sources:
            return self.async_abort(reason="no_sources")

        options = [
            SelectOptionDict(value=source.source_id, label=f"{source.source_id} ({source.redacted_value})")
            for source in sources
        ]
        if user_input is not None:
            remove_ids = set(user_input.get("source_ids", []))
            remaining = [source for source in sources if source.source_id not in remove_ids]
            await store.async_set_sources(remaining)
            return self.async_create_entry(title="", data={})

        schema = vol.Schema(
            {
                vol.Required("source_ids"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options, multiple=True)
                )
            }
        )
        return self.async_show_form(step_id="remove_source", data_schema=schema)

    async def async_step_add_shift_type(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            shift_id = slugify(user_input["name"])
            keywords = [kw.strip() for kw in user_input["keywords"].split(",") if kw.strip()]
            if not shift_id or not keywords:
                errors["base"] = "invalid_shift_type"
            else:
                store = await self._get_store()
                shift_types = store.custom_shift_types
                shift_types = [s for s in shift_types if s.id != shift_id]
                shift_types.append(
                    ShiftTypeConfig(
                        id=shift_id,
                        name=user_input["name"],
                        keywords=keywords,
                        icon=user_input.get("icon") or None,
                        color=user_input.get("color") or None,
                        default_start=user_input.get("default_start") or None,
                        default_end=user_input.get("default_end") or None,
                        category=user_input.get("category", "work"),
                    )
                )
                await store.async_set_custom_shift_types(shift_types)
                return self.async_create_entry(title="", data={})

        schema = vol.Schema(
            {
                vol.Required("name"): str,
                vol.Required("keywords"): str,
                vol.Optional("icon", default=""): selector.IconSelector(),
                vol.Optional("color", default=""): str,
                vol.Optional("default_start", default=""): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TIME)
                ),
                vol.Optional("default_end", default=""): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TIME)
                ),
                vol.Required("category", default="work"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value="work", label="Arbeit"),
                            SelectOptionDict(value="absence", label="Abwesenheit"),
                            SelectOptionDict(value="free", label="Frei"),
                            SelectOptionDict(value="other", label="Sonstiges"),
                        ]
                    )
                ),
            }
        )
        return self.async_show_form(step_id="add_shift_type", data_schema=schema, errors=errors)

    async def async_step_add_manual_event(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        store = await self._get_store()
        shift_options = [
            SelectOptionDict(value=item["id"], label=item["name"]) for item in DEFAULT_SHIFT_TYPES
        ] + [
            SelectOptionDict(value=shift_type.id, label=shift_type.name)
            for shift_type in store.custom_shift_types
        ]

        if user_input is not None:
            summary = user_input.get("summary", "").strip()
            if not summary:
                errors["base"] = "invalid_manual_event"
            else:
                try:
                    tz_name = self.config_entry.data.get(CONF_TIME_ZONE)
                    start_iso = _localize_naive(user_input["start"], tz_name)
                    end_iso = _localize_naive(user_input["end"], tz_name)
                except ValueError:
                    errors["base"] = "invalid_manual_event"
                else:
                    await store.async_add_manual_event(
                        ManualEvent(
                            id=uuid4().hex,
                            summary=summary,
                            start=start_iso,
                            end=end_iso,
                            all_day=user_input.get("all_day", False),
                            location=user_input.get("location") or None,
                            description=user_input.get("description") or None,
                            shift_id=user_input.get("shift_id") or None,
                        )
                    )
                    return self.async_create_entry(title="", data={})

        schema = vol.Schema(
            {
                vol.Required("summary"): str,
                vol.Required("start"): selector.DateTimeSelector(),
                vol.Required("end"): selector.DateTimeSelector(),
                vol.Optional("all_day", default=False): selector.BooleanSelector(),
                vol.Optional("shift_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=shift_options)
                ),
                vol.Optional("location", default=""): str,
                vol.Optional("description", default=""): str,
            }
        )
        return self.async_show_form(step_id="add_manual_event", data_schema=schema, errors=errors)

    async def async_step_remove_manual_event(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        store = await self._get_store()
        manual_events = store.manual_events
        if not manual_events:
            return self.async_abort(reason="no_manual_events")

        options = [
            SelectOptionDict(value=event.id, label=f"{event.summary} ({event.start})")
            for event in manual_events
        ]
        if user_input is not None:
            for event_id in user_input.get("event_ids", []):
                await store.async_remove_manual_event(event_id)
            return self.async_create_entry(title="", data={})

        schema = vol.Schema(
            {
                vol.Required("event_ids"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options, multiple=True)
                )
            }
        )
        return self.async_show_form(step_id="remove_manual_event", data_schema=schema)

    async def async_step_clear_overrides(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if user_input.get("confirm"):
                store = await self._get_store()
                await store.async_clear_overrides()
            return self.async_create_entry(title="", data={})

        schema = vol.Schema({vol.Required("confirm", default=False): selector.BooleanSelector()})
        return self.async_show_form(step_id="clear_overrides", data_schema=schema)

