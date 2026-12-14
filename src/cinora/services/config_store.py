"""JSON persistence for editable categories and custom sorting rules."""
from __future__ import annotations

import json
import logging
import os
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from cinora.core.categories import CategoryRegistry
from cinora.core.classifier import Classifier
from cinora.core.rules import MatchType, SortRule
from cinora.utils.paths import AppPaths

log = logging.getLogger(__name__)


def _quarantine_json(path: Path) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    target = path.with_name(f"{path.name}.corrupt-{stamp}")
    try:
        path.rename(target)
    except OSError:
        log.exception("Could not quarantine corrupt config file %s", path)


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def load_registry(path: Path) -> CategoryRegistry:
    """Load categories from JSON; fall back to defaults if missing or corrupt."""
    if not path.exists():
        return CategoryRegistry()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Categories config must be a JSON object.")
        return CategoryRegistry.from_dict(raw)
    except (OSError, ValueError, TypeError):
        log.exception("Invalid categories config at %s; using defaults.", path)
        _quarantine_json(path)
        return CategoryRegistry()


def save_registry(path: Path, registry: CategoryRegistry) -> None:
    """Persist categories safely to JSON."""
    _atomic_write_json(path, registry.to_dict())


def load_rules(path: Path, registry: CategoryRegistry) -> list[SortRule]:
    """Load sorting rules from JSON, skipping entries targeting missing categories."""
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("Rules config must be a JSON array.")
        rules: list[SortRule] = []
        for entry in raw:
            if not isinstance(entry, dict):
                raise ValueError("Each rule entry must be a JSON object.")
            category = str(entry["category"])
            if not registry.has_category(category):
                log.warning("Skipping rule '%s': unknown category '%s'.", entry.get("name"), category)
                continue
            rules.append(
                SortRule(
                    name=str(entry["name"]),
                    match_type=MatchType(entry["match_type"]),
                    pattern=str(entry["pattern"]),
                    category=category,
                    enabled=bool(entry.get("enabled", True)),
                )
            )
        return rules
    except (OSError, ValueError, TypeError, KeyError):
        log.exception("Invalid rules config at %s; starting with no custom rules.", path)
        _quarantine_json(path)
        return []


def save_rules(path: Path, rules: Sequence[SortRule]) -> None:
    """Persist sorting rules safely to JSON."""
    payload = [
        {
            "name": rule.name,
            "match_type": MatchType(rule.match_type).value,
            "pattern": rule.pattern,
            "category": rule.category,
            "enabled": rule.enabled,
        }
        for rule in rules
    ]
    _atomic_write_json(path, payload)


def load_classifier(paths: AppPaths) -> tuple[CategoryRegistry, list[SortRule], Classifier]:
    """Load persisted categories + rules and construct a Classifier."""
    registry = load_registry(paths.categories_file)
    rules = load_rules(paths.rules_file, registry)
    return registry, rules, Classifier(registry, rules)
