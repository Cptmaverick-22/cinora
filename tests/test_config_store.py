"""Tests for JSON persistence of categories and custom sorting rules."""
from __future__ import annotations

from cinora.core.categories import CategoryRegistry
from cinora.core.rules import MatchType, SortRule
from cinora.services.config_store import (
    load_classifier,
    load_registry,
    load_rules,
    save_registry,
    save_rules,
)
from cinora.utils.paths import AppPaths


def test_registry_round_trip_and_missing_defaults(tmp_path):
    cfg = tmp_path / "categories.json"
    default_reg = load_registry(cfg)
    assert default_reg.has_category("Documents")

    default_reg.add_category("3D Models", ["stl", "obj"])
    save_registry(cfg, default_reg)

    reloaded = load_registry(cfg)
    assert reloaded.has_category("3D Models")
    assert reloaded.category_for_extension("stl") == "3D Models"


def test_corrupt_registry_is_quarantined_and_falls_back(tmp_path):
    cfg = tmp_path / "categories.json"
    cfg.write_text("{not valid json", encoding="utf-8")

    reg = load_registry(cfg)
    assert reg.has_category("Documents")
    assert not cfg.exists()
    assert list(tmp_path.glob("categories.json.corrupt-*"))


def test_rules_round_trip_and_unknown_category_skipped(tmp_path):
    reg = CategoryRegistry()
    rules_path = tmp_path / "rules.json"
    rules = [
        SortRule("Invoices", MatchType.NAME_CONTAINS, "invoice", "Documents", enabled=True),
        SortRule("Legacy", MatchType.GLOB, "*.tmp2", "RemovedCategory", enabled=True),
    ]
    save_rules(rules_path, rules)

    loaded = load_rules(rules_path, reg)
    assert len(loaded) == 1
    assert loaded[0].name == "Invoices"
    assert loaded[0].match_type is MatchType.NAME_CONTAINS


def test_load_classifier_combines_registry_and_rules(tmp_path):
    paths = AppPaths(tmp_path / "Cinora")
    paths.ensure()
    reg = CategoryRegistry()
    reg.add_category("Invoices", [])
    save_registry(paths.categories_file, reg)
    save_rules(
        paths.rules_file,
        [SortRule("InvoicePDF", MatchType.NAME_CONTAINS, "invoice", "Invoices")],
    )

    loaded_reg, loaded_rules, classifier = load_classifier(paths)
    assert loaded_reg.has_category("Invoices")
    assert len(loaded_rules) == 1
    assert classifier.classify("monthly_invoice.pdf").category == "Invoices"
