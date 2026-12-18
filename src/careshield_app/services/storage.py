"""Uploaded files are written to the documents zone of the data lake (Supabase Storage in the
cloud deployment, the lake/ folder locally) and registered as document rows by the pipeline module."""
import re
from pathlib import Path
from werkzeug.datastructures import FileStorage
from careshield_core import config

ALLOWED = {".pdf", ".txt", ".png", ".jpg"}
MAX_BYTES = 10 * 1024 * 1024


def save_upload(upload: FileStorage, folder: str) -> Path:
    name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(upload.filename or "upload.txt").name)
    if Path(name).suffix.lower() not in ALLOWED:
        raise ValueError("Only PDF, TXT, PNG or JPG files can be uploaded.")
    target = config.LAKE / "documents" / folder / name
    target.parent.mkdir(parents=True, exist_ok=True)
    upload.save(target)
    if target.stat().st_size > MAX_BYTES:
        target.unlink()
        raise ValueError("The file is larger than 10 MB.")
    return target
