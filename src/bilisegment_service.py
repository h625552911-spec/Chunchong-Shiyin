# SPDX-License-Identifier: MPL-2.0
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

import yaml

from .analysis_cache import analyze_recording, media_id
from .bilisegment_core import (
    ANALYSIS_DEFAULTS,
    SegmentDependencyError,
    cut_segments,
    ensure_ffmpeg,
    find_media_files,
    media_duration_seconds,
    move_to_recycle,
    write_reports,
)


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "config" / "bilisegment.yaml"


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def configure_logging(log_file: Path | None = None, verbose: bool = False) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-8s %(message)s",
        handlers=handlers,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Segment local media files into detected music clips."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--input-dir", type=Path)
    parser.add_argument("--media", type=Path, nargs="+")
    parser.add_argument("--outdir", type=Path)
    parser.add_argument("--report-dir", type=Path)
    parser.add_argument("--recycle-dir", type=Path)
    parser.add_argument("--recursive", action="store_true", default=None)
    parser.add_argument(
        "--audio-only",
        action="store_true",
        default=None,
        help="cut mp3 audio clips instead of video clips",
    )
    parser.add_argument("--overwrite", action="store_true", default=None)
    parser.add_argument("--keep-input", action="store_true", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--batch-size", type=int)
    parser.add_argument("--energy-ratio", type=float)
    parser.add_argument("--max-segment-length", type=int)
    parser.add_argument("--min-music-length", type=int)
    parser.add_argument("--final-min-length", type=int)
    parser.add_argument("--connect-gap", type=int)
    parser.add_argument("--start-padding", type=int)
    parser.add_argument("--end-padding", type=int)
    return parser


def cfg_get(args: argparse.Namespace, config: dict[str, Any], key: str, default: Any) -> Any:
    arg_name = key.replace("-", "_")
    value = getattr(args, arg_name, None)
    if value is not None:
        return value
    return config.get(key, default)


def resolve_paths(args: argparse.Namespace, config: dict[str, Any]) -> tuple[list[Path], Path, Path, Path]:
    input_dir = cfg_get(args, config, "input-dir", ROOT / "input")
    outdir = cfg_get(args, config, "outdir", ROOT / "output") or ROOT / "output"
    report_dir = cfg_get(args, config, "report-dir", ROOT / "data")
    recycle_dir = cfg_get(args, config, "recycle-dir", ROOT / "recycle")

    input_dir = Path(input_dir)
    outdir = Path(outdir)
    report_dir = Path(report_dir)
    recycle_dir = Path(recycle_dir)

    if args.media:
        media_files = [path.resolve() for path in args.media]
    else:
        recursive = bool(cfg_get(args, config, "recursive", False))
        media_files = find_media_files(input_dir, recursive=recursive)

    return media_files, outdir, report_dir, recycle_dir


def process_media(
    media: Path,
    outdir: Path,
    report_dir: Path,
    recycle_dir: Path,
    args: argparse.Namespace,
    config: dict[str, Any],
) -> int:
    if not media.exists():
        logging.error("media file does not exist: %s", media)
        return 1

    duration = media_duration_seconds(media)
    settings = {key: cfg_get(args, config, key, default) for key, default in ANALYSIS_DEFAULTS.items()}
    result = analyze_recording(
        media, settings=settings, duration=duration,
        cache_dir=report_dir / "webui-cache" / media_id(media, ROOT / "input") / "analysis",
    )
    segments = result.segments
    logging.info("%s: detected %d music segments", media.name, len(segments))

    cut = cut_segments(
        media,
        segments,
        outdir=outdir / media.stem,
        audio_only=bool(cfg_get(args, config, "audio-only", False)),
        overwrite=bool(cfg_get(args, config, "overwrite", False)),
        dry_run=args.dry_run,
    )
    write_reports(media, cut, report_dir)
    if not bool(cfg_get(args, config, "keep-input", False)) and not args.dry_run:
        move_to_recycle(media, recycle_dir)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(args.config)
    configure_logging(
        Path(config.get("log-file", ROOT / "logs" / "bilisegment.log")),
        verbose=args.verbose,
    )

    try:
        ensure_ffmpeg()
        media_files, outdir, report_dir, recycle_dir = resolve_paths(args, config)
        if not media_files:
            logging.warning("no media files found")
            return 0

        failures = 0
        for media in media_files:
            logging.info("processing %s", media)
            try:
                failures += process_media(media, outdir, report_dir, recycle_dir, args, config)
            except Exception:
                failures += 1
                logging.exception("failed to process %s", media)
        return 1 if failures else 0
    except SegmentDependencyError as exc:
        logging.error(str(exc))
        return 2


if __name__ == "__main__":
    sys.exit(main())
