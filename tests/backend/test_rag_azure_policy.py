"""Azure operations require explicit enablement and verified resource evidence."""

import json
from datetime import datetime, timezone

import pytest

from backend.services.rag.azure_policy import AzurePolicyError, assert_azure_ready, run_preflight


def evidence(app):
    app.config.update(RAG_AZURE_ENABLED=True, RAG_REQUIRE_PRIVATE_NETWORK=False,
                      AZURE_SEARCH_ENDPOINT="https://demo.search.windows.net", AZURE_SEARCH_INDEX="atlas-project-rag",
                      AZURE_ALLOWED_GEOGRAPHY="uksouth", AZURE_AUTH_MODE="api_key", AZURE_SEARCH_API_KEY="private-key")
    resource_id = "/subscriptions/sub/resourceGroups/demo/providers/Microsoft.Search/searchServices/demo"
    checklist = {"resource_id": resource_id, "index": "atlas-project-rag", "confirmed_at": datetime.now(timezone.utc).isoformat(),
                 "vs_benefit_eligible": True, "spending_limit_enabled": True, "no_billable_dependencies": True,
                 "approved_sample_data": True, "query_admin_keys_separated": True}
    observed = {"resource_id": resource_id, "sku": "free", "location": "uksouth", "ready": True,
                "indexes": [], "storage_bytes": 0, "documents": 0, "indexers": 0, "skillsets": 0,
                "paid_features": False}
    return checklist, observed


def test_preflight_verifies_free_resource_and_binds_receipt_to_config(app):
    checklist, observed = evidence(app)
    result = run_preflight(checklist, inspector=lambda _: observed)
    assert result["status"] == "verified"
    assert_azure_ready()
    app.config["AZURE_SEARCH_INDEX"] = "different"
    with pytest.raises(AzurePolicyError):
        assert_azure_ready()


def test_failed_preflight_revokes_old_evidence_and_logs_no_credentials(app):
    checklist, observed = evidence(app)
    run_preflight(checklist, inspector=lambda _: observed)
    observed["sku"] = "basic"
    with pytest.raises(AzurePolicyError):
        run_preflight(checklist, inspector=lambda _: observed)
    with pytest.raises(AzurePolicyError):
        assert_azure_ready()
    log = (app.config["LOG_ROOT"] / "azure_resources" / "resources.log").read_text()
    assert '"status": "failed"' in log
    assert "private-key" not in log


def test_off_preflight_does_not_contact_resource(app):
    checklist, observed = evidence(app)
    app.config["RAG_AZURE_ENABLED"] = False
    def forbidden(_):
        raise AssertionError("No Azure access allowed")
    with pytest.raises(AzurePolicyError):
        run_preflight(checklist, inspector=forbidden)


@pytest.mark.parametrize("setting", ["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"])
def test_model_settings_block_preflight_before_network(app, setting):
    checklist, observed = evidence(app)
    app.config[setting] = "not-allowed"
    with pytest.raises(AzurePolicyError):
        run_preflight(checklist, inspector=lambda _: pytest.fail("No network allowed"))


def test_disabled_rebuild_never_touches_injected_azure_clients(app):
    from backend.services.rag.ingestion import rebuild_azure_search_index
    class Forbidden:
        def create_or_update_index(self, *args):
            pytest.fail("Azure schema call while disabled")
    app.config["RAG_AZURE_ENABLED"] = False
    with pytest.raises(AzurePolicyError):
        rebuild_azure_search_index(index_admin_client=Forbidden(), search_client=object(), documents=[])


@pytest.mark.parametrize("change", [
    {"location": "unapproved"}, {"ready": False}, {"paid_features": True},
    {"indexers": 1}, {"skillsets": 1}, {"storage_bytes": 50 * 1024 * 1024},
    {"indexes": ["one", "two", "three"]},
])
def test_preflight_rejects_incompatible_resource_facts(app, change):
    checklist, observed = evidence(app)
    observed.update(change)
    with pytest.raises(AzurePolicyError):
        run_preflight(checklist, inspector=lambda _: observed)


def test_preflight_requires_all_operator_confirmations(app):
    checklist, observed = evidence(app)
    checklist["spending_limit_enabled"] = False
    with pytest.raises(AzurePolicyError):
        run_preflight(checklist, inspector=lambda _: pytest.fail("No inspection before operator confirmation"))


def test_old_receipt_and_operator_confirmation_remain_valid(app):
    from backend.services.rag.azure_policy import receipt_path
    checklist, observed = evidence(app)
    checklist["confirmed_at"] = "2000-01-01T00:00:00+00:00"
    receipt = run_preflight(checklist, inspector=lambda _: observed)
    receipt["verified_at"] = "2000-01-01T00:00:00+00:00"
    receipt_path().write_text(json.dumps(receipt))
    assert_azure_ready(for_query=True)


@pytest.mark.parametrize("timestamp", [None, "", "invalid", "2000-01-01T00:00:00", "2999-01-01T00:00:00+00:00"])
def test_preflight_requires_valid_dated_confirmation(app, timestamp):
    checklist, observed = evidence(app)
    checklist["confirmed_at"] = timestamp
    with pytest.raises(AzurePolicyError):
        run_preflight(checklist, inspector=lambda _: pytest.fail("Invalid confirmation must block inspection"))



def test_client_factories_and_direct_retrieval_obey_azure_off(app):
    from backend.services.rag.azure_clients import build_search_client, build_index_admin_client
    from backend.services.rag.retrievers import AzureSearchRagRetriever
    app.config["RAG_AZURE_ENABLED"] = False
    for operation in (build_search_client, build_index_admin_client, lambda: AzureSearchRagRetriever(object()).search("sample")):
        with pytest.raises(AzurePolicyError):
            operation()


@pytest.mark.parametrize("location", ["UK South", "uksouth"])
def test_preflight_accepts_approved_region_display_name_or_identifier(app, location):
    checklist, observed = evidence(app)
    observed["location"] = location
    result = run_preflight(checklist, inspector=lambda _: observed)
    assert result["status"] == "verified"
    assert_azure_ready()


def test_preflight_rejects_other_region_display_name(app):
    checklist, observed = evidence(app)
    observed["location"] = "UK West"
    with pytest.raises(AzurePolicyError, match="approved region"):
        run_preflight(checklist, inspector=lambda _: observed)
