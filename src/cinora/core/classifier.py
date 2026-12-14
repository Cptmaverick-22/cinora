"""Extension/name based classification. Files are never opened or executed."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from cinora.core.categories import CategoryRegistry
from cinora.core.rules import SortRule, first_matching_rule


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
        for rule in rules:
            if not registry.has_category(rule.category):
                raise ValueError(
                    f"Rule '{rule.name}' targets unknown category '{rule.category}'."
                )
        self.registry = registry
        self.rules = tuple(rules)

    def classify(self, path: Path | str) -> Classification:
        """Classify by file name only."""
        name = Path(path).name
        rule = first_matching_rule(self.rules, name)
        if rule is not None:
            return Classification(rule.category, rule.name)
        return Classification(self.registry.category_for_extension(extension_of(name)))
