# SPDX-License-Identifier: MPL-2.0
"""Shared CLI/WebUI inference. Cache model evidence, never edited or named clips."""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any, Callable, NamedTuple

from .bilisegment_core import (
    ANALYSIS_CONTEXT_SECONDS, PCM_RATE, MusicSegment, analysis_limits, available_memory_mb,
    decode_pcm, extract_music_segments, pcm_windows, run_ina_segmentation,
)
from .virtual_media import Media
from .ced_assist import (
    LABELS_SHA256, WEIGHTS_SHA256, CedAssistant, Scores, correct_segments,
)


ROOT = Path(__file__).resolve().parents[1]
INA_MODEL = ROOT / "python/Lib/site-packages/inaSpeechSegmenter/models/keras_speech_music_cnn.hdf5"
Progress = Callable[[float, float], None]


class AnalysisResult(NamedTuple):
    segments: list[MusicSegment]
    scores: list[Scores]
    cache_hits: dict[str, bool]


def media_id(path: Path, input_dir: Path) -> str:
    stat = path.stat()
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(input_dir.resolve()).as_posix()
    except ValueError:
        relative = resolved.as_posix()
    raw = f"{relative}\0{stat.st_size}\0{stat.st_mtime_ns}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _checksum(rows: list) -> str:
    encoded = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def _load(path: Path, key: dict) -> list | None:
    if not path.is_file():
        return None
    try:
        cached = json.loads(path.read_bytes())
        if cached["key"] != key:
            return None
        rows = cached["rows"]
        if not isinstance(rows, list) or not rows or _checksum(rows) != cached["sha256"]:
            raise ValueError("invalid analysis cache")
        if path.stem == "ced":
            if not all(len(row) == 3 and all(0 <= n <= 1 for n in row) for row in rows):
                raise ValueError("invalid CED scores")
            return [Scores(*row) for row in rows]
        if not all(len(row) == 3 and isinstance(row[0], str) and 0 <= row[1] < row[2] for row in rows):
            raise ValueError("invalid INA timeline")
        return [tuple(row) for row in rows]
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        logging.warning("Ignoring damaged raw analysis cache: %s", path)
        return None


def _ced_key(stat, duration: float) -> dict:
    return {"size": stat.st_size, "mtime": stat.st_mtime_ns, "duration": duration,
            "rate": PCM_RATE, "context": ANALYSIS_CONTEXT_SECONDS, "revision": "ced-4s-hop1-v1",
            "weights": WEIGHTS_SHA256, "labels": LABELS_SHA256}


def cached_scores(source: Media, duration: float, cache_dir: Path) -> list[Scores]:
    return _load(cache_dir / "ced.json", _ced_key(source.stat(), duration)) or []


def _save(path: Path, key: dict, rows: list) -> None:
    temp = path.with_name(f".ocs-{uuid.uuid4().hex}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"key": key, "rows": rows, "sha256": _checksum(rows)}
        temp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        temp.replace(path)
    except OSError:
        logging.warning("Could not cache model output: %s", path, exc_info=True)
    finally:
        with suppress(OSError):
            temp.unlink(missing_ok=True)


def analyze_recording(
    source: Media, *, settings: dict[str, Any], duration: float,
    cache_dir: Path, ina_progress: Progress | None = None, ced_progress: Progress | None = None,
) -> AnalysisResult:
    stat = source.stat()
    available = available_memory_mb()
    window, batch = analysis_limits(int(settings["max-segment-length"]), int(settings["batch-size"]), available)
    energy = float(settings["energy-ratio"])
    # Only inference inputs belong in these keys. Bump the respective revision
    # when extraction changes; changing fusion, padding or naming costs no inference.
    common = {"size": stat.st_size, "mtime": stat.st_mtime_ns, "duration": duration,
              "rate": PCM_RATE, "context": ANALYSIS_CONTEXT_SECONDS}
    ina_key = {**common, "revision": "ina-sm-v1", "window": window, "batch": batch, "energy": energy,
               "weights": hashlib.sha256(INA_MODEL.read_bytes()).hexdigest() if INA_MODEL.is_file() else None}
    ced_key = _ced_key(stat, duration)
    ina_path, ced_path = cache_dir / "ina.json", cache_dir / "ced.json"
    labels = _load(ina_path, ina_key) if ina_key["weights"] else None
    scores = _load(ced_path, ced_key)
    hits = {"ina": labels is not None, "ced": scores is not None}
    logging.info("raw analysis cache hits: %s for %s", hits, source.name)
    assistant = CedAssistant(ced_progress) if scores is None else None
    if labels is None:
        labels = run_ina_segmentation(
            source, batch_size=batch, energy_ratio=energy, max_segment_seconds=window,
            available_mb=available, progress=ina_progress, pcm_observer=assistant.scan if assistant else None,
        )
    elif assistant:
        # An earlier INA-only run already populated its timeline.
        with decode_pcm(source) as stream:
            for block in pcm_windows(stream, window):
                assistant.scan(*block)
    if assistant:
        scores = assistant.scores
        del assistant
    current = source.stat()
    if (stat.st_size, stat.st_mtime_ns) != (current.st_size, current.st_mtime_ns):
        raise RuntimeError("录播在分析期间发生变化，请刷新素材池后重试。")
    if not hits["ina"] and ina_key["weights"]:
        _save(ina_path, ina_key, labels)
    if scores and not hits["ced"]:
        _save(ced_path, ced_key, scores)

    final_min = int(settings["final-min-length"])
    baseline = extract_music_segments(
        labels, min_music_seconds=int(settings["min-music-length"]),
        final_min_seconds=final_min, connect_seconds=int(settings["connect-gap"]),
        start_padding_seconds=int(settings["start-padding"]), end_padding_seconds=int(settings["end-padding"]),
        duration=duration,
    )
    segments = correct_segments(baseline, scores, final_min_seconds=final_min)
    return AnalysisResult(segments, scores, hits)
