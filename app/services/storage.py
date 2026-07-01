import os
import uuid
from pathlib import Path

import aiofiles
from fastapi import UploadFile

from app.config import get_settings


async def save_upload(file: UploadFile, subfolder: str) -> str:
    settings = get_settings()
    upload_root = Path(settings.upload_dir) / subfolder
    upload_root.mkdir(parents=True, exist_ok=True)

    ext = Path(file.filename or "file").suffix or ".bin"
    filename = f"{uuid.uuid4().hex}{ext}"
    filepath = upload_root / filename

    async with aiofiles.open(filepath, "wb") as out:
        content = await file.read()
        await out.write(content)

    return str(filepath)


def file_to_public_url(relative_path: str) -> str:
    settings = get_settings()
    normalized = relative_path.replace("\\", "/")
    if normalized.startswith(settings.upload_dir):
        normalized = normalized[len(settings.upload_dir) :].lstrip("/")
    return f"{settings.base_url.rstrip('/')}/uploads/{normalized}"


def ensure_upload_dirs() -> None:
    settings = get_settings()
    for sub in ("cards", "audio"):
        Path(settings.upload_dir, sub).mkdir(parents=True, exist_ok=True)
