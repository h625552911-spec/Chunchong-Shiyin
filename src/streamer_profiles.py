# SPDX-License-Identifier: MPL-2.0
"""Portable streamer presets. A source belongs to at most one profile."""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from .local_store import publish

COLORS = ("teal", "blue", "berry", "amber", "green")
OPTIONS = {"name", "color", "sourceIds", "settings", "outdir", "exportFormats",
           "filenameFields", "allowRecognition", "concurrency", "focus"}


def read(path: Path) -> dict:
    if not path.is_file():
        return {"version": 1, "revision": "", "profiles": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("version") != 1
            or not isinstance(data.get("profiles"), list) or not isinstance(data.get("revision"), str)):
        raise ValueError("无法读取工作区配置，请检查 webui-profiles.json。")
    owners = set()
    ids = set()
    for row in data["profiles"]:
        if (not isinstance(row, dict) or not re.fullmatch("[a-f0-9]{16}", str(row.get("id", "")))
                or row["id"] in ids or not isinstance(row.get("name"), str)
                or not isinstance(row.get("sourceIds"), list) or row.get("color") not in COLORS
                or row.get("focus", "balanced") not in ("balanced", "vocal", "broad")
                or type(row.get("allowRecognition", True)) is not bool
                or not isinstance(row.get("settings"), dict) or owners.intersection(row["sourceIds"])):
            raise ValueError("工作区配置损坏，请检查 webui-profiles.json。")
        owners.update(row["sourceIds"])
        ids.add(row["id"])
    return data


def write(path: Path, profiles: list) -> None:
    data = {"version": 1, "revision": uuid.uuid4().hex, "profiles": profiles}
    publish(path, json.dumps(data, ensure_ascii=False, indent=2))


def update(path: Path, revision: str, key: str, values: dict | None, sources: set[str]) -> None:
    # The caller holds the same lock as the source registry.
    data = read(path)
    if data["revision"] != revision:
        raise ValueError("工作区已变更，请刷新素材库后再试。")
    other = [p for p in data["profiles"] if p["id"] != key]
    if key and len(other) == len(data["profiles"]):
        raise ValueError("工作区已不存在。")
    if values is None:
        if not key:
            raise ValueError("请选择要删除的工作区。")
        write(path, other)
        return
    if set(values) - OPTIONS:
        raise ValueError("工作区包含不支持的设置。")
    name = values.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40 or not name.isprintable():
        raise ValueError("工作区名称应为 1 至 40 个可显示字符。")
    assigned = values.get("sourceIds")
    if (not isinstance(assigned, list) or not all(isinstance(k, str) and k in sources for k in assigned)
            or len(set(assigned)) != len(assigned)):
        raise ValueError("素材来源无效，请刷新素材库。")
    if values.get("color", "teal") not in COLORS:
        raise ValueError("工作区颜色无效。")
    if values.get("focus", "balanced") not in ("balanced", "vocal", "broad"):
        raise ValueError("复核偏好无效。")
    for profile in other:
        if profile["name"].casefold() == name.strip().casefold():
            raise ValueError("工作区名称已存在。")
        if set(assigned).intersection(profile["sourceIds"]):
            raise ValueError("请先从原工作区解除该来源的绑定。")
    item = {"color": "teal", **values, "id": key or uuid.uuid4().hex[:16], "name": name.strip()}
    rows = [p if p["id"] != key else item for p in data["profiles"]]
    write(path, rows if key else [*rows, item])


def assign(files: list, sources: list, profiles: list) -> None:
    owners = {sid: p["id"] for p in profiles for sid in p["sourceIds"]}
    ranks = {s["id"]: (s["type"] == "file", len(Path(s["path"]).parts), s["id"]) for s in sources}
    for source in sources:
        source["profileId"] = owners.get(source["id"], "")
    for file in files:
        bound = (sid for sid in file["sourceIds"] if sid in owners and sid in ranks)
        file["profileId"] = owners.get(max(bound, key=ranks.get, default=""), "")
