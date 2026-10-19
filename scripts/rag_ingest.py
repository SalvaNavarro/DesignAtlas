"""Prepare local documents, verify Free resources, or rebuild the approved demo index."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Support `python scripts/rag_ingest.py` without an installed application package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import create_app
from backend.services.rag.azure_policy import AzurePolicyError, receipt_path, run_preflight
from backend.services.rag.ingestion import RagIngestionError, build_index_documents, upload_to_azure_search


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--upload-azure", action="store_true", help="Rebuild the dedicated development index after preflight.")
    action.add_argument("--preflight-checklist", type=Path, help="Verify Azure resource facts and the dated operator JSON checklist.")
    parser.add_argument("--maintenance-confirmed", action="store_true", help="Confirm queries/editing are paused for a destructive rebuild.")
    args = parser.parse_args(argv)
    if args.upload_azure and not args.maintenance_confirmed:
        parser.error("--upload-azure requires --maintenance-confirmed; pause queries and editing first")
    app = create_app()
    with app.app_context():
        try:
            if args.preflight_checklist:
                receipt_path().unlink(missing_ok=True)
                checklist = json.loads(args.preflight_checklist.read_text(encoding="utf-8-sig"))
                run_preflight(checklist)
                print("Free resource preflight verified for 24 hours; inspect local resource logs.")
            elif args.upload_azure:
                result = upload_to_azure_search()
                print(f"Verified {result['documents_uploaded']} searchable documents; rebuild complete.")
            else:
                print(f"Built {len(build_index_documents())} RAG index documents locally; no Azure calls.")
            return 0
        except (AzurePolicyError, RagIngestionError) as exc:
            print(str(exc), file=sys.stderr)
        except Exception as exc:
            # Never print SDK bodies, credentials, database content, or chained traces.
            print(f"RAG operation failed ({type(exc).__name__}); see sanitized resource logs.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
