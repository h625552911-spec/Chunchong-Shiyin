# SPDX-License-Identifier: MPL-2.0
"""Offline evidence from one CED score per second, independent of song lookup."""
from __future__ import annotations

import math
import unicodedata
from typing import Sequence

from .ced_assist import Scores


def _index(t: float) -> int:
    return max(0, math.ceil(t - 0.5))


def _vocal(s: Scores) -> bool:
    return s.singing >= 0.015 and s.speech < 0.45


def _percent(rows, test):
    return round(100 * sum(test(s) for s in rows) / len(rows))


def describe(scores: Sequence[Scores], start: float, end: float) -> dict | None:
    """Frame occupancy, not confidence and not a singer identity."""
    rows = scores[_index(start):_index(end)]
    if not rows or _index(end) > len(scores):
        return None
    music = _percent(rows, lambda s: s.music >= 0.35)
    voice = _percent(rows, _vocal)
    talk = _percent(rows, lambda s: s.speech >= 0.45)
    if talk >= 60:
        tag = "commentary"
    elif talk >= 30 and music >= 50:
        tag = "mixed"
    elif voice >= 35:
        tag = "vocal"
    elif music >= 60 and voice < 10:
        tag = "instrumental"
    else:
        tag = "uncertain"
    return dict(start=start, end=end, music=music, vocal=voice, speech=talk, tag=tag)


def _title(clip: dict) -> str:
    return "".join(unicodedata.normalize("NFKC", clip.get("name", "").split(" - ", 1)[0]).casefold().split())


def _gap(scores, a, b, left, right):
    start, end = a["end"], b["start"]
    if not 0 < end - start <= 90:
        return None
    evidence = describe(scores, start, end)
    if not evidence:
        return None
    first, second = _title(a), _title(b)
    # Known, conflicting titles veto a hint. Matching titles alone are never evidence.
    if first and second and first != second:
        return None
    continuous = evidence["music"] >= 85
    pause = (end - start <= 12 and left and right and min(left["vocal"], right["vocal"]) >= 35
             and evidence["speech"] >= 45)
    if not continuous and not pause:
        return None
    return {**evidence, "leftId": a["id"], "rightId": b["id"],
            "reason": "musicContinues" if continuous else "shortPause",
            "sameTitle": bool(first and first == second)}


def _missed(scores, start, end, minimum):
    """Find sustained singing outside selections. Never change a draft automatically."""
    if end - start < minimum:
        return
    lo, hi = _index(start), min(len(scores), _index(end))
    first = last = None
    for i in range(lo, hi + 1):
        if i < hi and _vocal(scores[i]) and scores[i].music >= 0.35:
            if first is None:
                first = i
            last = i
        elif first is not None and (i == hi or i - last > 10):
            if last + 1 - first >= minimum:
                left, right = first, last + 1
                # Include contiguous accompaniment, up to 20 seconds either side.
                while left > max(lo, first - 20) and scores[left - 1].music >= 0.35:
                    left -= 1
                while right < min(hi, last + 21) and scores[right].music >= 0.35:
                    right += 1
                row = describe(scores, max(start, left), min(end, right))
                if row and row["vocal"] >= 45 and row["music"] >= 85 and row["speech"] < 25:
                    yield row
            first = last = None


def _lead_in(scores, stop, clip):
    """Suggest a missed onset only if singing continues across the current in-point."""
    start = clip["start"]
    end = _index(start)
    lower = max(_index(stop), end - 30)
    if end - lower < 8 or end >= len(scores):
        return None
    i = end
    while i > lower and scores[i - 1].music >= 0.35:
        i -= 1
    # Do not invent a start on an uninterrupted bed or borrow from a previous selection.
    if end - i < 8 or (i == lower and lower > 0):
        return None
    before = scores[max(i, end - 10):end]
    after = scores[end:min(_index(clip["end"]), end + 10)]
    if min(sum(map(_vocal, before)), sum(map(_vocal, after))) < 6:
        return None
    evidence = describe(scores, max(stop, i), start)
    if evidence and evidence["speech"] <= 25:
        return {**evidence, "segmentId": clip["id"]}
    return None


def inspect_draft(draft: dict, scores: Sequence[Scores], focus: str = "balanced") -> dict:
    clips = draft["segments"]
    result = {"revision": draft["revision"], "fileId": draft["fileId"], "focus": focus,
              "available": bool(scores), "tags": [], "gaps": [], "missed": [], "leadIns": []}
    minimum = {"vocal": 45, "balanced": 35, "broad": 25}[focus]
    previous = None
    stop = 0
    for i, clip in enumerate(clips):
        start, end = clip["start"], clip["end"]
        evidence = describe(scores, start, end) if scores else clip.get("review", {}).get("local")
        if evidence and (evidence["start"], evidence["end"]) == (start, end):
            check = evidence["tag"] in ("commentary", "instrumental", "uncertain") or (
                focus != "broad" and (evidence["tag"] == "mixed" or focus == "vocal" and evidence["speech"] >= 20))
            result["tags"].append({**evidence, "segmentId": clip["id"], "check": check})
        if scores:
            # A sustained vocal passage deserves its own audition before suggesting a join.
            missed = list(_missed(scores, stop, start, minimum))
            if missed:
                # A truncated opening can also look like a whole missing clip.
                head = scores[_index(start):min(_index(end), _index(start) + 10)]
                if start - missed[-1]["end"] <= 1 and sum(s.music >= 0.35 for s in head) >= 8:
                    missed[-1]["nextId"] = clip["id"]
                result["missed"].extend(missed)
            elif lead := _lead_in(scores, stop, clip):
                result["leadIns"].append(lead)
            elif i and (gap := _gap(scores, clips[i - 1], clip, previous, evidence)):
                result["gaps"].append(gap)
        previous, stop = evidence, end
    if scores:
        result["missed"].extend(_missed(scores, stop, draft["duration"], minimum))
        # One long musical passage can have several vocal runs with overlapping handles.
        merged = []
        for row in result["missed"]:
            if merged and row["start"] <= merged[-1]["end"]:
                span = describe(scores, merged.pop()["start"], row["end"])
                row = {**row, **span}
            merged.append(row)
        result["missed"] = merged
    return result
