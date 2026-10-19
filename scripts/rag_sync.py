"""Run one production indexing pass; scheduling belongs to Windows Task Scheduler."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import create_app
from backend.services.rag.sync import synchronize_pending_tasks


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true', help='Single pass (also the default).')
    parser.add_argument('--reconcile', action='store_true', help='Explicit cutover/recovery: reconcile all production tasks and remove orphaned documents.')
    args = parser.parse_args(argv)
    # Nightly pending-only indexing is deliberate. Increasing frequency requires
    # the user's explicit approval; do not restore continuous polling by default.
    app = create_app()
    try:
        with app.app_context():
            result = synchronize_pending_tasks(reconcile=args.reconcile)
        print(f"RAG synchronization: {result['synchronized']} synchronized, {result['failed']} failed.", flush=True)
        return 1 if result['failed'] else 0
    except Exception as exc:
        # SDK exception text can contain credentials or indexed content.
        print(f'RAG synchronization deferred ({type(exc).__name__}); pending work retained.', flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
