"""Data lake catalog: change detection by SHA-256 checksum against data_asset (Part II)."""
import hashlib
from datetime import datetime
from pathlib import Path
from sqlalchemy import select
from careshield_core import config
from careshield_core.models import DataAsset

BUCKET = "supabase://careshield-data-lake/"


def uri_for(rel_path: str) -> str:
    return BUCKET + rel_path


def local_path(uri: str) -> Path:
    return config.LAKE / uri.split("careshield-data-lake/", 1)[1]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_changes(session, rel_paths) -> list:
    """Compare each lake file with its catalog entry; record the new checksum.
    Returns the DataAsset rows whose content changed since the last run."""
    changed = []
    for rel in rel_paths:
        uri, path = uri_for(rel), config.LAKE / rel
        if not path.exists():
            continue
        digest = sha256(path)
        asset = session.scalar(select(DataAsset).where(DataAsset.storage_uri == uri))
        if asset is None:                       # new source file: register it
            asset = DataAsset(asset_name=Path(rel).name[:80], source_org="CareShield", lake_zone=rel.split("/")[0],
                              storage_uri=uri, file_format=Path(rel).suffixes[0].lstrip(".")[:10] or "csv",
                              sha256=digest, data_steward="Data engineering")
            session.add(asset); session.flush(); changed.append(asset)
        elif asset.sha256 != digest:
            asset.sha256, asset.ingested_at = digest, datetime.now()
            changed.append(asset)
    return changed


def asset_ids(session, rel_paths) -> list:
    return list(session.scalars(select(DataAsset.data_asset_id).where(DataAsset.storage_uri.in_([uri_for(r) for r in rel_paths]))))
