# SPDX-License-Identifier: MPL-2.0
"""Collect source material for the pinned Windows x64 build. Does not run downloaded code."""
import argparse
import csv
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import re
import tarfile
import tomllib
from zipfile import ZipFile, ZIP_STORED

INPUTS = {
    "ff-core-aa9f7a5289.zip": "1a64fd218bfcd2e2f2a7162992a5575ad09e7da9d3aa4c890eced8ecb16a99bc",
    "ff-recipes.zip": "1e9e7717366e44f7b9bc27dcec5c29c957dc8cf20dc7bab199c6d888f479cd0f",
    "ffdeps-51782610304.zip": "d605af73fa9eede2d7a77a833594f7caed23053028cedb2a696fecfa208ef6ed",
    "rav1e-Cargo.lock": "4dc33950691aaf914acc9fd06b533170b73f93b3de5c0bb9abe48a7ed9276401",
    "cc-candidates.json": "a3cc7c6aaad1016b5691af7910753ead8b6079deba3df92d9ac36fae3631c6ec",
}
PREFIX = "FFmpeg-8.1-win64-source/"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


MANIFEST = Path(__file__).with_name("ffmpeg-win64-8.1-inputs.tsv")
FILES = {"core": "FFmpeg-core-source.zip", "A": "FFmpeg-deps-A.zip", "B": "FFmpeg-deps-B.zip"}


def stages(recipes):
    # The Windows job actually mounted these cache entries, not every recipe in scripts.d.
    result = {}
    sizes = {"A": 0, "B": 0}
    with MANIFEST.open(encoding="utf-8", newline="") as src, ZipFile(recipes) as z:
        scripts = {p.split("/", 1)[1] for p in z.namelist() if "/scripts.d/" in p}
        for row in sorted(csv.DictReader(src, delimiter="\t"), key=lambda r: -int(r["bytes"])):
            name = row["file"]
            require(row["script"] in scripts and name not in result, "Unexpected stage: " + name)
            require(re.fullmatch(re.escape(Path(row["script"]).stem) + r"_[a-f0-9]{64}\.tar\.xz", name),
                    "Invalid cache key: " + name)
            part = min(sizes, key=sizes.get)
            sizes[part] += int(row["bytes"])
            result[name] = (part, int(row["bytes"]), row["sha256"])
    require(len(result) == 97, "Unexpected build stage set")
    return result


def collect(base, output):
    for filename, checksum in INPUTS.items():
        require(digest(base / filename) == checksum, "Invalid input: " + filename)
    selected = stages(base / "ff-recipes.zip")
    output.mkdir(parents=True, exist_ok=True)
    require(not any((output / n).exists() for n in FILES.values()), "Output exists")
    hashes = {k: {} for k in FILES}
    with ExitStack() as stack:
        archives = {k: stack.enter_context(ZipFile(output / v, "x", compression=ZIP_STORED))
                    for k, v in FILES.items()}

        def add(path, content, part="core"):
            require(not any(path in h for h in hashes.values()), "Duplicate: " + path)
            hashes[part][path] = hashlib.sha256(content).hexdigest()
            archives[part].writestr(PREFIX + path, content)

        for name in ("ff-core-aa9f7a5289.zip", "ff-recipes.zip", "rav1e-Cargo.lock", "cc-candidates.json"):
            add(name, (base / name).read_bytes())
        for name in ("FFmpeg-GPLv3.txt", "FFmpeg-build.txt"):
            add(name, (base / "runtimes/licenses" / name).read_bytes())
        add("stages.tsv", MANIFEST.read_bytes())
        with ZipFile(base / "ffdeps-51782610304.zip") as cache, cache.open("cache.tar.gz") as gz:
            with tarfile.open(fileobj=gz, mode="r|gz") as archive:
                for member in archive:
                    filename = Path(member.name).name
                    if not member.isfile() or filename not in selected:
                        continue
                    part, size, expected = selected.pop(filename)
                    require(member.size == size, "Unexpected size: " + filename)
                    raw = archive.extractfile(member).read()
                    require(hashlib.sha256(raw).hexdigest() == expected, "Unexpected source: " + filename)
                    add("downloads/" + filename, raw, part)
        require(not selected, "Missing source caches: " + str(selected))
        lock = tomllib.loads((base / "rav1e-Cargo.lock").read_text(encoding="utf-8"))
        crates = {p["name"] + "-" + p["version"] + ".crate": p["checksum"]
                  for p in lock["package"] if "checksum" in p}
        extra = json.loads((base / "cc-candidates.json").read_text(encoding="utf-8"))
        require(len(crates) == 273 and len(extra) == 10, "Unexpected Rust package set")
        # Match the registry archives from the cached layer that produced librav1e.a.
        observed = crates.copy()
        del observed["cc-1.2.26.crate"]
        for name in ("cc-1.15.0.crate", "find-msvc-tools-0.1.18.crate", "shlex-2.0.1.crate"):
            observed[name] = extra[name]
        lines = "".join(f"{v}  {k}\n" for k, v in sorted(observed.items())).encode()
        require(hashlib.sha256(lines).hexdigest() ==
                "c0d44acfcf79199f653e4a702caf569ce2883ef85c00c0a28fe55166e51a0269", "Unexpected Rust set")
        add("rav1e-observed-SHA256SUMS", "".join(
            f"{v}  {'rav1e-crates' if k in crates else 'compiler-crates'}/{k}\n"
            for k, v in sorted(observed.items())).encode())
        for folder, packages in (("rav1e-crates", crates), ("compiler-crates", extra)):
            for name, checksum in sorted(packages.items()):
                require(re.fullmatch(r"[\w.+-]+\.crate", name), "Invalid archive name")
                content = (base / folder / name).read_bytes()
                require(hashlib.sha256(content).hexdigest() == checksum, "Invalid Rust crate " + name)
                add(folder + "/" + name, content)
        add("DISTRIBUTION.md", (MANIFEST.parents[1] / "DISTRIBUTION.md").read_bytes())
        for part, records in hashes.items():
            add("SHA256SUMS-" + part, "".join(f"{v}  {k}\n" for k, v in sorted(records.items())).encode(), part)
    for part, filename in FILES.items():
        p = output / filename
        require(p.stat().st_size < 2**31, "Exceeds release size: " + filename)
        with ZipFile(p) as z:
            for path, expected in hashes[part].items():
                with z.open(PREFIX + path) as stream:
                    require(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "Bad output: " + path)
        print(filename, len(hashes[part]), p.stat().st_size, digest(p), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    collect(args.input_dir, args.output_dir)
