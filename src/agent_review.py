# SPDX-License-Identifier: MPL-2.0
"""Non-destructive, revision-bound notes shared by the browser and agents."""
from __future__ import annotations

import json
from pathlib import Path
from .local_store import exclusive, publish


def read_notes(root: Path, draft: dict | None) -> list:
    if not draft:
        return []
    path = root / "agent" / draft["fileId"] / "review.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    by_id = {clip["id"]: clip for clip in draft["segments"]}
    following = {a["id"]: b for a, b in zip(draft["segments"], draft["segments"][1:])}
    # A name edit or a new sequence shouldn't discard notes for other clips.
    return [row for row in data["notes"] if row["segmentId"] in by_id and
            all(row[k] == by_id[row["segmentId"]][k] for k in ("start", "end")) and
            ("next" not in row or all(row["next"][k] == following.get(row["segmentId"], {}).get(k)
                                      for k in ("id", "start", "end")))]


def annotate(root: Path, draft: dict, segment: dict, args: dict) -> dict:
    path = root / "agent" / draft["fileId"] / "review.json"
    item = {key: args[key] for key in ("revision", "segmentId", "verdict", "note", "name") if key in args}
    item.update(start=segment["start"], end=segment["end"])
    if item["verdict"] in ("mergeNext", "keepSeparate"):
        i = draft["segments"].index(segment)
        if i + 1 >= len(draft["segments"]):
            raise ValueError("本段之后没有选段。")
        item["next"] = {k: draft["segments"][i + 1][k] for k in ("id", "start", "end")}
    with exclusive(path.with_suffix(".lock")):
        notes = [i for i in read_notes(root, draft) if i["segmentId"] != segment["id"]]
        publish(path, json.dumps({"schemaVersion": 1, "notes": [*notes, item]}, ensure_ascii=False, indent=2))
    return item
