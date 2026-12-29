"""Product videos: one short MP4/QuickTime clip per product; its length is read from the file (no ffmpeg)."""

from __future__ import annotations

import logging
import shutil
import struct
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from gnango_kernel.clock import Clock, SystemClock
from gnango_kernel.errors import DomainError
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Actor, Permission

from catalog.application.limits import ensure_storage_room
from catalog.application.ports import MediaStore, UowFactory

log = logging.getLogger(__name__)

MAX_VIDEO_SECONDS = 15
MAX_HEIGHT = 720  # taller videos are scaled down to 720p (never scaled up)
CRF = "26"  # H.264 quality: visually close to the original, 70-90 % smaller
ENCODE_TIMEOUT = 120  # seconds
MAX_VIDEO_BYTES = 40 * 1024 * 1024
TOLERANCE = 0.25  # containers round the duration: a clip of "15 s" may be stored as 15.2


class InvalidVideo(DomainError):
    code = "INVALID_VIDEO"


class VideoTooLong(DomainError):
    code = "VIDEO_TOO_LONG"


class VideoTooLarge(DomainError):
    code = "VIDEO_TOO_LARGE"


def _boxes(data: bytes, start: int, end: int):
    """(type, body_start, body_end) of each ISO-BMFF box between start and end."""
    pos = start
    while pos + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, pos)
        header = 8
        if size == 1:
            if pos + 16 > end:
                return
            (size,) = struct.unpack_from(">Q", data, pos + 8)
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            return
        yield kind, pos + header, pos + size
        pos += size


def mp4_duration(data: bytes) -> float:
    """Length in seconds of an MP4 / QuickTime file, from its `moov/mvhd` box."""
    boxes = {kind: (a, b) for kind, a, b in _boxes(data, 0, len(data))}
    if b"ftyp" not in boxes or b"moov" not in boxes:
        raise InvalidVideo("this file is not a readable MP4 or MOV video")
    a, b = boxes[b"moov"]
    for kind, x, y in _boxes(data, a, b):
        if kind != b"mvhd":
            continue
        version = data[x]
        if version == 1 and y - x >= 32:
            timescale, duration = struct.unpack_from(">IQ", data, x + 20)
        elif version == 0 and y - x >= 20:
            timescale, duration = struct.unpack_from(">II", data, x + 12)
        else:
            break
        if timescale:
            return duration / timescale
    raise InvalidVideo("this file is not a readable MP4 or MOV video")


def transcode(data: bytes) -> bytes:
    """H.264 / AAC MP4, 720p at most, playable while downloading (`faststart`).

    Without ffmpeg (a dev machine) or if it fails, the original is kept: the upload still works. The
    result is used only if it is smaller."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        log.warning("ffmpeg not found: the video is stored as it was uploaded")
        return data
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp, "in"), Path(tmp, "out.mp4")
        src.write_bytes(data)
        cmd = [
            ffmpeg, "-nostdin", "-y", "-v", "error", "-i", str(src),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", f"scale=-2:'min({MAX_HEIGHT},ih)'",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", CRF, "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k",
            "-t", str(MAX_VIDEO_SECONDS), "-movflags", "+faststart", str(dst),
        ]  # fmt: skip
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=ENCODE_TIMEOUT)  # noqa: S603 (fixed argv, temp files)
            out = dst.read_bytes()
        except (subprocess.SubprocessError, OSError) as exc:
            log.warning("ffmpeg failed (%s): the video is stored as it was uploaded", exc)
            return data
    return out if 0 < len(out) < len(data) else data


@dataclass(frozen=True)
class UploadProductVideo:
    store: MediaStore
    encode: Callable[[bytes], bytes] = transcode
    uow: UowFactory | None = None  # None: no plan limit (tests of the video itself)
    clock: Clock = field(default_factory=SystemClock)

    def __call__(self, actor: Actor, data: bytes) -> tuple[str, float]:
        actor.require(Permission.CATALOG_WRITE)
        if len(data) > MAX_VIDEO_BYTES:
            raise VideoTooLarge(f"video larger than {MAX_VIDEO_BYTES // (1024 * 1024)} MB")
        seconds = mp4_duration(data)
        if seconds <= 0:
            raise InvalidVideo("this video is empty")
        if seconds > MAX_VIDEO_SECONDS + TOLERANCE:
            raise VideoTooLong(f"video longer than {MAX_VIDEO_SECONDS} seconds ({seconds:.1f} s)")
        data = self.encode(data)
        if self.uow is not None:
            ensure_storage_room(self.uow, self.store, actor.shop_id, len(data), self.clock.now())
        url = self.store.put(f"products/{actor.shop_id}/{new_id()}.mp4", data, "video/mp4")
        return url, round(seconds, 1)
