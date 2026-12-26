# SPDX-License-Identifier: MPL-2.0
"""An ordered timeline over registered media, never a merged recording."""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple, Sequence

from .local_store import publish


def join_id(ids: Sequence[str]) -> str:
    return hashlib.sha256(("ocs-join-v1:" + ":".join(ids)).encode()).hexdigest()[:24]


def valid_members(ids: object) -> bool:
    return (isinstance(ids, list) and 2 <= len(ids) <= 100
            and all(isinstance(k, str) and re.fullmatch("[a-f0-9]{24}", k) for k in ids)
            and len(set(ids)) == len(ids))


class TimelineStat(NamedTuple):
    st_size: int
    st_mtime_ns: int


@dataclass(frozen=True)
class VirtualMedia:
    name: str
    ids: tuple[str, ...]
    paths: tuple[Path, ...]
    durations: tuple[float, ...]
    manifest: Path

    @property
    def stem(self) -> str:
        return Path(self.name).stem

    @property
    def duration(self) -> float:
        return round(math.fsum(self.durations), 6)

    def __str__(self) -> str:
        return f"virtual:{join_id(self.ids)}/{self.name}"

    def stat(self) -> TimelineStat:
        stats = [path.stat() for path in self.paths]
        return TimelineStat(sum(s.st_size for s in stats), max(s.st_mtime_ns for s in stats))

    def timeline(self) -> list[dict]:
        parts = []
        start = 0.0
        for key, path, duration in zip(self.ids, self.paths, self.durations):
            parts.append({"id": key, "name": path.name, "start": start, "duration": duration})
            start = round(start + duration, 6)
        return parts

    def slices(self, start: float, end: float):
        for path, part in zip(self.paths, self.timeline()):
            a = max(0.0, start - part["start"])
            b = min(part["duration"], end - part["start"])
            if b - a > 1e-6:
                yield path, round(a, 6), round(b, 6)

    def spans_boundary(self, start: float, end: float) -> bool:
        return any(start < part["start"] < end for part in self.timeline()[1:])

    def concat_file(self) -> Path:
        # Explicit durations make concat seekable. Only the registry supplies paths.
        lines = ["ffconcat version 1.0"]
        for path, duration in zip(self.paths, self.durations):
            if not path.is_absolute() or any(c in str(path) for c in "\n\r\0"):
                raise ValueError("分卷路径无效。")
            escaped = path.as_posix().replace("'", "'\\''")
            lines += [f"file 'file:{escaped}'", f"duration {duration:.6f}"]
        content = "\n".join(lines) + "\n"
        if not self.manifest.is_file() or self.manifest.read_text(encoding="utf-8") != content:
            publish(self.manifest, content)
        return self.manifest


Media = Path | VirtualMedia


def ffmpeg_input(source: Media) -> list[str]:
    if isinstance(source, VirtualMedia):
        return ["-f", "concat", "-safe", "0", "-protocol_whitelist", "file", "-i", str(source.concat_file())]
    return ["-i", str(source)]


def clip_input(source: Media, start: float, end: float) -> list[str]:
    # A single-volume clip can seek in its original index, even late in a long session.
    if isinstance(source, VirtualMedia):
        portions = list(source.slices(start, end))
        if len(portions) == 1:
            source, start, end = portions[0]
    return ["-ss", f"{start:.6f}", "-t", f"{end - start:.6f}", *ffmpeg_input(source)]
