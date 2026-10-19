"""Verify the credit-funded generation profile without invoking a model."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import create_app
from backend.services.rag.generation_policy import receipt_path, run_generation_preflight


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checklist", required=True, type=Path)
    args = parser.parse_args(argv)
    app = create_app()
    with app.app_context():
        try:
            # Even missing or malformed checklist attempts revoke prior evidence.
            receipt_path().unlink(missing_ok=True)
            checklist = json.loads(args.checklist.read_text(encoding="utf-8-sig"))
            run_generation_preflight(checklist)
            print("Generation preflight verified for at most 24 hours. No model invocation performed.")
            return 0
        except Exception as exc:
            print(f"Generation preflight failed ({type(exc).__name__}); generation remains blocked.", file=sys.stderr)
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
