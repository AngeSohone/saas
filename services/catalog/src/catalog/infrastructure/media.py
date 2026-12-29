"""Photo storage adapters and the Pillow normalizer."""

from __future__ import annotations

import io
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from catalog.application.ports import StoredFile
from catalog.domain.model import InvalidImage

MAX_SIDE = 1600  # Meta/TikTok accept >= 500 px; bigger only costs bandwidth
KEY = re.compile(r"^products/[0-9a-f-]{36}/[0-9a-f-]{36}\.(jpg|mp4)$")
Image.MAX_IMAGE_PIXELS = 50_000_000  # refuse decompression bombs


def normalize_photo(data: bytes) -> bytes:
    """Decode (JPEG, PNG, WebP, HEIF-less), honour EXIF orientation, drop all metadata, flatten
    transparency on white, fit in MAX_SIDE and re-encode as JPEG."""
    try:
        with Image.open(io.BytesIO(data)) as src:
            if src.format not in {"JPEG", "PNG", "WEBP", "GIF"}:
                raise InvalidImage("use a JPEG, PNG or WebP photo")
            src.load()
            img: Image.Image = ImageOps.exif_transpose(src)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                flat = Image.new("RGB", img.size, "white")
                flat.paste(img, mask=img.getchannel("A"))
                img = flat
            else:
                img = img.convert("RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            img.save(out, "JPEG", quality=85, optimize=True, progressive=True)
            return out.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise InvalidImage("this file is not a readable photo") from exc


class LocalMediaStore:
    """Dev: files on a volume, served by the catalog API at GET /media/{key}."""

    def __init__(self, root: str | Path, public_url: str) -> None:
        self.root, self.public_url = Path(root), public_url.rstrip("/")

    def put(self, key: str, data: bytes, content_type: str) -> str:
        if not KEY.match(key):
            raise ValueError("unexpected media key")
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        return f"{self.public_url}/{key}"

    def read(self, key: str) -> bytes | None:
        if not KEY.match(key):
            return None
        path = self.root / key
        return path.read_bytes() if path.is_file() else None

    def path(self, key: str) -> Path | None:
        """The file itself, served with Range support (Safari will not play a video without it)."""
        if not KEY.match(key):
            return None
        path = self.root / key
        return path if path.is_file() else None

    def files(self, prefix: str) -> list[StoredFile]:
        folder = self.root / prefix
        if not folder.is_dir():
            return []
        found = []
        for entry in os.scandir(folder):
            key = f"{prefix.rstrip('/')}/{entry.name}"
            if entry.is_file() and KEY.match(key):
                stat = entry.stat()
                found.append(StoredFile(key, stat.st_size, datetime.fromtimestamp(stat.st_mtime, UTC)))
        return found


class MemoryMediaStore:
    def __init__(self, public_url: str = "http://media.test") -> None:
        self.public_url = public_url
        self.stored: dict[str, bytes] = {}
        self.modified: dict[str, datetime] = {}

    def put(self, key: str, data: bytes, content_type: str) -> str:
        self.stored[key] = data
        self.modified[key] = datetime.now(UTC)
        return f"{self.public_url}/{key}"

    def read(self, key: str) -> bytes | None:
        return self.stored.get(key)

    def files(self, prefix: str) -> list[StoredFile]:
        return [
            StoredFile(k, len(v), self.modified[k]) for k, v in self.stored.items() if k.startswith(prefix)
        ]
