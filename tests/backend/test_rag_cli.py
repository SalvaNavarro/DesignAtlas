"""Operator CLI behavior without external resources."""
from scripts import rag_ingest


def test_upload_disabled_returns_nonzero_without_reading_content(app, monkeypatch, capsys):
    monkeypatch.setattr(rag_ingest, "create_app", lambda: app)
    app.config["RAG_AZURE_ENABLED"] = False
    assert rag_ingest.main(["--upload-azure", "--maintenance-confirmed"]) == 1
    assert "Azure operations are disabled" in capsys.readouterr().err


def test_invalid_operator_file_returns_nonzero_without_leaking_contents(app, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(rag_ingest, "create_app", lambda: app)
    path = tmp_path / "checklist.json"
    path.write_text("sensitive invalid JSON")
    assert rag_ingest.main(["--preflight-checklist", str(path)]) == 1
    assert "sensitive invalid" not in capsys.readouterr().err


def test_missing_checklist_revokes_existing_receipt(app, azure_ready, monkeypatch, tmp_path):
    from backend.services.rag.azure_policy import receipt_path
    monkeypatch.setattr(rag_ingest, "create_app", lambda: app)
    receipt = receipt_path()
    assert receipt.exists()
    assert rag_ingest.main(["--preflight-checklist", str(tmp_path / "missing.json")]) == 1
    assert not receipt.exists()


def test_malformed_checklist_revokes_existing_receipt(app, azure_ready, monkeypatch, tmp_path):
    from backend.services.rag.azure_policy import receipt_path
    monkeypatch.setattr(rag_ingest, "create_app", lambda: app)
    receipt = receipt_path()
    path = tmp_path / "invalid.json"
    path.write_text("invalid JSON")
    assert receipt.exists()
    assert rag_ingest.main(["--preflight-checklist", str(path)]) == 1
    assert not receipt.exists()
