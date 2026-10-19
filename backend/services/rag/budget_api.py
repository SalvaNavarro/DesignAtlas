"""Private budget reservation endpoint on the existing Flask server."""
import hmac
from flask import Blueprint, current_app, request
from backend.services.rag.azure_policy import resource_log
from backend.services.rag.generation_budget import BudgetLedger, BudgetUnavailable, profile_key
from backend.services.rag.generation_policy import assert_generation_ready

budget_bp = Blueprint("rag_budget", __name__)


@budget_bp.post("/api/internal/rag-budget/reserve")
def reserve_budget():
    expected = current_app.config.get("RAG_BUDGET_API_KEY", "")
    supplied = request.headers.get("Authorization", "")
    if (current_app.config.get("RAG_BUDGET_AUTHORITY") is not True or len(expected) < 32
            or not hmac.compare_digest(supplied, "Bearer " + expected)):
        return {"error": "unavailable"}, 403
    if request.content_length is None or request.content_length > 2048:
        return {"error": "invalid_request"}, 400
    try:
        profile = assert_generation_ready()
        body = request.get_json()
        if body["profile_key"] != profile_key(profile):
            raise BudgetUnavailable("Profile mismatch")
        result = BudgetLedger(current_app.config["RAG_BUDGET_LEDGER_PATH"]).reserve(
            profile, body["input_tokens"], body["output_tokens"])
        resource_log("generation_budget", "reserved", reserved_nano_usd=result["reserved_nano_usd"])
        return result
    except Exception as exc:
        resource_log("generation_budget", "unavailable", error_type=type(exc).__name__)
        return {"error": "budget_unavailable"}, 503
