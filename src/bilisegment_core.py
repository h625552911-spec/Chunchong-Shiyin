# SPDX-License-Identifier: MPL-2.0
from __future__ import annotations

import csv
import gc
import json
import logging
import math
import os
import re
import subprocess
import shutil
import sys
import tempfile
import wave
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Iterable, Iterator, Sequence

from .virtual_media import Media, VirtualMedia, ffmpeg_input


# Console tools launched from pythonw would otherwise each open a new CMD window.
CHILD_CREATION_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if Path(sys.executable).name.lower() == "pythonw.exe" else 0

DEFAULT_MEDIA_EXTENSIONS = {
    ".mp4",
    ".mkv",
    ".flv",
    ".mov",
    ".avi",
    ".webm",
    ".mp3",
    ".m4a",
    ".wav",
    ".flac",
    ".aac",
    ".ogg",
}

DEFAULT_MAX_SEGMENT_SECONDS = 600
ANALYSIS_CONTEXT_SECONDS = 4
PCM_RATE = 16000
DEFAULT_MIN_MUSIC_SECONDS = 40
DEFAULT_FINAL_MIN_SECONDS = 60
DEFAULT_CONNECT_SECONDS = 10
DEFAULT_START_PADDING_SECONDS = 1
DEFAULT_END_PADDING_SECONDS = 4
DEFAULT_ENERGY_RATIO = 0.02
DEFAULT_BATCH_SIZE = 128
ANALYSIS_DEFAULTS = {
    "batch-size": DEFAULT_BATCH_SIZE,
    "energy-ratio": DEFAULT_ENERGY_RATIO,
    "max-segment-length": DEFAULT_MAX_SEGMENT_SECONDS,
    "min-music-length": DEFAULT_MIN_MUSIC_SECONDS,
    "final-min-length": DEFAULT_FINAL_MIN_SECONDS,
    "connect-gap": DEFAULT_CONNECT_SECONDS,
    "start-padding": DEFAULT_START_PADDING_SECONDS,
    "end-padding": DEFAULT_END_PADDING_SECONDS,
}


class SegmentDependencyError(RuntimeError):
    pass


@dataclass
class MusicSegment:
    index: int
    start: float
    end: float
    start_timestamp: str
    end_timestamp: str
    output_file: str | None = None
    export_format: str = ""
    source_name: str = ""
    sequence: str = ""
    label: str = ""
    name: str = ""
    reused: bool = False

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def sec_to_timestamp(seconds: float | int | None) -> str:
    if seconds is None:
        return "infinity"
    hours, rest = divmod(round(seconds * 1000), 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    whole, fraction = divmod(rest, 1000)
    suffix = f".{fraction:03d}" if fraction else ""
    return f"{hours}:{minutes:02d}:{whole:02d}{suffix}"


def timestamp_to_sec(timestamp: str) -> float:
    parts = list(reversed(timestamp.split(":")))
    total = 0
    for power, part in enumerate(parts):
        total += float(part) * (60**power)
    return total


def safe_stem(name: str, limit: int = 90) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return (cleaned or "media")[:limit]


def safe_segment_name(name: str, limit: int = 80) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return cleaned[:limit]


def run_checked(cmd: Sequence[str], dry_run: bool = False) -> None:
    logging.info("running: %s", " ".join(cmd))
    if dry_run:
        return
    subprocess.run(cmd, check=True, creationflags=CHILD_CREATION_FLAGS)


def ensure_ffmpeg() -> None:
    for binary in ("ffmpeg", "ffprobe"):
        try:
            subprocess.run(
                [binary, "-version"],
                creationflags=CHILD_CREATION_FLAGS,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
        except (FileNotFoundError, subprocess.CalledProcessError) as exc:
            raise SegmentDependencyError(
                f"{binary} is required. Install ffmpeg and make sure {binary} is on PATH."
            ) from exc


def media_duration_seconds(media: Media) -> float:
    if isinstance(media, VirtualMedia):
        return media.duration
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media),
        ],
        creationflags=CHILD_CREATION_FLAGS,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    return float(result.stdout.strip())


def available_memory_mb() -> int:
    try:
        import psutil

        return psutil.virtual_memory().available // (1024 * 1024)
    except (ImportError, OSError, NotImplementedError):
        return 2048


def analysis_limits(window: int, batch: int, available_mb: int) -> tuple[int, int]:
    # Treat the configured window as an upper bound, including legacy 3600 s drafts.
    seconds, batch_limit = DEFAULT_MAX_SEGMENT_SECONDS, DEFAULT_BATCH_SIZE
    if available_mb < 2048:
        seconds, batch_limit = (120, 32)
    elif available_mb < 4096:
        seconds, batch_limit = (300, 64)
    if window > 0:
        seconds = min(window, seconds)
    return seconds, max(1, min(batch, batch_limit))


@contextmanager
def decode_pcm(media: Media, rate: int = PCM_RATE) -> Iterator[BinaryIO]:
    # One decoder per recording. Seeking separately for every block repeatedly
    # decodes the prefix of FLVs without a usable index.
    cmd = [
        "ffmpeg", "-nostdin", "-v", "error", *ffmpeg_input(media), "-vn",
        *(["-af", "aresample=async=1:first_pts=0", "-t", str(media.duration)]
          if isinstance(media, VirtualMedia) else []),
        "-ac", "1", "-ar", str(rate), "-f", "s16le", "pipe:1",
    ]
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=errors, creationflags=CHILD_CREATION_FLAGS
    ) as proc:
        assert proc.stdout is not None
        try:
            yield proc.stdout
            proc.stdout.close()
            if proc.wait():
                errors.seek(max(0, errors.tell() - 4096))
                detail = errors.read().decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"音频解码失败：{detail or media.name}")
        finally:
            if proc.poll() is None:
                proc.kill()


def pcm_windows(stream: BinaryIO, seconds: int) -> Iterator[tuple[float, float, float, bytes]]:
    """Return core bounds, left context duration, and a bounded PCM buffer."""
    bps = PCM_RATE * 2
    step = seconds * bps
    context = ANALYSIS_CONTEXT_SECONDS * bps
    position = 0
    left = pending = b""
    while True:
        pending += stream.read(step + context - len(pending))
        if not pending:
            break
        consumed = min(step, len(pending))
        yield position / bps, (position + consumed) / bps, len(left) / bps, left + pending
        left = (left + pending[:consumed])[-context:]
        pending = pending[consumed:]
        position += consumed


def run_ina_segmentation(
    media: Media,
    batch_size: int = DEFAULT_BATCH_SIZE,
    energy_ratio: float = DEFAULT_ENERGY_RATIO,
    max_segment_seconds: int = DEFAULT_MAX_SEGMENT_SECONDS,
    progress: Callable[[float, float], None] | None = None,
    pcm_observer: Callable[[float, float, float, bytes], None] | None = None,
    available_mb: int | None = None,
) -> list[tuple[str, float, float]]:
    try:
        from inaSpeechSegmenter import Segmenter
    except ImportError as exc:
        raise SegmentDependencyError(
            "inaSpeechSegmenter is required. Install dependencies with "
            "`python -m pip install -r requirements.txt`."
        ) from exc

    available = available_memory_mb() if available_mb is None else available_mb
    window, batch_size = analysis_limits(max_segment_seconds, batch_size, available)
    logging.info("analysis: available=%d MiB, window=%ds, batch=%d", available, window, batch_size)
    segmenter = Segmenter(
        ffmpeg=None,
        vad_engine="sm",
        detect_gender=False,
        energy_ratio=energy_ratio,
        batch_size=batch_size,
    )

    result: list[tuple[str, float, float]] = []
    try:
        with tempfile.TemporaryDirectory(prefix="ocs-") as temp, decode_pcm(media) as pcm:
            block = str(Path(temp) / "audio.wav")
            for start, end, lead, chunk in pcm_windows(pcm, window):
                logging.info("segmenting %s: %.3f to %.3f", media.name, start, end)
                if progress:
                    progress(start, end)
                with wave.open(block, "wb") as wav:
                    wav.setparams((1, 2, PCM_RATE, 0, "NONE", ""))
                    wav.writeframes(chunk)
                # The model sees both sides of a boundary, but each point on the
                # source timeline belongs to exactly one non-overlapping core.
                offset = start - lead
                for label, begin, stop in segmenter(block):
                    a = round(max(start, offset + begin), 3)
                    b = round(min(end, offset + stop), 3)
                    if b > a:
                        result.append((label, a, b))
                if pcm_observer is not None:
                    pcm_observer(start, end, lead, chunk)
                gc.collect()
        if not result:
            raise RuntimeError("没有可分析的音频，请检查素材音轨。")
        return result
    finally:
        del segmenter
        if "tensorflow" in sys.modules:
            sys.modules["tensorflow"].keras.backend.clear_session()
        gc.collect()


def extract_music_segments(
    segmentation: Sequence[tuple[str, float, float]],
    min_music_seconds: int = DEFAULT_MIN_MUSIC_SECONDS,
    final_min_seconds: int = DEFAULT_FINAL_MIN_SECONDS,
    connect_seconds: int = DEFAULT_CONNECT_SECONDS,
    start_padding_seconds: int = DEFAULT_START_PADDING_SECONDS,
    end_padding_seconds: int = DEFAULT_END_PADDING_SECONDS,
    duration: float | None = None,
) -> list[MusicSegment]:
    # Join contiguous model output before filtering. A short silent interruption
    # may bridge two short pieces, but speech must not count as silence.
    runs: list[tuple[float, float]] = []
    silence_only = False
    for label, start, end in segmentation:
        if label != "music":
            if label != "noEnergy":
                silence_only = False
            continue
        gap = round(start - runs[-1][1], 3) if runs else math.inf
        if gap <= 0 or (silence_only and gap < min(4, connect_seconds)):
            runs[-1] = (runs[-1][0], max(runs[-1][1], end))
        else:
            runs.append((start, end))
        silence_only = True

    candidates: list[tuple[float, float]] = []
    for start, end in runs:
        if round(end - start, 3) <= min_music_seconds:
            continue
        if candidates and round(start - candidates[-1][1], 3) < connect_seconds:
            candidates[-1] = (candidates[-1][0], end)
        else:
            candidates.append((start, end))

    limit = duration if duration is not None else math.inf
    padded = [
        [max(0.0, a - start_padding_seconds), min(limit, b + end_padding_seconds)]
        for a, b in candidates
    ]
    for i in range(1, len(padded)):
        previous, current = padded[i - 1], padded[i]
        if previous[1] > current[0]:
            midpoint = (candidates[i - 1][1] + candidates[i][0]) / 2
            previous[1] = current[0] = min(previous[1], max(current[0], midpoint))

    segments: list[MusicSegment] = []
    for start, end in padded:
        start, end = round(start, 3), round(end, 3)
        if round(end - start, 3) <= final_min_seconds:
            continue
        index = len(segments)
        segments.append(
            MusicSegment(
                index=index,
                start=start,
                end=end,
                start_timestamp=sec_to_timestamp(start),
                end_timestamp=sec_to_timestamp(end),
            )
        )
    return segments


def cut_segments(
    media: Path,
    segments: Iterable[MusicSegment],
    outdir: Path,
    audio_only: bool = True,
    overwrite: bool = False,
    skip_existing: bool = False,
    dry_run: bool = False,
) -> list[MusicSegment]:
    outdir.mkdir(parents=True, exist_ok=True)
    stem = safe_stem(media.stem)
    source_ext = media.suffix
    results: list[MusicSegment] = []

    for segment in segments:
        ext = ".mp3" if audio_only else source_ext
        segment_label = safe_segment_name(segment.label, limit=110)
        segment_name = safe_segment_name(segment.name)
        fallback_label = f"{stem}_{segment.index:02d}_{segment.start_timestamp.replace(':', '-')}_{segment.end_timestamp.replace(':', '-')}"
        base_name = segment_label or fallback_label
        name_suffix = f"_{segment_name}" if segment_name else ""
        output = outdir / f"{base_name}{name_suffix}{ext}"
        if output.exists() and not overwrite and skip_existing:
            logging.info("reusing existing output: %s", output)
            segment.output_file = str(output)
            results.append(segment)
            continue
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-y" if overwrite else "-n",
            "-ss",
            segment.start_timestamp,
            "-to",
            segment.end_timestamp,
            "-i",
            str(media),
            "-reset_timestamps",
            "1",
        ]
        if audio_only:
            cmd += ["-vn", "-ab", "320k"]
        else:
            cmd += ["-c:v", "copy", "-c:a", "copy"]
        cmd.append(str(output))
        run_checked(cmd, dry_run=dry_run)
        segment.output_file = str(output)
        results.append(segment)
    return results


def load_existing_report_entries(report_dir: Path) -> list[dict[str, object]]:
    report_dir.mkdir(parents=True, exist_ok=True)
    aggregate_path = report_dir / "bilisegment_segments.json"
    if not aggregate_path.exists():
        return []
    try:
        data = json.loads(aggregate_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logging.warning("ignoring invalid aggregate report: %s", aggregate_path)
        return []
    entries = data.get("media", [])
    if not isinstance(entries, list):
        return []
    return entries


def write_reports(media: Media, segments: Sequence[MusicSegment], report_dir: Path) -> None:
    report_dir.mkdir(parents=True, exist_ok=True)
    rows = [asdict(segment) | {"duration": segment.duration} for segment in segments]
    intervals = {(s.index, s.start, s.end) for s in segments}

    media_key = str(media)
    entries = [
        entry
        for entry in load_existing_report_entries(report_dir)
        if entry.get("media") != media_key
    ]
    entries.append(
        {
            "media": media_key,
            "media_name": media.name,
            "segment_count": len(intervals),
            "output_count": len(rows),
            "clip_duration": round(sum(end - start for _, start, end in intervals), 3),
            "segments": rows,
        }
    )
    entries.sort(key=lambda entry: str(entry.get("media_name", "")))

    json_path = report_dir / "bilisegment_segments.json"
    json_path.write_text(
        json.dumps(
            {
                "media": entries,
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding="utf-8",
    )

    csv_path = report_dir / "bilisegment_segments.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "media_name",
                "media",
                "index",
                "start_timestamp",
                "end_timestamp",
                "duration",
                "source_name",
                "sequence",
                "label",
                "name",
                "export_format",
                "output_file",
                "reused",
            ],
        )
        writer.writeheader()
        for entry in entries:
            segments_value = entry.get("segments", [])
            if not segments_value:
                writer.writerow(
                    {
                        "media_name": entry.get("media_name", ""),
                        "media": entry.get("media", ""),
                        "index": "",
                        "start_timestamp": "",
                        "end_timestamp": "",
                        "duration": "",
                        "source_name": "",
                        "sequence": "",
                        "label": "",
                        "name": "",
                        "export_format": "",
                        "output_file": "",
                        "reused": "",
                    }
                )
                continue
            for row in segments_value:
                writer.writerow(
                    {
                        "media_name": entry.get("media_name", ""),
                        "media": entry.get("media", ""),
                        "index": row["index"],
                        "start_timestamp": row["start_timestamp"],
                        "end_timestamp": row["end_timestamp"],
                        "duration": row["duration"],
                        "source_name": row.get("source_name", ""),
                        "sequence": row.get("sequence", ""),
                        "label": row.get("label", ""),
                        "name": row.get("name", ""),
                        "export_format": row.get("export_format", ""),
                        "output_file": row["output_file"],
                        "reused": row.get("reused", False),
                    }
                )


def find_media_files(input_dir: Path, recursive: bool, extensions: set[str] | None = None) -> list[Path]:
    exts = extensions or DEFAULT_MEDIA_EXTENSIONS
    pattern = "**/*" if recursive else "*"
    return sorted(
        path
        for path in input_dir.glob(pattern)
        if path.is_file() and path.suffix.lower() in exts
    )


def unique_destination(path: Path) -> Path:
    if not path.exists():
        return path
    for index in range(1, 10000):
        candidate = path.with_name(f"{path.stem}_{index:03d}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"could not find a free destination name for {path}")


def move_to_recycle(media: Path, recycle_dir: Path) -> Path:
    recycle_dir.mkdir(parents=True, exist_ok=True)
    destination = unique_destination(recycle_dir / media.name)
    shutil.move(str(media), str(destination))
    logging.info("moved processed media to %s", destination)
    return destination
