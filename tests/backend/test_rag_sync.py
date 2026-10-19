"""Publication-to-index behavior through HTTP and the synchronization interface."""
from io import BytesIO
from types import SimpleNamespace

from PIL import Image
import pytest

from backend.extensions import db
from backend.models import Category, Project, User, Visibility

HEADERS = {"X-Loader-Password": "atlas-demo"}


class SearchIndex:
    """Azure document API fake with replace-by-key upload semantics."""
    def __init__(self):
        self.documents = {}

    def search(self, *, search_text, select, filter=None):
        documents = list(self.documents.values())
        if filter:
            project, task = filter.split(" and ")
            project_id = project.removeprefix("project_id eq '")[:-1].replace("''", "'")
            task_no = int(task.removeprefix("task_no eq "))
            documents = [d for d in documents if (d["project_id"], d["task_no"]) == (project_id, task_no)]
        return [{**{key: d[key] for key in select}, "@search.score": 1.0} for d in documents]

    def upload_documents(self, documents):
        self.documents.update({d["id"]: dict(d) for d in documents})
        return [SimpleNamespace(key=d["id"], succeeded=True) for d in documents]

    def delete_documents(self, documents):
        for d in documents:
            self.documents.pop(d["id"], None)
        return [SimpleNamespace(key=d["id"], succeeded=True) for d in documents]


@pytest.fixture()
def loader(app):
    db.session.add_all([Category(category_id=1, name="Knowledge"),
                        Visibility(visibility_id=1, name="Internal"),
                        User(user_id=1, name="Sam", surname="Navarro", portrait="sam.webp"),
                        Project(project_id="0888", name="Design Atlas", year=2026)])
    db.session.commit()


def create_task(client, *, enabled=True, text="Original published passage"):
    thumbnail = BytesIO()
    Image.new("RGB", (4, 4), "red").save(thumbnail, format="PNG")
    thumbnail.seek(0)
    response = client.post("/api/tasks", headers=HEADERS, data={
        "project_select": "0888", "task_name": "Habitat", "task_year": "2026",
        "category_id": "1", "visibility_id": "1", "person_ids": "1",
        "enable_rag": str(enabled).lower(), "thumbnail": (thumbnail, "thumb.png"),
        "blocks[0][blockID]": "0", "blocks[0][blockType]": "single-text",
        "blocks[0][texts][0][content]": text,
    })
    assert response.status_code == 201, response.get_json()
    return response.get_json()


def test_loader_publication_is_indexed(loader, client, azure_ready):
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client)
    index = SearchIndex()
    result = synchronize_pending_tasks(search_client=index)
    assert result["synchronized"] == 1
    assert "Original published passage" in [d["chunk_text"] for d in index.documents.values()]
    assert synchronize_pending_tasks(search_client=index)["synchronized"] == 0


def edit_task(client, task_no=0, *, text="Updated published passage", enabled=True):
    response = client.post(f"/api/loader/tasks/0888/{task_no}/draft", headers=HEADERS)
    assert response.status_code in (200, 201), response.get_json()
    draft = response.get_json()
    payload = draft["payload"]
    payload["enableRag"] = enabled
    payload["blocks"] = [{"id": "0", "type": "single-text",
                          "texts": [text], "images": [], "videos": []}]
    response = client.put(f"/api/loader/drafts/{draft['draftId']}", headers=HEADERS,
                          json={"payload": payload})
    assert response.status_code == 200, response.get_json()
    return draft["draftId"]


def publish(client, draft_id):
    response = client.post(f"/api/loader/drafts/{draft_id}/publish", headers=HEADERS)
    assert response.status_code == 201, response.get_json()


def test_published_edits_replace_obsolete_chunks_without_changing_other_tasks(loader, client, azure_ready):
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client, text="Old content. " * 150)
    create_task(client, text="Unrelated task passage")
    index = SearchIndex()
    synchronize_pending_tasks(search_client=index)
    other = {k: v for k, v in index.documents.items() if v["task_no"] == 1}
    draft_id = edit_task(client)
    publish(client, draft_id)
    synchronize_pending_tasks(search_client=index)
    assert {d["chunk_text"] for d in index.documents.values() if d["task_no"] == 0 and d["content_type"] == "text"} == {"Updated published passage"}
    assert {k: v for k, v in index.documents.items() if v["task_no"] == 1} == other


def test_edit_published_during_indexing_remains_pending(loader, client, azure_ready):
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client)
    draft_id = edit_task(client)

    class PublishingIndex(SearchIndex):
        def upload_documents(self, documents):
            result = super().upload_documents(documents)
            if not getattr(self, "published", False):
                self.published = True
                publish(client, draft_id)
            return result

    index = PublishingIndex()
    synchronize_pending_tasks(search_client=index)
    assert synchronize_pending_tasks(search_client=index)["synchronized"] == 1
    assert {d["chunk_text"] for d in index.documents.values() if d["content_type"] == "text"} == {"Updated published passage"}


def test_partial_upload_failure_is_retried_without_blocking_other_tasks(loader, client, azure_ready):
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client)
    create_task(client, text="Other task")

    class FailingIndex(SearchIndex):
        fail = True
        def upload_documents(self, documents):
            results = super().upload_documents(documents)
            if self.fail and documents[0]["task_no"] == 0:
                results[-1].succeeded = False
            return results

    index = FailingIndex()
    result = synchronize_pending_tasks(search_client=index)
    assert result == {"synchronized": 1, "failed": 1}
    index.fail = False
    assert synchronize_pending_tasks(search_client=index) == {"synchronized": 1, "failed": 0}
    assert len(index.documents) == 4


@pytest.mark.parametrize("action", ["disable", "delete"])
def test_disabled_or_deleted_tasks_are_removed(loader, client, azure_ready, action):
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client)
    index = SearchIndex()
    synchronize_pending_tasks(search_client=index)
    if action == "disable":
        publish(client, edit_task(client, enabled=False))
    else:
        response = client.delete("/api/loader/tasks/0888/0", headers=HEADERS,
                                 json={"confirmationName": "Habitat"})
        assert response.status_code == 200
    assert synchronize_pending_tasks(search_client=index)["synchronized"] == 1
    assert index.documents == {}


def test_unpublished_edits_and_ineligible_tasks_do_not_enter_index(loader, client, azure_ready):
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client)
    create_task(client, enabled=False, text="Excluded content")
    index = SearchIndex()
    synchronize_pending_tasks(search_client=index)
    edit_task(client)
    assert synchronize_pending_tasks(search_client=index)["synchronized"] == 0
    assert {d["chunk_text"] for d in index.documents.values() if d["content_type"] == "text"} == {"Original published passage"}


def test_sync_respects_rebuild_and_other_worker_lock(loader, client, azure_ready):
    from backend.services.rag.sync import synchronize_pending_tasks
    from backend.services.rag.azure_policy import receipt_path
    from backend.services.rag.ingestion import RagIngestionError
    create_task(client)
    index = SearchIndex()
    receipt_path().with_name("rebuild.lock").touch()
    with pytest.raises(RagIngestionError, match="lock"):
        synchronize_pending_tasks(search_client=index)
    assert index.documents == {}


def test_reconciliation_indexes_existing_tasks_and_cleans_orphans(loader, client, azure_ready):
    from backend.services.rag.sync import synchronize_pending_tasks
    from backend.models import RagRefreshMarker
    create_task(client)
    db.session.query(RagRefreshMarker).delete()
    db.session.commit()  # Represents tasks published before refresh markers existed.
    index = SearchIndex()
    index.documents["orphan"] = {"id": "orphan", "project_id": "9999", "task_no": 42}
    result = synchronize_pending_tasks(search_client=index, reconcile=True)
    assert result == {"synchronized": 1, "failed": 0}
    assert "orphan" not in index.documents
    assert "Original published passage" in [d["chunk_text"] for d in index.documents.values()]


def test_acknowledged_but_unsearchable_upload_stays_pending(loader, client, azure_ready):
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client)

    class DelayedIndex(SearchIndex):
        visible = False
        def search(self, **kwargs):
            return super().search(**kwargs) if self.visible else []

    index = DelayedIndex()
    assert synchronize_pending_tasks(search_client=index, readiness_attempts=1)["failed"] == 1
    index.visible = True
    assert synchronize_pending_tasks(search_client=index, readiness_attempts=1)["synchronized"] == 1


def test_sync_keeps_pending_work_when_free_storage_guard_rejects_upload(loader, client, azure_ready):
    import json
    from backend.services.rag.azure_policy import receipt_path
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client)
    receipt = json.loads(receipt_path().read_text())
    receipt["resource"]["storage_bytes"] = 45 * 1024 * 1024
    receipt_path().write_text(json.dumps(receipt))
    index = SearchIndex()
    assert synchronize_pending_tasks(search_client=index)["failed"] == 1
    assert index.documents == {}
    azure_ready()
    assert synchronize_pending_tasks(search_client=index)["synchronized"] == 1


def test_new_draft_only_enters_index_after_publication(loader, client, azure_ready):
    import json
    from backend.services.rag.sync import synchronize_pending_tasks
    thumbnail = BytesIO()
    Image.new("RGB", (4, 4), "red").save(thumbnail, format="PNG")
    thumbnail.seek(0)
    response = client.post("/api/loader/drafts", headers=HEADERS, data={
        "intent": "create_task", "title": "Draft habitat",
        "payload": json.dumps({
            "projectMode": "existing", "projectSelect": "0888", "taskName": "Draft habitat",
            "taskYear": "2026", "visibilityId": "1", "categoryId": "1", "selectedPeople": [1],
            "enableRag": True, "contentType": "upload_new",
            "thumbnail": {"draftMediaField": "thumbnail"},
            "blocks": [{"id": "0", "type": "single-text", "texts": ["Draft publication passage"],
                        "images": [], "videos": []}],
        }), "thumbnail": (thumbnail, "thumb.png"),
    })
    assert response.status_code == 201, response.get_json()
    draft_id = response.get_json()["draftId"]
    index = SearchIndex()
    assert synchronize_pending_tasks(search_client=index)["synchronized"] == 0
    assert index.documents == {}
    publish(client, draft_id)
    assert synchronize_pending_tasks(search_client=index)["synchronized"] == 1
    assert "Draft publication passage" in [d["chunk_text"] for d in index.documents.values()]


def test_enabling_existing_task_indexes_current_published_content(loader, client, azure_ready):
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client, enabled=False)
    index = SearchIndex()
    synchronize_pending_tasks(search_client=index)
    assert index.documents == {}
    publish(client, edit_task(client, enabled=True))
    assert synchronize_pending_tasks(search_client=index)["synchronized"] == 1
    assert "Updated published passage" in [d["chunk_text"] for d in index.documents.values()]


def test_azure_disabled_keeps_published_work_pending(loader, client, app, azure_ready):
    from backend.services.rag.azure_policy import AzurePolicyError
    from backend.services.rag.sync import synchronize_pending_tasks
    app.config["RAG_AZURE_ENABLED"] = False
    create_task(client)
    index = SearchIndex()
    with pytest.raises(AzurePolicyError):
        synchronize_pending_tasks(search_client=index)
    assert index.documents == {}
    app.config["RAG_AZURE_ENABLED"] = True
    assert synchronize_pending_tasks(search_client=index)["synchronized"] == 1


def test_worker_releases_its_azure_client(loader, client, azure_ready, monkeypatch):
    from backend.services.rag.sync import synchronize_pending_tasks
    create_task(client)

    class ManagedIndex(SearchIndex):
        closed = False
        def close(self):
            self.closed = True

    index = ManagedIndex()
    monkeypatch.setattr("azure.search.documents.SearchClient", lambda **kwargs: index)
    assert synchronize_pending_tasks()["synchronized"] == 1
    assert index.closed is True
