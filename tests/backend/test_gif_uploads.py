"""GIF uploads preserve animation through thumbnail and content publication."""
from io import BytesIO
import json

import pytest
from PIL import Image, ImageSequence
from backend.extensions import db
from backend.models import Category, Project, Task, Visibility
from backend.repositories import generate_path
from backend.services.gifs import save_looping_gif

HEADERS = {"X-Loader-Password": "atlas-demo"}


def gif_bytes(loop=None):
    stream = BytesIO()
    frames = [Image.new("RGBA", (32, 24), color) for color in ("red", "blue", "green")]
    options = {} if loop is None else {"loop": loop}
    frames[0].save(stream, "GIF", save_all=True, append_images=frames[1:], duration=[80, 120, 200], disposal=2, **options)
    return stream.getvalue()


def assert_animation(data):
    with Image.open(BytesIO(data)) as image:
        assert image.format == "GIF"
        assert image.n_frames == 3
        assert image.info["loop"] == 0
        assert [frame.info["duration"] for frame in ImageSequence.Iterator(image)] == [80, 120, 200]


@pytest.mark.parametrize("loop", [None, 0, 2])
def test_gif_preserves_pixels_and_timing_and_loops_forever(tmp_path, loop):
    original = gif_bytes(loop)
    result = save_looping_gif(BytesIO(original), tmp_path / "result.gif")
    assert_animation(result.read_bytes())
    with Image.open(BytesIO(original)) as before, Image.open(result) as after:
        assert [frame.convert("RGBA").tobytes() for frame in ImageSequence.Iterator(before)] == [
            frame.convert("RGBA").tobytes() for frame in ImageSequence.Iterator(after)]


def test_gif_draft_preview_publish_rename_and_image_replacement(app, client, tmp_path, monkeypatch):
    with app.app_context():
        db.session.add_all([Category(category_id=1, name="Knowledge"), Visibility(visibility_id=1, name="Design Atlas"),
                            Project(project_id="gif", name="GIF", year=2026)])
        db.session.commit()
    payload = {"projectMode": "existing", "projectSelect": "gif", "taskName": "Animation",
               "taskYear": "2026", "categoryId": "1", "visibilityId": "1", "selectedPeople": [],
               "thumbnail": {"draftMediaField": "thumb"}, "blocks": [{"id": "image", "type": "single-image",
               "texts": [], "images": [{"id": "gif", "caption": "Animation", "draftMediaField": "body"}], "videos": []}]}
    saved = client.post("/api/loader/drafts", headers=HEADERS, data={"intent": "create_task", "payload": json.dumps(payload),
                        "thumb": (BytesIO(gif_bytes(2)), "image.gif"), "body": (BytesIO(gif_bytes()), "content.gif")})
    assert saved.status_code == 201, saved.json
    draft = saved.json
    media = draft["payload"]["thumbnail"]["draftMedia"]
    assert media["contentType"] == "image/gif"
    assert_animation(client.get(media["url"], headers=HEADERS).data)
    assert client.get(media["posterUrl"], headers=HEADERS).mimetype == "image/png"
    preview = client.post(f"/api/loader/drafts/{draft['draftId']}/preview", headers=HEADERS)
    assert preview.status_code == 200, preview.json
    assert preview.json["thumbnailUrl"].endswith("thumbnail.gif")
    assert preview.json["content"][0]["images"][0].endswith("00a.gif")
    assert_animation(client.get(preview.json["thumbnailUrl"]).data)
    assert client.post(f"/api/loader/drafts/{draft['draftId']}/publish", headers=HEADERS).status_code == 201
    card = client.get("/api/tasks").json["tasks"][0]
    assert_animation(client.get(card["thumbnailUrl"]).data)
    assert card["thumbnailVideoUrl"] is None
    with app.app_context():
        folder = generate_path(db.session.get(Task, ("gif", 0)))
    assert not (folder / "thumbnail.webp").exists()
    assert_animation((folder / "00a.gif").read_bytes())
    edit = client.post("/api/loader/tasks/gif/0/draft", headers=HEADERS).json
    edit_payload = {**edit["payload"], "taskName": "Renamed animation"}
    assert client.put(f"/api/loader/drafts/{edit['draftId']}", headers=HEADERS, json={"payload": edit_payload}).status_code == 200
    assert client.post(f"/api/loader/drafts/{edit['draftId']}/publish", headers=HEADERS).status_code == 201
    with app.app_context():
        folder = generate_path(db.session.get(Task, ("gif", 0)))
    assert_animation((folder / "thumbnail.gif").read_bytes())
    assert_animation((folder / "00a.gif").read_bytes())
    edit = client.post("/api/loader/tasks/gif/0/draft", headers=HEADERS).json
    png = BytesIO()
    Image.new("RGB", (20, 20), "yellow").save(png, "PNG")
    png.seek(0)
    payload = {**edit["payload"], "thumbnail": {"draftMediaField": "thumb"}}
    assert client.put(f"/api/loader/drafts/{edit['draftId']}", headers=HEADERS, data={"payload": json.dumps(payload),
                      "thumb": (png, "replacement.png")}).status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(db.session, "commit", lambda: (_ for _ in ()).throw(RuntimeError("commit failed")))
        assert client.post(f"/api/loader/drafts/{edit['draftId']}/publish", headers=HEADERS).status_code == 500
    assert_animation((folder / "thumbnail.gif").read_bytes())
    assert client.post(f"/api/loader/drafts/{edit['draftId']}/publish", headers=HEADERS).status_code == 201
    assert not (folder / "thumbnail.gif").exists()
    assert not (folder / "thumbnail.png").exists()
    assert (folder / "thumbnail.webp").exists()
