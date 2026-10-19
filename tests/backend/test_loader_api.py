"""Tests for loader ingestion, preview generation, and explicit asset routes."""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from backend.extensions import db
from backend.models import Category, Project, Task, User, Visibility


LOADER_HEADERS = {"X-Loader-Password": "atlas-demo"}


def _image_upload(name: str = "test.png"):
    buf = BytesIO()
    Image.new("RGB", (4, 4), color="red").save(buf, format="PNG")
    buf.seek(0)
    return buf, name


def _seed_loader_dependencies():
    db.session.add_all(
        [
            Category(category_id=1, name="Knowledge"),
            Visibility(visibility_id=1, name="Internal"),
            User(user_id=1, name="Sam", surname="Navarro", portrait="sam.webp"),
        ]
    )
    db.session.commit()


def test_loader_options_endpoint_returns_seed_lists(app, client):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.get("/api/loader/options", headers=LOADER_HEADERS)

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["projects"][0]["projectId"] == "0888"
    assert payload["categories"][0]["name"] == "Knowledge"
    assert payload["visibility"][0]["name"] == "Internal"
    assert payload["users"][0]["userId"] == 1


def test_loader_options_excludes_inactive_users(app, client):
    with app.app_context():
        db.session.add_all(
            [
                Category(category_id=1, name="Knowledge"),
                Visibility(visibility_id=1, name="Internal"),
                User(user_id=1, name="Active", surname="Person", portrait="active.webp", active=True),
                User(user_id=2, name="Inactive", surname="Person", portrait="inactive.webp", active=False),
            ]
        )
        db.session.commit()

    response = client.get("/api/loader/options", headers=LOADER_HEADERS)

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["users"] == [
        {"userId": 1, "name": "Active", "surname": "Person", "portrait": "active.webp"}
    ]


def test_create_task_endpoint_persists_project_task_blocks_and_assets(app, client, tmp_path):
    with app.app_context():
        _seed_loader_dependencies()

    response = client.post(
        "/api/tasks",
        headers=LOADER_HEADERS,
        data={
            "project_select": "new",
            "code": "P15777",
            "name": "Lunar Outfitting",
            "year": "2022",
            "client": "NASA",
            "collaborators": "Stanford",
            "confidential": "true",
            "task_name": "Lunar Outfitting",
            "task_year": "2022",
            "visibility_id": "1",
            "category_id": "1",
            "enable_rag": "true",
            "person_ids": "1",
            "thumbnail": _image_upload("thumb.png"),
            "blocks[0][blockID]": "0",
            "blocks[0][blockType]": "single-text",
            "blocks[0][texts][0][content]": "Hello world",
            "blocks[1][blockID]": "1",
            "blocks[1][blockType]": "single-image",
            "blocks[1][images][0][caption]": "Preview caption",
            "blocks[1][images][0][file]": _image_upload("image.png"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    payload = response.get_json()
    assert payload["projectId"] == "P15777"
    assert payload["taskNo"] == 0
    assert payload["hasLocalContent"] is True
    assert payload["task"]["content"][0]["blockNo"] == 0
    assert payload["task"]["content"][0]["texts"] == ["Hello world"]
    assert payload["task"]["content"][0]["textAnchors"] == ["rag-block-0-text-0"]
    assert payload["task"]["content"][1]["imagesWithCaptions"][0]["sourceAnchor"] == "rag-block-1-image_caption-0"
    assert payload["task"]["content"][1]["blockNo"] == 1
    assert payload["task"]["content"][1]["imagesWithCaptions"][0]["caption"] == "Preview caption"

    with app.app_context():
        stored_task = db.session.get(Task, ("P15777", 0))
        assert stored_task is not None

        asset_root = tmp_path / "assets"
        task_folder = asset_root / "P15777_Lunar_Outfitting" / "000_Lunar_Outfitting"
        assert (task_folder / "thumbnail.webp").exists()
        assert (task_folder / "01a.webp").exists()


def test_preview_endpoint_returns_preview_payload_and_file(app, client, tmp_path):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.post(
        "/api/preview",
        headers=LOADER_HEADERS,
        data={
            "project_select": "0888",
            "task_name": "Preview Task",
            "task_year": "2026",
            "visibility_id": "1",
            "category_id": "1",
            "blocks[0][blockID]": "0",
            "blocks[0][blockType]": "single-image",
            "blocks[0][images][0][caption]": "Preview image",
            "blocks[0][images][0][file]": _image_upload("preview.png"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["name"] == "Preview Task"
    assert payload["content"][0]["blockNo"] == 0
    assert payload["content"][0]["imagesWithCaptions"][0]["caption"] == "Preview image"

    preview_id = payload["previewId"]
    preview_file = tmp_path / "preview_assets" / preview_id / "00a.webp"
    assert preview_file.exists()

    asset_response = client.get(payload["content"][0]["images"][0])
    assert asset_response.status_code == 200


def test_preview_endpoint_returns_single_text_block(app, client):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.post(
        "/api/preview",
        headers=LOADER_HEADERS,
        data={
            "project_select": "0888",
            "task_name": "Text Preview",
            "task_year": "2026",
            "visibility_id": "1",
            "category_id": "1",
            "blocks[0][blockID]": "0",
            "blocks[0][blockType]": "single-text",
            "blocks[0][texts][0][content]": "Standalone text",
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["content"][0] == {
        "blockNo": 0,
        "type": "single-text",
        "images": [],
        "captions": [],
        "imagesWithCaptions": [],
        "texts": ["Standalone text"],
        "videosWithCaptions": [],
    }


def test_create_task_endpoint_persists_single_text_block(app, client):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.post(
        "/api/tasks",
        headers=LOADER_HEADERS,
        data={
            "project_select": "0888",
            "task_name": "Text Submit",
            "task_year": "2026",
            "visibility_id": "1",
            "category_id": "1",
            "enable_rag": "true",
            "person_ids": "1",
            "thumbnail": _image_upload("thumb.png"),
            "blocks[0][blockID]": "0",
            "blocks[0][blockType]": "single-text",
            "blocks[0][texts][0][content]": "Persisted text",
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    payload = response.get_json()
    assert payload["hasLocalContent"] is True
    assert payload["task"]["content"][0]["type"] == "single-text"
    assert payload["task"]["content"][0]["texts"] == ["Persisted text"]
    assert payload["task"]["enableRag"] is True
    with app.app_context():
        task = db.session.get(Task, ("0888", payload["taskNo"]))
        assert task.enable_rag is True


def test_loader_ignores_empty_text_entries(app, client):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.post(
        "/api/preview",
        headers=LOADER_HEADERS,
        data={
            "project_select": "0888",
            "task_name": "Empty Text",
            "task_year": "2026",
            "visibility_id": "1",
            "category_id": "1",
            "blocks[0][blockID]": "0",
            "blocks[0][blockType]": "single-text",
            "blocks[0][texts][0][content]": "   ",
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    assert response.get_json()["content"][0]["texts"] == []


def test_create_task_rejects_media_caption_without_file(app, client):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.post(
        "/api/tasks",
        headers=LOADER_HEADERS,
        data={
            "project_select": "0888",
            "task_name": "Missing Image File",
            "task_year": "2026",
            "visibility_id": "1",
            "category_id": "1",
            "enable_rag": "true",
            "person_ids": "1",
            "thumbnail": _image_upload("thumb.png"),
            "blocks[0][blockID]": "0",
            "blocks[0][blockType]": "single-image",
            "blocks[0][images][0][caption]": "Caption without upload",
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    payload = response.get_json()
    assert payload["fields"]["blocks[0][images][0][file]"] == "Missing file."


def test_preview_ignores_media_caption_without_file(app, client):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.post(
        "/api/preview",
        headers=LOADER_HEADERS,
        data={
            "project_select": "0888",
            "task_name": "Caption Preview",
            "task_year": "2026",
            "visibility_id": "1",
            "category_id": "1",
            "blocks[0][blockID]": "0",
            "blocks[0][blockType]": "single-image",
            "blocks[0][images][0][caption]": "Caption without upload",
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["content"][0]["images"] == []
    assert payload["content"][0]["imagesWithCaptions"] == []


def test_loader_preserves_sparse_block_order_and_numbers(app, client):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.post(
        "/api/preview",
        headers=LOADER_HEADERS,
        data={
            "project_select": "0888",
            "task_name": "Sparse Blocks",
            "task_year": "2026",
            "visibility_id": "1",
            "category_id": "1",
            "blocks[2][blockID]": "2",
            "blocks[2][blockType]": "single-text",
            "blocks[2][texts][0][content]": "Third",
            "blocks[0][blockID]": "0",
            "blocks[0][blockType]": "single-text",
            "blocks[0][texts][0][content]": "First",
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    content = response.get_json()["content"]
    assert [block["blockNo"] for block in content] == [0, 2]
    assert [block["texts"][0] for block in content] == ["First", "Third"]


def test_create_task_allows_linked_content_without_blocks(app, client):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.post(
        "/api/tasks",
        headers=LOADER_HEADERS,
        data={
            "project_select": "0888",
            "task_name": "Linked Task",
            "task_year": "2026",
            "visibility_id": "1",
            "category_id": "1",
            "enable_rag": "true",
            "person_ids": "1",
            "external_link": "https://example.com/task",
            "thumbnail": _image_upload("thumb.png"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    payload = response.get_json()
    assert payload["hasLocalContent"] is False
    assert payload["task"]["externalLink"] == "https://example.com/task"


def test_create_task_validation_reports_unknown_references_and_block_type(app, client):
    with app.app_context():
        _seed_loader_dependencies()
        db.session.add(Project(project_id="0888", name="Design Atlas", year=2026))
        db.session.commit()

    response = client.post(
        "/api/tasks",
        headers=LOADER_HEADERS,
        data={
            "project_select": "missing",
            "task_name": "Bad References",
            "task_year": "2026",
            "visibility_id": "999",
            "category_id": "999",
            "person_ids": "999",
            "thumbnail": _image_upload("thumb.png"),
            "blocks[0][blockID]": "0",
            "blocks[0][blockType]": "unsupported",
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    fields = response.get_json()["fields"]
    assert fields["project_select"] == "Unknown project."
    assert fields["visibility_id"] == "Unknown visibility."
    assert fields["category_id"] == "Unknown category."
    assert fields["person_ids"] == "One or more selected users do not exist."
    assert fields["blocks[0][blockType]"] == "Unsupported block type."


def test_create_task_validation_error_returns_structured_fields(app, client):
    with app.app_context():
        _seed_loader_dependencies()

    response = client.post(
        "/api/tasks",
        headers=LOADER_HEADERS,
        data={
            "project_select": "new",
            "task_name": "",
            "task_year": "",
            "visibility_id": "1",
            "category_id": "1",
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    payload = response.get_json()
    assert payload["error"] == "validation_error"
    assert "task_name" in payload["fields"]
    assert "thumbnail" in payload["fields"]


def test_loader_options_rejects_missing_password(client):
    response = client.get("/api/loader/options")

    assert response.status_code == 401
    assert response.get_json()["error"] == "unauthorized"


def test_loader_options_rejects_wrong_password(client):
    response = client.get("/api/loader/options", headers={"X-Loader-Password": "wrong"})

    assert response.status_code == 401
    assert response.get_json()["error"] == "unauthorized"
