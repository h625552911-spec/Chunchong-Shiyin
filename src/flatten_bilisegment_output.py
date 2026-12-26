# SPDX-License-Identifier: MPL-2.0
from __future__ import annotations

import argparse
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MEDIA_EXTENSIONS = {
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


def unique_destination(path: Path) -> Path:
    if not path.exists():
        return path
    for index in range(1, 10000):
        candidate = path.with_name(f"{path.stem}_{index:03d}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"could not find a free destination name for {path}")


def next_batch_dir(upload_ready_dir: Path) -> Path:
    upload_ready_dir.mkdir(parents=True, exist_ok=True)
    used_numbers = []
    for child in upload_ready_dir.iterdir():
        if child.is_dir() and child.name.isdigit():
            used_numbers.append(int(child.name))
    next_number = 1
    while next_number in used_numbers:
        next_number += 1
    return upload_ready_dir / str(next_number)


def iter_clip_files(output_dir: Path, upload_ready_dir: Path) -> list[Path]:
    upload_ready_dir = upload_ready_dir.resolve()
    root = output_dir.resolve()
    clips: list[Path] = []
    for path in output_dir.rglob("*"):
        if not path.is_file():
            continue
        if path.name.startswith(".ocs-") or path.is_symlink():
            continue
        if not path.resolve().is_relative_to(root):
            continue
        if path.suffix.lower() not in MEDIA_EXTENSIONS:
            continue
        try:
            path.resolve().relative_to(upload_ready_dir)
            continue
        except ValueError:
            pass
        clips.append(path)
    return sorted(clips, key=lambda item: str(item.relative_to(output_dir)))


def clip_stamp(path: Path) -> tuple[int, int, int]:
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def flatten_output(output_dir: Path, upload_ready_dir: Path, keep_output: bool = False) -> int:
    if not output_dir.exists():
        print(f"output directory does not exist: {output_dir}")
        return 1

    clips = iter_clip_files(output_dir, upload_ready_dir)
    if not clips:
        print("flattened_clips=0")
        print("no clips found")
        return 0

    batch_dir = next_batch_dir(upload_ready_dir)
    batch_dir.mkdir(parents=True, exist_ok=False)
    copied = {}

    for clip in clips:
        destination = batch_dir / clip.name
        if destination.exists():
            destination = unique_destination(destination)
        before = clip_stamp(clip)
        shutil.copy2(clip, destination)
        if destination.stat().st_size != before[1]:
            raise OSError(f"copy size mismatch: {destination}")
        copied[clip] = before
        print(f"{clip} -> {destination}")

    if not keep_output:
        # Drafts, notes and exports that arrived during the copy stay in place.
        root = output_dir.resolve()
        for path, before in copied.items():
            if (
                path.is_file() and not path.is_symlink()
                and path.resolve().is_relative_to(root) and clip_stamp(path) == before
            ):
                path.unlink()
            else:
                print(f"changed_since_copy={path}")

    print(f"flattened_clips={len(copied)}")
    print(f"batch_dir={batch_dir}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy all generated clips into one flat upload folder.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output")
    parser.add_argument("--upload-ready-dir", type=Path, default=ROOT / "upload-ready")
    parser.add_argument("--keep-output", action="store_true")
    args = parser.parse_args()
    return flatten_output(args.output_dir, args.upload_ready_dir, keep_output=args.keep_output)


if __name__ == "__main__":
    raise SystemExit(main())
