"""Video encoding and thumbnail publication contract tests."""
from io import BytesIO
import json
import os
import shutil
import subprocess

import pytest
from PIL import Image
from werkzeug.datastructures import FileStorage

from backend.extensions import db
from backend.models import Category, Project, Task, Visibility
from backend.repositories import generate_path
from backend.services.thumbnails import prepare_thumbnail

HEADERS = {"X-Loader-Password": "atlas-demo"}


@pytest.fixture()
def clip(tmp_path):
    encoder = os.environ.get("FFMPEG_BINARY") or shutil.which("ffmpeg")
    if not encoder:
        pytest.skip("FFmpeg is required for real thumbnail encoding tests")
    path = tmp_path / "input.mp4"
    subprocess.run([encoder, "-y", "-f", "lavfi", "-i", "testsrc2=size=960x540:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "21",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(path)],
                   capture_output=True, check=True)
    return path


def image_upload():
    output = BytesIO()
    Image.new("RGB", (40, 30), "red").save(output, "PNG")
    output.seek(0)
    return output, "image.png"


def save(client, payload, upload, draft_id=None):
    url = "/api/loader/drafts" + (f"/{draft_id}" if draft_id else "")
    return client.open(url, method="PUT" if draft_id else "POST", headers=HEADERS,
                       data={"intent": "edit_task" if draft_id else "create_task", "title": "Video task",
                             "payload": json.dumps({**payload, "thumbnail": {"draftMediaField": "draft-thumbnail"}}),
                             "draft-thumbnail": upload})


def test_real_encoding_strips_audio_caps_resolution_rate_and_keeps_duration(clip, tmp_path):
    with clip.open("rb") as source:
        result = prepare_thumbnail(FileStorage(source, filename="input.mp4"), tmp_path / "encoded")
    encoded = subprocess.run([os.environ.get("FFMPEG_BINARY", "ffmpeg"), "-i", str(result)], capture_output=True, text=True)
    assert "Video: h264" in encoded.stderr
    assert "640x480" in encoded.stderr
    assert "24 fps" in encoded.stderr
    assert "Audio:" not in encoded.stderr
    assert "Duration: 00:00:21." in encoded.stderr
    assert result.stat().st_size < 2_500_000
    assert Image.open(result.with_suffix(".webp")).size == (640, 480)
    content = result.read_bytes()
    assert content.index(b"moov") < content.index(b"mdat")


def test_video_draft_preview_publish_replace_and_rollback(app, client, clip, monkeypatch):
    with app.app_context():
        db.session.add_all([Category(category_id=1, name="Knowledge"), Visibility(visibility_id=1, name="Design Atlas"),
                            Project(project_id="video", name="Video", year=2026)])
        db.session.commit()
    payload = {"projectMode": "existing", "projectSelect": "video", "taskName": "Video task",
               "taskYear": "2026", "categoryId": "1", "visibilityId": "1", "selectedPeople": [],
               "blocks": [], "externalLink": "https://example.com"}
    with clip.open("rb") as source:
        response = save(client, payload, (source, "clip.mp4"))
    assert response.status_code == 201, response.json
    draft = response.json
    media = draft["payload"]["thumbnail"]["draftMedia"]
    assert media["contentType"] == "video/mp4"
    assert client.get(media["posterUrl"]).status_code == 401
    assert client.get(media["posterUrl"], headers=HEADERS).mimetype == "image/webp"
    # Saving has already encoded the clip; publication and preview must reuse it.
    monkeypatch.setattr("backend.services.thumbnails._ffmpeg", lambda *a, **k: pytest.fail("Unexpected re-encoding"))
    preview = client.post(f"/api/loader/drafts/{draft['draftId']}/preview", headers=HEADERS)
    assert preview.status_code == 200, preview.json
    assert preview.json["thumbnailVideoUrl"].endswith("thumbnail.mp4")
    published = client.post(f"/api/loader/drafts/{draft['draftId']}/publish", headers=HEADERS)
    assert published.status_code == 201, published.json
    with app.app_context():
        folder = generate_path(db.session.get(Task, ("video", 0)))
    before = {name: (folder / name).read_bytes() for name in ("thumbnail.webp", "thumbnail.mp4")}
    card = client.get("/api/tasks").json["tasks"][0]
    assert "thumbnail.mp4" in card["thumbnailVideoUrl"]
    assert "thumbnail.webp" in card["thumbnailUrl"]
    edit = client.post("/api/loader/tasks/video/0/draft", headers=HEADERS).json
    assert edit["payload"]["thumbnail"]["productionMedia"]["filename"] == "thumbnail.mp4"
    renamed_payload = {**edit["payload"], "taskName": "Renamed video task"}
    assert client.put(f"/api/loader/drafts/{edit['draftId']}", headers=HEADERS,
                      json={"payload": renamed_payload}).status_code == 200
    assert client.post(f"/api/loader/drafts/{edit['draftId']}/publish", headers=HEADERS).status_code == 201
    with app.app_context():
        folder = generate_path(db.session.get(Task, ("video", 0)))
    assert all((folder / name).read_bytes() == content for name, content in before.items())
    edit = client.post("/api/loader/tasks/video/0/draft", headers=HEADERS).json
    replacement = save(client, edit["payload"], image_upload(), edit["draftId"])
    assert replacement.status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(db.session, "commit", lambda: (_ for _ in ()).throw(RuntimeError("commit failed")))
        failure = client.post(f"/api/loader/drafts/{edit['draftId']}/publish", headers=HEADERS)
        assert failure.status_code == 500
    assert all((folder / name).read_bytes() == content for name, content in before.items())
    assert client.post(f"/api/loader/drafts/{edit['draftId']}/publish", headers=HEADERS).status_code == 201
    assert not (folder / "thumbnail.mp4").exists()
    assert client.get("/api/tasks").json["tasks"][0]["thumbnailVideoUrl"] is None
    # Renaming back to a historical folder must not resurrect its old video.
    edit = client.post("/api/loader/tasks/video/0/draft", headers=HEADERS).json
    assert client.put(f"/api/loader/drafts/{edit['draftId']}", headers=HEADERS,
                      json={"payload": {**edit["payload"], "taskName": "Video task"}}).status_code == 200
    assert client.post(f"/api/loader/drafts/{edit['draftId']}/publish", headers=HEADERS).status_code == 201
    assert client.get("/api/tasks").json["tasks"][0]["thumbnailVideoUrl"] is None


def test_bad_video_does_not_replace_saved_draft(client):
    created = save(client, {"blocks": []}, image_upload()).json
    response = save(client, created["payload"], (BytesIO(b"not video"), "bad.mp4"), created["draftId"])
    assert response.status_code == 400
    retained = client.get(f"/api/loader/drafts/{created['draftId']}", headers=HEADERS).json
    assert retained["payload"] == created["payload"]


def test_upload_size_is_enforced_before_encoding(client, monkeypatch):
    monkeypatch.setattr("backend.services.thumbnails.MAX_VIDEO_BYTES", 8)
    response = save(client, {}, (BytesIO(b"too much data"), "clip.mov"))
    assert response.status_code == 400
    assert "100 MB" in response.json["message"]


@pytest.mark.parametrize("extension,codec", [("mov", "libx264"), ("webm", "libvpx-vp9")])
def test_portrait_low_frame_rate_formats_are_not_upscaled(tmp_path, extension, codec):
    encoder = os.environ.get("FFMPEG_BINARY") or shutil.which("ffmpeg")
    if not encoder:
        pytest.skip("FFmpeg is required for real thumbnail encoding tests")
    source = tmp_path / f"portrait.{extension}"
    subprocess.run([encoder, "-y", "-f", "lavfi", "-i", "testsrc2=size=160x240:rate=12",
                    "-t", "1", "-c:v", codec, str(source)], capture_output=True, check=True)
    with source.open("rb") as stream:
        result = prepare_thumbnail(FileStorage(stream, filename=source.name), tmp_path / "out")
    metadata = subprocess.run([encoder, "-i", str(result)], capture_output=True, text=True).stderr
    assert "160x120" in metadata
    assert "12 fps" in metadata


def test_missing_encoder_reports_actionable_error(client, monkeypatch):
    monkeypatch.setenv("FFMPEG_BINARY", "missing-thumbnail-encoder")
    response = save(client, {}, (BytesIO(b"input"), "clip.mp4"))
    assert response.status_code == 400
    assert "Configure FFmpeg" in response.json["message"]


@pytest.mark.parametrize("replacement_name", ["clip.mp4", "renamed.mp4"])
def test_edit_publishes_new_video_bytes_and_urls_regardless_of_upload_name(app, client, tmp_path, replacement_name):
    encoder = os.environ.get("FFMPEG_BINARY") or shutil.which("ffmpeg")
    if not encoder:
        pytest.skip("FFmpeg is required for real thumbnail encoding tests")
    with app.app_context():
        db.session.add_all([Category(category_id=1, name="Knowledge"), Visibility(visibility_id=1, name="Design Atlas"),
                            Project(project_id="replace", name="Replace", year=2026)])
        db.session.commit()
    payload = {"projectMode": "existing", "projectSelect": "replace", "taskName": "Replacement",
               "taskYear": "2026", "categoryId": "1", "visibilityId": "1", "selectedPeople": [],
               "blocks": [], "externalLink": "https://example.com"}
    original_url = None
    original_bytes = None
    for color, name in [("red", "clip.mp4"), ("blue", replacement_name)]:
        source = tmp_path / f"{color}.mp4"
        subprocess.run([encoder, "-y", "-v", "error", "-f", "lavfi", "-i",
                        f"color=c={color}:size=64x48:rate=12", "-t", "0.5", "-c:v", "libx264", str(source)], check=True)
        draft_id = None
        if original_url:
            edit = client.post("/api/loader/tasks/replace/0/draft", headers=HEADERS).json
            payload = edit["payload"]
            draft_id = edit["draftId"]
        with source.open("rb") as upload:
            saved = save(client, payload, (upload, name), draft_id)
        assert saved.status_code in (200, 201), saved.json
        draft = saved.json
        media = draft["payload"]["thumbnail"]["draftMedia"]
        expected = client.get(media["url"], headers=HEADERS).data
        assert client.post(f"/api/loader/drafts/{draft['draftId']}/publish", headers=HEADERS).status_code == 201
        card = client.get("/api/tasks").json["tasks"][0]
        actual = client.get(card["thumbnailVideoUrl"])
        assert actual.status_code == 200
        assert actual.data == expected
        if original_url:
            assert card["thumbnailVideoUrl"] != original_url
            assert actual.data != original_bytes
        original_url = card["thumbnailVideoUrl"]
        original_bytes = actual.data
