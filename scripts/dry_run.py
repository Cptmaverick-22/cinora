"""Developer tool: print what Cinora WOULD do to a folder. Never moves anything.

Usage: python scripts/dry_run.py <folder>
A folder argument is mandatory on purpose: development must never touch the
real Downloads folder.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cinora.core.categories import CategoryRegistry  # noqa: E402
from cinora.core.classifier import Classifier  # noqa: E402
from cinora.services.organizer import build_plan, execute_plan  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    plan = build_plan(Path(argv[1]), Classifier(CategoryRegistry()))
    for item in plan.items:
        print(f"[{item.status.value:7}] {item.source.name} -> {item.category}/"
              f"{item.destination.name}  ({item.size} bytes) {item.note}")
    for skipped in plan.skipped:
        print(f"[SKIPPED] {skipped.path.name}: {skipped.reason}")
    report = execute_plan(plan, dry_run=True)
    print(f"\nDry run: {len(report.results)} file(s) would be moved. Nothing was changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
