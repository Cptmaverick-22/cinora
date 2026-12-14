import pytest

from cinora.core.categories import DEFAULT_CATEGORIES, OTHERS, CategoryRegistry
from cinora.core.classifier import Classifier, extension_of
from cinora.core.rules import MatchType, SortRule
from cinora.core.validator import InvalidNameError


@pytest.mark.parametrize(
    "category,extensions", [(c, e) for c, e in DEFAULT_CATEGORIES.items() if e]
)
def test_every_default_extension_maps_to_its_category(classifier, category, extensions):
    for ext in extensions:
        assert classifier.classify(f"file.{ext}").category == category
        assert classifier.classify(f"FILE.{ext.upper()}").category == category


@pytest.mark.parametrize("name", ["data.xyz", "README", ".env", "file.", "noext", "x.unknownext"])
def test_unknown_or_missing_extension_goes_to_others(classifier, name):
    assert classifier.classify(name).category == OTHERS


def test_compound_extension_uses_last_suffix(classifier):
    assert classifier.classify("backup.tar.gz").category == "Archives"
    assert extension_of("a.b.C") == "c"


def test_unicode_and_special_names(classifier):
    assert classifier.classify("résumé 日本語 (final) #1.PDF").category == "Documents"
    assert classifier.classify("ünï.mp3").category == "Audio"


def test_registry_extension_moves_between_categories():
    reg = CategoryRegistry()
    reg.assign_extension("Documents", "csv")
    assert reg.category_for_extension("csv") == "Documents"
    assert "csv" not in reg.extensions("Spreadsheets")


def test_registry_add_rename_remove_category():
    reg = CategoryRegistry()
    reg.add_category("Fonts", [".TTF", "otf"])
    assert reg.category_for_extension("ttf") == "Fonts"
    reg.rename_category("Fonts", "Typefaces")
    assert reg.category_for_extension("otf") == "Typefaces"
    reg.remove_category("Typefaces")
    assert reg.category_for_extension("otf") == OTHERS
    with pytest.raises(ValueError):
        reg.remove_category(OTHERS)


@pytest.mark.parametrize("bad", ["", "a/b", "CON", "x.", "a:b", "..", "  "])
def test_unsafe_category_names_rejected(bad):
    with pytest.raises(InvalidNameError):
        CategoryRegistry().add_category(bad)


def test_duplicate_category_name_rejected_case_insensitively():
    with pytest.raises(ValueError):
        CategoryRegistry().add_category("documents")


def test_registry_round_trip():
    reg = CategoryRegistry()
    reg.add_category("Fonts", ["ttf"])
    assert CategoryRegistry.from_dict(reg.to_dict()).to_dict() == reg.to_dict()


def test_custom_rules_take_priority_and_respect_order():
    reg = CategoryRegistry()
    reg.add_category("Invoices")
    rules = [
        SortRule("invoices", MatchType.NAME_CONTAINS, "invoice", "Invoices"),
        SortRule("pdfs", MatchType.EXTENSION, "pdf", "Documents"),
    ]
    clf = Classifier(reg, rules)
    hit = clf.classify("Invoice-2026.pdf")
    assert (hit.category, hit.rule_name) == ("Invoices", "invoices")
    assert clf.classify("notes.pdf").category == "Documents"


def test_glob_rule_and_disabled_rule():
    reg = CategoryRegistry()
    rules = [
        SortRule("shots", MatchType.GLOB, "screenshot*.png", "Images"),
        SortRule("off", MatchType.EXTENSION, "txt", "Code", enabled=False),
    ]
    clf = Classifier(reg, rules)
    assert clf.classify("Screenshot 1.PNG").rule_name == "shots"
    assert clf.classify("a.txt").category == "Documents"


def test_rule_with_unknown_category_rejected():
    rule = SortRule("bad", MatchType.EXTENSION, "x", "Nope")
    with pytest.raises(ValueError):
        Classifier(CategoryRegistry(), [rule])
