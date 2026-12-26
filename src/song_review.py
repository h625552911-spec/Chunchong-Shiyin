# SPDX-License-Identifier: MPL-2.0
"""Choose short, disjoint fingerprint samples and retain evidence for review."""
from __future__ import annotations

import logging
import math
import re
import unicodedata
from collections import Counter
from typing import Any, Callable, Sequence

from .ced_assist import Scores


FLAGS = ("long", "weakVocal", "speech", "conflict", "unmatched", "unavailable")
# The optional ncm-audio-recognize 1.3.0 encoder uses Encode(data, 4, 6, 0).
OFFSET, SPAN = 4, 6


def review_flags(scores: Sequence[Scores], start: float, end: float) -> list[str]:
    """Flag ambiguous selections without cutting or suppressing any audio."""
    flags = ["long"] if end - start >= 480 else []
    a, b = math.ceil(start - 0.5), math.ceil(end - 0.5)
    if b > len(scores) or b - a < 45:
        return flags
    vocal = talk = longest = 0
    for i in range(a, b):
        s = scores[i]
        vocal += s.singing >= 0.015 and s.speech < 0.45
        if a + 12 <= i < b - 12 and s.speech >= 0.5 and s.singing < 0.01:
            talk += 1
            longest = max(longest, talk)
        else:
            talk = 0
    if vocal < 0.05 * (b - a):
        flags.append("weakVocal")
    if longest >= 12:
        flags.append("speech")
    return flags


def fingerprint_start(pos: float, length: float) -> float:
    return round(pos + min(OFFSET, max(0, length - SPAN)), 3)


def recognition_windows(scores: Sequence[Scores], start: float, end: float) -> list[tuple[float, float]]:
    """Select one window per region, trying the strongest and then the most distant."""
    duration = round(end - start, 3)
    if duration <= 0:
        return []
    length = min(15, duration)
    count = min(3, max(1, int(duration // 15)))
    candidates = []
    for part in range(count):
        left = start + duration * part / count
        right = start + duration * (part + 1) / count
        centre = (left + right - length) / 2
        best = (0.0, 0.0, 0.0, round(centre, 3))
        for t in range(math.ceil(left), min(math.floor(right), len(scores)) - 15 + 1):
            window = scores[t:t + 15]
            focus = window[OFFSET:OFFSET + SPAN]
            clear = [s.music * (1 - s.speech) ** 2 * (0.015 + min(s.singing, 0.1)) for s in focus]
            strength = sum(clear) + min(clear) * 2
            context = sum(min(s.singing, 0.1) * s.music * (1 - s.speech) for s in window)
            best = max(best, (strength, context, -abs(t - centre), t))
        candidates.append(best)
    first = max(candidates, key=lambda item: item[0])
    candidates.remove(first)
    candidates.sort(key=lambda item: abs(item[-1] - first[-1]), reverse=True)
    return [(item[-1], length) for item in [first, *candidates]]


def accompaniment_windows(scores: Sequence[Scores], start: float, end: float,
                          used: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """After misses, try up to two clean passages with less live vocal masking."""
    candidates = []
    for t in range(math.ceil(start), min(math.floor(end), len(scores)) - 14):
        if any(t < pos + length and t + 15 > pos for pos, length in used):
            continue
        focus = scores[t + OFFSET:t + OFFSET + SPAN]
        if (min(s.music for s in focus) < .5 or max(s.speech for s in focus) > .25
                or sum(s.singing < .05 for s in focus) < 4):
            continue
        clarity = sum(s.music * (1 - s.speech) / (1 + 12 * s.singing) for s in focus)
        distance = min(abs(t - pos) for pos, _ in used)
        candidates.append((clarity, distance, t))
    if not candidates:
        return []
    best = max(candidates)[-1]
    others = [row for row in candidates if abs(row[-1] - best) >= 30]
    return [(best, 15)] + ([(max(others)[-1], 15)] if others else [])


def _short(value: Any) -> str:
    return value.strip()[:120] if isinstance(value, str) else ""


def _title_key(match: dict) -> str:
    title = unicodedata.normalize("NFKC", match["title"]).casefold().strip()
    # Only equivalence for voting. Never rewrite the returned title or evidence.
    base = re.sub(r"\(\s*(?:live|现场版|伴奏|原版伴奏|instrumental|纯音乐版|bgm纯享版|cover[\s.:]+[^()]+)\s*\)$", "", title)
    return "".join((base.strip() or title).split())


def recognize_clip(scores: Sequence[Scores], start: float, end: float,
                   identify: Callable[[float, float], dict]) -> tuple[str, dict]:
    matches = []
    votes = Counter()
    failed = False
    primary = recognition_windows(scores, start, end) if end - start >= SPAN else []

    def attempts():
        yield from primary
        if primary and not matches:
            yield from accompaniment_windows(scores, start, end, primary)

    for pos, length in attempts():
        try:
            result = identify(pos, length)
            if not result.get("success"):
                if result.get("error") == "no match":
                    continue
                logging.info("Song recognition unavailable at %.3f: %s", pos, str(result.get("error"))[:200])
                failed = True
                break
            title = _short(result.get("title"))
            if not title:
                continue
            match = {"start": fingerprint_start(pos, length), "title": title, "artist": _short(result.get("artist"))}
            matches.append(match)
            key = _title_key(match)
            votes[key] += 1
            if votes[key] >= 2:
                break
        except Exception:
            logging.info("Song recognition failed at %.3f", pos, exc_info=True)
            failed = True
            break

    flags = []
    name = ""
    if not matches:
        flags.append("unavailable" if failed else "unmatched")
    else:
        if len(votes) > 1:
            flags.append("conflict")
        key, count = votes.most_common(1)[0]
        if len(votes) == 1 or count >= 2:
            winner = min((m for m in matches if _title_key(m) == key), key=lambda m: len(m["title"]))
            name = " - ".join(filter(None, (winner["title"], winner["artist"])))[:120]
    return name, {"flags": flags, "matches": sorted(matches, key=lambda m: m["start"])}


def sanitize_review(value: Any, duration: float) -> dict | None:
    """Whitelist local review data, including when imported from a portable draft."""
    if not isinstance(value, dict):
        return None
    raw_flags = value.get("flags")
    flags = [f for f in FLAGS if f in raw_flags] if isinstance(raw_flags, list) else []
    raw_matches = value.get("matches")
    matches = []
    for item in raw_matches if isinstance(raw_matches, list) else ():
        if not isinstance(item, dict):
            continue
        start = item.get("start")
        title = _short(item.get("title"))
        if type(start) not in (float, int) or not 0 <= start < duration or not title:
            continue
        matches.append({"start": round(start, 3), "title": title, "artist": _short(item.get("artist"))})
        if len(matches) == 3:
            break
    local = value.get("local")
    tags = ("commentary", "mixed", "vocal", "instrumental", "uncertain")
    summary = {}
    if (isinstance(local, dict) and local.get("tag") in tags
            and all(type(local.get(k)) is int and 0 <= local[k] <= 100 for k in ("music", "vocal", "speech"))
            and all(type(local.get(k)) in (int, float) for k in ("start", "end"))
            and 0 <= local["start"] < local["end"] <= duration):
        summary["local"] = {k: local[k] for k in ("tag", "music", "vocal", "speech", "start", "end")}
    if not flags and not matches and not summary and value.get("confirmed") is not True:
        return None
    return {"flags": flags, "matches": matches, "confirmed": value.get("confirmed") is True, **summary}
