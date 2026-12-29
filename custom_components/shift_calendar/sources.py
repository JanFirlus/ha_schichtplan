"""Loading one schedule source, shared by the coordinator and the guided setup."""
from __future__ import annotations

import asyncio
import base64
import binascii
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from pathlib import Path

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import (
    EVENT_WINDOW_FUTURE_DAYS,
    EVENT_WINDOW_PAST_DAYS,
    SOURCE_TYPE_FILE,
    SOURCE_TYPE_TEXT,
    SOURCE_TYPE_UPLOAD,
)
from .exceptions import AuthenticationError, SourceUnavailableError
from .ics_parser import RawEvent, parse_ics
from .models import ICSSourceConfig, ShiftTypeConfig
from .shift_detection import build_keyword_rules, detect_shift
from .text_schedule_parser import parse_text_schedule

_REQUEST_TIMEOUT = 30


async def async_fetch_source(hass: HomeAssistant, source: ICSSourceConfig) -> bytes:
    """Return the raw content of a source."""
    if source.source_type in (SOURCE_TYPE_UPLOAD, SOURCE_TYPE_TEXT):
        if not source.content_b64:
            raise SourceUnavailableError("ICS source unavailable")
        try:
            return base64.b64decode(source.content_b64)
        except (binascii.Error, ValueError) as err:
            raise SourceUnavailableError("ICS source unavailable") from err

    if source.source_type == SOURCE_TYPE_FILE:
        path = Path(source.value)
        exists = await hass.async_add_executor_job(path.is_file)
        if not exists:
            raise SourceUnavailableError("ICS source unavailable")
        try:
            return await hass.async_add_executor_job(path.read_bytes)
        except OSError as err:
            raise SourceUnavailableError("ICS source unavailable") from err

    session = async_get_clientsession(hass)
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


async def async_load_source(
    hass: HomeAssistant, source: ICSSourceConfig, default_tz: tzinfo
) -> list[RawEvent]:
    """Fetch and parse a source, limited to the window the integration keeps."""
    now = dt_util.utcnow()
    parser = parse_text_schedule if source.source_type == SOURCE_TYPE_TEXT else parse_ics
    content = await async_fetch_source(hass, source)
    return await hass.async_add_executor_job(
        parser,
        content,
        now - timedelta(days=EVENT_WINDOW_PAST_DAYS),
        now + timedelta(days=EVENT_WINDOW_FUTURE_DAYS),
        default_tz,
    )


@dataclass(slots=True)
class SourceSummary:
    """What a source contains, shown to the user before it is saved."""

    count: int
    first: datetime | None
    last: datetime | None
    shifts: Counter[str]
    unknown: Counter[str]


def summarize(events: list[RawEvent], shift_types: Iterable[ShiftTypeConfig]) -> SourceSummary:
    rules = build_keyword_rules(list(shift_types))
    shifts: Counter[str] = Counter()
    unknown: Counter[str] = Counter()
    for event in events:
        shift_type = detect_shift(event.summary, event.description, rules)
        if shift_type:
            shifts[shift_type.name] += 1
        else:
            unknown[event.summary or "–"] += 1
    return SourceSummary(
        count=len(events),
        first=events[0].start if events else None,
        last=events[-1].start if events else None,
        shifts=shifts,
        unknown=unknown,
    )
