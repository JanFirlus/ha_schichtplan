"""Shared fixtures.

Uses `pytest-homeassistant-custom-component`, which provides the `hass`
fixture and everything else needed to load a custom_components
integration in tests. Install the `dev` extra from pyproject.toml to run
these (`pip install -e ".[dev]"`).
"""
from __future__ import annotations

import pytest

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Make custom_components/ discoverable in every test."""
    yield


SAMPLE_ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//Test//EN
BEGIN:VEVENT
UID:event-1@example.com
DTSTAMP:20260101T000000Z
DTSTART:20260824T060000Z
DTEND:20260824T140000Z
SUMMARY:Fruehschicht
LOCATION:Werk 1
DESCRIPTION:Regulaere Fruehschicht
END:VEVENT
END:VCALENDAR
"""
