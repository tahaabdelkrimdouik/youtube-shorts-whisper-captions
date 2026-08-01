"""Create CapCut 9:16 Shorts drafts from extracted clip files."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from capcut_mcp.config import CANVAS_PRESETS, get_drafts_folder
from capcut_mcp.draft_manager import DraftManager


def _ffprobe_duration_us(file_path: str) -> int:
    try:
        r = subprocess.run(
            [
                "ffprobe",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                file_path,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if r.returncode == 0:
            info = json.loads(r.stdout)
            return int(float(info["format"]["duration"]) * 1_000_000)
    except (OSError, KeyError, ValueError, json.JSONDecodeError):
        pass
    return 30_000_000


def _safe_project_name(s: str, max_len: int = 48) -> str:
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"[-\s]+", " ", s).strip()
    return (s or "Short")[:max_len]


def create_shorts_draft(
    clip_path: str,
    *,
    project_name: str,
    hook_title: str | None = None,
    manager: DraftManager | None = None,
) -> dict[str, Any]:
    """
    Create a new CapCut tiktok/portrait project and place one 9:16 clip on the timeline.
    """
    if not os.path.isfile(clip_path):
        raise FileNotFoundError(clip_path)

    mgr = manager or DraftManager(get_drafts_folder())
    preset = CANVAS_PRESETS["tiktok"]
    name = _safe_project_name(project_name)

    # Avoid collisions
    existing = {p["name"] for p in mgr.list_projects()}
    base = name
    n = 2
    while name in existing:
        name = f"{base} {n}"
        n += 1

    draft = mgr.create_project(
        name=name,
        width=preset["width"],
        height=preset["height"],
        fps=30.0,
        ratio=preset["ratio"],
    )

    duration_us = _ffprobe_duration_us(clip_path)
    video_track = mgr.get_or_create_track(draft, "video", 0)
    mat = mgr.add_video_material(
        draft,
        str(Path(clip_path).resolve()),
        duration_us,
        width=preset["width"],
        height=preset["height"],
    )
    speed_mat = mgr.add_speed_material(draft, speed=1.0)
    clip = mgr.create_clip(
        material_id=mat.id,
        clip_type="video",
        source_start_us=0,
        source_duration_us=duration_us,
        target_start_us=0,
        target_duration_us=duration_us,
        extra_material_refs=[speed_mat.id],
    )
    video_track.segments.append(clip)

    mgr.recalculate_duration(draft)
    folder = mgr.get_project_folder(name)
    if folder is None:
        for entry in mgr.drafts_folder.iterdir():
            if not entry.is_dir():
                continue
            dc = entry / "draft_content.json"
            if not dc.exists():
                continue
            try:
                data = json.loads(dc.read_text(encoding="utf-8"))
                if data.get("id") == draft.id:
                    folder = entry
                    break
            except (OSError, json.JSONDecodeError):
                continue

    folder_name = folder.name if folder else name
    mgr.save_draft(folder_name, draft)

    return {
        "project_name": name,
        "folder_name": folder_name,
        "path": str(folder) if folder else None,
        "duration_s": duration_us / 1_000_000,
        "clip_path": str(Path(clip_path).resolve()),
        "canvas": f"{preset['width']}x{preset['height']}",
        "hook_title": hook_title,
    }


def create_trimmed_shot_draft(
    source_video: str,
    *,
    start_s: float,
    end_s: float,
    project_name: str,
    hook_title: str | None = None,
    manager: DraftManager | None = None,
) -> dict[str, Any]:
    """
    Create a CapCut 9:16 draft that uses the source video trimmed to [start_s, end_s).

    No standalone export mp4 — CapCut draft is the deliverable.
    """
    if not os.path.isfile(source_video):
        raise FileNotFoundError(source_video)

    mgr = manager or DraftManager(get_drafts_folder())
    preset = CANVAS_PRESETS["tiktok"]
    name = _safe_project_name(project_name)

    existing = {p["name"] for p in mgr.list_projects()}
    base = name
    n = 2
    while name in existing:
        name = f"{base} {n}"
        n += 1

    draft = mgr.create_project(
        name=name,
        width=preset["width"],
        height=preset["height"],
        fps=30.0,
        ratio=preset["ratio"],
    )

    full_duration_us = _ffprobe_duration_us(source_video)
    start_us = max(0, int(start_s * 1_000_000))
    end_us = min(full_duration_us, int(end_s * 1_000_000))
    if end_us <= start_us:
        end_us = min(full_duration_us, start_us + int(45 * 1_000_000))
    clip_dur_us = end_us - start_us

    video_track = mgr.get_or_create_track(draft, "video", 0)
    mat = mgr.add_video_material(
        draft,
        str(Path(source_video).resolve()),
        full_duration_us,
        width=preset["width"],
        height=preset["height"],
    )
    speed_mat = mgr.add_speed_material(draft, speed=1.0)
    clip = mgr.create_clip(
        material_id=mat.id,
        clip_type="video",
        source_start_us=start_us,
        source_duration_us=clip_dur_us,
        target_start_us=0,
        target_duration_us=clip_dur_us,
        extra_material_refs=[speed_mat.id],
    )
    video_track.segments.append(clip)

    mgr.recalculate_duration(draft)
    folder = mgr.get_project_folder(name)
    if folder is None:
        for entry in mgr.drafts_folder.iterdir():
            if not entry.is_dir():
                continue
            dc = entry / "draft_content.json"
            if not dc.exists():
                continue
            try:
                data = json.loads(dc.read_text(encoding="utf-8"))
                if data.get("id") == draft.id:
                    folder = entry
                    break
            except (OSError, json.JSONDecodeError):
                continue

    folder_name = folder.name if folder else name
    mgr.save_draft(folder_name, draft)

    return {
        "project_name": name,
        "folder_name": folder_name,
        "path": str(folder) if folder else None,
        "duration_s": clip_dur_us / 1_000_000,
        "source_video": str(Path(source_video).resolve()),
        "trim_start_s": start_us / 1_000_000,
        "trim_end_s": end_us / 1_000_000,
        "canvas": f"{preset['width']}x{preset['height']}",
        "hook_title": hook_title,
    }


def export_clips_to_capcut(
    clip_items: list[dict[str, Any]],
    *,
    source_title: str = "YT",
) -> list[dict[str, Any]]:
    """
    For each extracted clip dict (must include file_path), create a CapCut Shorts draft.
    """
    mgr = DraftManager(get_drafts_folder())
    stamp = time.strftime("%m%d_%H%M")
    results = []
    for item in clip_items:
        path = item.get("file_path")
        if not path or not os.path.isfile(path):
            results.append({"error": f"missing clip file: {path}", **item})
            continue
        rank = item.get("rank", 0)
        hook = item.get("hook_title") or f"Short {rank}"
        project_name = f"Short {rank} {stamp} {_safe_project_name(hook, 28)}"
        created = create_shorts_draft(
            path,
            project_name=project_name,
            hook_title=hook,
            manager=mgr,
        )
        created["rank"] = rank
        created["score"] = item.get("score")
        created["hook_title"] = hook
        created["reason"] = item.get("reason")
        created["source_title"] = source_title
        results.append(created)
        # Tiny pause so folder timestamps differ
        time.sleep(0.05)
    return results
