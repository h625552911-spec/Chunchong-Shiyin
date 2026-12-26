# SPDX-License-Identifier: MPL-2.0
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import logging
import math
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from array import array
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import asdict, replace
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import parse_qs, quote, unquote, urlparse

import yaml

from . import APP_NAME, APP_VERSION, music_component, skins, streamer_profiles
from .analysis_cache import analyze_recording, cached_scores, media_id
from .local_review import describe, inspect_draft
from .bilisegment_core import (
    ANALYSIS_DEFAULTS,
    CHILD_CREATION_FLAGS,
    DEFAULT_MEDIA_EXTENSIONS,
    MusicSegment,
    decode_pcm,
    safe_stem,
    safe_segment_name,
    ensure_ffmpeg,
    find_media_files,
    media_duration_seconds,
    move_to_recycle,
    write_reports,
)
from .bilisegment_service import load_config
from .ced_assist import Scores
from .local_store import exclusive, publish
from . import review_finish
from .agent_review import read_notes
from .song_review import recognize_clip, review_flags, sanitize_review
from .virtual_media import Media, VirtualMedia, clip_input, join_id, valid_members


ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = Path(__file__).resolve().parent / "webui"
CONFIG_PATH = ROOT / "config" / "bilisegment.yaml"
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
REPORT_DIR = ROOT / "data"
RECYCLE_DIR = ROOT / "recycle"
CACHE_DIR = REPORT_DIR / "webui-cache"
DRAFT_DIR = REPORT_DIR / "webui-drafts"
EXTERNAL_SOURCES_PATH = REPORT_DIR / "webui-sources.json"
MUSIC_DIR = ROOT / "music"
NCM_RECOGNIZE_SCRIPT = MUSIC_DIR / "ncm_recognize.js"
NODE_EXE = ROOT / "bin" / "node.exe"
RECOGNITION_TEMP_DIR = CACHE_DIR / "temp-recognition"
LOG_FILE = ROOT / "logs" / "bilisegment-webui.log"
CACHE_MAX_AGE_SECONDS = 7 * 24 * 60 * 60
LOW_SPEC_PREVIEW_PROFILE = "low-spec"
LOW_SPEC_PREVIEW_MODE = False
# These identifiers and the fingerprint domains must stay stable across the rename.
PORTABLE_DRAFT_FORMAT = "oneclicksegmenter-draft"
PORTABLE_DRAFT_SCHEMA_VERSION = 1
PORTABLE_DRAFT_MAX_BYTES = 2_000_000
FINGERPRINT_ALGORITHM = "sha256-sampled-v1"
FINGERPRINT_CHUNK_SIZE = 1024 * 1024
EXPORT_FORMATS = {
    "mp3": {"ext": ".mp3", "label": "MP3"},
    "wav": {"ext": ".wav", "label": "WAV"},
    "mp4": {"ext": ".mp4", "label": "MP4"},
    "flv": {"ext": ".flv", "label": "FLV"},
    "mkv-hires": {"ext": ".mkv", "label": "MKV（伪HiRES）"},
}
EXPORT_FORMAT_ALIASES = {
    "mkv": "mkv-hires",
    "pseudo-hires": "mkv-hires",
    "pseudo_hires": "mkv-hires",
    "hires": "mkv-hires",
}
FILENAME_FIELDS = {
    "sequence": "序号",
    "name": "歌名",
    "sourceName": "源文件名",
}
FILENAME_FIELD_ALIASES = {
    "source": "sourceName",
    "source_name": "sourceName",
    "source-name": "sourceName",
    "song": "name",
}

CONFIG_FIELDS: dict[str, tuple[type, float, float]] = {
    "batch-size": (int, 1, 4096),
    "energy-ratio": (float, 0.0001, 1),
    "max-segment-length": (int, 0, 86400),
    "min-music-length": (int, 0, 86400),
    "final-min-length": (int, 0, 86400),
    "connect-gap": (int, 0, 3600),
    "start-padding": (int, 0, 3600),
    "end-padding": (int, 0, 3600),
    "webui-seek-step": (float, 0.05, 10),
}
CONFIG_DEFAULTS: dict[str, Any] = {
    **ANALYSIS_DEFAULTS,
    "webui-seek-step": 0.2,
}
LOW_SPEC_CONFIG_FIELDS: dict[str, tuple[type, float, float]] = {
    "low-spec-preview-video-maxrate-kbps": (int, 250, 3000),
}
LOW_SPEC_CONFIG_DEFAULTS: dict[str, int | float] = {
    "low-spec-preview-video-maxrate-kbps": 700,
}
WEBUI_CONFIG_DEFAULTS: dict[str, Any] = {
    "outdir": "",
    "music-recognition-enabled": True,
    "music-recognition-concurrency": 2,
    "webui-undo-history-limit": 20,
}
EXPECTED_DISCONNECT_ERRORS = (BrokenPipeError, ConnectionAbortedError, ConnectionResetError)
CACHE_CLEANUP_LOCK = threading.Lock()
ACTIVE_CACHE_LOCK = threading.Lock()
ACTIVE_CACHE_IDS: dict[str, int] = {}
DIALOG_LOCK = threading.Lock()
RECOGNIZE_ONE_LOCK = threading.Lock()
EXPORT_JOB_KINDS = {"cut", "cut-one"}


class WebUIError(RuntimeError):
    pass


class JoinCompatibilityError(WebUIError):
    def __init__(self, detail: str):
        super().__init__(f"{detail}\n本次未合并，原文件未改动。请分开处理这些分卷。")


def set_low_spec_preview_mode(enabled: bool) -> None:
    global LOW_SPEC_PREVIEW_MODE
    LOW_SPEC_PREVIEW_MODE = enabled


class FileRegistry:
    def __init__(self) -> None:
        self._files: dict[str, Media] = {}
        self._sources: dict[str, str] = {}
        self._memberships: dict[str, tuple[str, ...]] = {}
        self._source_summaries: list[dict[str, Any]] = []
        self._registry_token = None
        self._lock = threading.Lock()

    @staticmethod
    def fingerprint(path: Media) -> str:
        if isinstance(path, VirtualMedia):
            return join_id([media_id(p, INPUT_DIR) for p in path.paths])
        return media_id(path, INPUT_DIR)

    @staticmethod
    def relative_display(path: Path, source_type: str) -> str:
        resolved = path.resolve()
        if source_type == "input":
            return resolved.relative_to(INPUT_DIR.resolve()).as_posix()
        return str(resolved)

    @staticmethod
    def registry_token() -> tuple:
        stamps = []
        for path in (CONFIG_PATH, EXTERNAL_SOURCES_PATH, joins_path(), profile_path()):
            try:
                stat = path.stat()
                stamps.append((path, stat.st_ino, stat.st_mtime_ns, stat.st_size))
            except FileNotFoundError:
                stamps.append((path, None))
        return INPUT_DIR, *stamps

    def refresh(self) -> list[dict[str, Any]]:
        token = self.registry_token()
        config = load_config(CONFIG_PATH)
        recursive = bool(config.get("recursive", False))
        # Legacy configs keep their fixed input source, including its profile bindings.
        auto_input = config.get("webui-auto-input", True)
        input_files = discover_originals(INPUT_DIR, recursive) if auto_input else []
        external_found, source_summaries = external_files_and_sources(recursive)
        all_source_summaries = ([input_source_summary(len(input_files))] if auto_input else []) + source_summaries
        found = [(path, "input", "input") for path in input_files]
        input_root = INPUT_DIR.resolve()
        for path, source_id in external_found:
            kind = "input" if path.is_relative_to(input_root) else "external"
            found.append((path, kind, source_id))
        files: dict[str, Media] = {}
        sources: dict[str, str] = {}
        result = []
        seen_paths: dict[str, list[str]] = {}
        for path, source_type, source_id in found:
            try:
                resolved = path.resolve()
                if source_type == "input" and not resolved.is_relative_to(INPUT_DIR.resolve()):
                    continue
                stat = resolved.stat()
                file_id = self.fingerprint(resolved)
            except OSError:
                continue
            path_key = os.path.normcase(str(resolved))
            if path_key in seen_paths:
                seen_paths[path_key].append(source_id)
                continue
            seen_paths[path_key] = [source_id]
            relative = self.relative_display(resolved, source_type)
            has_draft = draft_path(file_id).exists()
            # A virtual session may have prepared only the native media, not
            # this volume's individual waveform.
            has_preview = waveform_path(file_id).is_file() and preview_is_ready(file_id)
            files[file_id] = resolved
            sources[file_id] = source_type
            result.append(
                {
                    "id": file_id,
                    "name": resolved.name,
                    "sourceType": source_type,
                    "sourceId": source_id,
                    "sourceIds": seen_paths[path_key],
                    "relativePath": relative,
                    "displayPath": relative,
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                    "hasDraft": has_draft,
                    "hasPreview": has_preview,
                    "processingStatus": "draft" if has_draft else ("preview" if has_preview else "new"),
                }
            )
        joins = read_joins()
        if joins:
            streamer_profiles.assign(result, all_source_summaries, profile_data()["profiles"])
            native = {row["id"]: row for row in result}
            for item in joins:
                ids = item["fileIds"]
                if (not all(k in native for k in ids)
                        or len({native[k]["profileId"] for k in ids}) != 1):
                    continue
                key = item["id"]
                media = VirtualMedia(item["name"], tuple(ids), tuple(files[k] for k in ids),
                                     tuple(item["durations"]), CACHE_DIR / key / "parts.ffconcat")
                files[key] = media
                sources[key] = "virtual"
                draft = draft_path(key).exists()
                preview = waveform_path(key).is_file() and preview_is_ready(key)
                label = f"虚拟合并 · {len(ids)} 卷"
                result.append({
                    "id": key, "name": media.name, "sourceType": "virtual",
                    "sourceId": native[ids[0]]["sourceId"],
                    "sourceIds": list(dict.fromkeys(sid for k in ids for sid in native[k]["sourceIds"])),
                    "relativePath": media.name, "displayPath": label, "parts": media.timeline(),
                    "duration": media.duration, "size": sum(native[k]["size"] for k in ids),
                    "modified": item["created"], "hasDraft": draft, "hasPreview": preview,
                    "processingStatus": "draft" if draft else ("preview" if preview else "new"),
                })
        result.sort(key=lambda item: (0 if item["sourceType"] == "input" else 1, str(item["relativePath"]).lower()))
        with self._lock:
            self._files = files
            self._sources = sources
            self._memberships = {f["id"]: tuple(f["sourceIds"]) for f in result}
            self._source_summaries = all_source_summaries
            self._registry_token = token
        return result

    def get(self, file_id: str) -> Media:
        # Range requests and auto-saves revalidate the selected file without walking every disk.
        token = self.registry_token()
        with self._lock:
            path = self._files.get(file_id) if self._registry_token == token else None
        if path is None:
            self.refresh()
            with self._lock:
                path = self._files.get(file_id)
        try:
            if path is not None and (isinstance(path, VirtualMedia) or path.is_file()) and self.fingerprint(path) == file_id:
                return path
        except OSError:
            pass
        raise WebUIError("文件不存在或已变化，请刷新素材库。")

    def source_type(self, file_id: str) -> str:
        self.get(file_id)
        with self._lock:
            source_type = self._sources.get(file_id)
        if source_type is None:
            raise WebUIError("文件不存在，或者素材池已经发生变化。")
        return source_type

    def source_summaries(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(source) for source in self._source_summaries]

    def profile(self, file_id: str) -> dict:
        # Reuse source membership on edits and export previews, but reread the small preset file.
        self.get(file_id)
        with self._lock:
            item = {"sourceIds": self._memberships.get(file_id, ())}
            sources = [dict(s) for s in self._source_summaries]
        profiles = profile_data()["profiles"]
        streamer_profiles.assign([item], sources, profiles)
        return next((p for p in profiles if p["id"] == item["profileId"]), {})


class JobStore:
    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory
        self._jobs: dict[str, dict[str, Any]] = {}
        self._submission = threading.Lock()
        self._lock = threading.Lock()
        self._exit_pending = False
        self._writes = 0

    def _persist(self, job: dict[str, Any]) -> None:
        if self.directory:
            save_json(self.directory / (job["id"] + ".json"), job)

    def _load(self, job_id: str) -> dict[str, Any] | None:
        if not self.directory or not re.fullmatch("[0-9a-f]{32}", job_id):
            return None
        try:
            data = load_json(self.directory / (job_id + ".json"))
        except (ValueError, OSError):
            return None
        if not isinstance(data, dict) or data.get("id") != job_id or not all(
            key in data for key in ("kind", "status", "created")
        ):
            return None
        if data.get("status") in {"queued", "running"}:
            import psutil
            try:
                alive = psutil.Process(data["pid"]).create_time() <= data["created"] + 0.1
            except (psutil.NoSuchProcess, KeyError, ValueError, TypeError):
                alive = False
            except psutil.AccessDenied:
                alive = True
            if not alive:
                data.update(status="interrupted", message="进程已中断，可继续未完成的分析。")
        return data

    def set_exit_pending(self, pending: bool) -> None:
        with self._lock:
            self._exit_pending = pending

    def tray_activity(self) -> tuple[bool, int, list[dict[str, Any]]]:
        with self._lock:
            active = [dict(job) for job in self._jobs.values() if job["status"] in {"queued", "running"}]
            return self._exit_pending, self._writes, active

    @contextmanager
    def track_write(self) -> Iterator[None]:
        # Let existing requests finish. Media streams and polling must not hold up exit.
        with self._lock:
            if self._exit_pending and not any(job["status"] in {"queued", "running"} for job in self._jobs.values()):
                raise WebUIError("工作台正在退出。")
            self._writes += 1
        try:
            yield
        finally:
            with self._lock:
                self._writes -= 1

    def create(self, kind: str, worker: Callable[[str], dict[str, Any]], **metadata: Any) -> str:
        # Serialize job admission, including the CLI and a second preview process.
        with exclusive(self.directory / "submit.lock") if self.directory else self._submission:
            keys = set(metadata.get("fileIds") or [metadata.get("fileId")])
            for job in self.list():
                if job["status"] not in {"queued", "running"} or "finish" not in {kind, job["kind"]}:
                    continue
                busy = set(job.get("fileIds") or [job.get("fileId")])
                if keys & busy or any((keys.intersection(j["fileIds"]) and j["id"] in busy)
                                      or (busy.intersection(j["fileIds"]) and j["id"] in keys)
                                      for j in read_joins()):
                    raise WebUIError("录播或关联分卷正在处理中，请等待任务完成。")
            return self._create(kind, worker, **metadata)

    def _create(self, kind: str, worker: Callable[[str], dict[str, Any]], **metadata: Any) -> str:
        job_id = uuid.uuid4().hex
        now = time.time()
        with self._lock:
            if self._exit_pending:
                raise WebUIError("已设置任务完成后退出。如需继续处理，请先在托盘菜单中取消退出。")
            if kind in EXPORT_JOB_KINDS and any(
                job["kind"] in EXPORT_JOB_KINDS and job["status"] in {"queued", "running"}
                for job in self._jobs.values()
            ):
                raise WebUIError("已有导出任务正在运行，请等待完成后再试。")
            self._jobs[job_id] = {
                "id": job_id,
                "kind": kind,
                "status": "queued",
                "phase": "queued",
                "progress": 0,
                "message": "任务已加入队列",
                "created": now,
                "pid": os.getpid(),
                "updated": now,
                **metadata,
            }

            try:
                self._persist(self._jobs[job_id])
            except OSError:
                del self._jobs[job_id]
                raise

        def run() -> None:
            try:
                self.update(job_id, status="running")
                group = "analysis" if kind in {"analyze", "analyze-batch"} else "export" if kind in EXPORT_JOB_KINDS else None
                guard = exclusive(self.directory / (group + ".lock"), 0) if group and self.directory else nullcontext()
                with guard:
                    result = worker(job_id)
                failed = sum(item["status"] == "failed" for item in result.get("items", []))
                self.update(
                    job_id,
                    status="completed",
                    phase="completed",
                    progress=100,
                    message=f"部分失败：{failed} 个素材" if failed else "完成",
                    result=result,
                )
            except Exception as exc:
                logging.exception("%s job failed", kind)
                self.update(
                    job_id,
                    status="failed",
                    phase="failed",
                    message=str(exc),
                    error=str(exc),
                    traceback=traceback.format_exc(),
                )

        threading.Thread(target=run, name=f"webui-{kind}-{job_id[:8]}", daemon=True).start()
        return job_id

    def update(self, job_id: str, **values: Any) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job.update(values)
            job["updated"] = time.time()
            if ("status" in values or "items" in values or job["updated"] - job.get("savedAt", 0) > 0.65):
                job["savedAt"] = job["updated"]
                self._persist(job)

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id) or self._load(job_id)
            if job is None:
                raise WebUIError("找不到任务。")
            return dict(job)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            jobs = {key: dict(job) for key, job in self._jobs.items()}
            if self.directory:
                for path in self.directory.glob("*.json"):
                    if path.stem not in jobs and (job := self._load(path.stem)):
                        jobs[path.stem] = job
        return sorted(jobs.values(), key=lambda item: item.get("updated", 0), reverse=True)

    def find_active(self, kind: str, **metadata: Any) -> dict[str, Any] | None:
        with self._lock:
            for job in sorted(self._jobs.values(), key=lambda item: float(item.get("created", 0)), reverse=True):
                if job.get("kind") != kind or job.get("status") not in {"queued", "running"}:
                    continue
                if all(job.get(key) == value for key, value in metadata.items()):
                    return dict(job)
        return None

    def has_active(self, kinds: set[str]) -> bool:
        with self._lock:
            return any(job.get("kind") in kinds and job.get("status") in {"queued", "running"} for job in self._jobs.values())


FILES = FileRegistry()
JOBS = JobStore()
ANALYSIS_SUBMIT_LOCK = threading.Lock()


def draft_path(file_id: str) -> Path:
    return DRAFT_DIR / f"{file_id}.json"


def cache_path(file_id: str) -> Path:
    return CACHE_DIR / file_id


def preview_metadata_path(file_id: str) -> Path:
    return cache_path(file_id) / "preview.json"


def low_spec_preview_dir(file_id: str) -> Path:
    return cache_path(file_id) / LOW_SPEC_PREVIEW_PROFILE


def low_spec_preview_metadata_path(file_id: str) -> Path:
    return low_spec_preview_dir(file_id) / "preview.json"


def active_preview_metadata_path(file_id: str) -> Path:
    return low_spec_preview_metadata_path(file_id) if LOW_SPEC_PREVIEW_MODE else preview_metadata_path(file_id)


def waveform_path(file_id: str) -> Path:
    return cache_path(file_id) / "waveform.json"


def preview_is_ready(file_id: str, *, native_only: bool = False) -> bool:
    metadata_file = active_preview_metadata_path(file_id)
    if not metadata_file.exists():
        return False
    try:
        metadata = load_json(metadata_file)
    except (OSError, json.JSONDecodeError):
        return False
    if "partIds" in metadata:
        ids = metadata["partIds"]
        return (not native_only and valid_members(ids) and join_id(ids) == file_id
                and all(preview_is_ready(k, native_only=True) for k in ids))
    if LOW_SPEC_PREVIEW_MODE:
        expected = int(effective_low_spec_settings()["low-spec-preview-video-maxrate-kbps"])
        if int(metadata.get("videoMaxrateKbps", -1)) != expected:
            return False
        return (low_spec_preview_dir(file_id) / str(metadata.get("mediaFile", ""))).is_file()
    if metadata.get("direct"):
        return True
    return (cache_path(file_id) / str(metadata.get("mediaFile", ""))).is_file()


@contextmanager
def protect_cache(file_id: str):
    with ACTIVE_CACHE_LOCK:
        ACTIVE_CACHE_IDS[file_id] = ACTIVE_CACHE_IDS.get(file_id, 0) + 1
    try:
        yield
    finally:
        with ACTIVE_CACHE_LOCK:
            remaining = ACTIVE_CACHE_IDS[file_id] - 1
            if remaining:
                ACTIVE_CACHE_IDS[file_id] = remaining
            else:
                del ACTIVE_CACHE_IDS[file_id]


def active_cache_ids() -> set[str]:
    with ACTIVE_CACHE_LOCK:
        return set(ACTIVE_CACHE_IDS)


def cache_entry_usage(path: Path) -> tuple[int, float]:
    size = 0
    latest_mtime = path.stat().st_mtime
    for child in path.rglob("*"):
        if not child.is_file():
            continue
        stat = child.stat()
        size += stat.st_size
        latest_mtime = max(latest_mtime, stat.st_mtime)
    return size, latest_mtime


def touch_cache_entry(file_id: str) -> None:
    entry = cache_path(file_id)
    if entry.exists():
        os.utime(entry, None)


def cleanup_preview_cache(
    *,
    protected_ids: set[str] | None = None,
    max_age_seconds: int = CACHE_MAX_AGE_SECONDS,
    now: float | None = None,
) -> dict[str, int]:
    protected = active_cache_ids() | (protected_ids or set())
    if not CACHE_DIR.exists():
        return {"removedEntries": 0, "removedBytes": 0}

    with CACHE_CLEANUP_LOCK:
        entries = []
        for child in CACHE_DIR.iterdir():
            if not child.is_dir():
                continue
            try:
                size, latest_mtime = cache_entry_usage(child)
            except FileNotFoundError:
                continue
            entries.append({"path": child, "id": child.name, "size": size, "mtime": latest_mtime})

        removed_entries = 0
        removed_bytes = 0
        current_time = time.time() if now is None else now
        oldest_first = sorted(entries, key=lambda entry: float(entry["mtime"]))

        def remove_entry(entry: dict[str, Any]) -> None:
            nonlocal removed_entries, removed_bytes
            try:
                shutil.rmtree(Path(entry["path"]))
            except FileNotFoundError:
                return
            entry_size = int(entry["size"])
            removed_entries += 1
            removed_bytes += entry_size

        expired_before = current_time - max_age_seconds
        for entry in oldest_first:
            if str(entry["id"]) in protected:
                continue
            if float(entry["mtime"]) < expired_before:
                remove_entry(entry)

    if removed_entries:
        logging.info(
            "cleaned %d expired preview cache entries (%d bytes)",
            removed_entries,
            removed_bytes,
        )
    return {"removedEntries": removed_entries, "removedBytes": removed_bytes}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, value: Any) -> None:
    publish(path, json.dumps(value, ensure_ascii=False, indent=2))


def normalize_source_path(path: Path) -> Path:
    try:
        return path.expanduser().resolve()
    except OSError:
        return path.expanduser().absolute()


def external_source_id(source_type: str, path: Path) -> str:
    raw = f"{source_type}\0{os.path.normcase(str(normalize_source_path(path)))}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def make_external_source(path: Path, source_type: str | None = None, *, created: float | None = None) -> dict[str, Any]:
    resolved = normalize_source_path(path)
    if source_type not in {"directory", "file"}:
        source_type = "directory" if resolved.is_dir() else "file"
    return {
        "id": external_source_id(source_type, resolved),
        "type": source_type,
        "path": str(resolved),
        "created": float(created or time.time()),
    }


def source_identity(source: dict[str, Any]) -> tuple[str, str]:
    return str(source.get("type", "")), os.path.normcase(str(source.get("path", "")))


def compact_sibling_file_sources(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped_files: dict[str, list[dict[str, Any]]] = {}
    passthrough: list[dict[str, Any]] = []
    parent_paths: dict[str, Path] = {}

    for source in sources:
        if source.get("type") != "file":
            passthrough.append(source)
            continue
        path = normalize_source_path(Path(str(source.get("path", ""))))
        if not path.exists() or not path.is_file() or path.suffix.lower() not in DEFAULT_MEDIA_EXTENSIONS:
            passthrough.append(source)
            continue
        parent = path.parent
        parent_key = os.path.normcase(str(parent))
        parent_paths[parent_key] = parent
        grouped_files.setdefault(parent_key, []).append(source)

    result = list(passthrough)
    for parent_key, group in grouped_files.items():
        if len(group) < 2 or len(find_media_files(parent_paths[parent_key], recursive=True)) != len(group):
            result.extend(group)
            continue
        created_values = []
        for source in group:
            try:
                created_values.append(float(source.get("created") or time.time()))
            except (TypeError, ValueError):
                continue
        result.append(
            make_external_source(
                parent_paths[parent_key],
                "directory",
                created=min(created_values) if created_values else None,
            )
        )

    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for source in result:
        unique[source_identity(source)] = source
    return sorted(unique.values(), key=lambda item: (str(item["type"]), str(item["path"]).lower()))


def load_external_sources() -> list[dict[str, Any]]:
    if not EXTERNAL_SOURCES_PATH.exists():
        return []
    try:
        data = json.loads(EXTERNAL_SOURCES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logging.warning("ignoring invalid external source registry: %s", EXTERNAL_SOURCES_PATH)
        return []
    migrated = False
    if isinstance(data, dict) and isinstance(data.get("sources"), list):
        raw_items = data["sources"]
    else:
        raw_items = data.get("paths", data) if isinstance(data, dict) else data
        migrated = True
    if not isinstance(raw_items, list):
        return []
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in raw_items:
        path_value = item.get("path") if isinstance(item, dict) else item
        if not isinstance(path_value, str) or not path_value.strip():
            continue
        item_type = str(item.get("type", "")) if isinstance(item, dict) else ""
        source_type = item_type if item_type in {"directory", "file"} else ("directory" if Path(path_value).expanduser().is_dir() and not migrated else "file")
        source = make_external_source(Path(path_value), source_type, created=item.get("created") if isinstance(item, dict) else None)
        key = (source["type"], os.path.normcase(source["path"]))
        if key in seen:
            continue
        seen.add(key)
        result.append(source)
    # Only legacy packages expanded directories into file lists. Never expand explicit imports.
    compacted = compact_sibling_file_sources(result) if isinstance(data, dict) and data.get("version") == 2 else result
    if isinstance(data, dict) and data.get("version") == 2:
        migrated = True
    if [source_identity(item) for item in compacted] != [source_identity(item) for item in result]:
        result = compacted
        migrated = True
    if migrated:
        publish(EXTERNAL_SOURCES_PATH.with_suffix(".before-v3.json"), json.dumps(data, ensure_ascii=False, indent=2))
        save_external_sources(result)
    return result


def save_external_sources(sources: list[dict[str, Any]]) -> None:
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for source in sources:
        path_value = source.get("path")
        source_type = source.get("type")
        if not isinstance(path_value, str) or source_type not in {"directory", "file"}:
            continue
        normalized = make_external_source(Path(path_value), str(source_type), created=float(source.get("created") or time.time()))
        unique[(normalized["type"], os.path.normcase(normalized["path"]))] = normalized
    ordered = sorted(unique.values(), key=lambda item: (str(item["type"]), str(item["path"]).lower()))
    save_json(EXTERNAL_SOURCES_PATH, {"version": 3, "sources": ordered, "updated": time.time()})


def discover_originals(directory: Path, recursive: bool) -> list[Path]:
    root, recycle = directory.resolve(), RECYCLE_DIR.resolve()
    originals = []
    for path in find_media_files(directory, recursive=recursive):
        resolved = path.resolve()
        if not path.is_symlink() and resolved.is_relative_to(root) and not resolved.is_relative_to(recycle):
            originals.append(resolved)
    return originals


def scan_external_source(source: dict[str, Any], *, recursive: bool) -> tuple[list[Path], dict[str, Any]]:
    source_type = str(source.get("type", "file"))
    path = normalize_source_path(Path(str(source.get("path", ""))))
    summary = {
        "id": str(source.get("id") or external_source_id(source_type, path)),
        "type": source_type,
        "sourceType": "external",
        "path": str(path),
        "displayPath": str(path),
        "status": "ok",
        "mediaCount": 0,
        "removable": True,
    }
    if source_type == "directory":
        if not path.exists() or not path.is_dir():
            summary["status"] = "missing"
            return [], summary
        files = discover_originals(path, recursive)
        summary["mediaCount"] = len(files)
        return files, summary
    if not path.exists() or not path.is_file() or path.is_relative_to(RECYCLE_DIR.resolve()):
        summary["status"] = "missing"
        return [], summary
    if path.suffix.lower() not in DEFAULT_MEDIA_EXTENSIONS:
        summary["status"] = "unsupported"
        return [], summary
    summary["mediaCount"] = 1
    return [path.resolve()], summary


def input_source_summary(media_count: int) -> dict[str, Any]:
    path = normalize_source_path(INPUT_DIR)
    return {
        "id": "input",
        "type": "directory",
        "sourceType": "input",
        "path": str(path),
        "displayPath": "input",
        "status": "ok" if path.exists() and path.is_dir() else "missing",
        "mediaCount": media_count,
        "removable": False,
    }


def external_files_and_sources(recursive: bool) -> tuple[list[tuple[Path, str]], list[dict[str, Any]]]:
    files: list[tuple[Path, str]] = []
    summaries: list[dict[str, Any]] = []
    for source in load_external_sources():
        source_files, summary = scan_external_source(source, recursive=recursive)
        summaries.append(summary)
        files.extend((path, str(summary["id"])) for path in source_files)
    return files, summaries


def split_user_paths(raw: Any) -> list[str]:
    if isinstance(raw, list):
        candidates = raw
    else:
        candidates = re.split(r"[\r\n]+", str(raw or ""))
    return [str(item).strip().strip('"').strip("'") for item in candidates if str(item).strip()]


def source_from_user_path(path: Path) -> dict[str, Any]:
    resolved = normalize_source_path(path)
    if resolved.exists() and resolved.is_file():
        if resolved.suffix.lower() not in DEFAULT_MEDIA_EXTENSIONS:
            raise WebUIError(f"不是支持的媒体文件：{resolved}")
        return make_external_source(resolved, "file")
    if resolved.exists() and resolved.is_dir():
        return make_external_source(resolved, "directory")
    source_type = "file" if resolved.suffix.lower() in DEFAULT_MEDIA_EXTENSIONS else "directory"
    return make_external_source(resolved, source_type)


def register_external_sources(raw_paths: Any) -> dict[str, Any]:
    with exclusive(EXTERNAL_SOURCES_PATH.with_suffix(".lock")):
        return _register_sources(raw_paths)


def _register_sources(raw_paths: Any) -> dict[str, Any]:
    current = load_external_sources()
    current_keys = {(str(source["type"]), os.path.normcase(str(source["path"]))) for source in current}
    added: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []
    sources_to_save = list(current)

    for raw_path in split_user_paths(raw_paths):
        try:
            source = source_from_user_path(Path(raw_path).expanduser())
        except WebUIError as exc:
            errors.append(str(exc))
            continue
        key = (str(source["type"]), os.path.normcase(str(source["path"])))
        if key in current_keys:
            skipped.append(str(source["path"]))
            continue
        current_keys.add(key)
        sources_to_save.append(source)
        added.append(str(source["path"]))

    if added:
        save_external_sources(sources_to_save)
    return {"added": added, "skipped": skipped, "errors": errors, **files_payload()}


def remove_external_source(source_id: str) -> dict[str, Any]:
    with exclusive(EXTERNAL_SOURCES_PATH.with_suffix(".lock")):
        return _remove_source(source_id)


def _remove_source(source_id: str) -> dict[str, Any]:
    sources = load_external_sources()
    remaining = [source for source in sources if str(source.get("id")) != source_id]
    removed = len(remaining) != len(sources)
    if not removed:
        raise WebUIError("找不到这个外部来源。")
    profiles = profile_data()["profiles"]
    if any(source_id in p["sourceIds"] for p in profiles):
        for profile in profiles:
            if source_id in profile["sourceIds"]:
                profile["sourceIds"].remove(source_id)
        streamer_profiles.write(profile_path(), profiles)
    save_external_sources(remaining)
    return {"removed": source_id, **files_payload()}


def profile_path() -> Path:
    return EXTERNAL_SOURCES_PATH.with_name("webui-profiles.json")


def joins_path() -> Path:
    return EXTERNAL_SOURCES_PATH.with_name("webui-joins.json")


def reviewed_path() -> Path:
    return EXTERNAL_SOURCES_PATH.with_name("webui-reviewed.json")


def finish_plan(key: str) -> dict:
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{24}", key):
        raise WebUIError("请从素材库选择录播。")
    available = {row["id"] for row in FILES.refresh()}
    source = FILES.get(key)
    virtual = isinstance(source, VirtualMedia)
    ids = list(source.ids) if virtual else [key]
    paths = source.paths if virtual else (source,)
    volumes = []
    for file_id, path in zip(ids, paths):
        stamp = review_finish.identity(path)
        if (path.suffix.lower() not in DEFAULT_MEDIA_EXTENSIONS or FILES.get(file_id) != path
                or path.is_relative_to(RECYCLE_DIR.resolve()) or path.is_relative_to(CACHE_DIR.resolve())):
            raise WebUIError("只支持素材库中的原始录播。")
        volumes.append({"id": file_id, "path": str(path), "size": stamp[2], "identity": stamp})
    marks = review_finish.marked(reviewed_path())
    shared = [j for j in read_joins() if j["id"] != key and set(j["fileIds"]).intersection(ids)]
    return {"fileId": key, "name": source.name, "virtual": virtual, "volumes": volumes,
            "marked": key in marks, "shared": [j["name"] for j in shared],
            "covered": [j["name"] for j in shared if not virtual and j["id"] in marks
                        and j["id"] in available],
            "recycle": str(RECYCLE_DIR), "size": sum(v["size"] for v in volumes)}


def finish_preview(payload: dict) -> dict:
    if set(payload) != {"fileId"}:
        raise WebUIError("仅接受一个素材编号。")
    plan = finish_plan(payload["fileId"])
    volumes = [{k: v for k, v in row.items() if k != "identity"} for row in plan["volumes"]]
    return {**plan, "volumes": volumes, "revision": review_finish.signature(plan)}


def checked_finish_plan(key: str, revision: str) -> dict:
    plan = finish_plan(key)
    if revision != review_finish.signature(plan):
        raise WebUIError("原片、引用关系或审阅状态已变化，请重新核对。")
    return plan


def finish_worker(job_id: str, key: str, revision: str, action: str) -> dict:
    plan = checked_finish_plan(key, revision)
    volumes = plan["volumes"]
    sizes = [v["size"] for v in volumes]
    action_name = "回收" if action == "recycle" else "删除"
    if plan["shared"] or action not in {"recycle", "delete"}:
        raise WebUIError("存在共享分卷或操作无效，未处理原片。")

    def progress(index, copied):
        done = sum(sizes[:index-1]) + copied
        JOBS.update(job_id, phase="finish", progress=int(95 * done / max(1, plan["size"])),
                    message=f"正在{action_name}原片 {index}/{len(volumes)}")

    @contextmanager
    def commit():
        # Long cross-drive copies must not lock unrelated workspaces. Validate again under the lock.
        with exclusive(EXTERNAL_SOURCES_PATH.with_suffix(".lock")):
            checked_finish_plan(key, revision)
            yield
            try:
                if plan["virtual"]:
                    save_json(joins_path(), {"version": 1, "items": [j for j in read_joins() if j["id"] != key]})
                # Unregister exact file sources only. Never remove their parent folders or other recordings.
                paths = {Path(row["path"]) for row in volumes}
                sources = load_external_sources()
                removed = {s["id"] for s in sources if s["type"] == "file" and Path(s["path"]) in paths}
                if removed:
                    profiles = profile_data()["profiles"]
                    if any(removed.intersection(p["sourceIds"]) for p in profiles):
                        for profile in profiles:
                            profile["sourceIds"] = [sid for sid in profile["sourceIds"] if sid not in removed]
                        streamer_profiles.write(profile_path(), profiles)
                    save_external_sources([s for s in sources if s["id"] not in removed])
                review_finish.set_mark(reviewed_path(), key, False)
            except (OSError, RuntimeError, ValueError):
                logging.exception("Originals already handled, could not update library")
                result["warning"] = "原片已处理，但素材库登记更新失败，请刷新后检查来源与整场。"

    result = {"fileId": key, "action": action, "count": len(volumes), "size": plan["size"]}
    folder = review_finish.dispose(plan, RECYCLE_DIR if action == "recycle" else None, progress, commit)
    if folder:
        result["folder"] = str(folder)
    return result


def finish_review(payload: dict) -> dict:
    key, action = payload.get("fileId"), payload.get("action")
    revision = payload.get("revision")
    if (set(payload) - {"fileId", "action", "revision", "confirmation"} or
            action not in ("mark", "reopen", "recycle", "delete") or not isinstance(revision, str)):
        raise WebUIError("请选择完成审阅方式并核对原片。")
    with exclusive(EXTERNAL_SOURCES_PATH.with_suffix(".lock")):
        plan = checked_finish_plan(key, revision)
        if action in {"mark", "reopen"}:
            if plan["covered"] and not plan["marked"]:
                raise WebUIError("此卷随整场标记，请在对应整场中恢复待审阅。")
            review_finish.set_mark(reviewed_path(), key, action == "mark")
            return {"reviewed": action == "mark"}
        if plan["shared"]:
            raise WebUIError("原片仍被以下虚拟整场引用，请先解除相关合并：" + "、".join(plan["shared"]))
        if payload.get("confirmation") != ("永久删除" if action == "delete" else "移至回收目录"):
            raise WebUIError("尚未确认原片处理，未执行操作。")
        keys = list(dict.fromkeys([key, *(v["id"] for v in plan["volumes"])]))
        job_id = JOBS.create("finish", lambda job: finish_worker(job, key, revision, action),
                             fileId=key, fileIds=keys, recycled=action == "recycle",
                             title=f"{'回收' if action == 'recycle' else '删除'}原片：{plan['name']}")
        return {"jobId": job_id}


def read_joins() -> list[dict]:
    if not joins_path().is_file():
        return []
    try:
        data = load_json(joins_path())
        if data["version"] != 1 or not isinstance(data["items"], list):
            raise ValueError
        for item in data["items"]:
            ids, durations = item["fileIds"], item["durations"]
            if (not valid_members(ids) or join_id(ids) != item["id"]
                    or not isinstance(item["name"], str) or not isinstance(durations, list)
                    or len(ids) != len(durations) or type(item["created"]) not in (int, float)
                    or not all(type(d) in (int, float) and math.isfinite(d) and d > 0 for d in durations)):
                raise ValueError
        return data["items"]
    except (ValueError, KeyError, OSError, TypeError, OverflowError) as exc:
        raise WebUIError("无法读取虚拟合并记录，请检查 data/webui-joins.json。") from exc


def volume_duration(path: Path, probe: dict) -> float:
    # Some recorders round FLV duration to whole seconds. A short tail probe
    # prevents overlap (and backward DTS) at every subsequent volume boundary.
    duration = probe["duration"]
    if probe["format"] != "flv":
        return duration
    result = run_process([
        "ffprobe", "-v", "error", "-read_intervals", f"{max(0, duration - 4):.6f}%+#4096",
        "-show_entries", "packet=pts_time,duration_time:format=start_time", "-of", "json", str(path)
    ], capture=True)
    data = json.loads(result.stdout)
    packets = data.get("packets", [])
    start = float(data.get("format", {}).get("start_time", 0))
    end = max((float(p["pts_time"]) + float(p.get("duration_time", 0))
               for p in packets if "pts_time" in p), default=0) - start
    if len(packets) >= 4096 or not end > 0 or abs(end - duration) > 5:
        raise WebUIError(f"无法确定分卷结尾，请先检查录播是否完整：{path.name}")
    return round(end, 6)


def describe_layout_difference(first: list, other: list) -> tuple[str, str, str]:
    """Describe the first mismatch without changing the strict join criteria."""
    if len(first) != len(other):
        return "轨道数量不同", f"{len(first)} 条轨道", f"{len(other)} 条轨道"
    kinds = {"video": "视频", "audio": "音频", "subtitle": "字幕", "data": "数据", "attachment": "附件"}

    def tracks(layout):
        return [kinds.get(s.get("codec_type"), s.get("codec_type") or "未知") for s in layout]

    left, right = tracks(first), tracks(other)
    if left != right:
        reason = "轨道顺序不同，按顺序拼接可能读错音轨" if sorted(left) == sorted(right) else "轨道类型不同"
        return reason, "、".join(left), "、".join(right)
    labels = {"codec_name": "编码", "sample_rate": "采样率", "channels": "声道数",
              "pix_fmt": "像素格式", "time_base": "时间基", "index": "轨道编号"}
    for kind, a, b in zip(left, first, other):
        if (a.get("width"), a.get("height")) != (b.get("width"), b.get("height")):
            return ("视频分辨率不同", f"{a.get('width', '?')}×{a.get('height', '?')}",
                    f"{b.get('width', '?')}×{b.get('height', '?')}")
        for field, label in labels.items():
            if a.get(field) != b.get(field):
                unit = " Hz" if field == "sample_rate" else ""
                return f"{kind}{label}不同", f"{a.get(field, '未知')}{unit}", f"{b.get(field, '未知')}{unit}"
    return "轨道参数不同", "参考分卷", "与参考分卷不一致"


def check_join_volumes(parts: list[Path]) -> list[dict]:
    probes = []
    for index, path in enumerate(parts, 1):
        volume = f"第 {index} 卷「{path.name}」"
        try:
            probe = probe_media(path)
        except (subprocess.CalledProcessError, ValueError) as exc:
            raise JoinCompatibilityError(f"{volume} 无法读取，请检查录播是否完整。") from exc
        if not probe["audioCodec"]:
            raise JoinCompatibilityError(f"{volume} 没有可用的音轨。")
        if not math.isfinite(probe["duration"]) or probe["duration"] <= 0:
            raise JoinCompatibilityError(f"{volume} 无法确定有效时长。")
        if probes and probe["layout"] != probes[0]["layout"]:
            reason, left, right = describe_layout_difference(probes[0]["layout"], probe["layout"])
            raise JoinCompatibilityError(
                f"分卷音视频参数不一致：{reason}。\n"
                f"第 1 卷「{parts[0].name}」：{left}\n{volume}：{right}"
            )
        probes.append(probe)
    return probes


def create_join(payload: dict) -> dict:
    if not isinstance(payload, dict) or set(payload) - {"fileIds", "name"}:
        raise WebUIError("虚拟合并只接受素材编号和整场名称。")
    ids = payload.get("fileIds")
    title = payload.get("name", "")
    if not valid_members(ids):
        raise WebUIError("请选择 2 至 100 份不同的原始分卷。")
    if not isinstance(title, str) or not title.isprintable() or len(title) > 90:
        raise WebUIError("整场名称最多 90 个字符。")
    key = join_id(ids)
    parts = [FILES.get(k) for k in ids]
    if any(isinstance(p, VirtualMedia) for p in parts):
        raise WebUIError("虚拟素材不能再次合并，请选择原始分卷。")
    probes = check_join_volumes(parts)
    title = title.strip()
    if title.lower().endswith(parts[0].suffix.lower()):
        title = title[:-len(parts[0].suffix)]
    title = safe_stem(title or (parts[0].stem[:80] + "_整场"))
    if (Path(title).is_reserved() or any(p.stem.casefold() == title.casefold() for p in parts)):
        raise WebUIError("请为整场选择一个与分卷不同的有效名称。")
    durations = []
    for index, (path, info) in enumerate(zip(parts, probes), 1):
        try:
            durations.append(volume_duration(path, info))
        except (subprocess.CalledProcessError, ValueError, WebUIError) as exc:
            raise JoinCompatibilityError(f"第 {index} 卷「{path.name}」无法确定结尾，请检查录播是否完整。") from exc
    item = {"id": key, "fileIds": ids, "durations": durations,
            "name": title + parts[0].suffix, "created": time.time()}
    with exclusive(EXTERNAL_SOURCES_PATH.with_suffix(".lock")):
        items = read_joins()
        if any(row["id"] == key for row in items):
            raise WebUIError("相同分卷和顺序的整场已存在，请直接打开。")
        if any(FILES.get(k) != part for k, part in zip(ids, parts)):
            raise WebUIError("分卷已变化，请刷新素材库。")
        if len({file_profile(k).get("id", "") for k in ids}) != 1:
            raise WebUIError("只能合并同一个工作区的分卷。")
        save_json(joins_path(), {"version": 1, "items": [*items, item]})
    return {**files_payload(), "joinedId": key}


def remove_join(key: str) -> dict:
    with exclusive(EXTERNAL_SOURCES_PATH.with_suffix(".lock")):
        items = read_joins()
        if not any(row["id"] == key for row in items):
            raise WebUIError("整场已不存在，请刷新素材库。")
        if any(j["status"] in {"queued", "running"} and
               (j.get("fileId") == key or key in (j.get("fileIds") or [])) for j in JOBS.list()):
            raise WebUIError("整场正在处理中，请等待任务完成后再解除合并。")
        save_json(joins_path(), {"version": 1, "items": [row for row in items if row["id"] != key]})
    return files_payload()


def skin_dir() -> Path:
    return EXTERNAL_SOURCES_PATH.with_name("webui-skins")


def read_skins() -> dict:
    try:
        return skins.read(skin_dir())
    except (OSError, ValueError) as exc:
        raise WebUIError("皮肤配置读取失败，请检查 data/webui-skins/skins.json。") from exc


def save_skin(payload: dict) -> dict:
    target = payload.get("scope")
    if "skin" not in payload or not isinstance(target, str):
        raise WebUIError("请选择要设置的工作区和皮肤。")
    with exclusive(EXTERNAL_SOURCES_PATH.with_suffix(".lock")):
        if target != "global" and not any(p["id"] == target for p in profile_data()["profiles"]):
            raise WebUIError("工作区已不存在，请刷新素材库。")
        try:
            return skins.save(skin_dir(), target, payload.get("revision"), payload["skin"],
                              payload.get("upload"), payload.get("cursorUpload"))
        except ValueError as exc:
            raise WebUIError(str(exc)) from exc


def profile_data() -> dict:
    try:
        return streamer_profiles.read(profile_path())
    except (ValueError, OSError, TypeError) as exc:
        raise WebUIError("无法读取主播工作区，请检查 data/webui-profiles.json。") from exc


def update_profile(payload: dict, *, remove: bool = False) -> dict:
    value = payload.get("profile")
    if not remove:
        if not isinstance(value, dict) or not isinstance(value.get("settings", {}), dict):
            raise WebUIError("主播设置格式不正确。")
        fields = value.get("settings", {})
        if set(fields) - ANALYSIS_DEFAULTS.keys():
            raise WebUIError("包含不支持的分段参数。")
        value = {**value, "settings": validate_settings(fields, partial=True)}
        if "allowRecognition" in value and not isinstance(value["allowRecognition"], bool):
            raise WebUIError("联网识歌必须使用开关。")
        if "concurrency" in value:
            value["concurrency"] = validate_webui_settings(
                {"music-recognition-concurrency": value["concurrency"]}, partial=True)["music-recognition-concurrency"]
        if "outdir" in value:
            if not isinstance(value["outdir"], str) or "\0" in value["outdir"]:
                raise WebUIError("导出目录无效。")
            value["outdir"] = validate_webui_settings({"outdir": value["outdir"]}, partial=True)["outdir"]
        if "exportFormats" in value:
            value["exportFormats"] = validate_export_formats(value["exportFormats"])
        if "filenameFields" in value:
            value["filenameFields"] = validate_filename_fields(value["filenameFields"])
    key = payload.get("id", "")
    if not isinstance(key, str):
        raise WebUIError("工作区编号无效。")
    with exclusive(EXTERNAL_SOURCES_PATH.with_suffix(".lock")):
        allowed = {s["id"] for s in load_external_sources()}
        if load_config(CONFIG_PATH).get("webui-auto-input", True):
            allowed.add("input")
        try:
            streamer_profiles.update(profile_path(), payload.get("revision"), key,
                                     None if remove else value, allowed)
        except ValueError as exc:
            raise WebUIError(str(exc)) from exc
        if remove:
            try:
                skins.save(skin_dir(), key, read_skins()["revision"], None)
            except (WebUIError, OSError, ValueError):
                logging.warning("Could not detach unused workspace skin: %s", key)
    return files_payload()


def library_files() -> dict:
    files = FILES.refresh()
    sources = FILES.source_summaries()
    data = profile_data()
    streamer_profiles.assign(files, sources, data["profiles"])
    return {"files": files, "sources": sources, "profiles": data["profiles"], "profileRevision": data["revision"]}


def file_profile(file_id: str) -> dict:
    return FILES.profile(file_id)


def export_preferences(file_id: str, requested: dict | None) -> dict:
    if requested and "outdir" in requested:
        settings = effective_webui_settings(requested)
    else:
        profile = file_profile(file_id)
        settings = effective_webui_settings({**(requested or {}), **({"outdir": profile["outdir"]} if "outdir" in profile else {})})
    if not settings["outdir"]:
        raise WebUIError("请先选择导出目录。")
    return settings


def files_payload() -> dict[str, Any]:
    library = library_files()
    files = library["files"]
    available = {row["id"] for row in files}
    library["joins"] = [{**item, "offline": item["id"] not in available} for item in read_joins()]
    reviewed = review_finish.marked(reviewed_path())
    covered = {k for join in library["joins"] if join["id"] in reviewed and not join["offline"]
               for k in join["fileIds"]}
    for item in files:
        item["reviewed"] = item["id"] in reviewed or item["id"] in covered
        if not item["hasDraft"]:
            continue
        try:
            draft = load_json(draft_path(item["id"]))
            item["revision"] = str(draft.get("revision") or draft.get("updated", "legacy"))
            rows = draft["segments"]
            item["segmentCount"] = len(rows)
            item["pending"] = sum(1 for row in rows if (review := row.get("review"))
                                  and review.get("flags") and not review.get("confirmed"))
        except (ValueError, KeyError, AttributeError, TypeError, OSError):
            item["draftError"] = True
    return library


def browse_for_directory(title: str, initial_dir: Path | None = None) -> Path | None:
    with DIALOG_LOCK:
        try:
            import tkinter as tk
            from tkinter import filedialog
        except Exception as exc:
            raise WebUIError(f"无法打开 Windows 文件夹选择窗口：{exc}") from exc
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            selected = filedialog.askdirectory(
                title=title,
                initialdir=str(initial_dir if initial_dir and initial_dir.exists() else ROOT),
                mustexist=False,
                parent=root,
            )
        finally:
            root.destroy()
        return normalize_source_path(Path(selected)) if selected else None


def browse_and_register_source_folder() -> dict[str, Any]:
    selected = browse_for_directory("选择素材文件夹", INPUT_DIR)
    if selected is None:
        return {"cancelled": True, **files_payload()}
    result = register_external_sources([str(selected)])
    result["cancelled"] = False
    result["selectedPath"] = str(selected)
    return result


def config_value_for_path(path: Path) -> str:
    resolved = normalize_source_path(path)
    try:
        return resolved.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def browse_output_directory(initial: str | None = None) -> dict[str, Any]:
    current = initial or effective_webui_settings()["outdir"]
    selected = browse_for_directory("选择导出目录", resolve_project_path(current) if current else OUTPUT_DIR)
    if selected is None:
        return {"cancelled": True, "outdir": effective_webui_settings()["outdir"]}
    return {"cancelled": False, "outdir": config_value_for_path(selected), "selectedPath": str(normalize_source_path(selected))}


def validate_settings(raw: dict[str, Any] | None, *, partial: bool = False) -> dict[str, Any]:
    if raw is not None and not isinstance(raw, dict):
        raise WebUIError("分段参数格式不正确。")
    raw = raw or {}
    return validate_setting_group(raw, CONFIG_FIELDS, CONFIG_DEFAULTS, partial=partial)


def draft_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    # Old draft provenance is metadata only, never an inference selector.
    settings = validate_settings(raw)
    mode = (raw or {}).get("segmentation-mode")
    if mode in ("ina", "ina-ced", "ina-ced-v2"):
        settings["segmentation-mode"] = mode
    return settings


def validate_low_spec_settings(raw: dict[str, Any] | None, *, partial: bool = False) -> dict[str, int | float]:
    return validate_setting_group(raw, LOW_SPEC_CONFIG_FIELDS, LOW_SPEC_CONFIG_DEFAULTS, partial=partial)


def validate_webui_settings(raw: dict[str, Any] | None, *, partial: bool = False) -> dict[str, Any]:
    raw = raw or {}
    result: dict[str, Any] = {}
    if not partial or "outdir" in raw:
        outdir = raw.get("outdir", WEBUI_CONFIG_DEFAULTS["outdir"])
        if not isinstance(outdir, str) or (partial and not outdir.strip()):
            raise WebUIError("导出文件夹不能为空。")
        outdir = outdir.strip()
        if len(outdir) > 500:
            raise WebUIError("导出文件夹路径过长。")
        if outdir:
            output_path = resolve_project_path(outdir)
            if output_path.exists() and not output_path.is_dir():
                raise WebUIError("导出文件夹不能是已有文件。")
        result["outdir"] = outdir
    if not partial or "music-recognition-enabled" in raw:
        result["music-recognition-enabled"] = bool(raw.get("music-recognition-enabled", WEBUI_CONFIG_DEFAULTS["music-recognition-enabled"]))
    if not partial or "music-recognition-concurrency" in raw:
        try:
            concurrency = int(raw.get("music-recognition-concurrency", WEBUI_CONFIG_DEFAULTS["music-recognition-concurrency"]))
        except (TypeError, ValueError) as exc:
            raise WebUIError("歌曲识别并发数不是有效数字。") from exc
        raw_count = raw.get("music-recognition-concurrency", concurrency)
        if isinstance(raw_count, bool) or isinstance(raw_count, float) and raw_count != concurrency:
            raise WebUIError("歌曲识别并发数必须是整数。")
        if concurrency < 1 or concurrency > 8:
            raise WebUIError("歌曲识别并发数必须在 1 到 8 之间。")
        result["music-recognition-concurrency"] = concurrency
    if not partial or "webui-undo-history-limit" in raw:
        value = raw.get("webui-undo-history-limit", WEBUI_CONFIG_DEFAULTS["webui-undo-history-limit"])
        if isinstance(value, bool):
            raise WebUIError("撤回历史步数不是有效整数。")
        try:
            numeric_value = float(value)
        except (TypeError, ValueError) as exc:
            raise WebUIError("撤回历史步数不是有效整数。") from exc
        if not math.isfinite(numeric_value) or not numeric_value.is_integer():
            raise WebUIError("撤回历史步数不是有效整数。")
        history_limit = int(numeric_value)
        if history_limit < 1 or history_limit > 200:
            raise WebUIError("撤回历史步数必须在 1 到 200 之间。")
        result["webui-undo-history-limit"] = history_limit
    return result


def validate_setting_group(
    raw: dict[str, Any] | None,
    fields: dict[str, tuple[type, float, float]],
    defaults: dict[str, int | float],
    *,
    partial: bool = False,
) -> dict[str, int | float]:
    raw = raw or {}
    result: dict[str, int | float] = {}
    for key, default in defaults.items():
        if key not in raw:
            if not partial:
                result[key] = default
            continue
        value = raw[key]
        value_type, minimum, maximum = fields[key]
        if isinstance(value, bool):
            raise WebUIError(f"{key} 不是有效数字。")
        try:
            converted = value_type(value)
        except (TypeError, ValueError) as exc:
            raise WebUIError(f"{key} 不是有效数字。") from exc
        if value_type is int and isinstance(value, float) and converted != value:
            raise WebUIError(f"{key} 必须是整数。")
        if not minimum <= converted <= maximum:
            raise WebUIError(f"{key} 必须在 {minimum:g} 到 {maximum:g} 之间。")
        result[key] = converted
    return result


def effective_settings() -> dict[str, Any]:
    config = load_config(CONFIG_PATH)
    return validate_settings({key: config.get(key, default) for key, default in CONFIG_DEFAULTS.items()})


def effective_low_spec_settings() -> dict[str, int | float]:
    config = load_config(CONFIG_PATH)
    return validate_low_spec_settings({key: config.get(key, default) for key, default in LOW_SPEC_CONFIG_DEFAULTS.items()})


def effective_webui_settings(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    config = load_config(CONFIG_PATH)
    values = {key: config.get(key, default) for key, default in WEBUI_CONFIG_DEFAULTS.items()}
    values.update(overrides or {})
    return validate_webui_settings(values)


def analysis_preferences(payload: dict) -> dict:
    prefs = effective_webui_settings(payload.get("webuiSettings"))
    prefs["music-recognition-enabled"] = prefs["music-recognition-enabled"] and payload.get("allowNetwork") is True
    return prefs


def save_settings(raw: dict[str, Any]) -> dict[str, Any]:
    values = validate_settings(raw)
    persist_setting_values(values)
    return values


def save_low_spec_settings(raw: dict[str, Any]) -> dict[str, int | float]:
    values = validate_low_spec_settings(raw)
    persist_setting_values(values)
    return values


def save_webui_settings(raw: dict[str, Any]) -> dict[str, Any]:
    values = validate_webui_settings(raw)
    persist_setting_values(values)
    return values


def resolve_project_path(value: str | Path) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def effective_output_dir(overrides: dict[str, Any] | None = None) -> Path:
    outdir = effective_webui_settings(overrides)["outdir"]
    if not outdir:
        raise WebUIError("请先选择导出目录。")
    return resolve_project_path(outdir)


def persist_setting_values(values: dict[str, Any]) -> None:
    with exclusive(CONFIG_PATH.with_suffix(".lock")):
        text = CONFIG_PATH.read_text(encoding="utf-8") if CONFIG_PATH.exists() else ""
        original = yaml.safe_load(text) or {}
        for key, value in values.items():
            # JSON scalars are valid YAML. Never interpolate Windows paths in a regex replacement.
            rendered = json.dumps(value, ensure_ascii=False)
            pattern = re.compile(rf"(?m)^{re.escape(key)}[ \t]*:.*$")
            line = f"{key}: {rendered}"
            if pattern.search(text):
                text = pattern.sub(lambda _: line, text)
            else:
                text += f"\n{line}\n"
        if yaml.safe_load(text) != {**original, **values}:
            raise WebUIError("写入后配置校验失败，已保留原配置。")
        if CONFIG_PATH.exists():
            publish(CONFIG_PATH.with_suffix(".previous.yaml"), CONFIG_PATH.read_text(encoding="utf-8"))
        publish(CONFIG_PATH, text)


def save_configuration(payload: dict[str, Any], *, persist: bool = True) -> dict[str, Any]:
    settings = validate_settings({**effective_settings(), **payload.get("settings", {})})
    low = validate_low_spec_settings({**effective_low_spec_settings(), **payload.get("lowSpecSettings", {})})
    ui = effective_webui_settings(payload.get("webuiSettings"))
    if persist:
        persist_setting_values({**settings, **low, **ui})
    return {"settings": settings, "lowSpecSettings": low, "webuiSettings": ui}


def run_process(cmd: list[str], *, capture: bool = False) -> subprocess.CompletedProcess[bytes]:
    logging.info("running: %s", " ".join(cmd))
    return subprocess.run(
        cmd,
        creationflags=CHILD_CREATION_FLAGS,
        check=True,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )


def probe_media(source: Path) -> dict[str, Any]:
    result = run_process(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,format_name:stream=index,codec_type,codec_name,width,height,pix_fmt,channels,sample_rate,time_base",
            "-of",
            "json",
            str(source),
        ],
        capture=True,
    )
    data = json.loads(result.stdout.decode("utf-8", errors="replace"))
    streams = data.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration") or media_duration_seconds(source))
    return {
        "duration": duration,
        "format": data.get("format", {}).get("format_name", ""),
        "layout": streams,
        "videoCodec": video.get("codec_name") if video else None,
        "audioCodec": audio.get("codec_name") if audio else None,
        "kind": "video" if video else "audio",
    }


def browser_direct_playable(source: Path, probe: dict[str, Any]) -> bool:
    suffix = source.suffix.lower()
    if probe["kind"] == "audio":
        return suffix in {".mp3", ".m4a", ".wav", ".ogg", ".aac"}
    return (
        suffix in {".mp4", ".m4v"}
        and probe["videoCodec"] in {"h264", "av1", "vp9"}
        and probe["audioCodec"] in {None, "aac", "mp3", "opus"}
    )


def write_preview_metadata(file_id: str, source: Path, probe: dict[str, Any], media_path: Path) -> dict[str, Any]:
    metadata = {
        **probe,
        "sourceName": source.name,
        "mediaFile": media_path.name if media_path.parent == cache_path(file_id) else None,
        "direct": media_path == source,
    }
    save_json(preview_metadata_path(file_id), metadata)
    return metadata


def write_low_spec_preview_metadata(
    file_id: str,
    source: Path,
    probe: dict[str, Any],
    media_path: Path,
    *,
    maxrate: int,
    audio_mode: str,
    encoder: str,
) -> dict[str, Any]:
    metadata = {
        **probe,
        "sourceName": source.name,
        "profile": LOW_SPEC_PREVIEW_PROFILE,
        "mediaFile": media_path.name,
        "direct": False,
        "videoMaxrateKbps": maxrate,
        "audioMode": audio_mode,
        "videoEncoder": encoder,
    }
    save_json(low_spec_preview_metadata_path(file_id), metadata)
    return metadata


def prepare_preview(
    file_id: str,
    source: Media,
    progress: Callable[[float, str], None] | None = None,
) -> dict[str, Any]:
    with protect_cache(file_id), ExitStack() as stack:
        if isinstance(source, VirtualMedia):
            for k in source.ids:
                stack.enter_context(protect_cache(k))
        cleanup_preview_cache(protected_ids={file_id})
        metadata = prepare_preview_file(file_id, source, progress=progress)
        touch_cache_entry(file_id)
        cleanup_preview_cache(protected_ids={file_id})
        return metadata


def prepare_preview_file(
    file_id: str,
    source: Media,
    *,
    progress: Callable[[float, str], None] | None = None,
) -> dict[str, Any]:
    if isinstance(source, VirtualMedia):
        total = len(source.ids)
        for index, (key, path) in enumerate(zip(source.ids, source.paths)):
            def report(ratio, message, i=index):
                if progress:
                    progress((i + ratio) / total, f"第 {i + 1}/{total} 卷 · {message}")
            report(0, "准备预览")
            prepare_preview_file(key, path, progress=report)
            touch_cache_entry(key)
        if FILES.get(file_id) != source:
            raise WebUIError("分卷已变化，请刷新素材库。")
        metadata = {"sourceName": source.name, "duration": source.duration, "partIds": list(source.ids)}
        save_json(active_preview_metadata_path(file_id), metadata)
        return metadata
    # A volume and a virtual session may be previewed concurrently.
    with exclusive(active_preview_metadata_path(file_id).with_name(".prepare.lock"), timeout=1800):
        if LOW_SPEC_PREVIEW_MODE:
            return prepare_low_spec_preview_file(file_id, source, progress=progress)
        return prepare_standard_preview_file(file_id, source)


def prepare_standard_preview_file(file_id: str, source: Path) -> dict[str, Any]:
    target_dir = cache_path(file_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    metadata_file = preview_metadata_path(file_id)
    if metadata_file.exists():
        metadata = load_json(metadata_file)
        if metadata.get("direct"):
            return metadata
        cached_file = target_dir / str(metadata.get("mediaFile", ""))
        if cached_file.is_file():
            return metadata

    probe = probe_media(source)
    if browser_direct_playable(source, probe):
        return write_preview_metadata(file_id, source, probe, source)

    if probe["kind"] == "audio":
        output = target_dir / "preview.m4a"
        temp = target_dir / "preview.tmp.m4a"
        run_process(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source), "-vn", "-c:a", "aac", "-b:a", "128k", str(temp)]
        )
        temp.replace(output)
        return write_preview_metadata(file_id, source, probe, output)

    output = target_dir / "preview.mp4"
    temp = target_dir / "preview.tmp.mp4"
    if probe["videoCodec"] == "h264" and probe["audioCodec"] in {None, "aac", "mp3"}:
        try:
            run_process(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(source),
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a:0?",
                    "-c",
                    "copy",
                    "-movflags",
                    "+faststart",
                    str(temp),
                ]
            )
            temp.replace(output)
            return write_preview_metadata(file_id, source, probe, output)
        except subprocess.CalledProcessError:
            temp.unlink(missing_ok=True)
            logging.warning("preview remux failed, falling back to H.264/AAC transcoding")

    run_process(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-vf",
            "scale=1280:-2:force_original_aspect_ratio=decrease",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-crf",
            "25",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(temp),
        ]
    )
    temp.replace(output)
    return write_preview_metadata(file_id, source, probe, output)


def run_ffmpeg_with_progress(
    cmd: list[str],
    *,
    duration: float,
    progress: Callable[[float, str], None] | None = None,
    message_prefix: str,
) -> None:
    logging.info("running: %s", " ".join(cmd))
    process = subprocess.Popen(
        cmd,
        creationflags=CHILD_CREATION_FLAGS,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert process.stdout is not None
    for line in process.stdout:
        key, separator, raw_value = line.strip().partition("=")
        if separator != "=" or key != "out_time_ms":
            continue
        try:
            ratio = min(1.0, max(0.0, (int(raw_value) / 1_000_000) / max(duration, 0.001)))
        except ValueError:
            continue
        if progress:
            progress(ratio, f"{message_prefix} {ratio * 100:.0f}%")
    process.stdout.close()
    stderr = process.stderr.read() if process.stderr else ""
    if process.stderr:
        process.stderr.close()
    return_code = process.wait()
    if return_code:
        raise subprocess.CalledProcessError(return_code, cmd, stderr=stderr.encode("utf-8"))
    if progress:
        progress(1.0, f"{message_prefix}完成")


def low_spec_encoder_candidates() -> list[tuple[str, str, list[str]]]:
    return [
        ("NVIDIA NVENC", "h264_nvenc", []),
        ("Intel QSV", "h264_qsv", []),
        ("AMD AMF", "h264_amf", []),
        ("CPU libx264", "libx264", ["-preset", "veryfast", "-crf", "28"]),
    ]


def prepare_low_spec_preview_file(
    file_id: str,
    source: Path,
    *,
    progress: Callable[[float, str], None] | None = None,
) -> dict[str, Any]:
    target_dir = low_spec_preview_dir(file_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    maxrate = int(effective_low_spec_settings()["low-spec-preview-video-maxrate-kbps"])
    metadata_file = low_spec_preview_metadata_path(file_id)
    if metadata_file.exists():
        metadata = load_json(metadata_file)
        cached_file = target_dir / str(metadata.get("mediaFile", ""))
        if int(metadata.get("videoMaxrateKbps", -1)) == maxrate and cached_file.is_file():
            return metadata

    for stale in target_dir.glob("preview*"):
        if stale.is_file():
            stale.unlink()
    probe = probe_media(source)
    audio_codec = "copy" if probe["audioCodec"] == "aac" else "aac"
    audio_args = ["-c:a", audio_codec]
    if audio_codec == "aac":
        audio_args += ["-b:a", "320k"]
    audio_mode = "copy" if audio_codec == "copy" else "aac-320k"

    if probe["kind"] == "audio":
        output = target_dir / "preview.m4a"
        temp = target_dir / "preview.tmp.m4a"
        run_process(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source),
                "-vn",
                *audio_args,
                str(temp),
            ]
        )
        temp.replace(output)
        return write_low_spec_preview_metadata(
            file_id,
            source,
            probe,
            output,
            maxrate=maxrate,
            audio_mode=audio_mode,
            encoder="audio-only",
        )

    output = target_dir / "preview.mp4"
    temp = target_dir / "preview.tmp.mp4"
    last_error: subprocess.CalledProcessError | None = None
    for label, encoder, encoder_args in low_spec_encoder_candidates():
        temp.unlink(missing_ok=True)
        if progress:
            progress(0.0, f"正在尝试使用 {label} 生成流畅预览")
        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-vf",
            "scale=854:480:force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-c:v",
            encoder,
            "-pix_fmt",
            "yuv420p",
            "-b:v",
            f"{maxrate}k",
            "-maxrate",
            f"{maxrate}k",
            "-bufsize",
            f"{maxrate * 2}k",
            *encoder_args,
            *audio_args,
            "-movflags",
            "+faststart",
            "-progress",
            "pipe:1",
            "-nostats",
            str(temp),
        ]
        try:
            run_ffmpeg_with_progress(
                command,
                duration=float(probe["duration"]),
                progress=progress,
                message_prefix=f"正在使用 {label} 生成流畅预览",
            )
            temp.replace(output)
            return write_low_spec_preview_metadata(
                file_id,
                source,
                probe,
                output,
                maxrate=maxrate,
                audio_mode=audio_mode,
                encoder=encoder,
            )
        except subprocess.CalledProcessError as exc:
            last_error = exc
            temp.unlink(missing_ok=True)
            logging.warning("%s preview encoding failed, trying the next encoder", label)
    assert last_error is not None
    raise last_error


def generate_waveform(file_id: str, source: Media, duration: float) -> dict[str, Any]:
    with protect_cache(file_id):
        return _generate_waveform(file_id, source, duration)


def _generate_waveform(file_id: str, source: Media, duration: float) -> dict[str, Any]:
    output = waveform_path(file_id)
    if output.exists():
        return load_json(output)
    step = max(1, math.ceil(duration * 400 / 12000))
    peaks: list[float] = []
    with decode_pcm(source, rate=400) as pcm:
        # Each read is a whole number of peak groups except at end of stream.
        while data := pcm.read(2 * step * max(1, 65536 // step)):
            samples = array("h")
            samples.frombytes(data)
            if sys.byteorder != "little":
                samples.byteswap()
            for index in range(0, len(samples), step):
                peak = max(map(abs, samples[index:index + step]))
                peaks.append(round(peak / 32768, 4))
    waveform = {"duration": duration, "sampleRate": 400, "peaks": peaks}
    save_json(output, waveform)
    return waveform


def format_timestamp(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours}:{minutes:02d}:{secs:02d}.{millis:03d}"


def segment_file_label(source: Media, index: int, start: float, end: float) -> str:
    return (
        f"{safe_stem(source.stem, limit=80)}_"
        f"{index:02d}_"
        f"{format_timestamp(start).replace(':', '-')}_"
        f"{format_timestamp(end).replace(':', '-')}"
    )


def segment_sequence(index: int) -> str:
    return f"{index + 1:02d}"


def serialize_segments(segments: list[MusicSegment], duration: float, source: Media) -> list[dict[str, Any]]:
    serialized = []
    for segment in segments:
        start = max(0.0, min(float(segment.start), duration))
        end = max(0.0, min(float(segment.end), duration))
        if end - start < 0.1:
            continue
        index = len(serialized)
        serialized.append(
            {
                "id": uuid.uuid4().hex[:12],
                "start": start,
                "end": end,
                "label": segment_file_label(source, index, start, end),
                "sourceName": source.stem,
                "sequence": segment_sequence(index),
                "name": "",
                "source": "auto",
            }
        )
    return serialized


def validate_segments(raw_segments: Any, duration: float, source: Media | None = None) -> list[dict[str, Any]]:
    if not isinstance(raw_segments, list):
        raise WebUIError("选段格式不正确。")
    result = []
    for index, raw in enumerate(raw_segments):
        if not isinstance(raw, dict):
            raise WebUIError(f"第 {index + 1} 个选段格式不正确。")
        try:
            start = round(float(raw["start"]), 3)
            end = round(float(raw["end"]), 3)
        except (KeyError, TypeError, ValueError) as exc:
            raise WebUIError(f"第 {index + 1} 个选段时间不正确。") from exc
        if not math.isfinite(start) or not math.isfinite(end):
            raise WebUIError(f"第 {index + 1} 个选段时间不正确。")
        if start < 0 or end > duration + 0.05 or round(end - start, 3) < 0.1:
            raise WebUIError(f"第 {index + 1} 个选段超出视频范围或长度不足 0.1 秒。")
        name = str(raw.get("name", "")).strip()
        if len(name) > 120:
            raise WebUIError(f"第 {index + 1} 个选段名称不能超过 120 个字符。")
        label = str(raw.get("label", "")).strip()
        if len(label) > 160:
            raise WebUIError(f"第 {index + 1} 个选段标签不能超过 160 个字符。")
        source_name = str(raw.get("sourceName") or raw.get("source_name") or "").strip()
        if not source_name and source is not None:
            source_name = source.stem
        if len(source_name) > 160:
            raise WebUIError(f"第 {index + 1} 个选段源文件名不能超过 160 个字符。")
        sequence = str(raw.get("sequence") or "").strip()
        if len(sequence) > 32:
            raise WebUIError(f"第 {index + 1} 个选段序号不能超过 32 个字符。")
        review = sanitize_review(raw.get("review"), duration)
        if review and (tag := review.get("local")) and (tag["start"], tag["end"]) != (start, end):
            review.pop("local")
        result.append(
            {
                "id": str(raw.get("id") or uuid.uuid4().hex[:12]),
                **({"review": review} if review else {}),
                "start": start,
                "end": min(end, duration),
                "label": label,
                "sourceName": source_name,
                "sequence": sequence,
                "name": name,
                "source": "manual" if raw.get("source") == "manual" else "auto",
            }
        )
    if len({s["id"] for s in result}) != len(result):
        raise WebUIError("草稿中有重复选段 ID。")
    result.sort(key=lambda segment: segment["start"])
    for index, segment in enumerate(result):
        if not segment["sequence"]:
            segment["sequence"] = segment_sequence(index)
        if not segment["sourceName"] and source is not None:
            segment["sourceName"] = source.stem
        if not segment["label"] and source is not None:
            segment["label"] = segment_file_label(source, index, segment["start"], min(segment["end"], duration))
    for previous, current in zip(result, result[1:]):
        if current["start"] < previous["end"]:
            raise WebUIError("选段不能互相重叠。")
    return result


def read_draft(file_id: str, *, source: Media | None = None) -> dict[str, Any] | None:
    source = source or FILES.get(file_id)
    path = draft_path(file_id)
    if not path.exists():
        return None
    draft = load_json(path)
    duration = float(draft.get("duration") or media_duration_seconds(source))
    draft["fileId"] = file_id
    draft["segments"] = validate_segments(draft.get("segments", []), duration, source)
    draft["duration"] = duration
    draft.setdefault("revision", str(draft.get("updated", "legacy")))
    return draft


def local_insights(file_id: str) -> dict:
    source = FILES.get(file_id)
    draft = read_draft(file_id, source=source)
    if not draft:
        raise WebUIError("尚无草稿，请先分段。")
    focus = file_profile(file_id).get("focus", "balanced")
    with protect_cache(file_id):
        scores = cached_scores(source, draft["duration"], cache_path(file_id) / "analysis")
        if scores:
            touch_cache_entry(file_id)
    return inspect_draft(draft, scores, focus)


def draft_revision(file_id: str) -> str:
    path = draft_path(file_id)
    if not path.exists():
        return ""
    draft = load_json(path)
    return str(draft.get("revision") or draft.get("updated", "legacy"))


def save_draft(file_id: str, source: Media, duration: float, segments: Any,
               settings: dict[str, Any] | None = None, *, expected: str | None = None,
               backup: bool = False) -> dict[str, Any]:
    validated = validate_segments(segments, duration, source)
    draft = {
        "fileId": file_id,
        "sourceName": source.name,
        "sourcePath": str(source),
        "duration": duration,
        "segments": validated,
        "settings": draft_settings(settings) if settings else effective_settings(),
        "updated": time.time(),
    }
    draft["revision"] = uuid.uuid4().hex
    path = draft_path(file_id)
    with exclusive(DRAFT_DIR / ".locks" / f"{file_id}.lock"):
        if expected is not None and draft_revision(file_id) != expected:
            save_json(DRAFT_DIR / "conflicts" / f"{file_id}-{draft['revision']}.json", draft)
            raise WebUIError("草稿已被其他任务或窗口修改。本次内容已另存至 data/webui-drafts/conflicts，请重新载入后核对。")
        if backup and path.exists():
            save_json(DRAFT_DIR / "previous" / path.name, load_json(path))
        save_json(path, draft)
    return draft


def sampled_media_fingerprint(path: Media, *, chunk_size: int = FINGERPRINT_CHUNK_SIZE) -> dict[str, str]:
    if isinstance(path, VirtualMedia):
        digest = hashlib.sha256(b"OneClickSegmenter virtual media v1")
        for part in path.paths:
            digest.update(bytes.fromhex(sampled_media_fingerprint(part, chunk_size=chunk_size)["value"]))
        return {"algorithm": FINGERPRINT_ALGORITHM, "value": digest.hexdigest()}
    size = path.stat().st_size
    sample_size = max(1, int(chunk_size))
    offsets = sorted({0, max(0, (size - sample_size) // 2), max(0, size - sample_size)})
    digest = hashlib.sha256()
    digest.update(b"OneClickSegmenter sampled media fingerprint v1\0")
    digest.update(size.to_bytes(8, "big", signed=False))
    with path.open("rb") as handle:
        for offset in offsets:
            handle.seek(offset)
            chunk = handle.read(sample_size)
            digest.update(offset.to_bytes(8, "big", signed=False))
            digest.update(len(chunk).to_bytes(8, "big", signed=False))
            digest.update(chunk)
    return {"algorithm": FINGERPRINT_ALGORITHM, "value": digest.hexdigest()}


def portable_media_descriptor(source: Media, duration: float) -> dict[str, Any]:
    return {
        "name": source.name,
        "size": source.stat().st_size,
        "duration": round(float(duration), 3),
        "fingerprint": sampled_media_fingerprint(source),
    }


def build_portable_draft(file_id: str, *, snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
    source = FILES.get(file_id)
    draft = snapshot if snapshot is not None else read_draft(file_id)
    if not draft or not draft.get("segments"):
        raise WebUIError("当前素材没有可导出的草稿选段。")
    duration = float(draft["duration"])
    settings = draft_settings(draft.get("settings"))
    return {
        "format": PORTABLE_DRAFT_FORMAT,
        "schemaVersion": PORTABLE_DRAFT_SCHEMA_VERSION,
        "createdBy": {"app": APP_NAME, "version": APP_VERSION},
        "exportedAt": datetime.now(timezone.utc).isoformat(),
        "media": portable_media_descriptor(source, duration),
        "draft": {
            "duration": round(duration, 3),
            "segments": draft["segments"],
            "settings": settings,
            "updated": draft.get("updated"),
        },
    }


def portable_path(directory: Path, source: Media) -> Path:
    return directory / f"{safe_stem(source.stem, limit=120)}.ocs-draft.json"


def output_directory(source: Media, preferences: dict | None, *, reserve: bool = False) -> Path:
    root = effective_output_dir(preferences)
    stem = safe_stem(source.stem)
    owner = FileRegistry.fingerprint(source)
    ledger = DRAFT_DIR.parent / "webui-exports" / "folders"
    with exclusive(ledger / "destinations.lock") if reserve else nullcontext():
        for name in (stem, f"{stem}_{owner[:10]}"):
            directory = root / name
            if directory.resolve().parent != root.resolve() or (directory.exists() and not directory.is_dir()):
                raise WebUIError("导出子目录不是有效的本地目录，请更换位置。")
            key = hashlib.sha256(os.path.normcase(str(directory.resolve())).encode()).hexdigest()
            receipt = ledger / f"{key}.json"
            target = portable_path(directory, source)
            if receipt.exists() and load_json(receipt)["owner"] != owner:
                continue
            if target.exists() and not receipt.exists():
                try:
                    old = load_json(target)
                    if old["media"]["fingerprint"] != sampled_media_fingerprint(source):
                        continue
                except (OSError, ValueError, KeyError, TypeError):
                    continue
            if reserve:
                save_json(receipt, {"owner": owner})
            return directory
    raise WebUIError("导出目录与其他录播重复，请另选位置。")


def make_clip(row: dict, index: int) -> MusicSegment:
    return MusicSegment(index=index, start=row["start"], end=row["end"],
                        start_timestamp=format_timestamp(row["start"]), end_timestamp=format_timestamp(row["end"]),
                        source_name=row["sourceName"], sequence=row["sequence"], label=row["label"], name=row["name"])


def preview_export(payload: dict) -> dict:
    source = FILES.get(str(payload.get("fileId")))
    prefs = export_preferences(str(payload.get("fileId")), payload.get("webuiSettings"))
    directory = output_directory(source, prefs)
    formats = validate_export_formats(payload.get("exportFormats"))
    fields = validate_filename_fields(payload.get("filenameFields"))
    rows = validate_segments(payload.get("segments"), media_duration_seconds(source), source)
    if not rows:
        raise WebUIError("请先选择需要导出的选段。")
    clips = [make_clip(row, index) for index, row in enumerate(rows)]
    plan = plan_exports(source, clips, directory, formats, fields, overwrite=bool(payload.get("overwrite")))
    return {"directory": str(directory), "files": [out.name for _, _, out, _, _ in plan],
            "reused": sum(int(item[4]) for item in plan),
            "draftExists": portable_path(directory, source).exists(),
            "draftFile": None if payload.get("single") else str(portable_path(directory, source))}


def export_portable_draft(
    file_id: str, webui_settings: dict[str, Any] | None = None, *, snapshot: dict[str, Any] | None = None
) -> Path:
    source = FILES.get(file_id)
    portable_draft = build_portable_draft(file_id, snapshot=snapshot)
    encoded = json.dumps(portable_draft, ensure_ascii=False, indent=2).encode("utf-8")
    if len(encoded) > PORTABLE_DRAFT_MAX_BYTES:
        raise WebUIError("便携草稿超过 2 MB，无法导出。")
    output = portable_path(output_directory(source, webui_settings, reserve=True), source)
    with exclusive(DRAFT_DIR / ".locks" / f"portable-{file_id}.lock"):
        if output.exists():
            save_json(DRAFT_DIR / "previous" / f"{file_id}.ocs-draft.json", load_json(output))
        save_json(output, portable_draft)
    return output


def validate_portable_draft(value: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(value, dict):
        raise WebUIError("草稿文件格式不正确。")
    if value.get("format") != PORTABLE_DRAFT_FORMAT:
        raise WebUIError(f"这不是{APP_NAME}便携草稿文件。")
    if value.get("schemaVersion") != PORTABLE_DRAFT_SCHEMA_VERSION:
        raise WebUIError(f"不支持这个草稿版本，请使用兼容版本的{APP_NAME}。")
    media = value.get("media")
    draft = value.get("draft")
    if not isinstance(media, dict) or not isinstance(draft, dict):
        raise WebUIError("草稿文件缺少素材或选段信息。")
    fingerprint = media.get("fingerprint")
    if not isinstance(fingerprint, dict) or fingerprint.get("algorithm") != FINGERPRINT_ALGORITHM:
        raise WebUIError("草稿文件缺少受支持的素材指纹。")
    fingerprint_value = str(fingerprint.get("value", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", fingerprint_value):
        raise WebUIError("草稿文件中的素材指纹不正确。")
    try:
        media_size = int(media["size"])
        media_duration = float(media["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise WebUIError("草稿文件中的素材信息不正确。") from exc
    if media_size < 0 or not math.isfinite(media_duration) or media_duration <= 0:
        raise WebUIError("草稿文件中的素材信息不正确。")
    media["name"] = str(media.get("name", ""))
    media["size"] = media_size
    media["duration"] = media_duration
    fingerprint["value"] = fingerprint_value
    settings_raw = draft.get("settings")
    if settings_raw is not None and not isinstance(settings_raw, dict):
        raise WebUIError("草稿文件中的分段参数不正确。")
    draft["settings"] = draft_settings(settings_raw)
    if not isinstance(draft.get("segments"), list):
        raise WebUIError("草稿文件中的选段格式不正确。")
    return media, draft


def portable_draft_differences(source_media: dict[str, Any], target_media: dict[str, Any]) -> list[str]:
    differences = []
    if source_media["name"] != target_media["name"]:
        differences.append(f"文件名：{source_media['name']} -> {target_media['name']}")
    if source_media["size"] != target_media["size"]:
        differences.append(f"文件大小：{source_media['size']} -> {target_media['size']} 字节")
    if abs(float(source_media["duration"]) - float(target_media["duration"])) > 0.5:
        differences.append(
            f"时长：{float(source_media['duration']):.3f} -> {float(target_media['duration']):.3f} 秒"
        )
    if source_media["fingerprint"]["value"] != target_media["fingerprint"]["value"]:
        differences.append("素材内容指纹不同")
    return differences


def import_portable_draft(
    file_id: str,
    portable_draft: Any,
    *,
    overwrite: bool,
    force_mismatch: bool,
    expected: str | None = None,
) -> dict[str, Any]:
    source = FILES.get(file_id)
    source_media, imported_draft = validate_portable_draft(portable_draft)
    target_duration = float(media_duration_seconds(source))
    target_media = portable_media_descriptor(source, target_duration)
    differences = portable_draft_differences(source_media, target_media)
    content_matches = source_media["fingerprint"]["value"] == target_media["fingerprint"]["value"]
    validated_segments = validate_segments(imported_draft["segments"], target_duration, source)
    if not content_matches and not force_mismatch:
        return {
            "imported": False,
            "requiresForce": True,
            "differences": differences,
            "sourceMedia": {key: source_media[key] for key in ("name", "size", "duration")},
            "targetMedia": {key: target_media[key] for key in ("name", "size", "duration")},
        }
    if draft_path(file_id).exists() and not overwrite:
        raise WebUIError("当前素材已有草稿，请确认覆盖后重新导入。")
    saved = save_draft(
        file_id,
        source,
        target_duration,
        validated_segments,
        imported_draft["settings"], expected=expected if overwrite else "", backup=True,
    )
    return {
        "imported": True,
        "forced": bool(differences and force_mismatch),
        "differences": differences,
        "draft": saved,
    }


def recognize_audio_with_netease(audio_path: Path) -> dict[str, Any]:
    if not music_component.ready():
        return {"success": False, "error": "识歌组件缺失或校验未通过。"}
    if not NODE_EXE.is_file():
        return {"success": False, "error": "缺少内置 Node 运行时 bin/node.exe"}
    if not NCM_RECOGNIZE_SCRIPT.is_file():
        return {"success": False, "error": "缺少网易云识别脚本 music/ncm_recognize.js"}
    try:
        result = subprocess.run(
            [str(NODE_EXE), str(NCM_RECOGNIZE_SCRIPT), str(audio_path)],
            cwd=str(MUSIC_DIR),
            creationflags=CHILD_CREATION_FLAGS,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "网易云识别超时"}
    if result.stderr:
        logging.debug("ncm recognize stderr: %s", result.stderr.strip())
    match = re.search(r"(\{.*\})", result.stdout.strip(), re.DOTALL)
    if not match:
        return {"success": False, "error": result.stderr.strip() or "网易云识别没有返回 JSON"}
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        return {"success": False, "error": f"网易云识别返回格式异常：{exc}"}
    return data if isinstance(data, dict) else {"success": False, "error": "网易云识别返回格式异常"}


def recognize_sample(source: Media, start: float, length: float) -> dict[str, Any]:
    RECOGNITION_TEMP_DIR.mkdir(parents=True, exist_ok=True)
    audio_path = RECOGNITION_TEMP_DIR / f"recognize-{uuid.uuid4().hex}.wav"
    try:
        run_process([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            *clip_input(source, start, start + length),
            *(["-af", f"adelay={round((10 - length) * 1000)}:all=1,apad=whole_dur=10"] if length < 10 else []),
            "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(audio_path),
        ])
        return recognize_audio_with_netease(audio_path)
    finally:
        remove_partial_output(audio_path)


def recognize_segments(
    source: Media,
    serialized: list[dict[str, Any]],
    settings: dict[str, Any],
    *,
    scores: list[Scores],
    progress: Callable[[int, int], None] | None = None,
) -> None:
    if not serialized or not settings.get("music-recognition-enabled", True):
        return
    workers = max(1, min(8, int(settings.get("music-recognition-concurrency", 2))))

    def identify(start: float, length: float) -> dict[str, Any]:
        return recognize_sample(source, start, length)

    # Run samples serially within a clip, keeping concurrency bounded per recording.
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(recognize_clip, scores, clip["start"], clip["end"], identify): clip
            for clip in serialized
        }
        for done, future in enumerate(concurrent.futures.as_completed(futures), 1):
            clip = futures[future]
            try:
                name, evidence = future.result()
            except Exception:
                logging.exception("Song recognition failed for %s at %.3f", source.name, clip["start"])
                name, evidence = "", {"flags": ["unavailable"], "matches": []}
            evidence["flags"].extend(clip.get("review", {}).get("flags", []))
            clip["review"] = evidence
            if name and not clip.get("name"):
                clip["name"] = name
            if progress:
                progress(done, len(serialized))


def recognize_one(payload: dict) -> dict:
    """Return evidence only. The browser owns the current edit and its undo history."""
    key = str(payload.get("fileId", ""))
    if payload.get("allowNetwork") is not True or not file_profile(key).get("allowRecognition", True):
        raise WebUIError("尚未允许网易云联网识歌，或当前工作区已禁用识歌。")
    if not RECOGNIZE_ONE_LOCK.acquire(blocking=False):
        raise WebUIError("已有选段正在识歌，请稍后再试。")
    try:
        media = FILES.get(key)
        draft = read_draft(key, source=media)
        if not draft or draft["revision"] != payload.get("revision"):
            raise WebUIError("草稿已变化，请重新载入后再识歌。")
        clip = next((row for row in draft["segments"] if row["id"] == payload.get("segmentId")), None)
        if not clip or clip["end"] - clip["start"] < 6:
            raise WebUIError("请选择至少 6 秒的有效选段。")
        warning = music_component.prepare()
        if warning:
            raise WebUIError(warning + "已保留原结果。")
        with protect_cache(key):
            scores = cached_scores(media, draft["duration"], cache_path(key) / "analysis")
            if scores:
                touch_cache_entry(key)
            name, evidence = recognize_clip(scores, clip["start"], clip["end"],
                                            lambda pos, length: recognize_sample(media, pos, length))
        if FILES.get(key) != media or draft_revision(key) != draft["revision"]:
            raise WebUIError("素材或草稿已变化，未应用本次识歌结果。")
        return {"name": name, "review": evidence}
    finally:
        RECOGNIZE_ONE_LOCK.release()


def preview_worker(job_id: str, file_id: str) -> dict[str, Any]:
    source = FILES.get(file_id)
    JOBS.update(job_id, phase="preview", progress=5, message="正在准备浏览器预览")
    preview = prepare_preview(
        file_id,
        source,
        progress=lambda ratio, message: JOBS.update(job_id, progress=5 + round(ratio * 72), message=message),
    )
    duration = float(preview["duration"])
    JOBS.update(job_id, phase="waveform", progress=82, message="正在生成音频波形")
    generate_waveform(file_id, source, duration)
    return {"fileId": file_id, "preview": preview}


def analyze_file(
    job_id: str,
    file_id: str,
    settings: dict[str, Any],
    webui_settings: dict[str, Any],
    *,
    progress_start: int = 0,
    progress_span: int = 100,
    message_prefix: str = "",
    with_preview: bool = True,
    expected: str | None = None,
) -> dict[str, Any]:
    def update(phase: str, local_progress: int, message: str) -> None:
        progress = progress_start + round((max(0, min(100, local_progress)) / 100) * progress_span)
        JOBS.update(job_id, phase=phase, progress=progress, message=f"{message_prefix}{message}")

    source = FILES.get(file_id)
    if expected is None:
        expected = draft_revision(file_id)
    preview = None
    if with_preview:
        update("preview", 8, "正在准备浏览器预览")
        preview = prepare_preview(file_id, source, progress=lambda ratio, message: update("preview", 8 + round(ratio * 16), message))
        duration = float(preview["duration"])
        update("waveform", 28, "正在生成音频波形")
        generate_waveform(file_id, source, duration)
    else:
        duration = media_duration_seconds(source)
    update("analysis", 44, "正在载入模型或复用分析缓存")

    def analysis_progress(start: float, end: float) -> None:
        ratio = min(1.0, start / max(duration, 0.001))
        window = f"{format_timestamp(start)[:-4]} 至 {format_timestamp(end)[:-4]}"
        update("analysis", 44 + int(27 * ratio), f"INA 分段：{window} / {format_timestamp(duration)[:-4]}")

    def ced_progress(position: float, end: float) -> None:
        ratio = min(1.0, position / max(duration, 0.001))
        update("ced", 44 + int(27 * ratio),
               f"CED-Tiny 辅助分析：{format_timestamp(position)[:-4]} / {format_timestamp(duration)[:-4]}")

    with protect_cache(file_id):
        analysis = analyze_recording(
            source, settings=settings, duration=duration, cache_dir=cache_path(file_id) / "analysis",
            ina_progress=analysis_progress, ced_progress=ced_progress,
        )
    clips = serialize_segments(analysis.segments, duration, source)
    for clip in clips:
        flags = review_flags(analysis.scores, clip["start"], clip["end"])
        if flags:
            clip["review"] = {"flags": flags}
    warning = ""
    if clips and webui_settings.get("music-recognition-enabled") is True:
        update("recognition", 71, "正在准备识歌组件")
        warning = music_component.prepare()
        if not warning:
            update("recognition", 72, f"正在多点识歌 0/{len(clips)}")
            recognize_segments(
                source, clips, webui_settings, scores=analysis.scores,
                progress=lambda done, total: update("recognition", 72 + round(done / total * 20), f"正在多点识歌 {done}/{total}"),
            )
    for clip in clips:
        evidence = describe(analysis.scores, clip["start"], clip["end"])
        if evidence:
            clip.setdefault("review", {})["local"] = evidence
    update("draft", 94, "正在保存可编辑草稿")
    if FILES.get(file_id) != source:
        raise WebUIError("分析期间原片已变化，请刷新素材库。")
    draft = save_draft(file_id, source, duration, clips, {**settings, "segmentation-mode": "ina-ced-v2"},
                       expected=expected, backup=True)
    return {"fileId": file_id, "preview": preview, "draft": draft, "cacheHits": analysis.cache_hits,
            "recognitionWarning": warning}


def analyze_batch_worker(
    job_id: str,
    file_ids: list[str],
    settings: dict[str, Any],
    webui_settings: dict[str, Any],
    *,
    overwrite_drafts: bool,
    with_preview: bool = True,
    revisions: dict[str, str] | None = None,
    plans: dict | None = None,
) -> dict[str, Any]:
    items = []
    total = len(file_ids)
    if not total:
        raise WebUIError("请先勾选要处理的素材。")
    unavailable = ""
    for index, file_id in enumerate(file_ids):
        name = file_id
        start = round((index / total) * 100)
        span = max(1, round(100 / total))
        try:
            name = FILES.get(file_id).name
            plan = (plans or {}).get(file_id, {})
            prefix = f"第 {index + 1}/{total} 个：{plan.get('profileName', '默认')} · {name}："
            if draft_path(file_id).exists() and not overwrite_drafts:
                JOBS.update(job_id, phase="skipped", progress=start + span, message=f"{prefix}已有草稿，已跳过")
                items.append({"fileId": file_id, "name": name, "status": "skipped", "message": "已有草稿"})
                continue
            JOBS.update(job_id, currentFileId=file_id)
            preferences = plan.get("preferences", webui_settings)
            requested = preferences.get("music-recognition-enabled") is True
            if unavailable and requested:
                preferences = {**preferences, "music-recognition-enabled": False}
            result = analyze_file(
                job_id, file_id, plan.get("settings", settings), preferences, progress_start=start,
                progress_span=span, message_prefix=prefix, with_preview=with_preview,
                expected=revisions[file_id] if revisions is not None else None,
            )
            unavailable = unavailable or result.get("recognitionWarning", "")
            items.append({"fileId": file_id, "name": name, "status": "completed",
                          "recognitionWarning": unavailable if requested else "",
                          "profileName": plan.get("profileName", ""), "profileId": plan.get("profileId", ""),
                          "segments": len(result["draft"]["segments"]), "cacheHits": result.get("cacheHits")})
        except Exception as exc:
            logging.exception("batch analysis failed for %s", name)
            error = str(exc)
            if isinstance(exc, subprocess.CalledProcessError):
                error = "无法读取或转换素材，请检查文件是否完整、是否有音轨。"
            items.append({"fileId": file_id, "name": name, "status": "failed", "error": error})
        finally:
            JOBS.update(job_id, items=list(items), currentFileId=None)
    failures = [item for item in items if item["status"] == "failed"]
    if failures and len(failures) == len(items):
        raise WebUIError("批量处理全部失败，请查看日志。")
    return {"items": items}


def submit_analysis(file_ids: list[str], settings: dict, preferences: dict, *, overwrite: bool = False,
                    with_preview: bool = True, single: bool = False, revisions: dict | None = None,
                    use_draft_settings: bool = False, saved_plans: dict | None = None,
                    profile_revision: str | None = None) -> str:
    if not file_ids or not all(isinstance(i, str) for i in file_ids):
        raise WebUIError("请选择需要分析的素材。")
    ids = list(dict.fromkeys(file_ids))
    library = library_files()
    if profile_revision is not None and library["profileRevision"] != profile_revision:
        raise WebUIError("主播工作区已变更，请刷新素材库后重试。")
    pool = {item["id"]: item for item in library["files"]}
    if any(i not in pool for i in ids):
        raise WebUIError("素材已移除或已变化，请刷新后重新选择。")
    names = [pool[i]["name"] for i in ids]
    revisions = revisions if revisions is not None else {i: draft_revision(i) for i in ids}
    if any(not isinstance(revisions.get(i), str) or (overwrite or single) and draft_revision(i) != revisions[i] for i in ids):
        raise WebUIError("任务开始前草稿已变化，请重新载入后再决定是否覆盖。")
    profiles = {p["id"]: p for p in library["profiles"]}
    plans = {}
    for key in ids:
        profile = profiles.get(pool[key]["profileId"], {})
        options = profile.get("settings", {}) if not use_draft_settings else {}
        original = (saved_plans or {}).get(key)
        enabled = preferences.get("music-recognition-enabled") is True and profile.get("allowRecognition", True)
        limit = profile.get("concurrency", preferences.get("music-recognition-concurrency", 2))
        if original:
            enabled = enabled and original["preferences"]["music-recognition-enabled"] is True
            limit = original["preferences"]["music-recognition-concurrency"]
            if original["profileId"] != profile.get("id", ""):
                raise WebUIError("素材所属工作区已变更，请重新提交分段。")
        plans[key] = {
            "profileId": profile.get("id", ""), "profileName": profile.get("name", "默认"),
            "settings": validate_settings(original["settings"] if original else {**settings, **options}),
            "preferences": {"music-recognition-enabled": enabled, "music-recognition-concurrency": limit},
        }
    meta = dict(settings=settings, recognition=any(p["preferences"]["music-recognition-enabled"] for p in plans.values()),
                plans=plans,
                concurrency=preferences.get("music-recognition-concurrency", 2), overwriteDrafts=overwrite,
                withPreview=with_preview, revisions=revisions)
    with ANALYSIS_SUBMIT_LOCK:
        if JOBS.has_active({"analyze", "analyze-batch"}):
            raise WebUIError("已有分段任务正在运行，请等待完成后再启动新的分段。")
        if single:
            key = ids[0]
            if not overwrite and revisions[key]:
                raise WebUIError("当前素材已有草稿，请确认覆盖。")
            return JOBS.create("analyze", lambda job: analyze_file(
                job, key, plans[key]["settings"], plans[key]["preferences"], with_preview=with_preview, expected=revisions[key]),
                fileId=key, title=f"处理：{plans[key]['profileName']} · {names[0]}", **meta)
        return JOBS.create("analyze-batch", lambda job: analyze_batch_worker(
            job, ids, settings, preferences, overwrite_drafts=overwrite, with_preview=with_preview, revisions=revisions, plans=plans),
            fileIds=ids, fileNames=names, title=f"批量处理 {len(ids)} 个素材", **meta)


def resume_analysis(job_id: str, *, allow_network: bool = True) -> str:
    job = JOBS.get(job_id)
    if job["kind"] not in {"analyze", "analyze-batch"} or job["status"] in {"running", "queued"}:
        raise WebUIError("仅可恢复已中断或有失败项的分析。")
    finished = {i["fileId"] for i in job.get("items", []) if i["status"] in {"completed", "skipped"}}
    ids = [key for key in job.get("fileIds", [job.get("fileId")]) if key not in finished]
    if not ids or job["status"] == "completed" and not job.get("items"):
        raise WebUIError("没有未完成的分析。")
    preferences = {"music-recognition-enabled": allow_network and job["recognition"],
                   "music-recognition-concurrency": job["concurrency"]}
    return submit_analysis(ids, validate_settings(job["settings"]), preferences,
                           overwrite=job["overwriteDrafts"], with_preview=job["withPreview"],
                           revisions=job["revisions"], saved_plans=job.get("plans"))


def pseudo_hires_sample_rate(original_sample_rate: int) -> int:
    if original_sample_rate < 48_000:
        return 96_000
    if original_sample_rate < 96_000:
        return 48_000
    return original_sample_rate


def probe_primary_audio_sample_rate(media: Media) -> int:
    if isinstance(media, VirtualMedia):
        media = media.paths[0]
    result = run_process(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=sample_rate",
            "-of",
            "json",
            str(media),
        ],
        capture=True,
    )
    data = json.loads(result.stdout.decode("utf-8", errors="replace"))
    streams = data.get("streams") or []
    if not streams:
        raise WebUIError("伪HiRES导出需要源文件包含音轨。")
    raw = streams[0].get("sample_rate")
    try:
        sample_rate = int(raw)
    except (TypeError, ValueError) as exc:
        raise WebUIError("无法读取源文件音频采样率。") from exc
    return max(1, sample_rate)


def validate_filename_fields(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        raise WebUIError("请选择至少一个文件名栏位。")
    fields: list[str] = []
    for item in raw:
        raw_key = str(item).strip()
        key = FILENAME_FIELD_ALIASES.get(raw_key, FILENAME_FIELD_ALIASES.get(raw_key.lower(), raw_key))
        if key not in FILENAME_FIELDS:
            raise WebUIError(f"不支持的文件名栏位：{item}")
        if key not in fields:
            fields.append(key)
    if not fields:
        raise WebUIError("请选择至少一个文件名栏位。")
    return [field for field in FILENAME_FIELDS if field in fields]


def segment_filename_stem(media: Media, segment: MusicSegment, filename_fields: list[str] | None = None) -> str:
    stem = safe_stem(media.stem)
    if filename_fields is None:
        segment_label = safe_segment_name(segment.label, limit=110)
        segment_name = safe_segment_name(segment.name)
        fallback_label = f"{stem}_{segment.index:02d}_{segment.start_timestamp.replace(':', '-')}_{segment.end_timestamp.replace(':', '-')}"
        base_name = segment_label or fallback_label
        name_suffix = f"_{segment_name}" if segment_name else ""
        return f"{base_name}{name_suffix}"
    raw_values = {
        "sourceName": segment.source_name or media.stem,
        "sequence": segment.sequence,
        "name": segment.name,
    }
    limits = {"sourceName": 110, "sequence": 32, "name": 80}
    ordered_fields = [field for field in FILENAME_FIELDS if field in filename_fields]
    parts = [
        safe_segment_name(str(raw_values[field]), limit=limits[field])
        for field in ordered_fields
        if safe_segment_name(str(raw_values[field]), limit=limits[field])
    ]
    if not parts:
        raise WebUIError("当前文件名栏位没有可用内容，请填写内容或勾选更多栏位。")
    return "_".join(parts)


def segment_output_path(
    media: Media,
    segment: MusicSegment,
    outdir: Path,
    ext: str,
    filename_fields: list[str] | None = None,
) -> Path:
    return outdir / f"{segment_filename_stem(media, segment, filename_fields)}{ext}"


def validate_export_formats(raw: Any, *, pseudo_hires: bool = False) -> list[str]:
    if raw is None and pseudo_hires:
        return ["mkv-hires"]
    if not isinstance(raw, list):
        raise WebUIError("请选择至少一种导出格式。")
    formats: list[str] = []
    for item in raw:
        key = EXPORT_FORMAT_ALIASES.get(str(item).strip().lower(), str(item).strip().lower())
        if key not in EXPORT_FORMATS:
            raise WebUIError(f"不支持的导出格式：{item}")
        if key not in formats:
            formats.append(key)
    if not formats:
        raise WebUIError("请选择至少一种导出格式。")
    return formats


def exported_segment(segment: MusicSegment, output: Path, export_format: str, *, reused: bool = False) -> MusicSegment:
    return replace(segment, output_file=str(output), export_format=export_format, reused=reused)


def remove_partial_output(output: Path) -> None:
    try:
        if output.exists():
            output.unlink()
    except OSError:
        logging.warning("failed to remove partial output: %s", output, exc_info=True)


def base_export_command(media: Media, segment: MusicSegment) -> list[str]:
    if isinstance(media, VirtualMedia):
        return ["ffmpeg", "-hide_banner", "-nostdin", "-n", "-abort_on", "empty_output_stream",
                *clip_input(media, segment.start, segment.end)]
    return [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-n",
        "-abort_on",
        "empty_output_stream",
        "-ss",
        segment.start_timestamp,
        "-to",
        segment.end_timestamp,
        "-i",
        str(media),
    ]


def render_audio(media: Media, segment: MusicSegment, output: Path, export_format: str) -> None:
    command = base_export_command(media, segment) + ["-vn"]
    if export_format == "mp3":
        command += ["-c:a", "libmp3lame", "-b:a", "320k"]
    elif export_format == "wav":
        command += ["-c:a", "pcm_s16le"]
    else:
        raise WebUIError(f"不支持的音频导出格式：{export_format}")
    command += ["-reset_timestamps", "1", str(output)]
    run_process(command)


def video_copy_export_command(media: Media, segment: MusicSegment, output: Path, export_format: str) -> list[str]:
    command = base_export_command(media, segment) + [
        "-map",
        "0:v:0?",
        "-map",
        "0:a:0?",
        *(boundary_video_options(media, segment) if export_format == "flv" else ["-c:v", "copy"]),
        "-c:a",
        "copy",
        "-reset_timestamps",
        "1",
    ]
    if export_format == "mp4":
        command += ["-movflags", "+faststart"]
    command.append(str(output))
    return command


def video_transcode_export_command(media: Media, segment: MusicSegment, output: Path, export_format: str) -> list[str]:
    command = base_export_command(media, segment) + [
        "-map",
        "0:v:0?",
        "-map",
        "0:a:0?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "320k",
        "-reset_timestamps",
        "1",
    ]
    if export_format == "mp4":
        command += ["-movflags", "+faststart"]
    command.append(str(output))
    return command


def boundary_video_options(media: Media, segment: MusicSegment) -> list[str]:
    # FLV and Matroska cannot hide keyframe preroll like MP4 edit lists can.
    # Trim the decoded video at the requested in-point, not the preceding I-frame.
    if isinstance(media, VirtualMedia) and media.spans_boundary(segment.start, segment.end):
        return ["-ss", "0", "-t", f"{segment.duration:.6f}", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "16", "-pix_fmt", "yuv420p"]
    return ["-c:v", "copy"]


def render_video(media: Media, segment: MusicSegment, output: Path, export_format: str) -> None:
    try:
        run_process(video_copy_export_command(media, segment, output, export_format))
    except subprocess.CalledProcessError as exc:
        logging.warning(
            "stream copy %s export failed, falling back to H.264/AAC transcode: %s",
            export_format,
            exc.stderr.decode("utf-8", errors="replace") if exc.stderr else exc,
        )
        remove_partial_output(output)
        run_process(video_transcode_export_command(media, segment, output, export_format))


def render_pseudo_hires(media: Media, segment: MusicSegment, output: Path, target_sample_rate: int) -> None:
    command = base_export_command(media, segment) + [
        "-map",
        "0:v:0?",
        "-map",
        "0:a:0",
        *boundary_video_options(media, segment),
        "-c:a",
        "flac",
        "-sample_fmt",
        "s32",
        "-ar",
        str(target_sample_rate),
        "-compression_level",
        "8",
        "-reset_timestamps",
        "1",
        str(output),
    ]
    run_process(command)


def cut_pseudo_hires_segments(
    media: Media,
    segments: list[MusicSegment],
    outdir: Path,
    *,
    overwrite: bool,
    skip_existing: bool = True,
) -> list[MusicSegment]:
    return cut_webui_export_segments(
        media, segments, outdir, ["mkv-hires"], None,
        overwrite=overwrite, skip_existing=skip_existing,
    )


def export_receipt_path(output: Path) -> Path:
    key = os.path.normcase(str(output.resolve()))
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return REPORT_DIR / "webui-exports" / digest[:2] / f"{digest}.json"


def export_file_stamp(path: Media) -> dict[str, Any]:
    stat = path.stat()
    return {
        "size": stat.st_size,
        "mtimeNs": stat.st_mtime_ns,
        "fingerprint": sampled_media_fingerprint(path)["value"],
    }


def can_reuse_export(output: Path, signature: dict[str, Any]) -> bool:
    try:
        receipt = load_json(export_receipt_path(output))
        return (
            isinstance(receipt, dict)
            and receipt.get("cut") == signature
            and output.stat().st_size > 0
            and receipt.get("file") == export_file_stamp(output)
        )
    except (OSError, ValueError):
        return False


def plan_exports(
    media: Media,
    segments: list[MusicSegment],
    outdir: Path,
    export_formats: list[str],
    filename_fields: list[str] | None,
    *,
    overwrite: bool,
    skip_existing: bool = True,
) -> list[tuple[MusicSegment, str, Path, dict, bool]]:
    target_rate = pseudo_hires_sample_rate(probe_primary_audio_sample_rate(media)) if "mkv-hires" in export_formats else None
    source_stamp = export_file_stamp(media)
    source_id = FileRegistry.fingerprint(media)
    # Check the entire batch before rendering or replacing any files.
    plan = []
    seen = set()
    for segment in segments:
        for fmt in export_formats:
            output = segment_output_path(media, segment, outdir, EXPORT_FORMATS[fmt]["ext"], filename_fields)
            key = str(output.resolve()).casefold()
            if key in seen:
                raise WebUIError("导出文件名存在重复，请勾选序号/源文件名或修改选段文本后再导出。")
            seen.add(key)
            if output.exists() and any(output.samefile(p) for p in (media.paths if isinstance(media, VirtualMedia) else (media,))):
                raise WebUIError("导出文件不能与源文件相同，请更改文件名或导出目录。")
            if output.is_symlink() or (output.exists() and not output.is_file()):
                raise WebUIError(f"导出目标不是普通文件：{output.name}")
            signature = {
                "recipe": 1, "source": source_stamp, "sourceId": source_id,
                "start": segment.start, "end": segment.end, "format": fmt,
                "sampleRate": target_rate if fmt == "mkv-hires" else None,
            }
            reuse = output.exists() and not overwrite
            if reuse and not (skip_existing and can_reuse_export(output, signature)):
                raise WebUIError(
                    f"已有同名文件「{output.name}」，与本次选段不符或无法验证。"
                    "请改名、换目录或勾选“覆盖已有输出”后重试。"
                )
            plan.append((segment, fmt, output, signature, reuse))

    return plan


def cut_webui_export_segments(
    media: Media,
    segments: list[MusicSegment],
    outdir: Path,
    export_formats: list[str],
    filename_fields: list[str] | None,
    *,
    overwrite: bool,
    skip_existing: bool = True,
) -> list[MusicSegment]:
    outdir.mkdir(parents=True, exist_ok=True)
    plan = plan_exports(media, segments, outdir, export_formats, filename_fields,
                        overwrite=overwrite, skip_existing=skip_existing)
    source_id = FileRegistry.fingerprint(media)
    results = []
    for segment, fmt, output, signature, reuse in plan:
        target_rate = signature["sampleRate"]
        if reuse:
            logging.info("reusing verified output: %s", output)
        else:
            # Keep the original intact through FFmpeg failure or a failed copy fallback.
            temp = output.with_name(f".ocs-{uuid.uuid4().hex}{output.suffix}")
            try:
                if fmt in {"mp3", "wav"}:
                    render_audio(media, segment, temp, fmt)
                elif fmt in {"mp4", "flv"}:
                    render_video(media, segment, temp, fmt)
                elif fmt == "mkv-hires" and target_rate is not None:
                    render_pseudo_hires(media, segment, temp, target_rate)
                else:
                    raise WebUIError(f"不支持的导出格式：{fmt}")
                if not temp.is_file() or not temp.stat().st_size:
                    raise WebUIError(f"未能生成有效文件：{output.name}")
                if FileRegistry.fingerprint(media) != source_id:
                    raise WebUIError("导出期间源文件已变化，请刷新素材池后重新处理。")
                stamp = export_file_stamp(temp)
                if overwrite:
                    temp.replace(output)
                elif os.name == "nt":
                    temp.rename(output)  # Windows rename never replaces a competing destination.
                else:
                    os.link(temp, output)
                save_json(export_receipt_path(output), {"cut": signature, "file": stamp})
            except subprocess.CalledProcessError as exc:
                if b"empty output" in (exc.stderr or b"").lower():
                    raise WebUIError(f"「{output.name}」没有可导出的音频或画面，请检查选段时间和素材音轨。") from exc
                raise
            finally:
                remove_partial_output(temp)
        results.append(exported_segment(segment, output, fmt, reused=reuse))
    return results


def cut_worker(
    job_id: str,
    file_id: str,
    raw_segments: Any,
    *,
    overwrite: bool,
    move_source: bool,
    export_formats: list[str],
    filename_fields: list[str],
    webui_settings: dict[str, Any] | None = None,
    planned_directory: str | None = None,
    revision: str | None = None,
) -> dict[str, Any]:
    source = FILES.get(file_id)
    if move_source and isinstance(source, VirtualMedia):
        raise WebUIError("虚拟整场不支持移动原始分卷。")
    if revision is not None and draft_revision(file_id) != revision:
        raise WebUIError("草稿已变化，请重新审阅后再导出。")
    duration = media_duration_seconds(source)
    segments = validate_segments(raw_segments, duration, source)
    if not segments:
        raise WebUIError("当前素材没有可导出的选段。")
    saved = read_draft(file_id) or {}
    snapshot = {
        "duration": duration,
        "segments": segments,
        "settings": saved.get("settings") or effective_settings(),
        "updated": time.time(),
    }
    music_segments = [make_clip(segment, index) for index, segment in enumerate(segments)]
    output_dir = output_directory(source, webui_settings, reserve=True)
    if planned_directory is not None and str(output_dir) != planned_directory:
        raise WebUIError("目标目录已变化，请重新检查导出清单。")
    total_outputs = len(music_segments) * len(export_formats)
    labels = "、".join(EXPORT_FORMATS[item]["label"] for item in export_formats)
    JOBS.update(job_id, phase="cut", progress=20, message=f"正在导出 {labels}，共 {total_outputs} 个文件")
    output = cut_webui_export_segments(
        source,
        music_segments,
        outdir=output_dir,
        export_formats=export_formats,
        filename_fields=filename_fields,
        overwrite=overwrite,
        skip_existing=True,
    )
    JOBS.update(job_id, phase="report", progress=88, message="正在写入剪切报告")
    write_reports(source, output, REPORT_DIR)
    JOBS.update(job_id, phase="draft", progress=92, message="正在导出便携草稿")
    portable_draft_file = export_portable_draft(file_id, webui_settings, snapshot=snapshot)
    recycled_to = None
    if move_source:
        if revision is not None and draft_revision(file_id) != revision:
            raise WebUIError("导出期间草稿已变化，已保留原片。")
        if isinstance(source, VirtualMedia) or FILES.get(file_id) != source or not source.is_relative_to(INPUT_DIR.resolve()):
            raise WebUIError("原片已变化或不属于 input，未移动素材。")
        JOBS.update(job_id, phase="recycle", progress=95, message="正在将源文件移入 recycle")
        with exclusive(EXTERNAL_SOURCES_PATH.with_suffix(".lock")):
            if any(file_id in j["fileIds"] for j in read_joins()):
                raise WebUIError("原片被虚拟整场引用，已保留原片。请通过整场的「完成审阅」处理。")
            recycled_to = str(move_to_recycle(source, RECYCLE_DIR))
    return {
        "fileId": file_id,
        "outputs": [asdict(segment) | {"duration": segment.duration} for segment in output],
        "draftFile": str(portable_draft_file),
        "recycledTo": recycled_to,
    }


def cut_one_worker(
    job_id: str,
    file_id: str,
    raw_segment: Any,
    *,
    segment_index: int,
    overwrite: bool,
    export_formats: list[str],
    filename_fields: list[str],
    webui_settings: dict[str, Any] | None = None,
    planned_directory: str | None = None,
    revision: str | None = None,
) -> dict[str, Any]:
    source = FILES.get(file_id)
    if revision is not None and draft_revision(file_id) != revision:
        raise WebUIError("草稿已变化，请重新审阅后再导出。")
    duration = media_duration_seconds(source)
    if segment_index < 0 or segment_index > 9999:
        raise WebUIError("选段序号不正确。")
    segments = validate_segments([raw_segment], duration, source)
    segment = segments[0]
    music_segment = make_clip(segment, segment_index)
    output_dir = output_directory(source, webui_settings, reserve=True)
    if planned_directory is not None and str(output_dir) != planned_directory:
        raise WebUIError("目标目录已变化，请重新检查导出清单。")
    labels = "、".join(EXPORT_FORMATS[item]["label"] for item in export_formats)
    JOBS.update(job_id, phase="cut", progress=20, message=f"正在单独导出第 {segment_index + 1} 段：{labels}")
    output = cut_webui_export_segments(
        source,
        [music_segment],
        outdir=output_dir,
        export_formats=export_formats,
        filename_fields=filename_fields,
        overwrite=overwrite,
        skip_existing=True,
    )
    return {
        "fileId": file_id,
        "segmentIndex": segment_index,
        "outputs": [asdict(item) | {"duration": item.duration} for item in output],
    }


def clear_preview_cache() -> None:
    if not CACHE_DIR.exists():
        return
    protected = active_cache_ids()
    with CACHE_CLEANUP_LOCK:
        for child in CACHE_DIR.iterdir():
            if child.name in protected:
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()


def resolve_preview_file(file_id: str, part: int = 0) -> tuple[Path, dict[str, Any]]:
    source = FILES.get(file_id)
    if isinstance(source, VirtualMedia):
        if not 0 <= part < len(source.ids):
            raise WebUIError("分卷序号无效。")
        touch_cache_entry(file_id)
        return resolve_preview_file(source.ids[part])
    if part:
        raise WebUIError("该文件不是虚拟整场。")
    metadata_file = active_preview_metadata_path(file_id)
    if not metadata_file.exists():
        if LOW_SPEC_PREVIEW_MODE:
            raise WebUIError("请先准备流畅预览或点击“分析”。")
        probe = probe_media(source)
        if browser_direct_playable(source, probe):
            return source, write_preview_metadata(file_id, source, probe, source)
        raise WebUIError("请先点击“分析”，生成浏览器可播放的预览。")
    metadata = load_json(metadata_file)
    if LOW_SPEC_PREVIEW_MODE:
        expected = int(effective_low_spec_settings()["low-spec-preview-video-maxrate-kbps"])
        if int(metadata.get("videoMaxrateKbps", -1)) != expected:
            raise WebUIError("流畅预览码率已变更，请重新准备预览。")
    touch_cache_entry(file_id)
    if metadata.get("direct"):
        return source, metadata
    target_dir = low_spec_preview_dir(file_id) if LOW_SPEC_PREVIEW_MODE else cache_path(file_id)
    preview = target_dir / str(metadata.get("mediaFile", ""))
    if not preview.is_file():
        raise WebUIError("预览缓存不存在，请重新分析。")
    return preview, metadata


class WebUIHandler(BaseHTTPRequestHandler):
    server_version = f"ChunchongShiyin/{APP_VERSION}"

    def log_message(self, format_string: str, *args: Any) -> None:
        logging.info("%s - %s", self.address_string(), format_string % args)

    def send_json(self, value: Any, status: int = 200) -> None:
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json_attachment(self, value: Any, filename: str) -> None:
        body = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
        if len(body) > PORTABLE_DRAFT_MAX_BYTES:
            raise WebUIError("便携草稿超过 2 MB，无法导出。")
        encoded_filename = quote(filename, safe="")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header(
            "Content-Disposition",
            f"attachment; filename=\"draft.ocs-draft.json\"; filename*=UTF-8''{encoded_filename}",
        )
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self, limit: int = PORTABLE_DRAFT_MAX_BYTES) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > limit:
            raise WebUIError("请求内容过大，请选择不超过 12 MB 的图片。" if limit == skins.MAX_REQUEST else "请求内容过大。")
        if length == 0:
            return {}
        try:
            value = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WebUIError("请求 JSON 格式不正确。") from exc
        if not isinstance(value, dict):
            raise WebUIError("请求 JSON 必须是对象。")
        return value

    def dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if method == "POST" and path in {"/api/analyze", "/api/analyze-batch", "/api/jobs/resume", "/api/recognize-one"}:
            host = self.headers.get("Host")
            origin = self.headers.get("Origin")
            local_hosts = {f"{name}:{self.server.server_port}" for name in ("127.0.0.1", "localhost")}
            if host not in local_hosts or (origin and origin != f"http://{host}") or self.headers.get_content_type() != "application/json":
                raise WebUIError("请从本机工作台提交 JSON 识别请求。")
        if method == "GET" and path == "/api/files":
            self.send_json(files_payload())
        elif method == "GET" and path == "/api/skins":
            self.send_json(skins.visible(skin_dir(), read_skins()))
        elif method == "PUT" and path == "/api/skins":
            settings = save_skin(self.read_json(skins.MAX_REQUEST))
            self.send_json(skins.visible(skin_dir(), settings))
        elif method == "GET" and path.startswith("/api/skins/"):
            name = path.removeprefix("/api/skins/")
            if not any(name in skins.artwork_names(s) for s in read_skins()["items"].values()):
                raise FileNotFoundError
            try:
                image = skins.asset(skin_dir(), name)
            except ValueError as exc:
                raise FileNotFoundError from exc
            self.send_file(image, artwork=True)
        elif method == "PUT" and path == "/api/profiles":
            self.send_json(update_profile(self.read_json()))
        elif method == "DELETE" and path == "/api/profiles":
            self.send_json(update_profile(self.read_json(), remove=True))
        elif method == "POST" and path == "/api/joins":
            self.send_json(create_join(self.read_json()), HTTPStatus.CREATED)
        elif method == "DELETE" and path.startswith("/api/joins/"):
            self.send_json(remove_join(path.rsplit("/", 1)[-1]))
        elif method == "POST" and path in {"/api/review/plan", "/api/review/finish"}:
            host = self.headers.get("Host")
            if (host not in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
                    or self.headers.get("Origin") != f"http://{host}"
                    or self.headers.get_content_type() != "application/json"
                    or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
                raise WebUIError("请从本机工作台完成审阅。")
            payload = self.read_json(4096)
            self.send_json(finish_preview(payload) if path.endswith("/plan") else finish_review(payload))
        elif method == "POST" and path == "/api/sources/browse-files":
            with DIALOG_LOCK:
                from tkinter import filedialog
                selected = filedialog.askopenfilenames(title="选择录播文件", initialdir=str(INPUT_DIR),
                    filetypes=[("音视频", " ".join("*" + ext for ext in sorted(DEFAULT_MEDIA_EXTENSIONS)))])
            self.send_json(register_external_sources(list(selected)) if selected else {"cancelled": True})
        elif method == "POST" and path == "/api/sources/browse-folder":
            self.send_json(browse_and_register_source_folder())
        elif method == "POST" and path == "/api/sources":
            payload = self.read_json()
            self.send_json(register_external_sources(payload.get("paths", "")), HTTPStatus.CREATED)
        elif method == "DELETE" and path.startswith("/api/sources/"):
            self.send_json(remove_external_source(path.rsplit("/", 1)[-1]))
        elif method == "POST" and path == "/api/config/browse-output-dir":
            self.send_json(browse_output_directory(self.read_json().get("outdir")))
        elif method == "POST" and path == "/api/drafts/import":
            payload = self.read_json()
            result = import_portable_draft(
                str(payload.get("fileId", "")),
                payload.get("portableDraft"),
                overwrite=bool(payload.get("overwrite", False)),
                force_mismatch=bool(payload.get("forceMismatch", False)), expected=payload.get("revision"),
            )
            self.send_json(result)
        elif method == "POST" and path == "/api/drafts/export":
            payload = self.read_json()
            file_id = str(payload.get("fileId", ""))
            webui_settings = export_preferences(file_id, payload.get("webuiSettings"))
            output = export_portable_draft(file_id, webui_settings)
            self.send_json({"outputFile": str(output)})
        elif method == "GET" and path == "/api/config":
            config = load_config(CONFIG_PATH)
            self.send_json(
                {
                    "version": APP_VERSION,
                    "settings": effective_settings(),
                    "defaults": CONFIG_DEFAULTS,
                    "lowSpecPreviewMode": LOW_SPEC_PREVIEW_MODE,
                    "lowSpecSettings": effective_low_spec_settings(),
                    "lowSpecDefaults": LOW_SPEC_CONFIG_DEFAULTS,
                    "webuiSettings": effective_webui_settings(),
                    "recognitionInstalled": music_component.ready(),
                    "webuiDefaults": WEBUI_CONFIG_DEFAULTS,
                    "overwrite": bool(config.get("overwrite", False)),
                }
            )
        elif method == "PUT" and path in {"/api/config", "/api/config/validate"}:
            payload = self.read_json()
            self.send_json(save_configuration(payload, persist=path == "/api/config"))
        elif method == "POST" and path == "/api/preview":
            payload = self.read_json()
            file_id = str(payload.get("fileId", ""))
            source = FILES.get(file_id)
            existing = JOBS.find_active("preview", fileId=file_id)
            if existing:
                self.send_json({"jobId": existing["id"], "existing": True}, HTTPStatus.ACCEPTED)
                return
            job_id = JOBS.create(
                "preview",
                lambda current_job: preview_worker(current_job, file_id),
                fileId=file_id,
                title=f"预览：{source.name}",
            )
            self.send_json({"jobId": job_id}, HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/recognize-one":
            self.send_json(recognize_one(self.read_json()))
        elif method == "POST" and path == "/api/analyze":
            payload = self.read_json()
            if payload.get("compareOnly", False) is not False:
                raise WebUIError("分段已统一使用 V2，旧版对比请求未执行。请刷新页面。")
            file_id = str(payload.get("fileId", ""))
            source = FILES.get(file_id)
            settings = validate_settings(payload.get("settings") or effective_settings())
            webui_settings = analysis_preferences(payload)
            job_id = submit_analysis([file_id], settings, webui_settings, single=True,
                                     use_draft_settings=payload.get("useDraftSettings") is True,
                                     profile_revision=payload.get("profileRevision"),
                                     overwrite=bool(payload.get("overwriteDrafts")),
                                     revisions={file_id: payload["revision"]} if "revision" in payload else None)
            self.send_json({"jobId": job_id}, HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/analyze-batch":
            payload = self.read_json()
            ids = payload.get("fileIds")
            if not isinstance(ids, list) or payload.get("compareOnly"):
                raise WebUIError("请选择素材并使用新版分段。")
            requested = payload.get("revisions")
            if requested is not None and not isinstance(requested, dict):
                raise WebUIError("草稿版本信息格式不正确。")
            job_id = submit_analysis(ids, validate_settings(payload.get("settings") or effective_settings()),
                                     analysis_preferences(payload), profile_revision=payload.get("profileRevision"),
                                     overwrite=bool(payload.get("overwriteDrafts")), revisions=requested)
            self.send_json({"jobId": job_id}, HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/jobs/resume":
            payload = self.read_json()
            key = resume_analysis(str(payload.get("jobId")), allow_network=payload.get("allowNetwork") is True)
            self.send_json({"jobId": key}, HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/export/plan":
            self.send_json(preview_export(self.read_json()))
        elif method == "POST" and path == "/api/cut":
            payload = self.read_json()
            file_id = str(payload.get("fileId", ""))
            source = FILES.get(file_id)
            segments = payload.get("segments")
            overwrite = bool(payload.get("overwrite", False))
            move_source = bool(payload.get("moveSource", False))
            if move_source and (isinstance(source, VirtualMedia) or not source.is_relative_to(INPUT_DIR.resolve())):
                raise WebUIError("导出不能移动外部或虚拟录播，请单独使用「完成审阅」。")
            if move_source and any(file_id in j["fileIds"] for j in read_joins()):
                raise WebUIError("原片被虚拟整场引用，不能随导出移动。")
            pseudo_hires = bool(payload.get("pseudoHires", False))
            export_formats = validate_export_formats(payload.get("exportFormats"), pseudo_hires=pseudo_hires)
            filename_fields = validate_filename_fields(payload.get("filenameFields"))
            webui_settings = export_preferences(file_id, payload.get("webuiSettings"))
            job_id = JOBS.create(
                "cut",
                lambda current_job: cut_worker(
                    current_job,
                    file_id,
                    segments,
                    overwrite=overwrite,
                    move_source=move_source,
                    export_formats=export_formats,
                    filename_fields=filename_fields,
                    webui_settings=webui_settings,
                    planned_directory=payload.get("plannedDirectory"),
                    revision=payload.get("revision"),
                ),
                fileId=file_id,
                title=f"整体导出：{source.name}",
            )
            self.send_json({"jobId": job_id}, HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/cut-one":
            payload = self.read_json()
            file_id = str(payload.get("fileId", ""))
            source = FILES.get(file_id)
            try:
                segment_index = int(payload.get("segmentIndex"))
            except (TypeError, ValueError) as exc:
                raise WebUIError("选段序号不正确。") from exc
            segment = payload.get("segment")
            overwrite = bool(payload.get("overwrite", False))
            pseudo_hires = bool(payload.get("pseudoHires", False))
            export_formats = validate_export_formats(payload.get("exportFormats"), pseudo_hires=pseudo_hires)
            filename_fields = validate_filename_fields(payload.get("filenameFields"))
            webui_settings = export_preferences(file_id, payload.get("webuiSettings"))
            job_id = JOBS.create(
                "cut-one",
                lambda current_job: cut_one_worker(
                    current_job,
                    file_id,
                    segment,
                    segment_index=segment_index,
                    overwrite=overwrite,
                    export_formats=export_formats,
                    filename_fields=filename_fields,
                    webui_settings=webui_settings,
                    planned_directory=payload.get("plannedDirectory"),
                    revision=payload.get("revision"),
                ),
                fileId=file_id,
                title=f"单段导出：{source.name}",
            )
            self.send_json({"jobId": job_id}, HTTPStatus.ACCEPTED)
        elif method == "POST" and path == "/api/jobs/open-folder":
            job = JOBS.get(str(self.read_json().get("jobId")))
            if job["kind"] == "finish" and job["status"] == "completed" and job["result"].get("folder"):
                directory = Path(job["result"]["folder"]).resolve()
                if directory.parent != RECYCLE_DIR.resolve() or not directory.is_dir():
                    raise WebUIError("回收目录已不存在。")
                os.startfile(str(directory))
                self.send_json({"ok": True})
                return
            if job["kind"] not in EXPORT_JOB_KINDS or job["status"] != "completed":
                raise WebUIError("该任务没有可打开的导出目录。")
            directory = Path(job["result"]["outputs"][0]["output_file"]).parent.resolve()
            if not directory.is_dir():
                raise WebUIError("导出目录已不存在。")
            os.startfile(str(directory))
            self.send_json({"ok": True})
        elif method == "POST" and path == "/api/cache/clear":
            clear_preview_cache()
            self.send_json({"ok": True})
        elif method == "GET" and path == "/api/jobs":
            jobs = JOBS.list()
            public = [{key: value for key, value in job.items() if key not in
                       {"traceback", "result", "settings", "revisions", "plans"}} for idx, job in enumerate(jobs)
                      if idx < 50 or job["status"] in {"running", "queued", "interrupted"}]
            self.send_json({"jobs": public})
        elif method == "GET" and path.startswith("/api/jobs/"):
            self.send_json({"job": JOBS.get(path.rsplit("/", 1)[-1])})
        elif method == "GET" and path.startswith("/api/insights/"):
            self.send_json(local_insights(path.rsplit("/", 1)[-1]))
        elif method == "GET" and path.startswith("/api/drafts/") and path.endswith("/export"):
            file_id = path.removeprefix("/api/drafts/").removesuffix("/export").rstrip("/")
            portable_draft = build_portable_draft(file_id)
            source = FILES.get(file_id)
            filename = f"{safe_stem(source.stem, limit=120)}.ocs-draft.json"
            self.send_json_attachment(portable_draft, filename)
        elif method == "GET" and path.startswith("/api/drafts/"):
            file_id = path.rsplit("/", 1)[-1]
            source = FILES.get(file_id)
            draft = read_draft(file_id, source=source)
            try:
                notes = read_notes(REPORT_DIR, draft)
            except (ValueError, KeyError, OSError, TypeError):
                logging.warning("Ignoring damaged agent notes for %s", file_id)
                notes = []
            self.send_json({"draft": draft, "notes": notes})
        elif method == "PUT" and path.startswith("/api/drafts/"):
            file_id = path.rsplit("/", 1)[-1]
            source = FILES.get(file_id)
            payload = self.read_json()
            duration = source.duration if isinstance(source, VirtualMedia) else float(payload.get("duration") or media_duration_seconds(source))
            draft = save_draft(file_id, source, duration, payload.get("segments"), payload.get("settings"), expected=payload.get("revision"))
            self.send_json({"draft": draft})
        elif method == "GET" and path.startswith("/api/media/"):
            file_id = path.rsplit("/", 1)[-1]
            part = parse_qs(parsed.query).get("part", ["0"])[0]
            if not re.fullmatch("[0-9]{1,3}", part):
                raise WebUIError("分卷序号无效。")
            with protect_cache(file_id), ExitStack() as stack:
                media, _ = resolve_preview_file(file_id, int(part))
                if media.is_relative_to(CACHE_DIR):
                    stack.enter_context(protect_cache(media.relative_to(CACHE_DIR).parts[0]))
                self.send_file(media, range_enabled=True)
        elif method == "GET" and path.startswith("/api/waveform/"):
            file_id = path.rsplit("/", 1)[-1]
            with protect_cache(file_id):
                FILES.get(file_id)
                output = waveform_path(file_id)
                if not output.exists():
                    raise WebUIError("请先点击“分析”，生成波形。")
                touch_cache_entry(file_id)
                self.send_file(output)
        elif method == "GET" and (path == "/" or path.startswith("/assets/")):
            relative = "index.html" if path == "/" else path.removeprefix("/assets/")
            static_file = (STATIC_DIR / relative).resolve()
            if STATIC_DIR.resolve() not in static_file.parents or not static_file.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self.send_file(static_file)
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_GET(self) -> None:
        self.handle_dispatch("GET")

    def do_POST(self) -> None:
        self.handle_dispatch("POST")

    def do_PUT(self) -> None:
        self.handle_dispatch("PUT")

    def do_DELETE(self) -> None:
        self.handle_dispatch("DELETE")

    def handle_dispatch(self, method: str) -> None:
        try:
            with JOBS.track_write() if method != "GET" else nullcontext():
                self.dispatch(method)
        except EXPECTED_DISCONNECT_ERRORS:
            logging.debug("client disconnected while handling %s %s", method, self.path)
        except JoinCompatibilityError as exc:
            self.send_json({"error": str(exc), "code": "incompatible_volumes"}, HTTPStatus.BAD_REQUEST)
        except (WebUIError, review_finish.FinishError) as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except FileNotFoundError:
            self.send_json({"error": "文件不存在。"}, HTTPStatus.NOT_FOUND)
        except subprocess.CalledProcessError as exc:
            message = exc.stderr.decode("utf-8", errors="replace").strip() if exc.stderr else str(exc)
            self.send_json({"error": f"ffmpeg 执行失败：{message[-1000:]}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        except Exception:
            logging.exception("request failed: %s %s", method, self.path)
            self.send_json({"error": "服务端处理失败，请查看 logs/bilisegment-webui.log。"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def send_file(self, path: Path, *, range_enabled: bool = False, artwork: bool = False) -> None:
        size = path.stat().st_size
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if artwork:
            content_type = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}[path.suffix]
        start = 0
        end = size - 1
        status = HTTPStatus.OK
        range_header = self.headers.get("Range") if range_enabled else None
        if range_header:
            match = re.match(r"bytes=(\d*)-(\d*)", range_header)
            if not match:
                self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                return
            if match.group(1):
                start = int(match.group(1))
            if match.group(2):
                end = min(int(match.group(2)), end)
            if start > end or start >= size:
                self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                return
            status = HTTPStatus.PARTIAL_CONTENT
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        if artwork:
            self.send_header("Cache-Control", "private, max-age=86400, immutable")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Accept-Ranges", "bytes")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining:
                chunk = handle.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except EXPECTED_DISCONNECT_ERRORS:
                    logging.debug("client disconnected while streaming %s", path)
                    return
                remaining -= len(chunk)


def configure_logging() -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.FileHandler(LOG_FILE, encoding="utf-8")]
    if sys.__stderr__ is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-8s %(message)s",
        handlers=handlers,
    )


def find_port(start: int) -> int:
    for port in range(start, start + 100):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                candidate.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                candidate.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise WebUIError("找不到可用端口。")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} · 本地录播工作台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--low-spec-preview", action="store_true", help="Generate a 480p low-bitrate preview proxy for smoother review.")
    return parser.parse_args(argv)


def create_server(args: argparse.Namespace) -> ThreadingHTTPServer:
    set_low_spec_preview_mode(args.low_spec_preview)
    configure_logging()
    JOBS.directory = REPORT_DIR / "webui-jobs"
    ensure_ffmpeg()
    cleanup_preview_cache()
    server = ThreadingHTTPServer(("127.0.0.1", find_port(args.port)), WebUIHandler)
    logging.info("%s WebUI: http://127.0.0.1:%d/", APP_NAME, server.server_port)
    return server


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    server = create_server(args)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"{APP_NAME} WebUI: {url}")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nWebUI stopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
