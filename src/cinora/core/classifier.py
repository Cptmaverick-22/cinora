"""Extension/name based classification. Files are never opened or executed."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from cinora.core.categories import CategoryRegistry
from cinora.core.rules import MatchType, SortRule


@dataclass(frozen=True)
class Classification:
    """Result of classifying one file."""

    category: str
    rule_name: str | None = None


def extension_of(filename: str) -> str:
    """Lower-case final extension without the dot ('' if none)."""
    suffix = Path(filename).suffix
    return suffix[1:].lower() if suffix else ""


class Classifier:
    """Applies custom rules first, then the registry's extension mapping."""

    def __init__(
        self, registry: CategoryRegistry, rules: Sequence[SortRule] = ()
    ) -> None:
        compiled: list[tuple[SortRule, MatchType, str]] = []
        for rule in rules:
            if not registry.has_category(rule.category):
                raise ValueError(
                    f"Rule '{rule.name}' targets unknown category '{rule.category}'."
                )
            if rule.enabled and rule.pattern:
                mtype = MatchType(rule.match_type)
                lowered = rule.pattern.lower()
                if mtype is MatchType.EXTENSION:
                    lowered = "." + lowered.lstrip(".")
                compiled.append((rule, mtype, lowered))
        self.registry = registry
        self.rules = tuple(rules)
        self._compiled = tuple(compiled)

    def classify(self, path: Path | str) -> Classification:
        """Classify by file name only."""
        name = Path(path).name
        lowered = name.lower()
        for rule, mtype, pattern in self._compiled:
            if mtype is MatchType.EXTENSION:
                matched = lowered.endswith(pattern)
            elif mtype is MatchType.NAME_CONTAINS:
                matched = pattern in lowered
            else:
                matched = fnmatchcase(lowered, pattern)
            if matched:
                return Classification(rule.category, rule.name)
        return Classification(self.registry.category_for_extension(extension_of(name)))
