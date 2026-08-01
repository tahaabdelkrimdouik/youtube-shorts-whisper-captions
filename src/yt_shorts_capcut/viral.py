"""Score transcript windows for the most engaging Shorts moments."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from .defaults import (
    BEST_SHOT_MAX_S,
    BEST_SHOT_MIN_S,
    BEST_SHOTS_COUNT,
    CANDIDATE_POOL,
)
from .transcript import Cue

# Strong openers that stop the scroll in the first seconds
_HOOK_PATTERNS = [
    r"\byou (?:won'?t|will never) believe\b",
    r"\bhere'?s (?:the|why|how|what|exactly)\b",
    r"\bthe (?:truth|secret|real reason|mistake)\b",
    r"\bmost people (?:don'?t|get|fail|think)\b",
    r"\bstop (?:doing|saying|scrolling)\b",
    r"\bwait[,!]?\b",
    r"\bwatch this\b",
    r"\bthis (?:is|will) (?:crazy|insane|important|huge|change)\b",
    r"\bi (?:can'?t|couldn'?t) believe\b",
    r"\blet me (?:tell|show|explain|prove)\b",
    r"\bnobody (?:talks|tells|knows|wants)\b",
    r"\bif you(?:'re| are) (?:still|not|tired|struggling)\b",
    r"\bwhat if\b",
    r"\bthe biggest\b",
    r"\bone thing\b",
    r"\bpay attention\b",
    r"\blisten\b",
    r"\bim(?:portant|agine)\b",
]

# Curiosity / open loops that keep people watching
_CURIOSITY_PATTERNS = [
    r"\bbut (?:then|here'?s|wait)\b",
    r"\buntil\b",
    r"\bhowever\b",
    r"\bthe problem is\b",
    r"\bwhat happened (?:next|was)\b",
    r"\byou need to (?:see|hear|know)\b",
    r"\bstay (?:with me|tuned)\b",
    r"\bat the end\b",
    r"\bin a second\b",
    r"\bi'?ll (?:show|explain|tell) you\b",
    r"\bthere'?s a reason\b",
    r"\bturns out\b",
]

# Punch / surprise / humor
_PUNCH_PATTERNS = [
    r"\bfunny\b",
    r"\bhaha\b",
    r"\blol\b",
    r"\bjoke\b",
    r"\broast\b",
    r"\bburn\b",
    r"\bplot twist\b",
    r"\bsurprise\b",
    r"\bshock(?:ing|ed)?\b",
    r"\bmind[- ]?blown\b",
    r"\bgame[- ]?chang(?:er|ing)\b",
    r"\binsane\b",
    r"\bwtf\b",
    r"\bno way\b",
    r"\boh my god\b",
    r"\bomg\b",
]

# Emotion that drives shares/comments
_EMOTION_PATTERNS = [
    r"\bcry(?:ing)?\b",
    r"\btears?\b",
    r"\bheartbreak\b",
    r"\bscared\b",
    r"\bangry\b",
    r"\blove\b",
    r"\bhate\b",
    r"\bafraid\b",
    r"\bproud\b",
    r"\bgrateful\b",
    r"\bincredible\b",
    r"\bamazing\b",
    r"\bterrif(?:y|ied|ying)\b",
    r"\bexcit(?:ed|ing)\b",
    r"\bfrustrat(?:ed|ing)\b",
    r"\bpain(?:ful)?\b",
    r"\bwow\b",
]

# Direct address / debate = comments
_ENGAGE_PATTERNS = [
    r"\byou\b",
    r"\byour\b",
    r"\bcomment\b",
    r"\bagree\b",
    r"\bdisagree\b",
    r"\btell me\b",
    r"\bwhat do you think\b",
    r"\bbe honest\b",
    r"\braise your hand\b",
    r"\bif this is you\b",
]

# Low-engagement / skip zones (especially as openers)
_BOREDOM_PATTERNS = [
    r"\bthanks for watching\b",
    r"\bdon'?t forget to (?:like|subscribe|follow)\b",
    r"\bsmashing that (?:like|subscribe)\b",
    r"\blink in (?:the )?description\b",
    r"\bas (?:always|usual)\b",
    r"\bwelcome back to (?:my|another)\b",
    r"\bhi (?:guys|everyone|everybody)\b",
    r"\bhello (?:guys|everyone|everybody)\b",
    r"\btoday we(?:'re| are) going to\b",
    r"\bin this video\b",
    r"\bbefore we (?:start|begin|get into)\b",
    r"\bsponsor(?:ed|ship)?\b",
    r"\bdisclaimer\b",
]

_QUESTION_RE = re.compile(r"\?")
_EXCLAIM_RE = re.compile(r"!")
_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?%?\b")
_SECOND_PERSON_RE = re.compile(r"\b(?:you|your|you'?re|you'?ll|you'?ve)\b", re.I)


@dataclass
class ViralClip:
    rank: int
    start_s: float
    end_s: float
    duration_s: float
    score: float
    hook_title: str
    reason: str
    transcript_excerpt: str
    engagement_tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def find_viral_moments(
    cues: list[Cue],
    *,
    video_duration_s: float,
    num_clips: int = BEST_SHOTS_COUNT,
    min_s: float = BEST_SHOT_MIN_S,
    max_s: float = BEST_SHOT_MAX_S,
    step_s: float = 5.0,
) -> list[ViralClip]:
    """
    Rank the most engaging 45–60s windows (default top 3).

    Engagement = strong first-3s hook + curiosity/emotion/punch +
    second-person address − boring intro/outro filler.
    """
    if not cues:
        return []

    if video_duration_s <= 0:
        video_duration_s = max(c.end for c in cues)

    target = min(max_s, max(min_s, (min_s + max_s) / 2))
    if video_duration_s < min_s:
        text = " ".join(c.text for c in cues)
        score, tags = _engagement_score_text(text, opening=text)
        return [
            ViralClip(
                rank=1,
                start_s=0.0,
                end_s=video_duration_s,
                duration_s=video_duration_s,
                score=round(score, 2),
                hook_title=_hook_title(text),
                reason=_explain(score, tags, short_video=True),
                transcript_excerpt=_excerpt(text),
                engagement_tags=tags,
            )
        ]

    candidates: list[tuple[float, float, float, str, str, list[str]]] = []
    t = 0.0
    while t + min_s <= video_duration_s + 0.01:
        for length in _window_lengths(min_s, max_s, target):
            end = min(t + length, video_duration_s)
            if end - t < min_s * 0.9:
                continue
            window_cues = [c for c in cues if c.end > t and c.start < end]
            if not window_cues:
                continue
            text = " ".join(c.text for c in window_cues)
            opening = _opening_text(window_cues, t, open_s=4.0)
            score, tags = _score_window(
                window_cues, text, opening, t, end, video_duration_s
            )
            candidates.append((score, t, end, text, opening, tags))
        t += step_s

    # Keep best score per rough start bucket, then pick diverse top N
    candidates.sort(key=lambda x: x[0], reverse=True)
    picked: list[ViralClip] = []
    used: list[tuple[float, float]] = []

    for score, start, end, text, opening, tags in candidates:
        if score < 1.5 and picked:
            continue
        if any(_overlap(start, end, u0, u1) > 0.30 for u0, u1 in used):
            continue
        used.append((start, end))
        picked.append(
            ViralClip(
                rank=0,
                start_s=round(start, 2),
                end_s=round(end, 2),
                duration_s=round(end - start, 2),
                score=round(score, 2),
                hook_title=_hook_title(opening or text),
                reason=_explain(score, tags),
                transcript_excerpt=_excerpt(text),
                engagement_tags=tags,
            )
        )
        if len(picked) >= num_clips:
            break

    # If not enough strong clips, fill from remaining candidates
    if len(picked) < num_clips:
        for score, start, end, text, opening, tags in candidates:
            if any(_overlap(start, end, u0, u1) > 0.30 for u0, u1 in used):
                continue
            used.append((start, end))
            picked.append(
                ViralClip(
                    rank=0,
                    start_s=round(start, 2),
                    end_s=round(end, 2),
                    duration_s=round(end - start, 2),
                    score=round(score, 2),
                    hook_title=_hook_title(opening or text),
                    reason=_explain(score, tags),
                    transcript_excerpt=_excerpt(text),
                    engagement_tags=tags,
                )
            )
            if len(picked) >= num_clips:
                break

    by_score = sorted(picked, key=lambda c: c.score, reverse=True)
    for i, clip in enumerate(by_score, start=1):
        clip.rank = i
        if i == 1 and "most_engaging" not in clip.engagement_tags:
            clip.engagement_tags = ["most_engaging", *clip.engagement_tags]
            clip.reason = "MOST ENGAGING — " + clip.reason
    return by_score


def _window_lengths(min_s: float, max_s: float, target: float) -> list[float]:
    lengths = {round(min_s, 1), round(target, 1), round(max_s, 1)}
    lengths.update(
        {
            round((min_s + target) / 2, 1),
            round((target + max_s) / 2, 1),
        }
    )
    return sorted(lengths)


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    union = max(a1, b1) - min(a0, b0)
    return inter / union if union > 0 else 0.0


def _opening_text(cues: list[Cue], window_start: float, open_s: float = 4.0) -> str:
    end = window_start + open_s
    parts = [c.text for c in cues if c.end > window_start and c.start < end]
    return " ".join(parts) if parts else (cues[0].text if cues else "")


def _count_matches(patterns: list[str], text: str) -> int:
    return sum(1 for p in patterns if re.search(p, text))


def _engagement_score_text(text: str, *, opening: str) -> tuple[float, list[str]]:
    lower = text.lower()
    open_l = opening.lower()
    tags: list[str] = []
    score = 0.0

    hook_n = _count_matches(_HOOK_PATTERNS, open_l) + 0.5 * _count_matches(
        _HOOK_PATTERNS, lower
    )
    if hook_n:
        score += min(10.0, 4.0 * hook_n)
        tags.append("strong_hook")

    cur_n = _count_matches(_CURIOSITY_PATTERNS, lower)
    if cur_n:
        score += min(8.0, 3.0 * cur_n)
        tags.append("curiosity_loop")

    punch_n = _count_matches(_PUNCH_PATTERNS, lower)
    if punch_n:
        score += min(7.0, 2.8 * punch_n)
        tags.append("punch_surprise")

    emo_n = _count_matches(_EMOTION_PATTERNS, lower)
    if emo_n:
        score += min(7.0, 2.5 * emo_n)
        tags.append("emotional")

    engage_n = _count_matches(_ENGAGE_PATTERNS, lower)
    you_n = len(_SECOND_PERSON_RE.findall(text))
    if engage_n or you_n >= 3:
        score += min(6.0, 1.5 * engage_n + min(3.0, you_n * 0.35))
        tags.append("talks_to_viewer")

    q_n = len(_QUESTION_RE.findall(text))
    if q_n:
        score += min(5.0, 1.8 * q_n)
        tags.append("questions")

    bang_n = len(_EXCLAIM_RE.findall(text))
    if bang_n:
        score += min(3.5, 0.9 * bang_n)
        tags.append("high_energy")

    num_n = len(_NUMBER_RE.findall(text))
    if num_n:
        score += min(3.0, 0.7 * num_n)
        tags.append("specific_numbers")

    # Prefer concrete density over sparse talk
    words = len(text.split())
    score += min(4.0, words / 55.0)

    # Boring openers kill engagement hard (Shorts retention)
    bore_open = _count_matches(_BOREDOM_PATTERNS, open_l)
    bore_all = _count_matches(_BOREDOM_PATTERNS, lower)
    if bore_open:
        score -= 6.0 * bore_open
        tags.append("weak_opener")
    elif bore_all:
        score -= 2.0 * bore_all
        tags.append("filler")

    return max(0.0, score), tags


def _score_window(
    cues: list[Cue],
    text: str,
    opening: str,
    start: float,
    end: float,
    total: float,
) -> tuple[float, list[str]]:
    score, tags = _engagement_score_text(text, opening=opening)

    spoken = sum(max(0.0, min(c.end, end) - max(c.start, start)) for c in cues)
    density = spoken / max(0.1, end - start)
    score += density * 5.0
    if density >= 0.55:
        tags.append("dense_speech")
    if density < 0.25:
        score *= 0.45
        tags.append("sparse")

    # Prefer windows with a payoff near the end (not front-loaded filler)
    mid = (start + end) / 2
    if total > 0:
        # Mild boost for first 2/3 of video (higher retention inventory)
        if mid / total <= 0.72:
            score += 1.2
        # Soft penalty for extreme cold open of the source (often branding)
        if start < 3.0 and _count_matches(_BOREDOM_PATTERNS, opening.lower()):
            score -= 2.0

    # Prefer ~50s sweet spot inside 45–60
    dur = end - start
    score += max(0.0, 2.0 - abs(dur - 52.0) / 8.0)

    return score, tags


def _hook_title(text: str) -> str:
    chunk = re.split(r"[.!?]\s+", text.strip(), maxsplit=1)[0].strip()
    chunk = re.sub(r"\s+", " ", chunk)
    if len(chunk) > 72:
        chunk = chunk[:69].rstrip() + "…"
    return chunk or "Engaging moment"


def _excerpt(text: str, limit: int = 280) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) <= limit:
        return t
    return t[: limit - 1].rstrip() + "…"


def _explain(score: float, tags: list[str], *, short_video: bool = False) -> str:
    label = {
        "strong_hook": "scroll-stopping hook",
        "curiosity_loop": "curiosity / open loop",
        "punch_surprise": "punchline or surprise",
        "emotional": "emotional peak",
        "talks_to_viewer": "talks directly to viewer",
        "questions": "asks questions",
        "high_energy": "high energy",
        "specific_numbers": "specific claims/numbers",
        "dense_speech": "dense speech",
        "weak_opener": "weak opener (penalized)",
        "filler": "some filler (penalized)",
        "sparse": "sparse audio",
        "most_engaging": "top engagement pick",
        "prompt_match": "matches your prompt",
    }
    bits = [label.get(t, t) for t in tags if t in label]
    if short_video:
        bits.insert(0, "full video (shorter than target)")
    if not bits:
        bits.append("relative engagement density")
    return f"engagement={score:.1f}; " + ", ".join(bits)


_STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "of",
    "to",
    "in",
    "on",
    "for",
    "with",
    "is",
    "are",
    "be",
    "this",
    "that",
    "it",
    "as",
    "at",
    "by",
    "from",
    "my",
    "your",
    "our",
    "me",
    "we",
    "you",
    "i",
    "best",
    "shot",
    "shots",
    "clip",
    "video",
    "find",
    "most",
    "very",
    "really",
    "about",
}


def _prompt_tokens(prompt: str) -> list[str]:
    words = re.findall(r"[a-z0-9']+", prompt.lower())
    return [w for w in words if len(w) > 2 and w not in _STOPWORDS]


def _prompt_match_score(text: str, prompt_tokens: list[str]) -> tuple[float, int]:
    if not prompt_tokens:
        return 0.0, 0
    lower = text.lower()
    hits = 0
    score = 0.0
    for tok in prompt_tokens:
        # whole-word-ish match
        if re.search(rf"\b{re.escape(tok)}\b", lower):
            hits += 1
            score += 4.0
        elif tok in lower:
            hits += 1
            score += 2.0
    # Phrase boost: consecutive token pairs
    for a, b in zip(prompt_tokens, prompt_tokens[1:]):
        if f"{a} {b}" in lower:
            score += 3.0
    coverage = hits / max(1, len(prompt_tokens))
    score += coverage * 8.0
    return score, hits


def find_best_shot_for_prompt(
    cues: list[Cue],
    prompt: str,
    *,
    video_duration_s: float,
    min_s: float = BEST_SHOT_MIN_S,
    max_s: float = BEST_SHOT_MAX_S,
    step_s: float = 5.0,
    candidate_pool: int = CANDIDATE_POOL,
) -> ViralClip | None:
    """
    Pick the single best 45–60s shot for a subject prompt.

    Combines prompt relevance (primary) with engagement (secondary).
    """
    prompt = (prompt or "").strip()
    tokens = _prompt_tokens(prompt)

    # Over-generate engaging candidates, then re-rank by prompt fit
    pool = find_viral_moments(
        cues,
        video_duration_s=video_duration_s,
        num_clips=max(candidate_pool, 1),
        min_s=min_s,
        max_s=max_s,
        step_s=step_s,
    )
    if not pool:
        return None

    ranked: list[ViralClip] = []
    for clip in pool:
        p_score, hits = _prompt_match_score(clip.transcript_excerpt, tokens)
        # Also score full window text if excerpt truncated — use excerpt + hook
        p2, h2 = _prompt_match_score(
            f"{clip.hook_title} {clip.transcript_excerpt}", tokens
        )
        p_score = max(p_score, p2)
        hits = max(hits, h2)

        # Prompt is primary; engagement breaks ties / fills when prompt is vague
        if tokens:
            total = p_score * 2.2 + clip.score * 0.55
        else:
            total = clip.score

        tags = list(clip.engagement_tags)
        if hits:
            if "prompt_match" not in tags:
                tags.insert(0, "prompt_match")
        clip.score = round(total, 2)
        clip.engagement_tags = tags
        clip.reason = (
            f"PROMPT “{prompt}” — match_hits={hits}; " + _explain(total, tags)
            if prompt
            else _explain(total, tags)
        )
        ranked.append(clip)

    ranked.sort(key=lambda c: c.score, reverse=True)
    best = ranked[0]
    best.rank = 1
    if "most_engaging" not in best.engagement_tags:
        best.engagement_tags = ["best_for_prompt", *best.engagement_tags]
    else:
        best.engagement_tags = [
            "best_for_prompt" if t != "most_engaging" else t
            for t in ["best_for_prompt", *best.engagement_tags]
        ]
    # de-dupe tags
    seen = set()
    uniq = []
    for t in best.engagement_tags:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    best.engagement_tags = uniq
    best.reason = "BEST FOR PROMPT — " + best.reason
    return best
