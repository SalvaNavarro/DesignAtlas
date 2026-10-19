"""Generation stays off without verified credit, regional deployment and shared allowance."""
from copy import deepcopy
import pytest
from backend.services.rag.azure_policy import AzurePolicyError, assert_text_profile
from backend.services.rag.generation_policy import run_generation_preflight, assert_generation_ready, receipt_path
from backend.services.rag.generation_budget import BudgetLedger, BudgetUnavailable, profile_key


@pytest.mark.parametrize("field,value", [("spending_limit", "Off"), ("sku", "GlobalStandard"),
                                         ("geography", "eastus"), ("model", "gpt-4.1"), ("ready", False)])
def test_failed_generation_recheck_revokes_evidence(app, generation_ready, field, value):
    checklist, facts = generation_ready
    facts[field] = value
    with pytest.raises(AzurePolicyError):
        run_generation_preflight(checklist, inspector=lambda *_: facts)
    with pytest.raises(AzurePolicyError):
        assert_generation_ready()


def test_search_profile_allows_independently_guarded_chat_but_not_embeddings(app, generation_ready):
    assert_text_profile()
    app.config["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"] = "blocked"
    with pytest.raises(AzurePolicyError):
        assert_text_profile()


def test_master_switch_blocks_preflight_before_any_inspection(app, generation_ready):
    checklist, _ = generation_ready
    app.config["RAG_AZURE_ENABLED"] = False
    with pytest.raises(AzurePolicyError):
        run_generation_preflight(checklist, inspector=lambda *_: pytest.fail("No Azure calls"))


def test_budget_endpoint_requires_secret_and_matching_profile(app, client, generation_ready):
    profile = assert_generation_ready()
    body = {"profile_key": profile_key(profile), "input_tokens": 1000, "output_tokens": 512}
    assert client.post("/api/internal/rag-budget/reserve", json=body).status_code == 403
    headers = {"Authorization": "Bearer " + app.config["RAG_BUDGET_API_KEY"]}
    response = client.post("/api/internal/rag-budget/reserve", json=body, headers=headers)
    assert response.status_code == 200
    assert response.json["reserved_nano_usd"] == 1219200
    body["profile_key"] = "wrong"
    assert client.post("/api/internal/rag-budget/reserve", json=body, headers=headers).status_code == 503
    app.config["RAG_AZURE_ENABLED"] = False
    assert client.post("/api/internal/rag-budget/reserve", json=body, headers=headers).status_code == 503


def test_profile_change_or_overlapping_period_cannot_reset_budget(app, generation_ready):
    profile = assert_generation_ready()
    changed = deepcopy(profile)
    changed["deployment"] = "other"
    with pytest.raises(BudgetUnavailable):
        BudgetLedger(app.config["RAG_BUDGET_LEDGER_PATH"]).open_period(changed)


def test_cli_missing_checklist_revokes_generation_receipt(app, generation_ready, monkeypatch, tmp_path):
    from scripts import rag_generation
    monkeypatch.setattr(rag_generation, "create_app", lambda: app)
    assert receipt_path().exists()
    assert rag_generation.main(["--checklist", str(tmp_path / "missing.json")]) == 1
    assert not receipt_path().exists()
