"""Extract 9:16 Shorts clips with FFmpeg."""

from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

from .paths import CLIPS_DIR, SHOTS_DIR, ensure_dirs, shots_library_dir
from .viral import ViralClip


def _safe_name(s: str, max_len: int = 40) -> str:
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"[-\s]+", "_", s).strip("_")
    return (s or "clip")[:max_len]


def extract_portrait_clip(
    source_video: str | Path,
    *,
    start_s: float,
    end_s: float,
    out_path: Path,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Cut [start_s, end_s) and center-crop/scale to 9:16 portrait."""
    ensure_dirs()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    duration = max(0.1, end_s - start_s)

    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{start_s:.3f}",
        "-i",
        str(source_video),
        "-t",
        f"{duration:.3f}",
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)
    if r.returncode != 0 or not out_path.is_file():
        raise RuntimeError(f"ffmpeg failed for {out_path.name}:\n{r.stderr[-2000:]}")
    return out_path


def extract_viral_clips(
    source_video: str | Path,
    clips: list[ViralClip],
    *,
    video_id: str,
) -> list[dict]:
    """Extract each viral clip to .clips/<video_id>/short_NN_*.mp4."""
    ensure_dirs()
    out_dir = CLIPS_DIR / video_id
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []

    for clip in clips:
        name = f"short_{clip.rank:02d}_{_safe_name(clip.hook_title)}.mp4"
        out_path = out_dir / name
        extract_portrait_clip(
            source_video,
            start_s=clip.start_s,
            end_s=clip.end_s,
            out_path=out_path,
        )
        item = clip.to_dict()
        item["file_path"] = str(out_path.resolve())
        results.append(item)

    manifest = out_dir / "clips_manifest.json"
    manifest.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def save_shot_to_library(
    source_video: str | Path,
    clip: ViralClip,
    *,
    video_id: str,
    prompt: str,
    source_title: str = "",
    subject: str | None = None,
) -> dict:
    """
    Extract one best shot into shots/ (reusable library for other CapCut subjects).

    Layout:
      shots/<subject>/YYYYMMDD_HHMM_<video_id>_<hook>.mp4
      shots/index.jsonl
    """
    ensure_dirs()
    lib_dir = shots_library_dir(subject or prompt or "general")
    stamp = time.strftime("%Y%m%d_%H%M")
    fname = f"{stamp}_{video_id}_{_safe_name(clip.hook_title or prompt)}.mp4"
    out_path = lib_dir / fname

    extract_portrait_clip(
        source_video,
        start_s=clip.start_s,
        end_s=clip.end_s,
        out_path=out_path,
    )

    meta = clip.to_dict()
    meta.update(
        {
            "file_path": str(out_path.resolve()),
            "shots_folder": str(lib_dir.resolve()),
            "prompt": prompt,
            "video_id": video_id,
            "source_title": source_title,
            "saved_at": stamp,
        }
    )

    sidecar = out_path.with_suffix(".json")
    sidecar.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    index = SHOTS_DIR / "index.jsonl"
    with index.open("a", encoding="utf-8") as f:
        f.write(json.dumps(meta, ensure_ascii=False) + "\n")

    return meta
