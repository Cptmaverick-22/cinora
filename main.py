"""Cinora entry point."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))


def main() -> int:
    try:
        from cinora.app import run
    except ImportError as exc:
        print(f"Cinora could not start because a package is missing: {exc}")
        print("Run:  pip install -r requirements.txt")
        return 1
    return run()


if __name__ == "__main__":
    raise SystemExit(main())