"""Photo evidence on a complaint. A phone photo is validated by actually decoding it (the file
name and the declared type are never trusted), shrunk, and re-encoded as JPEG, which also drops
EXIF data such as the GPS position of the room."""

import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings

MAX_BYTES = 5 * 1024 * 1024
MAX_PHOTOS = 3
MAX_SIDE = 1600
ALLOWED = {"JPEG", "PNG", "WEBP"}
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse decompression bombs


class PhotoError(ValueError):
    pass


def _dir() -> Path:
    d = Path(settings.upload_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


def clean(data: bytes) -> bytes:
    if not data:
        raise PhotoError("the file is empty")
    if len(data) > MAX_BYTES:
        raise PhotoError("the photo is larger than 5 MB")
    try:
        with Image.open(BytesIO(data)) as probe:
            if probe.format not in ALLOWED:
                raise PhotoError("only JPEG, PNG or WebP photos are accepted")
            probe.verify()
        with Image.open(BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            out = BytesIO()
            img.save(out, "JPEG", quality=82, optimize=True)
    except PhotoError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise PhotoError("this file is not a readable photo") from None
    return out.getvalue()


def save(data: bytes) -> str:
    photo_id = uuid.uuid4().hex
    (_dir() / f"{photo_id}.jpg").write_bytes(clean(data))
    return photo_id


def path_of(photo_id: str) -> Path | None:
    if not photo_id.isalnum() or len(photo_id) != 32:
        return None
    p = _dir() / f"{photo_id}.jpg"
    return p if p.is_file() else None
