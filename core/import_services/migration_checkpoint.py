"""Checkpoint files for resumable QuickBooks GL bulk imports."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from django.conf import settings

CHECKPOINT_SUBDIR = "import_checkpoints"


def _checkpoint_root() -> Path:
    root = Path(settings.BASE_DIR) / "data" / CHECKPOINT_SUBDIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def _checkpoint_path(pipeline_id: str) -> Path:
    safe_id = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in pipeline_id)
    return _checkpoint_root() / f"{safe_id}.json"


def load_checkpoint(pipeline_id: str) -> dict[str, Any]:
    """Load checkpoint payload or return empty defaults."""
    path = _checkpoint_path(pipeline_id)
    if not path.is_file():
        return {
            "pipeline_id": pipeline_id,
            "completed_files": [],
            "updated_at": None,
            "metadata": {},
        }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "pipeline_id": pipeline_id,
            "completed_files": [],
            "updated_at": None,
            "metadata": {},
        }
    completed = data.get("completed_files") or []
    return {
        "pipeline_id": pipeline_id,
        "completed_files": list(completed),
        "updated_at": data.get("updated_at"),
        "metadata": data.get("metadata") or {},
    }


def save_checkpoint(pipeline_id: str, data: dict[str, Any]) -> None:
    """Persist checkpoint payload."""
    path = _checkpoint_path(pipeline_id)
    payload = {
        "pipeline_id": pipeline_id,
        "completed_files": list(data.get("completed_files") or []),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "metadata": data.get("metadata") or {},
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def get_completed_files(pipeline_id: str) -> set[str]:
    """Return filenames already imported for this pipeline."""
    return set(load_checkpoint(pipeline_id).get("completed_files") or [])


def mark_file_complete(pipeline_id: str, filename: str, **metadata: Any) -> None:
    """Record one GL file as successfully imported."""
    state = load_checkpoint(pipeline_id)
    completed = set(state.get("completed_files") or [])
    completed.add(filename)
    meta = dict(state.get("metadata") or {})
    if metadata:
        meta.update(metadata)
    save_checkpoint(
        pipeline_id,
        {
            "completed_files": sorted(completed),
            "metadata": meta,
        },
    )


def clear_checkpoint(pipeline_id: str) -> None:
    """Remove checkpoint file (e.g. after full successful run)."""
    path = _checkpoint_path(pipeline_id)
    if path.is_file():
        path.unlink()


def default_gl_pipeline_id(csv_dir: Path) -> str:
    """Stable checkpoint id from import directory path."""
    return f"gl_{csv_dir.resolve().name}"
