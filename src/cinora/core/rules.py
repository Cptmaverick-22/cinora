"""Custom sorting rules, evaluated before the default extension mapping."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from fnmatch import fnmatchcase


class MatchType(str, Enum):
    """How a rule's pattern is compared to a filename."""

    EXTENSION = "extension"
    NAME_CONTAINS = "name_contains"
    GLOB = "glob"


@dataclass(frozen=True)
class SortRule:
    """Send matching files to ``category``. Matching is case-insensitive."""

    name: str
    match_type: MatchType
    pattern: str
    category: str
    enabled: bool = True

    def matches(self, filename: str) -> bool:
        """True if this rule is enabled and ``filename`` matches the pattern."""
        if not self.enabled or not self.pattern:
            return False
        lowered, pattern = filename.lower(), self.pattern.lower()
        if self.match_type is MatchType.EXTENSION:
            return lowered.endswith("." + pattern.lstrip("."))
        if self.match_type is MatchType.NAME_CONTAINS:
            return pattern in lowered
        return fnmatchcase(lowered, pattern)


def first_matching_rule(rules: Iterable[SortRule], filename: str) -> SortRule | None:
    """First rule (list order = priority) matching ``filename``, or None."""
    return next((rule for rule in rules if rule.matches(filename)), None)
