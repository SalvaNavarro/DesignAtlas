"""Fail-closed Azure demo policy and local, content-free resource evidence.

A receipt is operator-controlled deployment evidence, not an access-control token.
It has no time-based expiry and never substitutes for subscription billing checks.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests
from flask import current_app


class AzurePolicyError(RuntimeError):
    """Azure operations are disabled or the no-cost profile is unverified."""


CHECKS = ("vs_benefit_eligible", "spending_limit_enabled", "no_billable_dependencies",
          "approved_sample_data", "query_admin_keys_separated")


def resource_log(operation: str, status: str, **facts) -> None:
    """Write only explicitly selected operational fields, never SDK bodies."""
    try:
        directory = Path(current_app.config["LOG_ROOT"]) / "azure_resources"
        directory.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(directory / "resources.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8")
        try:
            payload = {"time": datetime.now(timezone.utc).isoformat(), "operation": operation, "status": status,
                       "azure_enabled": current_app.config.get("RAG_AZURE_ENABLED") is True}
            allowed = {"error_type", "sku", "location", "storage_bytes", "documents", "ready", "resource_id", "index", "evidence", "model", "input_tokens", "output_tokens", "reserved_nano_usd"}
            payload.update({key: value for key, value in facts.items() if key in allowed})
            handler.emit(logging.LogRecord("azure_resources", logging.INFO, "", 0, json.dumps(payload), (), None))
        finally:
            handler.close()
    except OSError:
        # Operational telemetry must never disable keyword fallback.
        pass


def assert_azure_enabled() -> None:
    if current_app.config.get("RAG_AZURE_ENABLED") is not True:
        resource_log("gate", "disabled")
        raise AzurePolicyError("Azure operations are disabled; enable explicitly and restart to use Azure.")


def assert_text_profile() -> None:
    if any(str(current_app.config.get(name, "")).strip() for name in
           ("AZURE_OPENAI_EMBEDDING_DEPLOYMENT",)):
        raise AzurePolicyError("Embedding deployments and vectorization are prohibited in the Free text Search profile.")
    if current_app.config.get("RAG_DISABLE_RAW_CONTENT_LOGGING") is not True:
        raise AzurePolicyError("Raw content logging must be disabled.")


def _profile() -> dict:
    assert_azure_enabled()
    assert_text_profile()
    endpoint = str(current_app.config.get("AZURE_SEARCH_ENDPOINT", "")).rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9][a-z0-9-]*\.search\.windows\.net", endpoint):
        raise AzurePolicyError("AZURE_SEARCH_ENDPOINT is required and must be an Azure Search HTTPS endpoint.")
    index = str(current_app.config.get("AZURE_SEARCH_INDEX", ""))
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,127}", index):
        raise AzurePolicyError("A valid dedicated development index name is required.")
    geography = str(current_app.config.get("AZURE_ALLOWED_GEOGRAPHY", "")).strip().lower()
    if not geography or current_app.config.get("RAG_REQUIRE_PRIVATE_NETWORK") is not False:
        raise AzurePolicyError("The Free sample profile requires an approved region and explicit public endpoint allowance.")
    if current_app.config.get("AZURE_AUTH_MODE") != "api_key" or not current_app.config.get("AZURE_SEARCH_API_KEY"):
        raise AzurePolicyError("The prototype requires an API key supplied to this process.")
    return {"endpoint": endpoint, "index": index, "geography": geography}


def receipt_path() -> Path:
    return Path(current_app.config["LOG_ROOT"]) / "azure_resources" / "preflight.json"


def _valid_confirmation_time(value: str) -> bool:
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(value)).total_seconds()
        return age >= 0
    except (ValueError, TypeError):
        return False


def assert_azure_ready(*, for_query: bool = False) -> dict:
    profile = _profile()
    try:
        receipt = json.loads(receipt_path().read_text(encoding="utf-8"))
        valid = (receipt["status"] == "verified" and receipt["profile"] == profile
                 and _valid_confirmation_time(receipt["verified_at"]) and _valid_confirmation_time(receipt["operator_confirmed_at"]))
    except (OSError, ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        resource_log("gate", "unknown", index=profile["index"])
        raise AzurePolicyError("Verified resource preflight and a dated operator checklist matching this configuration are required.")
    if for_query:
        state_path = receipt_path().with_name("index_state.json")
        if state_path.exists():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
                blocked = (state["endpoint"] == profile["endpoint"] and state["index"] == profile["index"]
                           and state["status"] != "ready")
            except (OSError, ValueError, KeyError, TypeError):
                blocked = True
            if blocked:
                raise AzurePolicyError("Index rebuild is incomplete; query through Keyword Retrieval until recovery.")
    return receipt


def run_preflight(checklist: dict, *, inspector=None) -> dict:
    """Verify a Free resource plus dated operator checks, then publish a local receipt."""
    path = receipt_path()
    path.unlink(missing_ok=True)  # A failed recheck must revoke earlier approval.
    try:
        profile = _profile()
        if not all(checklist.get(check) is True for check in CHECKS) or not _valid_confirmation_time(checklist.get("confirmed_at")):
            raise AzurePolicyError("Every operator checklist item needs explicit confirmation with a valid timestamp.")
        resource_id = checklist.get("resource_id", "")
        match = re.fullmatch(r"/subscriptions/[A-Za-z0-9-]+/resourceGroups/[A-Za-z0-9_.-]+/providers/Microsoft.Search/searchServices/([a-z0-9-]+)", resource_id)
        if not match or profile["endpoint"] != f"https://{match[1]}.search.windows.net" or checklist.get("index") != profile["index"]:
            raise AzurePolicyError("Checklist resource and index must match the configured endpoint and index.")
        observed = (inspector or inspect_resource)(resource_id)
        if (observed.get("resource_id", "").lower() != resource_id.lower() or observed.get("sku", "").lower() != "free"
                or observed.get("location", "").lower().replace(" ", "") != profile["geography"] or observed.get("ready") is not True):
            raise AzurePolicyError("Only a ready Free Search resource in the approved region is allowed.")
        if (observed.get("paid_features") is not False or observed.get("indexers") != 0 or observed.get("skillsets") != 0):
            raise AzurePolicyError("Remove model/enrichment/indexer dependencies from the designated Free resource.")
        indexes = observed["indexes"]
        if profile["index"] not in indexes and len(indexes) >= 3:
            raise AzurePolicyError("The Free service has no spare index slot; do not upgrade.")
        if not isinstance(observed.get("storage_bytes"), int) or not 0 <= observed["storage_bytes"] < 45 * 1024 * 1024:
            raise AzurePolicyError("Free storage capacity is unknown or lacks prototype headroom.")
        receipt = {"status": "verified", "profile": profile, "verified_at": datetime.now(timezone.utc).isoformat(),
                   "operator_confirmed_at": checklist["confirmed_at"], "resource": observed}
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        temporary.replace(path)
        resource_log("preflight", "verified", **{k: observed[k] for k in ("resource_id", "sku", "location", "storage_bytes", "documents", "ready")},
                     index=profile["index"], evidence="azure_observation_and_operator_checklist")
        return receipt
    except Exception as exc:
        path.unlink(missing_ok=True)
        resource_log("preflight", "failed", error_type=type(exc).__name__)
        if isinstance(exc, AzurePolicyError):
            raise
        raise AzurePolicyError("Resource preflight failed; required evidence is unknown. Check operator access.") from None


def inspect_resource(resource_id: str) -> dict:
    """Read-only management inspection with operator CLI login; Search data uses its admin key."""
    executable = shutil.which("az")
    if not executable:
        raise AzurePolicyError("Install Azure CLI and sign in as the resource-check operator.")
    completed = subprocess.run([executable, "search", "service", "show", "--ids", resource_id,
                                "--output", "json", "--only-show-errors"], capture_output=True, text=True, timeout=60, check=True)
    service = json.loads(completed.stdout)
    endpoint = str(current_app.config["AZURE_SEARCH_ENDPOINT"]).rstrip("/")
    headers = {"api-key": current_app.config["AZURE_SEARCH_API_KEY"]}

    def read(path):
        response = requests.get(f"{endpoint}/{path}", params={"api-version": "2024-07-01"}, headers=headers, timeout=15)
        response.raise_for_status()
        return response.json()

    indexes = read("indexes")["value"]
    stats = read("servicestats")["counters"]
    return {"resource_id": service["id"], "sku": service["sku"]["name"], "location": service["location"],
            "ready": str(service.get("provisioningState", "")).lower() == "succeeded",
            "indexes": [index["name"] for index in indexes],
            "storage_bytes": stats["storageSize"]["usage"], "documents": stats["documentCount"]["usage"],
            "indexers": len(read("indexers")["value"]), "skillsets": len(read("skillsets")["value"]),
            "paid_features": (service.get("semanticSearch") not in (None, "disabled", "free")
                              or any(index.get("vectorSearch") or index.get("semantic") for index in indexes))}
