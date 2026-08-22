"""Exceptions raised by the Shift Calendar integration."""
from __future__ import annotations


class ShiftCalendarError(Exception):
    """Base class for all Shift Calendar errors."""


class SourceUnavailableError(ShiftCalendarError):
    """The ICS source (file or URL) could not be reached or read."""


class AuthenticationError(ShiftCalendarError):
    """The ICS source rejected the provided credentials."""


class TimeoutErrorShiftCalendar(ShiftCalendarError):
    """Fetching the ICS source timed out."""


class ParsingError(ShiftCalendarError):
    """The ICS content could not be parsed."""


class UnsupportedRecurrenceError(ShiftCalendarError):
    """An RRULE could not be expanded."""
