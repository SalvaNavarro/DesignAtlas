"""Fresh, operator-verified credit and regional model evidence, separate from Search."""
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
import json
from pathlib import Path
import re
import shutil
import subprocess
from flask import current_app
from backend.services.rag.azure_policy import AzurePolicyError, assert_azure_enabled, resource_log
from backend.services.rag.generation_budget import BudgetLedger

MODELS = {"gpt-4.1-mini": "2025-04-14", "gpt-4o-mini": "2024-07-18"}
CHECKS = ("vs_50_credit_confirmed", "no_separately_billed_services", "approved_llm_processing",
          "single_budget_authority", "prices_verified", "billing_period_verified")


def receipt_path():
    return Path(current_app.config["LOG_ROOT"]) / "azure_resources" / "generation_preflight.json"


def _fresh(value):
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(value)).total_seconds()
    return 0 <= age < 86400


def configured_profile():
    endpoint = str(current_app.config.get("AZURE_OPENAI_ENDPOINT", "")).rstrip("/")
    deployment = str(current_app.config.get("AZURE_OPENAI_CHAT_DEPLOYMENT", ""))
    geography = str(current_app.config.get("AZURE_ALLOWED_GEOGRAPHY", "")).replace(" ", "").lower()
    if not re.fullmatch(r"https://[a-z0-9][a-z0-9-]*\.openai\.azure\.com", endpoint):
        raise AzurePolicyError("A valid Azure OpenAI HTTPS endpoint is required.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", deployment) or not geography:
        raise AzurePolicyError("A deployment and approved geography are required.")
    return {"endpoint": endpoint, "deployment": deployment, "geography": geography}


def assert_generation_ready():
    assert_azure_enabled()
    try:
        receipt = json.loads(receipt_path().read_text(encoding="utf-8"))
        profile = receipt["profile"]
        if (not _fresh(receipt["verified_at"]) or not _fresh(receipt["confirmed_at"])
                or any(profile[k] != v for k, v in configured_profile().items())
                or not current_app.config.get("RAG_DISABLE_RAW_CONTENT_LOGGING")
                or not datetime.fromisoformat(profile["period_start"]) <= datetime.now(timezone.utc) < datetime.fromisoformat(profile["period_end"])):
            raise ValueError()
        return profile
    except (OSError, ValueError, TypeError, KeyError):
        raise AzurePolicyError("Fresh generation preflight is required.") from None


def run_generation_preflight(checklist, *, inspector=None):
    path = receipt_path()
    path.unlink(missing_ok=True)
    try:
        assert_azure_enabled()
        config = configured_profile()
        if not all(checklist.get(k) is True for k in CHECKS) or not _fresh(checklist["confirmed_at"]):
            raise ValueError("Checklist incomplete")
        resource_id = checklist["resource_id"]
        match = re.fullmatch(r"/subscriptions/([A-Za-z0-9-]+)/resourceGroups/[A-Za-z0-9_.-]+/providers/Microsoft.CognitiveServices/accounts/([A-Za-z0-9-]+)", resource_id)
        if not match or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", checklist["ledger_id"]):
            raise ValueError("Invalid resource or ledger identity")
        facts = (inspector or inspect_generation_resource)(resource_id, config["deployment"])
        model, version = facts["model"], facts["version"]
        if (facts["spending_limit"] != "On" or facts["subscription_state"] != "Enabled"
                or facts["sku"] != "Standard" or facts["ready"] is not True
                or facts["endpoint"].rstrip("/") != config["endpoint"]
                or facts["geography"].replace(" ", "").lower() != config["geography"]
                or model not in MODELS or MODELS[model] != version or facts["format"] != "OpenAI"):
            raise ValueError("Credit protection or regional economical deployment not verified")
        start, end = (datetime.fromisoformat(checklist[k]) for k in ("period_start", "period_end"))
        if not (start <= datetime.now(timezone.utc) < end and 0 < (end-start).total_seconds() <= 32*86400):
            raise ValueError("Invalid billing period")
        rates = {}
        for kind in ("input", "output"):
            rate = Decimal(str(checklist[kind + "_usd_per_million"]))
            if not rate.is_finite() or not 0 < rate <= 100:
                raise ValueError("Unknown pricing")
            rates[kind + "_nano_usd"] = int((rate * 1000).to_integral_value(rounding=ROUND_CEILING))
        profile = {**config, **rates, "ledger_id": checklist["ledger_id"], "subscription_id": match[1],
                   "model": model, "version": version, "period_start": start.isoformat(), "period_end": end.isoformat()}
        if current_app.config.get("RAG_BUDGET_AUTHORITY") is True:
            ledger = current_app.config.get("RAG_BUDGET_LEDGER_PATH")
            if not ledger:
                raise ValueError("Persistent authority ledger path required")
            BudgetLedger(ledger).open_period(profile)
        receipt = {"profile": profile, "verified_at": datetime.now(timezone.utc).isoformat(),
                   "confirmed_at": checklist["confirmed_at"]}
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        temporary.replace(path)
        resource_log("generation_preflight", "verified", model=model)
        return receipt
    except Exception as exc:
        path.unlink(missing_ok=True)
        resource_log("generation_preflight", "failed", error_type=type(exc).__name__)
        raise AzurePolicyError("Generation preflight failed; inspect subscription, deployment, dates, prices and authority settings.") from None


def inspect_generation_resource(resource_id, deployment):
    executable = shutil.which("az")
    if not executable:
        raise AzurePolicyError("Azure CLI operator login is required.")
    def read(resource, version):
        result = subprocess.run([executable, "rest", "--method", "get", "--url",
                                 "https://management.azure.com" + resource + "?api-version=" + version,
                                 "--only-show-errors"], capture_output=True, text=True, timeout=20, check=True)
        return json.loads(result.stdout)
    subscription = read("/subscriptions/" + resource_id.split("/")[2], "2022-12-01")
    account = read(resource_id, "2024-10-01")
    deployed = read(resource_id + "/deployments/" + deployment, "2024-10-01")
    properties = deployed["properties"]
    return {"spending_limit": subscription["subscriptionPolicies"]["spendingLimit"],
            "subscription_state": subscription["state"], "sku": deployed["sku"]["name"],
            "ready": properties["provisioningState"] == "Succeeded" and account["properties"]["provisioningState"] == "Succeeded",
            "endpoint": account["properties"]["endpoint"], "geography": account["location"],
            "model": properties["model"]["name"], "version": properties["model"]["version"],
            "format": properties["model"]["format"]}
