"""Tests for the loader Draft workflow."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from flask import current_app
from PIL import Image
from sqlalchemy.orm.attributes import flag_modified

from backend.extensions import db
from backend.repositories import generate_path
from backend.services.rag import ingestion
from backend.services.rag.chunking import build_rag_chunks
from backend.models import Block, Category, Draft, DraftMedia, Image as TaskImage, Project, RagRefreshMarker, Task, Text, User, UserTask, Video, Visibility


LOADER_HEADERS = {"X-Loader-Password": "atlas-demo"}


def test_create_draft_can_be_saved_fetched_and_listed(client):
    payload = {
        "intent": "create_task",
        "title": "Window study",
        "payload": {
            "projectMode": "existing",
            "projectSelect": "0888",
            "taskName": "Window study",
            "blocks": [],
        },
    }

    create_response = client.post("/api/loader/drafts", json=payload, headers=LOADER_HEADERS)

    assert create_response.status_code == 201
    created = create_response.get_json()
    assert created["status"] == "active"
    assert created["intent"] == "create_task"
    assert created["title"] == "Window study"
    assert created["payload"] == payload["payload"]
    assert created["publishedProjectId"] is None
    assert created["publishedTaskNo"] is None
    assert created["createdAt"]
    assert created["updatedAt"]

    fetch_response = client.get(f"/api/loader/drafts/{created['draftId']}", headers=LOADER_HEADERS)

    assert fetch_response.status_code == 200
    assert fetch_response.get_json() == created

    list_response = client.get("/api/loader/drafts", headers=LOADER_HEADERS)

    assert list_response.status_code == 200
    assert list_response.get_json()["drafts"] == [created]


def test_draft_list_returns_only_active_drafts(app, client):
    with app.app_context():
        db.session.add_all(
            [
                Draft(intent="create_task", status="active", title="Active", payload_json={"taskName": "Active"}),
                Draft(intent="create_task", status="published", title="Published", payload_json={}),
                Draft(intent="create_task", status="discarded", title="Discarded", payload_json={}),
            ]
        )
        db.session.commit()

    response = client.get("/api/loader/drafts", headers=LOADER_HEADERS)

    assert response.status_code == 200
    assert [draft["title"] for draft in response.get_json()["drafts"]] == ["Active"]


def test_create_draft_uses_fallback_title_for_incomplete_form(client):
    response = client.post(
        "/api/loader/drafts",
        json={"intent": "create_task", "title": "", "payload": {"blocks": []}},
        headers=LOADER_HEADERS,
    )

    assert response.status_code == 201
    payload = response.get_json()
    assert payload["status"] == "active"
    assert payload["title"] == "Untitled draft"
    assert payload["payload"] == {"blocks": []}

def test_create_draft_stages_uploaded_media(app, client, tmp_path):
    payload = {
        "blocks": [
            {
                "id": "block-1",
                "type": "single-image",
                "images": [
                    {
                        "id": "image-1",
                        "caption": "Facade study",
                        "draftMediaField": "media-image-1",
                    }
                ],
            }
        ]
    }

    response = client.post(
        "/api/loader/drafts",
        headers=LOADER_HEADERS,
        data={
            "intent": "create_task",
            "title": "Media draft",
            "payload": json_dumps(payload),
            "media-image-1": (BytesIO(b"draft image bytes"), "facade.png"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    draft = response.get_json()
    saved_image = draft["payload"]["blocks"][0]["images"][0]
    media = saved_image["draftMedia"]
    assert "draftMediaField" not in saved_image
    assert media["draftMediaId"]
    assert media["originalFilename"] == "facade.png"
    assert media["contentType"] == "image/png"
    assert media["byteSize"] == len(b"draft image bytes")
    assert media["url"] == f"/api/loader/draft-media/{media['draftMediaId']}"

    draft_media_file = tmp_path / "draft_assets" / str(draft["draftId"]) / media["filename"]
    assert draft_media_file.read_bytes() == b"draft image bytes"
    assert not (tmp_path / "assets").exists()

    fetch_response = client.get(f"/api/loader/drafts/{draft['draftId']}", headers=LOADER_HEADERS)
    assert fetch_response.status_code == 200
    assert fetch_response.get_json()["payload"] == draft["payload"]

    media_response = client.get(media["url"], headers=LOADER_HEADERS)
    assert media_response.status_code == 200
    assert media_response.data == b"draft image bytes"


def test_update_draft_reuses_existing_draft(client):
    create_response = client.post(
        "/api/loader/drafts",
        json={"intent": "create_task", "title": "First", "payload": {"taskName": "First"}},
        headers=LOADER_HEADERS,
    )
    created = create_response.get_json()

    update_response = client.put(
        f"/api/loader/drafts/{created['draftId']}",
        json={"intent": "create_task", "title": "Second", "payload": {"taskName": "Second"}},
        headers=LOADER_HEADERS,
    )

    assert update_response.status_code == 200
    updated = update_response.get_json()
    assert updated["draftId"] == created["draftId"]
    assert updated["title"] == "Second"
    assert updated["payload"] == {"taskName": "Second"}
    assert updated["createdAt"] == created["createdAt"]
    assert updated["updatedAt"] >= created["updatedAt"]

    list_response = client.get("/api/loader/drafts", headers=LOADER_HEADERS)
    assert [draft["draftId"] for draft in list_response.get_json()["drafts"]] == [created["draftId"]]


def test_preview_draft_renders_saved_payload_with_staged_media(app, client, tmp_path):
    with app.app_context():
        db.session.add_all([Category(category_id=1, name="Knowledge"), Visibility(visibility_id=1, name="Internal")])
        db.session.commit()

    image_bytes = image_upload_bytes()
    payload = {
        "projectMode": "existing",
        "projectSelect": "0888",
        "taskName": "Saved Preview Draft",
        "taskYear": "2026",
        "visibilityId": "1",
        "categoryId": "1",
        "selectedPeople": [],
        "contentType": "upload_new",
        "blocks": [
            {
                "id": "block-1",
                "type": "single-image",
                "texts": [],
                "images": [
                    {
                        "id": "image-1",
                        "caption": "Saved draft image",
                        "draftMediaField": "draft-image-1",
                    }
                ],
                "videos": [],
            }
        ],
    }
    create_response = client.post(
        "/api/loader/drafts",
        headers=LOADER_HEADERS,
        data={
            "intent": "create_task",
            "title": "Saved Preview Draft",
            "payload": json_dumps(payload),
            "draft-image-1": (BytesIO(image_bytes), "draft.png"),
        },
        content_type="multipart/form-data",
    )
    draft = create_response.get_json()

    preview_response = client.post(f"/api/loader/drafts/{draft['draftId']}/preview", headers=LOADER_HEADERS)

    assert preview_response.status_code == 200
    preview = preview_response.get_json()
    assert preview["name"] == "Saved Preview Draft"
    assert preview["content"][0]["type"] == "single-image"
    assert preview["content"][0]["imagesWithCaptions"][0]["caption"] == "Saved draft image"
    assert preview["content"][0]["images"][0].startswith(f"/preview-assets/{preview['previewId']}/")
    assert (tmp_path / "preview_assets" / preview["previewId"] / "00a.webp").exists()
    assert not (tmp_path / "assets").exists()


def _seed_publish_dependencies():
    db.session.add_all(
        [
            Category(category_id=1, name="Knowledge"),
            Visibility(visibility_id=1, name="Internal"),
            User(user_id=1, name="Sam", surname="Navarro", portrait="sam.webp"),
            Project(project_id="0888", name="Design Atlas", year=2026),
        ]
    )
    db.session.commit()


def test_publish_draft_creates_production_task_and_marks_draft_published(app, client, tmp_path, monkeypatch):
    with app.app_context():
        _seed_publish_dependencies()

    payload = {
        "projectMode": "existing",
        "projectSelect": "0888",
        "taskName": "Published Draft Task",
        "taskYear": "2026",
        "visibilityId": "1",
        "categoryId": "1",
        "selectedPeople": [1],
        "contentType": "upload_new",
        "thumbnail": {"draftMediaField": "draft-thumbnail"},
        "blocks": [
            {
                "id": "block-1",
                "type": "single-image",
                "texts": [],
                "images": [
                    {
                        "id": "image-1",
                        "caption": "Published draft image",
                        "draftMediaField": "draft-image-1",
                    }
                ],
                "videos": [],
            }
        ],
    }
    create_response = client.post(
        "/api/loader/drafts",
        headers=LOADER_HEADERS,
        data={
            "intent": "create_task",
            "title": "Published Draft Task",
            "payload": json_dumps(payload),
            "draft-thumbnail": (BytesIO(image_upload_bytes()), "thumb.png"),
            "draft-image-1": (BytesIO(image_upload_bytes()), "image.png"),
        },
        content_type="multipart/form-data",
    )
    draft = create_response.get_json()

    def fail_if_indexing_is_called(*args, **kwargs):
        raise AssertionError("Draft publication should only mark RAG refresh needed.")

    monkeypatch.setattr(ingestion, "rebuild_azure_search_index", fail_if_indexing_is_called)
    monkeypatch.setattr(ingestion, "upload_to_azure_search", fail_if_indexing_is_called)

    publish_response = client.post(f"/api/loader/drafts/{draft['draftId']}/publish", headers=LOADER_HEADERS)

    assert publish_response.status_code == 201
    published = publish_response.get_json()
    assert published["projectId"] == "0888"
    assert published["taskNo"] == 0
    assert published["hasLocalContent"] is True
    assert published["task"]["content"][0]["imagesWithCaptions"][0]["caption"] == "Published draft image"

    task_folder = tmp_path / "assets" / "0888_Design_Atlas" / "000_Published_Draft_Task"
    assert (task_folder / "thumbnail.webp").exists()
    assert (task_folder / "00a.webp").exists()

    with app.app_context():
        stored_task = db.session.get(Task, ("0888", 0))
        stored_draft = db.session.get(Draft, draft["draftId"])
        marker = db.session.get(RagRefreshMarker, ("0888", 0))
        assert stored_task is not None
        assert stored_draft.status == "published"
        assert stored_draft.published_project_id == "0888"
        assert stored_draft.published_task_no == 0
        assert marker is not None
        assert marker.status == "needed"
        assert marker.marked_at is not None


def test_publish_draft_validation_failure_keeps_draft_active_and_production_unchanged(app, client):
    with app.app_context():
        _seed_publish_dependencies()

    create_response = client.post(
        "/api/loader/drafts",
        headers=LOADER_HEADERS,
        json={
            "intent": "create_task",
            "title": "Incomplete draft",
            "payload": {
                "projectMode": "existing",
                "projectSelect": "0888",
                "taskName": "Incomplete draft",
                "taskYear": "2026",
                "visibilityId": "1",
                "categoryId": "1",
                "selectedPeople": [1],
                "contentType": "upload_new",
                "thumbnail": None,
                "blocks": [{"id": "block-1", "type": "single-text", "texts": ["Draft text"], "images": [], "videos": []}],
            },
        },
    )
    draft = create_response.get_json()

    publish_response = client.post(f"/api/loader/drafts/{draft['draftId']}/publish", headers=LOADER_HEADERS)

    assert publish_response.status_code == 400
    body = publish_response.get_json()
    assert body["error"] == "validation_error"
    assert body["fields"]["thumbnail"] == "Required."

    with app.app_context():
        stored_draft = db.session.get(Draft, draft["draftId"])
        assert stored_draft.status == "active"
        assert stored_draft.published_project_id is None
        assert stored_draft.published_task_no is None
        assert db.session.get(Task, ("0888", 0)) is None


def test_publish_draft_commit_failure_keeps_production_unchanged(app, client, tmp_path, monkeypatch):
    with app.app_context():
        _seed_publish_dependencies()

    payload = {
        "projectMode": "existing",
        "projectSelect": "0888",
        "taskName": "Atomic Draft Task",
        "taskYear": "2026",
        "visibilityId": "1",
        "categoryId": "1",
        "selectedPeople": [1],
        "contentType": "upload_new",
        "thumbnail": {"draftMediaField": "draft-thumbnail"},
        "blocks": [{"id": "block-1", "type": "single-text", "texts": ["Atomic text"], "images": [], "videos": []}],
    }
    create_response = client.post(
        "/api/loader/drafts",
        headers=LOADER_HEADERS,
        data={
            "intent": "create_task",
            "title": "Atomic Draft Task",
            "payload": json_dumps(payload),
            "draft-thumbnail": (BytesIO(image_upload_bytes()), "thumb.png"),
        },
        content_type="multipart/form-data",
    )
    draft = create_response.get_json()

    original_commit = db.session.commit

    def fail_commit():
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr(db.session, "commit", fail_commit)
    publish_response = client.post(f"/api/loader/drafts/{draft['draftId']}/publish", headers=LOADER_HEADERS)
    monkeypatch.setattr(db.session, "commit", original_commit)

    assert publish_response.status_code == 500
    assert publish_response.get_json()["error"] == "task_creation_error"
    assert not (tmp_path / "assets" / "0888_Design_Atlas" / "000_Atomic_Draft_Task").exists()

    with app.app_context():
        stored_draft = db.session.get(Draft, draft["draftId"])
        assert stored_draft.status == "active"
        assert stored_draft.published_project_id is None
        assert stored_draft.published_task_no is None
        assert db.session.get(Task, ("0888", 0)) is None


def test_discard_draft_marks_draft_discarded_and_removes_it_from_active_list(app, client):
    with app.app_context():
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    create_response = client.post(
        "/api/loader/drafts",
        json={"intent": "create_task", "title": "Discard me", "payload": {"projectSelect": "0888"}},
        headers=LOADER_HEADERS,
    )
    draft = create_response.get_json()

    discard_response = client.post(f"/api/loader/drafts/{draft['draftId']}/discard", headers=LOADER_HEADERS)

    assert discard_response.status_code == 200
    discarded = discard_response.get_json()
    assert discarded["draftId"] == draft["draftId"]
    assert discarded["status"] == "discarded"
    assert discarded["publishedProjectId"] is None
    assert discarded["publishedTaskNo"] is None

    list_response = client.get("/api/loader/drafts", headers=LOADER_HEADERS)
    assert list_response.status_code == 200
    assert list_response.get_json()["drafts"] == []

    with app.app_context():
        assert db.session.get(Task, ("0888", 0)) is None


def test_discarded_draft_cannot_be_updated_or_published(app, client):
    with app.app_context():
        _seed_publish_dependencies()

    create_response = client.post(
        "/api/loader/drafts",
        json={
            "intent": "create_task",
            "title": "Discarded workflow draft",
            "payload": {
                "projectMode": "existing",
                "projectSelect": "0888",
                "taskName": "Discarded workflow draft",
                "taskYear": "2026",
                "visibilityId": "1",
                "categoryId": "1",
                "selectedPeople": [1],
                "contentType": "upload_new",
                "thumbnail": None,
                "blocks": [{"id": "block-1", "type": "single-text", "texts": ["Draft text"], "images": [], "videos": []}],
            },
        },
        headers=LOADER_HEADERS,
    )
    draft = create_response.get_json()
    discard_response = client.post(f"/api/loader/drafts/{draft['draftId']}/discard", headers=LOADER_HEADERS)
    assert discard_response.status_code == 200

    update_response = client.put(
        f"/api/loader/drafts/{draft['draftId']}",
        json={"intent": "create_task", "title": "Should not save", "payload": {"taskName": "Should not save"}},
        headers=LOADER_HEADERS,
    )
    publish_response = client.post(f"/api/loader/drafts/{draft['draftId']}/publish", headers=LOADER_HEADERS)

    assert update_response.status_code == 400
    assert update_response.get_json()["fields"]["draft"] == "Only active drafts can be updated."
    assert publish_response.status_code == 400
    assert publish_response.get_json()["fields"]["draft"] == "Only active drafts can be published."

    with app.app_context():
        stored_draft = db.session.get(Draft, draft["draftId"])
        assert stored_draft.status == "discarded"
        assert stored_draft.title == "Discarded workflow draft"
        assert stored_draft.published_project_id is None
        assert stored_draft.published_task_no is None
        assert db.session.get(Task, ("0888", 0)) is None



def _seed_edit_publish_task() -> None:
    db.session.add_all(
        [
            Category(category_id=1, name="Knowledge"),
            Category(category_id=2, name="Research"),
            Visibility(visibility_id=1, name="Internal"),
            Visibility(visibility_id=2, name="Practice"),
            User(user_id=1, name="Sam", surname="Navarro", portrait="sam.webp"),
            User(user_id=2, name="Alex", surname="Editor", portrait="alex.webp"),
            Project(project_id="0888", name="Design Atlas", year=2026),
            Task(project_id="0888", task_no=0, task_year=2024, name="Original Task", category_id=1, visibility_id=1),
        ]
    )
    db.session.flush()
    task = db.session.get(Task, ("0888", 0))
    db.session.add_all(
        [
            UserTask(user_id=1, task=task),
            Block(task=task, block_no=0, block_type="single-image"),
            Block(task=task, block_no=1, block_type="single-video"),
        ]
    )
    db.session.flush()
    image_block = db.session.get(Block, ("0888", 0, 0))
    video_block = db.session.get(Block, ("0888", 0, 1))
    db.session.add(TaskImage(block=image_block, image_no=0, filename="00a.webp", caption="Original image caption"))
    db.session.add(Video(block=video_block, video_no=0, filename="01a.mp4", caption="Original video caption"))
    task_folder = generate_path(task)
    task_folder.mkdir(parents=True)
    (task_folder / "thumbnail.webp").write_bytes(b"original thumbnail")
    (task_folder / "00a.webp").write_bytes(b"original image")
    (task_folder / "01a.mp4").write_bytes(b"original video")
    db.session.commit()


def _create_edit_draft_with_replacement_media() -> Draft:
    draft = Draft(
        intent="edit_task",
        status="active",
        source_project_id="0888",
        source_task_no=0,
        title="Edit Original Task",
        payload_json={
            "projectMode": "existing",
            "projectSelect": "0888",
            "taskName": "Updated Task",
            "taskYear": "2027",
            "visibilityId": "2",
            "categoryId": "2",
            "selectedPeople": [2],
            "contentType": "upload_new",
            "thumbnail": {"draftMedia": {"draftMediaId": None}},
            "blocks": [
                {
                    "id": "source-block-0",
                    "type": "one-image-one-text-right",
                    "texts": ["Updated text"],
                    "images": [
                        {
                            "id": "replacement-image-0",
                            "caption": "Replaced existing image caption",
                            "draftMedia": {"draftMediaId": None},
                        }
                    ],
                    "videos": [],
                },
                {
                    "id": "replacement-block-1",
                    "type": "single-image",
                    "texts": [],
                    "images": [
                        {
                            "id": "replacement-image",
                            "caption": "Replacement image caption",
                            "draftMedia": {"draftMediaId": None},
                        }
                    ],
                    "videos": [],
                },
            ],
        },
    )
    db.session.add(draft)
    db.session.flush()
    media = DraftMedia(
        draft=draft,
        filename="replacement.png",
        original_filename="replacement.png",
        content_type="image/png",
        byte_size=len(image_upload_bytes()),
    )
    db.session.add(media)
    db.session.flush()
    draft.payload_json["thumbnail"]["draftMedia"]["draftMediaId"] = media.draft_media_id
    draft.payload_json["blocks"][0]["images"][0]["draftMedia"]["draftMediaId"] = media.draft_media_id
    draft.payload_json["blocks"][1]["images"][0]["draftMedia"]["draftMediaId"] = media.draft_media_id
    flag_modified(draft, "payload_json")
    draft_folder = Path(current_app.config["DRAFT_ASSETS_ROOT"]) / str(draft.draft_id)
    draft_folder.mkdir(parents=True)
    (draft_folder / media.filename).write_bytes(image_upload_bytes())
    db.session.commit()
    return draft


def test_update_edit_draft_stages_replacement_media_and_publish_replaces_files(app, client, tmp_path):
    with app.app_context():
        _seed_edit_publish_task()

    draft_response = client.post("/api/loader/tasks/0888/0/draft", headers=LOADER_HEADERS)
    assert draft_response.status_code == 201
    draft = draft_response.get_json()
    payload = draft["payload"]
    payload["thumbnail"] = {"draftMediaField": "draft-thumbnail"}
    payload["blocks"][0]["images"][0] = {
        "id": "source-image-0-0",
        "caption": "Multipart replacement image",
        "draftMediaField": "draft-image-0",
    }

    update_response = client.put(
        f"/api/loader/drafts/{draft['draftId']}",
        headers=LOADER_HEADERS,
        data={
            "intent": "edit_task",
            "title": "Edit Original Task",
            "payload": json_dumps(payload),
            "draft-thumbnail": (BytesIO(image_upload_bytes("red")), "thumb.png"),
            "draft-image-0": (BytesIO(image_upload_bytes("green")), "image.png"),
        },
        content_type="multipart/form-data",
    )

    assert update_response.status_code == 200
    updated = update_response.get_json()
    assert updated["payload"]["thumbnail"]["draftMedia"]["originalFilename"] == "thumb.png"
    assert "productionMedia" not in updated["payload"]["thumbnail"]
    assert updated["payload"]["blocks"][0]["images"][0]["draftMedia"]["originalFilename"] == "image.png"
    assert "productionMedia" not in updated["payload"]["blocks"][0]["images"][0]

    publish_response = client.post(f"/api/loader/drafts/{draft['draftId']}/publish", headers=LOADER_HEADERS)

    assert publish_response.status_code == 201
    task_folder = tmp_path / "assets" / "0888_Design_Atlas" / "000_Original_Task"
    assert (task_folder / "thumbnail.webp").read_bytes() != b"original thumbnail"
    assert (task_folder / "00a.webp").read_bytes() != b"original image"

    detail_response = client.get("/api/tasks/0888/0")
    detail = detail_response.get_json()
    assert detail["thumbnailUrl"].startswith("/assets/0888_Design_Atlas/000_Original_Task/thumbnail.webp?v=")
    assert detail["content"][0]["imagesWithCaptions"][0]["src"].startswith("/assets/0888_Design_Atlas/000_Original_Task/00a.webp?v=")

def test_publish_edit_draft_updates_existing_task_and_marks_draft_published(app, client, tmp_path, monkeypatch):
    with app.app_context():
        _seed_edit_publish_task()
        draft = _create_edit_draft_with_replacement_media()
        draft_id = draft.draft_id

    def fail_if_indexing_is_called(*args, **kwargs):
        raise AssertionError("Draft publication should only mark RAG refresh needed.")

    monkeypatch.setattr(ingestion, "rebuild_azure_search_index", fail_if_indexing_is_called)
    monkeypatch.setattr(ingestion, "upload_to_azure_search", fail_if_indexing_is_called)

    publish_response = client.post(f"/api/loader/drafts/{draft_id}/publish", headers=LOADER_HEADERS)

    assert publish_response.status_code == 201
    published = publish_response.get_json()
    assert published["projectId"] == "0888"
    assert published["taskNo"] == 0
    assert published["taskUrl"] == "/projects/0888/0"
    assert published["hasLocalContent"] is True
    assert published["task"]["name"] == "Updated Task"
    assert published["task"]["content"][0]["type"] == "one-image-one-text-right"
    assert published["task"]["content"][0]["imagesWithCaptions"][0]["src"].startswith("/assets/0888_Design_Atlas/000_Updated_Task/00a.webp?v=")
    assert published["task"]["content"][0]["imagesWithCaptions"][0]["caption"] == "Replaced existing image caption"
    assert published["task"]["content"][1]["imagesWithCaptions"][0]["caption"] == "Replacement image caption"

    task_folder = tmp_path / "assets" / "0888_Design_Atlas" / "000_Updated_Task"
    assert (task_folder / "thumbnail.webp").read_bytes() != b"original thumbnail"
    assert (task_folder / "00a.webp").exists()
    assert (task_folder / "00a.webp").read_bytes() != b"original image"
    assert (task_folder / "01a.webp").exists()
    assert (tmp_path / "assets" / "0888_Design_Atlas" / "000_Original_Task" / "01a.mp4").read_bytes() == b"original video"

    with app.app_context():
        task = db.session.get(Task, ("0888", 0))
        assert task.name == "Updated Task"
        assert task.task_year == 2027
        assert task.visibility_id == 2
        assert task.category_id == 2
        assert [link.user_id for link in task.user_tasks] == [2]
        assert [(block.block_no, block.block_type) for block in task.blocks] == [(0, "one-image-one-text-right"), (1, "single-image")]
        first_block = db.session.get(Block, ("0888", 0, 0))
        second_block = db.session.get(Block, ("0888", 0, 1))
        assert [text.content for text in first_block.texts] == ["Updated text"]
        assert [(image.image_no, image.filename, image.caption) for image in first_block.images] == [("0", "00a.webp", "Replaced existing image caption")]
        assert [(image.image_no, image.filename, image.caption) for image in second_block.images] == [("0", "01a.webp", "Replacement image caption")]
        assert second_block.videos == []
        stored_draft = db.session.get(Draft, draft_id)
        marker = db.session.get(RagRefreshMarker, ("0888", 0))
        assert stored_draft.status == "published"
        assert stored_draft.published_project_id == "0888"
        assert stored_draft.published_task_no == 0
        assert marker is not None
        assert marker.status == "needed"
        assert marker.marked_at is not None


def test_publish_edit_draft_commit_failure_keeps_existing_task_unchanged(app, client, monkeypatch):
    with app.app_context():
        _seed_edit_publish_task()
        draft = _create_edit_draft_with_replacement_media()
        draft_id = draft.draft_id

    original_commit = db.session.commit

    def fail_commit():
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr(db.session, "commit", fail_commit)
    publish_response = client.post(f"/api/loader/drafts/{draft_id}/publish", headers=LOADER_HEADERS)
    monkeypatch.setattr(db.session, "commit", original_commit)

    assert publish_response.status_code == 500
    assert publish_response.get_json()["error"] == "task_creation_error"

    with app.app_context():
        task = db.session.get(Task, ("0888", 0))
        assert task.name == "Original Task"
        assert task.task_year == 2024
        assert task.visibility_id == 1
        assert task.category_id == 1
        assert [link.user_id for link in task.user_tasks] == [1]
        assert [(block.block_no, block.block_type) for block in task.blocks] == [(0, "single-image"), (1, "single-video")]
        first_block = db.session.get(Block, ("0888", 0, 0))
        second_block = db.session.get(Block, ("0888", 0, 1))
        assert [(image.filename, image.caption) for image in first_block.images] == [("00a.webp", "Original image caption")]
        assert (Path(current_app.config["ASSET_ROOT"]) / "0888_Design_Atlas" / "000_Original_Task" / "thumbnail.webp").read_bytes() == b"original thumbnail"
        assert (Path(current_app.config["ASSET_ROOT"]) / "0888_Design_Atlas" / "000_Original_Task" / "00a.webp").read_bytes() == b"original image"
        assert [(video.filename, video.caption) for video in second_block.videos] == [("01a.mp4", "Original video caption")]
        stored_draft = db.session.get(Draft, draft_id)
        assert stored_draft.status == "active"
        assert stored_draft.published_project_id is None
        assert stored_draft.published_task_no is None
        assert db.session.get(RagRefreshMarker, ("0888", 0)) is None


def test_loader_task_picker_searches_and_sorts_production_tasks(app, client):
    with app.app_context():
        db.session.add_all(
            [
                Category(category_id=1, name="Knowledge"),
                Visibility(visibility_id=1, name="Internal"),
                Project(project_id="0999", name="Robotics", year=2025),
                Project(project_id="0888", name="Design Atlas", year=2026),
                Task(project_id="0999", task_no=1, task_year=2025, name="Robot Arm", category_id=1, visibility_id=1),
                Task(project_id="0888", task_no=2, task_year=2026, name="Atrium Study", category_id=1, visibility_id=1),
                Task(project_id="0888", task_no=0, task_year=2024, name="Facade Review", category_id=1, visibility_id=1),
            ]
        )
        db.session.commit()

    response = client.get("/api/loader/tasks?query=atlas", headers=LOADER_HEADERS)

    assert response.status_code == 200
    assert response.get_json()["tasks"] == [
        {
            "projectId": "0888",
            "projectName": "Design Atlas",
            "taskNo": 0,
            "taskName": "Facade Review",
            "taskYear": 2024,
            "thumbnailUrl": "/assets/0888_Design_Atlas/000_Facade_Review/thumbnail.webp",
        },
        {
            "projectId": "0888",
            "projectName": "Design Atlas",
            "taskNo": 2,
            "taskName": "Atrium Study",
            "taskYear": 2026,
            "thumbnailUrl": "/assets/0888_Design_Atlas/002_Atrium_Study/thumbnail.webp",
        },
    ]

    task_year_response = client.get('/api/loader/tasks?query=2024', headers=LOADER_HEADERS)
    project_year_response = client.get('/api/loader/tasks?query=2025', headers=LOADER_HEADERS)

    assert [task['taskName'] for task in task_year_response.get_json()['tasks']] == ['Facade Review']
    assert [task['taskName'] for task in project_year_response.get_json()['tasks']] == ['Robot Arm']


def test_open_edit_draft_creates_or_reuses_one_active_draft_for_source_task(app, client):
    with app.app_context():
        db.session.add_all(
            [
                Category(category_id=1, name="Knowledge"),
                Visibility(visibility_id=1, name="Internal"),
                User(user_id=1, name="Sam", surname="Navarro", portrait="sam.webp"),
                Project(project_id="0888", name="Design Atlas", year=2026, client="Example Client", collaborators="Studio", confidential=True),
                Task(project_id="0888", task_no=0, task_year=2026, name="Atrium Study", category_id=1, visibility_id=1, enable_rag=True),
            ]
        )
        db.session.flush()
        task = db.session.get(Task, ("0888", 0))
        db.session.add_all(
            [
                UserTask(user_id=1, task=task),
                Block(task=task, block_no=0, block_type="one-image-one-text-right"),
                Block(task=task, block_no=1, block_type="single-video"),
            ]
        )
        db.session.flush()
        block = db.session.get(Block, ("0888", 0, 0))
        video_block = db.session.get(Block, ("0888", 0, 1))
        db.session.add(Text(block=block, text_no=0, content="Existing task text"))
        db.session.add(TaskImage(block=block, image_no=0, filename="00a.webp", caption="Existing image caption"))
        db.session.add(Video(block=video_block, video_no=0, filename="01a.mp4", caption="Existing video caption"))
        task_folder = generate_path(task)
        task_folder.mkdir(parents=True)
        (task_folder / "thumbnail.webp").write_bytes(b"thumbnail")
        db.session.commit()

    first_response = client.post("/api/loader/tasks/0888/0/draft", headers=LOADER_HEADERS)
    second_response = client.post("/api/loader/tasks/0888/0/draft", headers=LOADER_HEADERS)

    assert first_response.status_code == 201
    assert second_response.status_code == 200
    first = first_response.get_json()
    second = second_response.get_json()
    assert second["draftId"] == first["draftId"]
    assert first["intent"] == "edit_task"
    assert first["status"] == "active"
    assert first["sourceProjectId"] == "0888"
    assert first["sourceTaskNo"] == 0
    assert first["title"] == "Edit Atrium Study"
    assert first["payload"]["projectMode"] == "existing"
    assert first["payload"]["projectSelect"] == "0888"
    assert first["payload"]["projectContext"] == {
        "projectId": "0888",
        "name": "Design Atlas",
        "year": 2026,
        "client": "Example Client",
        "collaborators": "Studio",
        "confidential": True,
    }
    assert first["payload"]["taskName"] == "Atrium Study"
    assert first["payload"]["taskYear"] == "2026"
    assert first["payload"]["visibilityId"] == "1"
    assert first["payload"]["categoryId"] == "1"
    assert first["payload"]["enableRag"] is True
    assert first["payload"]["selectedPeople"] == [1]
    assert first["payload"]["thumbnail"]["productionMedia"]["filename"] == "thumbnail.webp"
    assert first["payload"]["thumbnail"]["productionMedia"]["url"].startswith("/assets/0888_Design_Atlas/000_Atrium_Study/thumbnail.webp?v=")
    assert first["payload"]["blocks"][0]["type"] == "one-image-one-text-right"
    assert first["payload"]["blocks"][0]["texts"] == ["Existing task text"]
    assert first["payload"]["blocks"][0]["images"] == [
        {
            "id": "source-image-0-0",
            "caption": "Existing image caption",
            "productionMedia": {
                "filename": "00a.webp",
                "url": "/assets/0888_Design_Atlas/000_Atrium_Study/00a.webp",
            },
        }
    ]
    assert first["payload"]["blocks"][1]["type"] == "single-video"
    assert first["payload"]["blocks"][1]["videos"] == [
        {
            "id": "source-video-1-0",
            "caption": "Existing video caption",
            "productionMedia": {
                "filename": "01a.mp4",
                "url": "/assets/0888_Design_Atlas/000_Atrium_Study/01a.mp4",
            },
        }
    ]

    with app.app_context():
        active_edit_drafts = db.session.query(Draft).filter_by(intent="edit_task", source_project_id="0888", source_task_no=0).all()
        assert len(active_edit_drafts) == 1

def test_preview_edit_draft_renders_existing_production_media(app, client):
    with app.app_context():
        _seed_edit_publish_task()

    draft_response = client.post("/api/loader/tasks/0888/0/draft", headers=LOADER_HEADERS)
    draft = draft_response.get_json()

    preview_response = client.post(f"/api/loader/drafts/{draft['draftId']}/preview", headers=LOADER_HEADERS)

    assert preview_response.status_code == 200
    preview = preview_response.get_json()
    assert preview["name"] == "Original Task"
    assert preview["content"][0]["imagesWithCaptions"][0]["src"].startswith("/assets/0888_Design_Atlas/000_Original_Task/00a.webp?v=")
    assert preview["content"][0]["imagesWithCaptions"][0]["caption"] == "Original image caption"
    assert preview["content"][1]["videosWithCaptions"][0]["src"].startswith("/assets/0888_Design_Atlas/000_Original_Task/01a.mp4?v=")
    assert preview["content"][1]["videosWithCaptions"][0]["caption"] == "Original video caption"


def test_soft_delete_task_requires_exact_task_name(app, client):
    with app.app_context():
        _seed_edit_publish_task()

    response = client.delete(
        "/api/loader/tasks/0888/0",
        json={"confirmationName": "Wrong task"},
        headers=LOADER_HEADERS,
    )

    assert response.status_code == 400
    assert response.get_json()["fields"] == {"confirmationName": "Must match the task name exactly."}

    response = client.delete(
        "/api/loader/tasks/0888/0",
        json={"confirmationName": "Original Task "},
        headers=LOADER_HEADERS,
    )

    assert response.status_code == 400
    assert response.get_json()["fields"] == {"confirmationName": "Must match the task name exactly."}

    with app.app_context():
        task = db.session.get(Task, ("0888", 0))
        assert task.deleted_at is None


def test_soft_delete_task_hides_task_discards_edit_drafts_and_marks_rag_refresh(app, client, tmp_path):
    with app.app_context():
        _seed_edit_publish_task()

    draft_response = client.post("/api/loader/tasks/0888/0/draft", headers=LOADER_HEADERS)
    draft = draft_response.get_json()

    response = client.delete(
        "/api/loader/tasks/0888/0",
        json={"confirmationName": "Original Task"},
        headers=LOADER_HEADERS,
    )

    assert response.status_code == 200
    assert response.get_json() == {"projectId": "0888", "taskNo": 0, "deleted": True}

    assert client.get("/api/tasks").get_json()["tasks"] == []
    assert client.get("/api/tasks/0888/0").status_code == 404
    assert client.get("/api/loader/tasks", headers=LOADER_HEADERS).get_json()["tasks"] == []
    assert client.post("/api/loader/tasks/0888/0/draft", headers=LOADER_HEADERS).status_code == 404
    assert (tmp_path / "assets" / "0888_Design_Atlas" / "000_Original_Task" / "thumbnail.webp").exists()

    with app.app_context():
        task = db.session.get(Task, ("0888", 0))
        stored_draft = db.session.get(Draft, draft["draftId"])
        marker = db.session.get(RagRefreshMarker, ("0888", 0))
        assert task.deleted_at is not None
        assert task.deleted_by == "loader"
        assert stored_draft.status == "discarded"
        assert marker is not None
        assert marker.status == "needed"
        assert build_rag_chunks() == []
def test_loader_drafts_require_loader_password(client):
    response = client.get("/api/loader/drafts")

    assert response.status_code == 401
    assert response.get_json()["error"] == "unauthorized"


def image_upload_bytes(color: str = "blue") -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (4, 4), color=color).save(buffer, format="PNG")
    return buffer.getvalue()


def json_dumps(value):
    import json

    return json.dumps(value)
