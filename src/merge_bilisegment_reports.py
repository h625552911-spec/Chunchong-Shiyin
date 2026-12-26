# SPDX-License-Identifier: MPL-2.0
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .bilisegment_core import write_reports, MusicSegment


ROOT = Path(__file__).resolve().parents[1]


def load_legacy_report(path: Path) -> tuple[Path, list[MusicSegment]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    media = Path(data["media"])
    segments = []
    for item in data.get("segments", []):
        segments.append(
            MusicSegment(
                index=int(item["index"]),
                start=float(item["start"]),
                end=float(item["end"]),
                start_timestamp=str(item["start_timestamp"]),
                end_timestamp=str(item["end_timestamp"]),
                output_file=item.get("output_file"),
            )
        )
    return media, segments


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge legacy per-media reports into aggregate reports.")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--delete-legacy", action="store_true")
    args = parser.parse_args()

    legacy_jsons = sorted(args.data_dir.glob("*.segments.json"))
    legacy_jsons = [
        path
        for path in legacy_jsons
        if path.name != "bilisegment_segments.json"
    ]

    for path in legacy_jsons:
        media, segments = load_legacy_report(path)
        write_reports(media, segments, args.data_dir)

    if args.delete_legacy:
        for path in legacy_jsons:
            csv_path = path.with_suffix(".csv")
            path.unlink(missing_ok=True)
            csv_path.unlink(missing_ok=True)

    aggregate_csv = args.data_dir / "bilisegment_segments.csv"
    count = 0
    if aggregate_csv.exists():
        with aggregate_csv.open("r", encoding="utf-8-sig", newline="") as f:
            count = sum(1 for _ in csv.DictReader(f))
    print(f"merged_media={len(legacy_jsons)}")
    print(f"aggregate_rows={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
