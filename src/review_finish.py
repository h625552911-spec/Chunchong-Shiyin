# SPDX-License-Identifier: MPL-2.0
"""Finish one review. Only the server resolves recording IDs to physical files."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import stat
import time
import uuid
from pathlib import Path

from .local_store import publish


class FinishError(RuntimeError):
    pass


def marked(path: Path) -> set[str]:
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != 1 or not isinstance(data["ids"], list) or not all(
                isinstance(k, str) for k in data["ids"]):
            raise ValueError
        return set(data["ids"])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise FinishError("无法读取审阅标记，请检查 data/webui-reviewed.json。") from exc


def set_mark(path: Path, key: str, value: bool) -> None:
    ids = marked(path)
    if value:
        ids.add(key)
    else:
        ids.discard(key)
    publish(path, json.dumps({"version": 1, "ids": sorted(ids)}))


def identity(path: Path) -> tuple:
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or path.resolve(strict=True) != path:
        raise FinishError(f"原片不是普通文件或路径已变化：{path}")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def signature(plan: dict) -> str:
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def _verify(row: dict, location: Path) -> None:
    if identity(location) != row["identity"]:
        raise FinishError(f"原片已变化，请刷新后重新核对：{row['path']}")


def _copy_volume(src: Path, target: Path, size: int, progress) -> None:
    copied = 0
    with src.open("rb") as reader, target.open("xb") as writer:
        while block := reader.read(4 * 1024 * 1024):
            copied += writer.write(block)
            if copied > size:
                raise FinishError(f"原片仍在写入：{src}")
            progress(copied)
        writer.flush()
        os.fsync(writer.fileno())
    if copied != size or target.stat().st_size != size:
        raise FinishError(f"回收副本大小不一致：{src}")
    shutil.copystat(src, target)


def dispose(plan: dict, recycle: Path | None, progress, recheck) -> Path | None:
    """Stage every rename before unlinking anything. Copies across disks happen first."""
    rows = plan["volumes"]
    token = uuid.uuid4().hex
    folder = None
    staged = []
    removed = []
    try:
        if recycle is not None:
            if recycle.resolve() != recycle:
                raise FinishError("项目回收目录不能是链接。")
            folder = recycle / (time.strftime("%Y%m%d-%H%M%S-") + token[:10])
            folder.mkdir(parents=True)
            manifest = {"name": plan["name"], "fileId": plan["fileId"], "volumes": []}
            for index, row in enumerate(rows, 1):
                original = Path(row["path"])
                target = folder / f"{index:03}" / original.name
                target.parent.mkdir()
                manifest["volumes"].append({"original": str(original), "size": row["size"],
                                            "saved": target.relative_to(folder).as_posix()})
            publish(folder / "原片清单.json", json.dumps(manifest, ensure_ascii=False, indent=2))

        # Never fall back to a copy followed by an unchecked delete (shutil.move).
        device = folder.stat().st_dev if folder else None
        pending = []
        for index, row in enumerate(rows, 1):
            src = Path(row["path"])
            _verify(row, src)
            target = folder / f"{index:03}" / src.name if folder else None
            copy = target is not None and row["identity"][0] != device
            if copy:
                _copy_volume(src, target, row["size"], lambda n: progress(index, n))
                _verify(row, src)
                pending.append((target, identity(target)))
            progress(index, row["size"])
        with recheck():
            for target, stamp in pending:
                if identity(target) != stamp:
                    raise FinishError(f"回收副本已变化：{target}")
            for index, row in enumerate(rows, 1):
                src = Path(row["path"])
                keep = folder and row["identity"][0] == device
                dst = folder / f"{index:03}" / src.name if keep else src.with_name(f".ocs-{token}-{index}.tmp")
                _verify(row, src)
                if os.path.lexists(dst):
                    raise FinishError(f"目标已存在：{dst}")
                src.rename(dst)
                staged.append((src, dst, keep, row))
                _verify(row, dst)
            for src, dst, keep, row in staged:
                if not keep:
                    _verify(row, dst)
                    dst.unlink()
                    removed.append(src)
        return folder
    except Exception as exc:
        unrestored = []
        for src, dst, _, row in reversed(staged):
            if src in removed:
                continue
            try:
                if os.path.lexists(src):
                    raise FileExistsError(src)
                dst.rename(src)
            except OSError:
                unrestored.append(str(dst))
        details = []
        if removed:
            details.append(("已移入回收目录：" if folder else "已永久删除：") + "、".join(map(str, removed)))
        if unrestored:
            details.append("未能移回原位，请手动检查：" + "、".join(unrestored))
        if folder:
            details.append(f"请核对回收目录（可能有不完整副本）：{folder}")
        logging.exception("Recording disposal failed: %s", details)
        raise FinishError("；".join([f"原片处理未完成：{exc}", *details])) from exc
