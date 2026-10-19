"""Preserve GIF image data and timing while setting infinite looping."""
from io import BytesIO
from pathlib import Path

from PIL import Image


def save_looping_gif(source, destination: Path) -> Path:
    source.seek(0)
    data = source.read()
    with Image.open(BytesIO(data)) as image:
        if image.format != "GIF":
            raise ValueError("Expected a GIF image.")
        image.seek(image.n_frames - 1)
        image.load()
    # Keep compressed frames, palettes, transparency, disposal and delays intact.
    position = 13 + (3 * 2 ** ((data[10] & 7) + 1) if data[10] & 128 else 0)
    output = bytearray(b"GIF89a" + data[6:position])
    output.extend(b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00")
    while position < len(data):
        start = position
        marker = data[position]
        if marker == 0x3B:
            output.append(marker)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(output)
            return destination
        skip = False
        if marker == 0x21:
            label = data[position + 1]
            position += 2
            skip = label == 0xFF and data[position + 1:position + 12] in (b"NETSCAPE2.0", b"ANIMEXTS1.0")
        elif marker == 0x2C:
            flags = data[position + 9]
            position += 10 + (3 * 2 ** ((flags & 7) + 1) if flags & 128 else 0)
            position += 1  # LZW minimum code size, followed by data sub-blocks.
        else:
            raise ValueError("Invalid GIF block.")
        while position < len(data):
            size = data[position]
            position += 1 + size
            if size == 0:
                break
        if not skip:
            output.extend(data[start:position])
    raise ValueError("Incomplete GIF image.")
