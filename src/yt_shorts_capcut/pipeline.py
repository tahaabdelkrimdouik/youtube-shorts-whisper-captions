"""End-to-end orchestration: YouTube → prompt best shot → shots library."""

from __future__ import annotations

import json
from typing import Any

from .capcut_export import export_clips_to_capcut
from .clip import extract_viral_clips, save_shot_to_library
from .defaults import BEST_SHOT_MAX_S, BEST_SHOT_MIN_S, BEST_SHOTS_COUNT
from .download import resolve_prepared
from .paths import SHOTS_DIR, video_work_dir
from .transcript import load_transcript
from .viral import ViralClip, find_best_shot_for_prompt, find_viral_moments


def youtube_prepare(url: str) -> dict[str, Any]:
    prepared = resolve_prepared(url)
    cues = load_transcript(prepared.get("subtitle_path"))
    prepared["cue_count"] = len(cues)
    prepared["has_transcript"] = len(cues) > 0
    return prepared


def youtube_find_viral(
    url_or_id: str,
    *,
    num_clips: int = BEST_SHOTS_COUNT,
    min_s: float = BEST_SHOT_MIN_S,
    max_s: float = BEST_SHOT_MAX_S,
    prompt: str = "",
) -> dict[str, Any]:
    prepared = resolve_prepared(url_or_id)
    cues = load_transcript(prepared.get("subtitle_path"))
    if not cues:
        raise RuntimeError(
            "No captions/transcript found for this video. "
            "Best-shot scoring needs auto-captions (or add Whisper later)."
        )

    if prompt.strip():
        best = find_best_shot_for_prompt(
            cues,
            prompt,
            video_duration_s=float(prepared.get("duration_s") or 0),
            min_s=min_s,
            max_s=max_s,
        )
        clips = [best] if best else []
    else:
        clips = find_viral_moments(
            cues,
            video_duration_s=float(prepared.get("duration_s") or 0),
            num_clips=num_clips,
            min_s=min_s,
            max_s=max_s,
        )

    payload = {
        "video_id": prepared["video_id"],
        "title": prepared.get("title"),
        "duration_s": prepared.get("duration_s"),
        "prompt": prompt,
        "clips": [c.to_dict() for c in clips],
        "settings": {
            "num_clips": len(clips),
            "min_s": min_s,
            "max_s": max_s,
        },
    }
    out = video_work_dir(prepared["video_id"]) / "viral_moments.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    payload["viral_path"] = str(out)
    return payload


def youtube_to_capcut_shorts(
    url_or_id: str,
    *,
    clips: list[dict[str, Any]] | None = None,
    num_clips: int = BEST_SHOTS_COUNT,
    min_s: float = BEST_SHOT_MIN_S,
    max_s: float = BEST_SHOT_MAX_S,
    prompt: str = "",
) -> dict[str, Any]:
    """Full pipeline into CapCut drafts (legacy multi-shot path)."""
    prepared = resolve_prepared(url_or_id)

    if clips:
        viral_clips = [
            ViralClip(
                rank=int(c.get("rank") or i + 1),
                start_s=float(c["start_s"]),
                end_s=float(c["end_s"]),
                duration_s=float(
                    c.get("duration_s") or (float(c["end_s"]) - float(c["start_s"]))
                ),
                score=float(c.get("score") or 0),
                hook_title=str(c.get("hook_title") or f"Clip {i + 1}"),
                reason=str(c.get("reason") or ""),
                transcript_excerpt=str(c.get("transcript_excerpt") or ""),
                engagement_tags=list(c.get("engagement_tags") or []),
            )
            for i, c in enumerate(clips)
        ]
    else:
        found = youtube_find_viral(
            url_or_id,
            num_clips=num_clips,
            min_s=min_s,
            max_s=max_s,
            prompt=prompt,
        )
        viral_clips = [
            ViralClip(
                **{k: v for k, v in c.items() if k in ViralClip.__dataclass_fields__}
            )
            for c in found["clips"]
        ]

    extracted = extract_viral_clips(
        prepared["video_path"],
        viral_clips,
        video_id=prepared["video_id"],
    )
    drafts = export_clips_to_capcut(
        extracted,
        source_title=str(prepared.get("title") or prepared["video_id"]),
    )

    result = {
        "video_id": prepared["video_id"],
        "title": prepared.get("title"),
        "clips_extracted": len(extracted),
        "drafts": drafts,
        "settings": {
            "num_clips": num_clips,
            "min_s": min_s,
            "max_s": max_s,
            "prompt": prompt,
        },
        "note": "Close CapCut before writing drafts; reopen CapCut Home to see new projects.",
    }
    out = video_work_dir(prepared["video_id"]) / "capcut_export.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    result["export_path"] = str(out)
    return result


def prepare_shot_for_prompt(
    url_or_id: str,
    prompt: str,
    *,
    subject: str | None = None,
    min_s: float = BEST_SHOT_MIN_S,
    max_s: float = BEST_SHOT_MAX_S,
    start_s: float | None = None,
    end_s: float | None = None,
) -> dict[str, Any]:
    """
    Main multisystem flow:
      prompt → find ONE best matching engaging shot (45–60s)
      → export as MP4 into shots/<subject>/ for later CapCut use.
    """
    if not (prompt or "").strip():
        raise ValueError("prompt is required — describe the shot you want")

    prepared = resolve_prepared(url_or_id)
    cues = load_transcript(prepared.get("subtitle_path"))
    if not cues:
        raise RuntimeError(
            "No captions/transcript found. Need auto-captions to match a prompt."
        )

    if start_s is not None and end_s is not None:
        best = ViralClip(
            rank=1,
            start_s=float(start_s),
            end_s=float(end_s),
            duration_s=float(end_s) - float(start_s),
            score=0.0,
            hook_title=_safe_subject(prompt),
            reason=f"manual range for prompt “{prompt}”",
            transcript_excerpt="",
            engagement_tags=["manual_range"],
        )
    else:
        best = find_best_shot_for_prompt(
            cues,
            prompt,
            video_duration_s=float(prepared.get("duration_s") or 0),
            min_s=min_s,
            max_s=max_s,
        )
    if not best:
        raise RuntimeError("No suitable shot found for this prompt")

    subject_label = (subject or prompt).strip()
    saved = save_shot_to_library(
        prepared["video_path"],
        best,
        video_id=prepared["video_id"],
        prompt=prompt,
        source_title=str(prepared.get("title") or ""),
        subject=subject_label,
    )

    result = {
        "goal": "one_best_mp4_for_prompt",
        "prompt": prompt,
        "video_id": prepared["video_id"],
        "title": prepared.get("title"),
        "shot": saved,
        "shots_library": str(SHOTS_DIR.resolve()),
        "hint": (
            "MP4 saved under shots/ — import it into CapCut whenever you need it "
            "for another subject."
        ),
    }
    out = video_work_dir(prepared["video_id"]) / "prompt_shot.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    result["export_path"] = str(out)
    return result


def _safe_subject(s: str, max_len: int = 36) -> str:
    import re

    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"[-\s]+", " ", s).strip()
    return (s or "shot")[:max_len]


def prepare_best_shots(url_or_id: str, prompt: str = "") -> dict[str, Any]:
    """
    If prompt is set → one MP4 in shots/.
    If empty → legacy CapCut multi-draft path.
    """
    if prompt.strip():
        return prepare_shot_for_prompt(url_or_id, prompt)
    result = youtube_to_capcut_shorts(
        url_or_id,
        num_clips=max(BEST_SHOTS_COUNT, 1),
        min_s=BEST_SHOT_MIN_S,
        max_s=BEST_SHOT_MAX_S,
    )
    result["goal"] = "most_engaging"
    return result
