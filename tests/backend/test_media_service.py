from PIL import Image

import backend.services.media as media_module
from backend.services.media import ImageConverter


def test_normalize_image_uses_resampling_filter_when_available(monkeypatch):
    class FakeImageModule:
        class Resampling:
            LANCZOS = 1

    monkeypatch.setattr(media_module, "Image", FakeImageModule)

    converter = ImageConverter(max_size=10)
    img = Image.new("RGB", (100, 100), "red")

    normalized = converter._normalize_image(img)

    assert normalized.size == (10, 10)
