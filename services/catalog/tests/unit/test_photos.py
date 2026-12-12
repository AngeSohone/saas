import io

import pytest
from catalog.domain.model import InvalidImage
from catalog.infrastructure.media import MAX_SIDE, LocalMediaStore, normalize_photo
from PIL import Image


def _jpeg_with_gps(size=(3000, 2000)) -> bytes:
    img = Image.new("RGB", size, "green")
    exif = Image.Exif()
    exif[0x0112] = 6  # orientation: rotate 90°
    exif[0x8825] = {1: "N", 2: (14.0, 41.0, 0.0)}  # GPS: where the owner lives
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def test_photos_are_rotated_resized_and_stripped_of_metadata():
    out = Image.open(io.BytesIO(normalize_photo(_jpeg_with_gps())))
    assert out.format == "JPEG"
    width, height = out.size  # orientation applied (portrait), then fitted
    assert height == MAX_SIDE and abs(width - MAX_SIDE * 2 / 3) <= 1
    assert not out.getexif()


def test_transparent_png_is_flattened_on_white():
    src = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(src, "PNG")
    out = Image.open(io.BytesIO(normalize_photo(src.getvalue())))
    assert out.mode == "RGB" and out.getpixel((5, 5)) == (255, 255, 255)


@pytest.mark.parametrize("data", [b"", b"not an image", b"%PDF-1.7\n"])
def test_garbage_is_refused(data):
    with pytest.raises(InvalidImage):
        normalize_photo(data)


def test_local_store_only_accepts_and_serves_its_own_keys(tmp_path):
    store = LocalMediaStore(tmp_path, "http://x/media/")
    key = "products/01a2419d-e207-731d-ad9a-abe429feadc9/01a2419d-e207-731d-ad9a-abe429feadca.jpg"
    assert store.put(key, b"jpeg", "image/jpeg") == f"http://x/media/{key}"
    assert store.read(key) == b"jpeg"
    assert store.read("../secret") is None
    with pytest.raises(ValueError):
        store.put("../../etc/passwd", b"", "image/jpeg")
