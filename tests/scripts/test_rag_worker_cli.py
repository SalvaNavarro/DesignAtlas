"""Worker invocation stays single-pass and reports retryable failures safely."""
from contextlib import nullcontext
from types import SimpleNamespace

from scripts import rag_sync


def test_default_worker_runs_pending_only_once(monkeypatch):
    calls = []
    monkeypatch.setattr(rag_sync, 'create_app', lambda: SimpleNamespace(app_context=nullcontext))
    def synchronize(**kwargs):
        calls.append(kwargs)
        return dict(synchronized=0, failed=0)
    monkeypatch.setattr(rag_sync, 'synchronize_pending_tasks', synchronize)
    assert rag_sync.main([]) == 0
    assert calls == [dict(reconcile=False)]


def test_worker_failure_is_nonzero_and_does_not_print_sensitive_exception(monkeypatch, capsys):
    monkeypatch.setattr(rag_sync, 'create_app', lambda: SimpleNamespace(app_context=nullcontext))
    def fail(**kwargs):
        raise RuntimeError('private credential or document content')
    monkeypatch.setattr(rag_sync, 'synchronize_pending_tasks', fail)
    assert rag_sync.main(['--once']) == 1
    output = capsys.readouterr().out
    assert 'pending work retained' in output
    assert 'private credential' not in output
