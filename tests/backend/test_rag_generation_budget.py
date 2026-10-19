"""The shared allowance survives restarts and serializes concurrent reservations."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import pytest
from backend.services.rag.generation_budget import BudgetLedger, BudgetUnavailable


def profile():
    now = datetime.now(timezone.utc)
    return {"ledger_id": "demo-ledger", "subscription_id": "sub", "period_start": (now-timedelta(days=1)).isoformat(),
            "period_end": (now+timedelta(days=20)).isoformat(), "input_nano_usd": 1000000000,
            "output_nano_usd": 1, "endpoint": "https://demo.openai.azure.com", "deployment": "mini",
            "model": "gpt-4.1-mini", "version": "2025-04-14", "geography": "uksouth"}


def test_budget_is_shared_and_survives_reopening(tmp_path):
    path = tmp_path / "budget.sqlite3"
    ledger = BudgetLedger(path)
    settings = profile()
    ledger.open_period(settings)
    def reserve(_):
        try:
            return BudgetLedger(path).reserve(settings, 2, 1)
        except BudgetUnavailable:
            return None
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(reserve, range(3)))
    accepted = sum(result is not None for result in results)
    assert 0 < accepted <= 2
    # Lock contention may fail closed; use any remaining capacity serially.
    for _ in range(2 - accepted):
        ledger.reserve(settings, 2, 1)
    ledger.open_period(settings)  # rechecking never resets the allowance
    with pytest.raises(BudgetUnavailable):
        ledger.reserve(settings, 2, 1)


def test_missing_ledger_never_creates_a_fresh_allowance(tmp_path):
    path = tmp_path / "missing.sqlite3"
    with pytest.raises(BudgetUnavailable):
        BudgetLedger(path).reserve(profile(), 1, 1)
    assert not path.exists()


def test_relative_ledger_path_is_rejected():
    with pytest.raises(BudgetUnavailable):
        BudgetLedger("relative-budget.sqlite3")
