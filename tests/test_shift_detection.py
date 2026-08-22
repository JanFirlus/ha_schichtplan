"""Tests for keyword based shift-type detection (no Home Assistant runtime required)."""
from __future__ import annotations

from custom_components.shift_calendar.models import ShiftTypeConfig
from custom_components.shift_calendar.shift_detection import build_keyword_rules, detect_shift

SHIFT_TYPES = [
    ShiftTypeConfig(id="early", name="Frühschicht", keywords=["Frühschicht", "Früh", "F"]),
    ShiftTypeConfig(id="late", name="Spätschicht", keywords=["Spätschicht", "Spät", "S"]),
    ShiftTypeConfig(id="night", name="Nachtschicht", keywords=["Nachtschicht", "Nacht", "N"]),
]


def test_full_word_match():
    rules = build_keyword_rules(SHIFT_TYPES)
    result = detect_shift("Frühschicht Halle 3", None, rules)
    assert result is not None
    assert result.id == "early"


def test_short_code_match():
    rules = build_keyword_rules(SHIFT_TYPES)
    result = detect_shift("F", None, rules)
    assert result.id == "early"


def test_longest_keyword_wins_over_short_code():
    rules = build_keyword_rules(SHIFT_TYPES)
    # "Nachtschicht" contains no standalone "N" as its own token boundary match
    # collision case: summary matches both "Nacht" (night) fully and nothing else.
    result = detect_shift("Nachtschicht", None, rules)
    assert result.id == "night"


def test_short_code_does_not_match_inside_word():
    rules = build_keyword_rules(SHIFT_TYPES)
    # "Sonderschicht" should not match keyword "S" just because it starts with S.
    result = detect_shift("Sonderschicht", None, rules)
    assert result is None


def test_no_match_returns_none():
    rules = build_keyword_rules(SHIFT_TYPES)
    assert detect_shift("Teammeeting", "Projektbesprechung", rules) is None


def test_match_falls_back_to_description():
    rules = build_keyword_rules(SHIFT_TYPES)
    result = detect_shift("Termin", "Heute: Spätschicht", rules)
    assert result.id == "late"


def test_case_insensitive_match():
    rules = build_keyword_rules(SHIFT_TYPES)
    result = detect_shift("FRÜHSCHICHT", None, rules)
    assert result.id == "early"
