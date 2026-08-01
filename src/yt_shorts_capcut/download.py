"""Download YouTube video + auto-captions with yt-dlp."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from .paths import video_work_dir

_YT_ID_RE = re.compile(
    r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|shorts/|embed/|live/)|youtube\.com/.*[?&]v=)"
    r"([A-Za-z0-9_-]{11})"
)


def extract_video_id(url_or_id: str) -> str:
    """Return an 11-char YouTube video id from a URL or bare id."""
    s = url_or_id.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", s):
        return s
    m = _YT_ID_RE.search(s)
    if m:
        return m.group(1)
    # Fallback: let yt-dlp resolve later; use a sanitized slug
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", s)[:40]
    return slug or "video"


def _yt_dlp_base_args() -> list[str]:
    """Common yt-dlp flags (Node as JS runtime for YouTube EJS)."""
    return [
        "--no-playlist",
        "--js-runtimes",
        "node",
        "--extractor-args",
        "youtube:player_client=android,web",
    ]


def _run_yt_dlp(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["yt-dlp", *_yt_dlp_base_args(), *args],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )


def download_youtube(url: str) -> dict[str, Any]:
    """
    Download best ≤1080p video + auto-subs into downloads/<id>/.

    Returns dict with video_id, title, video_path, subtitle_path, work_dir, duration_s.
    """
    video_id = extract_video_id(url)
    work = video_work_dir(video_id)
    out_tmpl = str(work / "%(id)s.%(ext)s")

    # Metadata first (cheap)
    meta_proc = _run_yt_dlp(["--dump-json", "--no-download", "--skip-download", url])
    meta: dict[str, Any] = {}
    if meta_proc.returncode == 0 and meta_proc.stdout.strip():
        meta = json.loads(meta_proc.stdout.splitlines()[0])
        video_id = meta.get("id") or video_id
        work = video_work_dir(video_id)
        out_tmpl = str(work / "%(id)s.%(ext)s")

    title = meta.get("title") or video_id
    duration_s = float(meta.get("duration") or 0)

    # Prefer existing download
    existing_video = _find_video(work, video_id)
    existing_sub = _find_subtitle(work, video_id)

    # 1) Video only — never fail the whole job because of subtitle 429s
    if not existing_video:
        dl = _run_yt_dlp(
            [
                "-f",
                "bv*[height<=1080]+ba/b[height<=1080]/b",
                "--merge-output-format",
                "mp4",
                "-o",
                out_tmpl,
                url,
            ]
        )
        if dl.returncode != 0:
            raise RuntimeError(f"yt-dlp video download failed:\n{dl.stderr or dl.stdout}")
        existing_video = _find_video(work, video_id)

    if not existing_video:
        raise FileNotFoundError(f"Downloaded video not found in {work}")

    # 2) Captions (best-effort; viral scoring needs these)
    if not existing_sub:
        for langs in ("en", "en.*", "en.*,en"):
            _run_yt_dlp(
                [
                    "--skip-download",
                    "--write-auto-subs",
                    "--write-subs",
                    "--sub-langs",
                    langs,
                    "--convert-subs",
                    "vtt",
                    "--ignore-errors",
                    "-o",
                    out_tmpl,
                    url,
                ]
            )
            existing_sub = _find_subtitle(work, video_id)
            if existing_sub:
                break

    if duration_s <= 0:
        duration_s = _ffprobe_duration(existing_video)

    result = {
        "video_id": video_id,
        "title": title,
        "video_path": str(existing_video),
        "subtitle_path": str(existing_sub) if existing_sub else None,
        "work_dir": str(work),
        "duration_s": duration_s,
        "url": url,
    }
    (work / "prepare.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def load_prepare(video_id: str) -> dict[str, Any] | None:
    path = video_work_dir(video_id) / "prepare.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def resolve_prepared(url_or_id: str) -> dict[str, Any]:
    """Load prepare.json if present, else download."""
    video_id = extract_video_id(url_or_id)
    prepared = load_prepare(video_id)
    if prepared and Path(prepared.get("video_path", "")).is_file():
        return prepared
    # If looks like URL, download; if bare id, try reconstructing URL
    if url_or_id.startswith("http"):
        return download_youtube(url_or_id)
    return download_youtube(f"https://www.youtube.com/watch?v={video_id}")


def _find_video(work: Path, video_id: str) -> Path | None:
    for ext in (".mp4", ".mkv", ".webm", ".mov"):
        p = work / f"{video_id}{ext}"
        if p.is_file():
            return p
    # Any video in folder
    for p in sorted(work.iterdir()):
        if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"} and p.is_file():
            return p
    return None


def _find_subtitle(work: Path, video_id: str) -> Path | None:
    preferred = []
    others = []
    for p in work.iterdir():
        if not p.is_file():
            continue
        if p.suffix.lower() not in {".vtt", ".srt"}:
            continue
        name = p.name.lower()
        if video_id.lower() in name and (".en" in name or name.endswith(".vtt") or name.endswith(".srt")):
            preferred.append(p)
        else:
            others.append(p)
    # Prefer English
    for bucket in (preferred, others):
        for p in sorted(bucket):
            n = p.name.lower()
            if ".en" in n or n.endswith(".en.vtt") or n.endswith(".en.srt"):
                return p
        if bucket:
            return sorted(bucket)[0]
    return None


def _ffprobe_duration(path: Path) -> float:
    try:
        r = subprocess.run(
            [
                "ffprobe",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if r.returncode == 0:
            info = json.loads(r.stdout)
            return float(info["format"]["duration"])
    except (OSError, KeyError, ValueError, json.JSONDecodeError):
        pass
    return 0.0
