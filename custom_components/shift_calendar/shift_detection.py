"""Keyword based shift-type detection.

An ICS event is not assumed to already carry structured shift
information. Instead, the (configurable) shift type keyword lists are
matched against the event summary/description to derive a shift type.
Events that match nothing are still kept as plain calendar events.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .models import ShiftTypeConfig


@dataclass(slots=True)
class _KeywordRule:
    pattern: re.Pattern[str]
    keyword: str
    shift_type: ShiftTypeConfig


def build_keyword_rules(shift_types: list[ShiftTypeConfig]) -> list[_KeywordRule]:
    """Compile keyword match rules, longest keyword first.

    Longest-first avoids a short code like "F" shadowing a more specific
    keyword such as "Frühschicht" when both are configured. Matching uses
    word boundaries (Unicode-aware for German umlauts/ß) so short codes
    like "F" or "N" don't match inside unrelated words.
    """
    rules: list[_KeywordRule] = []
    for shift_type in shift_types:
        for keyword in shift_type.keywords:
            keyword = keyword.strip()
            if not keyword:
                continue
            pattern = re.compile(
                rf"(?<![A-Za-zÄÖÜäöüß0-9]){re.escape(keyword)}(?![A-Za-zÄÖÜäöüß0-9])",
                re.IGNORECASE,
            )
            rules.append(_KeywordRule(pattern=pattern, keyword=keyword, shift_type=shift_type))
    rules.sort(key=lambda rule: len(rule.keyword), reverse=True)
    return rules


def detect_shift(
    summary: str | None,
    description: str | None,
    rules: list[_KeywordRule],
) -> ShiftTypeConfig | None:
    """Return the best matching shift type, or None if nothing matches."""
    haystacks = [text for text in (summary, description) if text]
    for rule in rules:
        for text in haystacks:
            if rule.pattern.search(text):
                return rule.shift_type
    return None
