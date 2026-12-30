"""Config and options flow: add/edit/remove persons via the HA UI.

Each person is one config entry (unique_id = person_id), so persons can
be added, edited and removed independently through
Settings -> Devices & Services -> Shift2Family ICS, with no YAML required.
"""
from __future__ import annotations

import base64
import re
import zoneinfo
from collections import Counter
from dataclasses import replace
from datetime import datetime, tzinfo
from typing import Any
from uuid import uuid4

import voluptuous as vol

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from homeassistant.helpers.selector import SelectOptionDict
from homeassistant.util import dt as dt_util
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
    SOURCE_TYPE_TEXT,
    SOURCE_TYPE_UPLOAD,
    SOURCE_TYPE_URL,
)
from .exceptions import AuthenticationError, ParsingError, SourceUnavailableError
from .ics_parser import RawEvent
from .models import ICSSourceConfig, ManualEvent, ShiftTypeConfig
from .sources import async_load_source, summarize
from .storage import ShiftCalendarStore

_SOURCE_MENU = ["source_url", "source_upload", "source_text", "source_file"]

_MARKDOWN_RE = re.compile(r"[\\`*_\[\]<>#|]")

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


def _text_content(text: str) -> dict[str, str]:
    """Source fields for a pasted schedule; its first line serves as the label."""
    label = next((line.strip()[:100] for line in text.splitlines() if line.strip()), "Text-Import")
    return {"value": label, "content_b64": base64.b64encode(text.encode("utf-8")).decode("ascii")}


def _new_source_id() -> str:
    return f"source_{uuid4().hex[:8]}"


def _zone(name: str | None) -> tzinfo:
    try:
        return zoneinfo.ZoneInfo(name or "")
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return dt_util.get_default_time_zone()


def _to_hex(rgb: list[int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _to_rgb(color: str) -> list[int]:
    """Colors were free text before, so anything may be stored."""
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})", color.strip())
    return list(bytes.fromhex(match[1] if match else DEFAULT_COLOR[1:]))


def _person_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_PERSON_NAME, default=defaults.get(CONF_PERSON_NAME, "")): str,
            vol.Required(
                CONF_COLOR, default=_to_rgb(defaults.get(CONF_COLOR, DEFAULT_COLOR))
            ): selector.ColorRGBSelector(),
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


def _url_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_SOURCE_URL, default=defaults.get(CONF_SOURCE_URL, "")): str,
            vol.Optional(
                CONF_SOURCE_USERNAME, default=defaults.get(CONF_SOURCE_USERNAME, "")
            ): str,
            vol.Optional(CONF_SOURCE_PASSWORD, default=""): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
            _interval_key(defaults): _INTERVAL_SELECTOR,
        }
    )


def _file_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_SOURCE_FILE, default=defaults.get(CONF_SOURCE_FILE, "")): str,
            _interval_key(defaults): _INTERVAL_SELECTOR,
        }
    )


def _interval_key(defaults: dict[str, Any]) -> vol.Required:
    return vol.Required(
        CONF_SOURCE_UPDATE_INTERVAL,
        default=defaults.get(CONF_SOURCE_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES),
    )


_INTERVAL_SELECTOR = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=MIN_UPDATE_INTERVAL_MINUTES, max=1440, step=5, unit_of_measurement="min"
    )
)
_ICS_SELECTOR = selector.FileSelector(selector.FileSelectorConfig(accept=".ics,text/calendar"))
_TEXT_SELECTOR = selector.TextSelector(selector.TextSelectorConfig(multiline=True))


def _normalize_url(url: str) -> str:
    """Calendar apps hand out webcal:// links, which are plain HTTPS."""
    url = url.strip()
    for scheme in ("webcal://", "webcals://"):
        if url.lower().startswith(scheme):
            return f"https://{url[len(scheme):]}"
    return url


def _format_counts(counts: Counter[str], limit: int = 8) -> str:
    """Markdown list, most frequent first. The titles come from the imported file."""
    lines = [
        f"- {_MARKDOWN_RE.sub(_escape, name[:60])}: {count}"
        for name, count in counts.most_common(limit)
    ]
    if len(counts) > limit:
        lines.append(f"- … (+{len(counts) - limit})")
    return "\n".join(lines) or "–"


def _escape(match: re.Match[str]) -> str:
    return "\\" + match[0]


class _SourceSteps:
    """Guided import: choose a source, enter only what it needs, check it, confirm.

    Shared by the config flow (first source of a new person) and the options
    flow (further sources). Nothing is saved before the summary is confirmed.
    """

    hass: HomeAssistant
    _source: ICSSourceConfig | None = None
    _events: list[RawEvent] = []
    # Step id of the source menu, so that the summary can lead back to it
    _menu_step: str

    def _time_zone(self) -> str | None:
        raise NotImplementedError

    def _custom_shift_types(self) -> list[ShiftTypeConfig]:
        return []

    async def _async_save_source(self, source: ICSSourceConfig) -> ConfigFlowResult:
        raise NotImplementedError

    async def _async_check(
        self, source: ICSSourceConfig, unavailable: str = "cannot_connect"
    ) -> tuple[list[RawEvent], str | None]:
        """Load the source once. Returns its events and an error key."""
        try:
            events = await async_load_source(self.hass, source, _zone(self._time_zone()))
        except AuthenticationError:
            return [], "invalid_auth"
        except SourceUnavailableError:
            return [], unavailable
        except (ParsingError, UnicodeDecodeError):
            is_text = source.source_type == SOURCE_TYPE_TEXT
            return [], "invalid_text" if is_text else "invalid_ics"
        return events, None

    async def _async_review(
        self, source: ICSSourceConfig, errors: dict[str, str], unavailable: str = "cannot_connect"
    ) -> ConfigFlowResult | None:
        """Continue to the summary, or fill `errors` and return None."""
        events, error = await self._async_check(source, unavailable)
        if error:
            errors["base"] = error
            return None
        self._source, self._events = source, events
        return await (self.async_step_review_source() if events else self.async_step_empty_source())

    async def async_step_empty_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="empty_source", menu_options=[self._menu_step, "confirm_source"]
        )

    async def async_step_review_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        shift_types = [ShiftTypeConfig.from_dict(item) for item in DEFAULT_SHIFT_TYPES]
        summary = summarize(self._events, shift_types + self._custom_shift_types())
        zone = _zone(self._time_zone())
        return self.async_show_menu(
            step_id="review_source",
            menu_options=["confirm_source", self._menu_step],
            description_placeholders={
                "count": str(summary.count),
                "first": summary.first.astimezone(zone).date().isoformat(),
                "last": summary.last.astimezone(zone).date().isoformat(),
                "shifts": _format_counts(summary.shifts),
                "unknown": _format_counts(summary.unknown),
            },
        )

    async def async_step_confirm_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._source is not None
        return await self._async_save_source(self._source)

    async def async_step_source_url(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = _normalize_url(user_input[CONF_SOURCE_URL])
            if not url.lower().startswith(("http://", "https://")):
                errors["base"] = "invalid_url"
            else:
                source = ICSSourceConfig(
                    source_id=_new_source_id(),
                    source_type=SOURCE_TYPE_URL,
                    value=url,
                    update_interval_minutes=int(user_input[CONF_SOURCE_UPDATE_INTERVAL]),
                    username=user_input.get(CONF_SOURCE_USERNAME) or None,
                    password=user_input.get(CONF_SOURCE_PASSWORD) or None,
                )
                if result := await self._async_review(source, errors):
                    return result
        return self.async_show_form(
            step_id="source_url", data_schema=_url_schema(user_input or {}), errors=errors
        )

    async def async_step_source_file(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            source = ICSSourceConfig(
                source_id=_new_source_id(),
                source_type=SOURCE_TYPE_FILE,
                value=user_input[CONF_SOURCE_FILE].strip(),
                update_interval_minutes=int(user_input[CONF_SOURCE_UPDATE_INTERVAL]),
            )
            if result := await self._async_review(source, errors, "file_not_found"):
                return result
        return self.async_show_form(
            step_id="source_file", data_schema=_file_schema(user_input or {}), errors=errors
        )

    async def async_step_source_upload(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            content = await self._async_read_upload(user_input[CONF_SOURCE_UPLOAD], errors)
            if content:
                source = ICSSourceConfig(
                    source_id=_new_source_id(), source_type=SOURCE_TYPE_UPLOAD, **content
                )
                if result := await self._async_review(source, errors):
                    return result
        return self.async_show_form(
            step_id="source_upload",
            data_schema=vol.Schema({vol.Required(CONF_SOURCE_UPLOAD): _ICS_SELECTOR}),
            errors=errors,
        )

    async def async_step_source_text(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        text = (user_input or {}).get(CONF_SOURCE_TEXT, "")
        if user_input is not None:
            source = ICSSourceConfig(
                source_id=_new_source_id(), source_type=SOURCE_TYPE_TEXT, **_text_content(text)
            )
            if result := await self._async_review(source, errors):
                return result
        return self.async_show_form(
            step_id="source_text",
            data_schema=vol.Schema(
                {vol.Required(CONF_SOURCE_TEXT, default=text): _TEXT_SELECTOR}
            ),
            errors=errors,
        )

    async def _async_read_upload(
        self, file_id: str, errors: dict[str, str]
    ) -> dict[str, str] | None:
        try:
            filename, content = await self.hass.async_add_executor_job(
                _read_uploaded_ics, self.hass, file_id
            )
        except ValueError:
            errors["base"] = "invalid_upload"
            return None
        return {"value": filename, "content_b64": base64.b64encode(content).decode("ascii")}


class ShiftCalendarConfigFlow(_SourceSteps, ConfigFlow, domain=DOMAIN):
    """Handle adding a new person."""

    VERSION = 1
    _menu_step = "source"

    def __init__(self) -> None:
        self._person_data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            person_id = slugify(user_input[CONF_PERSON_NAME])
            if not person_id:
                errors["base"] = "invalid_name"
            else:
                # A dialog abandoned by closing the browser must not block a new attempt
                await self.async_set_unique_id(person_id, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                self._person_data = {
                    CONF_PERSON_ID: person_id,
                    CONF_PERSON_NAME: user_input[CONF_PERSON_NAME],
                    CONF_COLOR: _to_hex(user_input[CONF_COLOR]),
                    CONF_ICON: DEFAULT_ICON,
                    CONF_TIME_ZONE: self.hass.config.time_zone,
                    CONF_ACTIVE: True,
                }
                return await self.async_step_source()

        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_PERSON_NAME, default=defaults.get(CONF_PERSON_NAME, "")): str,
                vol.Required(
                    CONF_COLOR, default=defaults.get(CONF_COLOR, _to_rgb(DEFAULT_COLOR))
                ): selector.ColorRGBSelector(),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_source(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="source", menu_options=[*_SOURCE_MENU, "no_source"])

    async def async_step_no_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manual calendar: a source can be added later via the options flow."""
        return self._create()

    def _time_zone(self) -> str | None:
        return self._person_data[CONF_TIME_ZONE]

    async def _async_save_source(self, source: ICSSourceConfig) -> ConfigFlowResult:
        self._person_data["initial_source"] = source.to_dict()
        return self._create()

    def _create(self) -> ConfigFlowResult:
        return self.async_create_entry(
            title=self._person_data[CONF_PERSON_NAME], data=self._person_data
        )

    @staticmethod
    def async_get_options_flow(config_entry: ConfigEntry) -> "ShiftCalendarOptionsFlow":
        return ShiftCalendarOptionsFlow()


class ShiftCalendarOptionsFlow(_SourceSteps, OptionsFlow):
    """Edit an existing person: basic settings, sources, shift types, overrides."""

    _menu_step = "add_source"

    def _time_zone(self) -> str | None:
        return self.config_entry.data.get(CONF_TIME_ZONE)

    def _custom_shift_types(self) -> list[ShiftTypeConfig]:
        return self._store.custom_shift_types

    async def _async_save_source(self, source: ICSSourceConfig) -> ConfigFlowResult:
        await self._store.async_set_sources([*self._store.sources, source])
        return self._finish()

    def _finish(self) -> ConfigFlowResult:
        """Close the dialog and load the change. The options themselves never
        change, so Home Assistant would not reload the entry on its own."""
        self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
        return self.async_create_entry(title="", data={})

    @property
    def _store(self) -> ShiftCalendarStore:
        return self.hass.data[DOMAIN][self.config_entry.entry_id]["store"]

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Offer only what applies to this person."""
        source_types = {source.source_type for source in self._store.sources}
        options = {
            "update_upload": SOURCE_TYPE_UPLOAD in source_types,
            "update_text": SOURCE_TYPE_TEXT in source_types,
            "add_source": True,
            "remove_source": bool(source_types),
            "add_manual_event": True,
            "remove_manual_event": bool(self._store.manual_events),
            "add_shift_type": True,
            "clear_overrides": bool(self._store.overrides),
            "basic_settings": True,
        }
        return self.async_show_menu(
            step_id="init", menu_options=[step for step, applies in options.items() if applies]
        )

    async def async_step_add_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(step_id="add_source", menu_options=_SOURCE_MENU)

    async def async_step_basic_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            user_input = {**user_input, CONF_COLOR: _to_hex(user_input[CONF_COLOR])}
            new_data = {**self.config_entry.data, **user_input}
            self.hass.config_entries.async_update_entry(self.config_entry, data=new_data)
            return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="basic_settings", data_schema=_person_schema(dict(self.config_entry.data))
        )

    async def async_step_update_text(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace a previously pasted text schedule with newly pasted text."""
        errors: dict[str, str] = {}
        text = (user_input or {}).get(CONF_SOURCE_TEXT, "")
        if user_input is not None and await self._async_replace_content(
            user_input[CONF_SOURCE_ID], _text_content(text), errors
        ):
            return self._finish()

        schema = vol.Schema(
            {
                **self._source_choice(SOURCE_TYPE_TEXT, user_input),
                vol.Required(CONF_SOURCE_TEXT, default=text): _TEXT_SELECTOR,
            }
        )
        return self.async_show_form(step_id="update_text", data_schema=schema, errors=errors)

    async def async_step_update_upload(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace a previously uploaded ICS file with a newly uploaded one."""
        errors: dict[str, str] = {}
        if user_input is not None:
            content = await self._async_read_upload(user_input[CONF_SOURCE_UPLOAD], errors)
            if content and await self._async_replace_content(
                user_input[CONF_SOURCE_ID], content, errors
            ):
                return self._finish()

        schema = vol.Schema(
            {
                **self._source_choice(SOURCE_TYPE_UPLOAD, user_input),
                vol.Required(CONF_SOURCE_UPLOAD): _ICS_SELECTOR,
            }
        )
        return self.async_show_form(step_id="update_upload", data_schema=schema, errors=errors)

    def _source_choice(self, source_type: str, user_input: dict[str, Any] | None) -> dict:
        """Source selector, preset so that a single source needs no choice."""
        options = [
            SelectOptionDict(value=source.source_id, label=source.redacted_value)
            for source in self._store.sources
            if source.source_type == source_type
        ]
        default = (user_input or {}).get(CONF_SOURCE_ID, options[0]["value"])
        return {
            vol.Required(CONF_SOURCE_ID, default=default): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options)
            )
        }

    async def _async_replace_content(
        self, source_id: str, content: dict[str, str], errors: dict[str, str]
    ) -> bool:
        """Store new content only if it can be read, so that a wrong file does no harm."""
        sources = [
            replace(source, **content) if source.source_id == source_id else source
            for source in self._store.sources
        ]
        updated = next(source for source in sources if source.source_id == source_id)
        _, error = await self._async_check(updated)
        if error:
            errors["base"] = error
            return False
        await self._store.async_set_sources(sources)
        return True

    async def async_step_remove_source(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        store = self._store
        sources = store.sources
        options = [
            SelectOptionDict(value=source.source_id, label=source.redacted_value)
            for source in sources
        ]
        if user_input is not None:
            remove_ids = set(user_input.get("source_ids", []))
            remaining = [source for source in sources if source.source_id not in remove_ids]
            await store.async_set_sources(remaining)
            return self._finish()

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
                store = self._store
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
                return self._finish()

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
        store = self._store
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
                    return self._finish()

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
        store = self._store
        manual_events = store.manual_events
        options = [
            SelectOptionDict(value=event.id, label=f"{event.summary} ({event.start})")
            for event in manual_events
        ]
        if user_input is not None:
            for event_id in user_input.get("event_ids", []):
                await store.async_remove_manual_event(event_id)
            return self._finish()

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
                store = self._store
                await store.async_clear_overrides()
            return self._finish()

        schema = vol.Schema({vol.Required("confirm", default=False): selector.BooleanSelector()})
        return self.async_show_form(step_id="clear_overrides", data_schema=schema)

