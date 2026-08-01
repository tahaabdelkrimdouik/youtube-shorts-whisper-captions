"""Minimal unit checks for transcript + viral scoring."""

from yt_shorts_capcut.transcript import Cue, parse_vtt
from yt_shorts_capcut.viral import find_viral_moments
from pathlib import Path


def test_viral_finds_hook_window(tmp_path: Path):
    cues = [
        Cue(0, 10, "Hello everyone welcome back to the show today"),
        Cue(10, 25, "Here's why most people fail at this completely"),
        Cue(25, 40, "You won't believe what happened next in this story!"),
        Cue(40, 55, "The secret is consistency and focus every single day"),
        Cue(55, 70, "Amazing results if you stay proud and grateful always"),
        Cue(70, 90, "Wait stop doing that and let me show you the truth"),
        Cue(90, 110, "This is crazy important for anyone who wants results"),
        Cue(110, 130, "Thanks for watching see you in the next video soon"),
    ]
    clips = find_viral_moments(cues, video_duration_s=130, num_clips=3, min_s=45, max_s=60)
    assert len(clips) >= 1
    assert clips[0].score >= clips[-1].score
    assert clips[0].end_s > clips[0].start_s
    assert all(45 <= c.duration_s <= 60.01 for c in clips)


def test_parse_vtt(tmp_path: Path):
    p = tmp_path / "t.vtt"
    p.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello world!\n\n"
        "00:00:03.000 --> 00:00:05.000\nHere's the truth\n",
        encoding="utf-8",
    )
    cues = parse_vtt(p)
    assert len(cues) == 2
    assert "Hello" in cues[0].text
