import os

import pytest

from cinora.core.categories import CategoryRegistry
from cinora.core.classifier import Classifier
from cinora.core.file_operations import MoveResult, MoveStatus
from cinora.core.validator import PARTIAL_PREFIX
from cinora.core.file_scanner import ScanError, scan_directory
from cinora.core.rules import MatchType, SortRule
from cinora.services.organizer import PlanStatus, build_plan, execute_plan
from conftest import make_file


def tree(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


def test_empty_directory(tmp_path, classifier):
    res = scan_directory(tmp_path, classifier)
    assert res.files == [] and res.skipped == []
    plan = build_plan(tmp_path, classifier)
    assert plan.items == [] and execute_plan(plan).results == []


def test_missing_and_non_directory_roots(tmp_path, classifier):
    with pytest.raises(ScanError):
        scan_directory(tmp_path / "nope", classifier)
    f = make_file(tmp_path / "f.txt")
    with pytest.raises(ScanError):
        scan_directory(f, classifier)


def test_scanner_skips_dirs_temp_files_and_housekeeping(tmp_path, classifier):
    make_file(tmp_path / "ok.pdf")
    make_file(tmp_path / "movie.mp4.crdownload")
    make_file(tmp_path / "x.part")
    make_file(tmp_path / "desktop.ini")
    make_file(tmp_path / f"{PARTIAL_PREFIX}abc")  # leftover from an interrupted copy
    make_file(tmp_path / "Documents" / "already.pdf")  # category folder: never entered
    res = scan_directory(tmp_path, classifier)
    assert [f.path.name for f in res.files] == ["ok.pdf"]
    reasons = {s.path.name: s.reason for s in res.skipped}
    assert reasons["movie.mp4.crdownload"] == "incomplete download"
    assert reasons[f"{PARTIAL_PREFIX}abc"] == "incomplete download"
    assert "desktop.ini" in reasons


def test_scanner_never_follows_symlinks(tmp_path, classifier):
    outside = tmp_path / "outside"
    make_file(outside / "secret.txt")
    root = tmp_path / "dl"
    root.mkdir()
    try:
        os.symlink(outside, root / "linked_dir")
        os.symlink(outside / "secret.txt", root / "linked_file.txt")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    res = scan_directory(root, classifier)
    assert res.files == []
    assert {s.path.name for s in res.skipped} == {"linked_dir", "linked_file.txt"}


def test_plan_and_execute_organises_by_category(tmp_path, classifier):
    for n in ["a.pdf", "b.PNG", "c.zip", "d.unknown", "e"]:
        make_file(tmp_path / n, n.encode())
    plan = build_plan(tmp_path, classifier)
    assert plan.category_counts() == {"Documents": 1, "Images": 1, "Archives": 1, "Others": 2}
    report = execute_plan(plan)
    assert report.completed == 5 and report.failed == 0
    assert tree(tmp_path) == sorted([
        "Archives", "Archives/c.zip", "Documents", "Documents/a.pdf",
        "Images", "Images/b.PNG", "Others", "Others/d.unknown", "Others/e"])


def test_plan_does_not_modify_disk(tmp_path, classifier):
    make_file(tmp_path / "a.pdf")
    before = tree(tmp_path)
    build_plan(tmp_path, classifier)
    assert tree(tmp_path) == before


def test_dry_run_execution_moves_nothing(tmp_path, classifier):
    make_file(tmp_path / "a.pdf")
    before = tree(tmp_path)
    report = execute_plan(build_plan(tmp_path, classifier), dry_run=True)
    assert [r.status for r in report.results] == [MoveStatus.DRY_RUN]
    assert tree(tmp_path) == before


def test_exclusion_is_respected(tmp_path, classifier):
    keep, move = make_file(tmp_path / "keep.pdf"), make_file(tmp_path / "move.pdf")
    plan = build_plan(tmp_path, classifier)
    plan.set_included(keep, False)
    report = execute_plan(plan)
    assert report.completed == 1 and keep.exists() and not move.exists()


def test_plan_marks_conflicts_and_never_overwrites(tmp_path, classifier):
    make_file(tmp_path / "Documents" / "a.pdf", b"OLD")
    make_file(tmp_path / "a.pdf", b"NEW")
    plan = build_plan(tmp_path, classifier)
    item = plan.items[0]
    assert item.status is PlanStatus.RENAME and item.destination.name == "a (1).pdf"
    execute_plan(plan)
    assert (tmp_path / "Documents" / "a.pdf").read_bytes() == b"OLD"
    assert (tmp_path / "Documents" / "a (1).pdf").read_bytes() == b"NEW"


def test_conflict_appearing_after_preview_is_still_safe(tmp_path, classifier):
    make_file(tmp_path / "a.pdf", b"NEW")
    plan = build_plan(tmp_path, classifier)
    make_file(tmp_path / "Documents" / "a.pdf", b"APPEARED LATER")
    report = execute_plan(plan)
    assert report.results[0].renamed
    assert (tmp_path / "Documents" / "a.pdf").read_bytes() == b"APPEARED LATER"


def test_category_folder_blocked_by_file(tmp_path, classifier):
    make_file(tmp_path / "Documents", b"a file named like the folder")
    src = make_file(tmp_path / "a.pdf")
    plan = build_plan(tmp_path, classifier)
    blocked = [i for i in plan.items if i.source == src]
    assert blocked[0].status is PlanStatus.BLOCKED
    report = execute_plan(plan)
    assert src.exists()  # blocked item is never moved
    assert all(r.source != src for r in report.results)


def test_custom_rule_routing(tmp_path):
    reg = CategoryRegistry()
    reg.add_category("Invoices")
    clf = Classifier(reg, [SortRule("inv", MatchType.NAME_CONTAINS, "invoice", "Invoices")])
    make_file(tmp_path / "invoice_1.pdf")
    execute_plan(build_plan(tmp_path, clf))
    assert (tmp_path / "Invoices" / "invoice_1.pdf").exists()


def test_cancellation_stops_before_next_file(tmp_path, classifier):
    for n in "abc":
        make_file(tmp_path / f"{n}.pdf")
    state = {"n": 0}

    def cancel():
        return state["n"] >= 1

    report = execute_plan(build_plan(tmp_path, classifier), cancel=cancel,
                          progress=lambda i, t, r: state.update(n=i))
    assert report.cancelled and report.completed == 1
    assert len(list(tmp_path.glob("*.pdf"))) == 2


def test_observer_called_around_each_move(tmp_path, classifier):
    make_file(tmp_path / "a.pdf")
    events = []

    class Obs:
        def before_move(self, item):
            events.append(("before", item.source.name, item.source.exists()))

        def after_move(self, item, result):
            events.append(("after", result.status))

    execute_plan(build_plan(tmp_path, classifier), observer=Obs())
    assert events == [("before", "a.pdf", True), ("after", MoveStatus.COMPLETED)]


def test_journal_failure_before_move_prevents_the_move(tmp_path, classifier):
    src = make_file(tmp_path / "a.pdf")

    class Broken:
        def before_move(self, item):
            raise RuntimeError("db locked")

        def after_move(self, item, result):
            raise AssertionError("must not be called")

    report = execute_plan(build_plan(tmp_path, classifier), observer=Broken())
    assert report.failed == 1 and src.exists()


def test_failure_of_one_file_does_not_stop_the_rest(tmp_path, classifier, monkeypatch):
    from cinora.services import organizer
    a, b = make_file(tmp_path / "a.pdf"), make_file(tmp_path / "b.pdf")
    real = organizer.move_file

    def flaky(src, *args, **kw):
        if src.name == "a.pdf":
            return MoveResult(MoveStatus.FAILED, src, None, 0, "locked")
        return real(src, *args, **kw)

    monkeypatch.setattr(organizer, "move_file", flaky)
    report = execute_plan(build_plan(tmp_path, classifier))
    assert report.failed == 1 and report.completed == 1 and a.exists() and not b.exists()


def test_inaccessible_root_reported(tmp_path, classifier, monkeypatch):
    def deny(path):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "scandir", deny)
    with pytest.raises(ScanError):
        scan_directory(tmp_path, classifier)
