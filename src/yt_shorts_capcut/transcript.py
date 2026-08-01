"""Parse VTT/SRT captions into timed transcript segments."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Cue:
    start: float
    end: float
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


_TS = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})"
)
_TAG = re.compile(r"<[^>]+>")
_NOTE = re.compile(r"^(NOTE|STYLE|REGION)\b")


def _parse_ts(ts: str) -> float:
    m = _TS.fullmatch(ts.strip())
    if not m:
        raise ValueError(f"Bad timestamp: {ts}")
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2))
    seconds = int(m.group(3))
    millis = int(m.group(4))
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def _clean_text(raw: str) -> str:
    t = _TAG.sub("", raw)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def parse_vtt(path: Path) -> list[Cue]:
    text = path.read_text(encoding="utf-8", errors="replace")
    # Normalize newlines
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\n+", text)
    cues: list[Cue] = []
    seen: set[tuple[float, float, str]] = set()

    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip() != ""]
        if not lines:
            continue
        if lines[0].startswith("WEBVTT") or _NOTE.match(lines[0]):
            continue

        # Find timing line
        timing_idx = None
        for i, ln in enumerate(lines):
            if "-->" in ln:
                timing_idx = i
                break
        if timing_idx is None:
            continue

        left, right = lines[timing_idx].split("-->", 1)
        start = _parse_ts(left.strip().split()[0])
        end_token = right.strip().split()[0]
        end = _parse_ts(end_token)
        body = _clean_text(" ".join(lines[timing_idx + 1 :]))
        if not body:
            continue
        key = (round(start, 2), round(end, 2), body)
        if key in seen:
            continue
        seen.add(key)
        cues.append(Cue(start=start, end=end, text=body))

    cues.sort(key=lambda c: c.start)
    return _dedupe_rolling(cues)


def parse_srt(path: Path) -> list[Cue]:
    text = path.read_text(encoding="utf-8", errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\n+", text.strip())
    cues: list[Cue] = []

    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip() != ""]
        if len(lines) < 2:
            continue
        # Skip index line if present
        if "-->" not in lines[0] and len(lines) >= 2 and "-->" in lines[1]:
            lines = lines[1:]
        if "-->" not in lines[0]:
            continue
        left, right = lines[0].split("-->", 1)
        start = _parse_ts(left.strip())
        end = _parse_ts(right.strip().split()[0])
        body = _clean_text(" ".join(lines[1:]))
        if body:
            cues.append(Cue(start=start, end=end, text=body))

    cues.sort(key=lambda c: c.start)
    return cues


def load_transcript(subtitle_path: str | Path | None) -> list[Cue]:
    if not subtitle_path:
        return []
    path = Path(subtitle_path)
    if not path.is_file():
        return []
    if path.suffix.lower() == ".srt":
        return parse_srt(path)
    return parse_vtt(path)


def _dedupe_rolling(cues: list[Cue]) -> list[Cue]:
    """YouTube auto-VTT often repeats growing lines; keep newest unique text."""
    if not cues:
        return []
    out: list[Cue] = []
    for c in cues:
        if out and c.text == out[-1].text:
            out[-1].end = max(out[-1].end, c.end)
            continue
        # If new cue is an extension of previous (rolling caption), replace
        if out and c.text.startswith(out[-1].text) and len(c.text) > len(out[-1].text):
            out[-1] = Cue(start=out[-1].start, end=c.end, text=c.text)
            continue
        out.append(c)
    return out


def cues_to_plain(cues: list[Cue]) -> str:
    return "\n".join(f"[{c.start:.1f}-{c.end:.1f}] {c.text}" for c in cues)
