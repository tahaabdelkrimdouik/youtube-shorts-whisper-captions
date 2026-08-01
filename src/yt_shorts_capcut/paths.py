"""Workspace path helpers."""

from __future__ import annotations

import os
from pathlib import Path

from .defaults import READY_FOLDER_NAME, SHOTS_FOLDER_NAME

# Repo root: .../capcutedit (parent of src/)
REPO_ROOT = Path(__file__).resolve().parents[2]
DOWNLOADS_DIR = Path(os.environ.get("YT_SHORTS_DOWNLOADS", REPO_ROOT / "downloads"))
CLIPS_DIR = Path(os.environ.get("YT_SHORTS_CLIPS", REPO_ROOT / ".clips"))
SHOTS_DIR = Path(os.environ.get("YT_SHORTS_LIBRARY", REPO_ROOT / SHOTS_FOLDER_NAME))
READY_DIR = Path(os.environ.get("YT_SHORTS_READY", SHOTS_DIR / READY_FOLDER_NAME))


def ensure_dirs() -> None:
    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    READY_DIR.mkdir(parents=True, exist_ok=True)


def video_work_dir(video_id: str) -> Path:
    ensure_dirs()
    d = DOWNLOADS_DIR / video_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def shots_library_dir(subject: str | None = None) -> Path:
    """Reusable shots library; optional subject subfolder."""
    ensure_dirs()
    if not subject:
        return SHOTS_DIR
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in subject).strip()
    safe = "_".join(safe.split())[:48] or "general"
    d = SHOTS_DIR / safe
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_ready_mp4s() -> list[Path]:
    """MP4s dropped by your friend into shots/ready/ (newest first)."""
    ensure_dirs()
    files = [
        p
        for p in READY_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".mkv"}
    ]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def resolve_ready_video(path_or_name: str | None = None) -> Path:
    """
    Resolve a ready MP4:
    - absolute/relative path
    - filename inside shots/ready/
    - None → newest file in shots/ready/
    """
    ensure_dirs()
    if path_or_name:
        p = Path(path_or_name)
        if p.is_file():
            return p.resolve()
        cand = READY_DIR / path_or_name
        if cand.is_file():
            return cand.resolve()
        # search under shots/
        hits = list(SHOTS_DIR.rglob(path_or_name))
        hits = [h for h in hits if h.is_file()]
        if hits:
            return hits[0].resolve()
        raise FileNotFoundError(f"Ready video not found: {path_or_name}")

    files = list_ready_mp4s()
    if not files:
        raise FileNotFoundError(
            f"No MP4 in {READY_DIR}. Ask your friend to drop the finished video there."
        )
    return files[0]
