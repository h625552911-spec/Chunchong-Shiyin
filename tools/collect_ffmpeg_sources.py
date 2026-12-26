# SPDX-License-Identifier: MPL-2.0
"""Collect source material for the pinned Windows x64 build. Does not run downloaded code."""
import argparse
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


def stages(recipes):
    # This selection only applies to the exact recipe archive pinned above, not future builds.
    result = {}
    with ZipFile(recipes) as z:
        for path in z.namelist():
            if "/scripts.d/" not in path or not path.endswith(".sh"):
                continue
            script = z.read(path).decode()
            # Cacheless stages and stages disabled for win64 gpl 8.1.
            if re.search(r"ffbuild_dockerdl\(\) \{\s*(return 0|true)", script):
                continue
            if any(test in script for test in ("$TARGET != linux*", "$TARGET == linux* ]] || return 1",
                                                "$VARIANT == nonfree*")):
                continue
            if path.endswith(("50-whisper.sh", "50-libcurl.sh")):
                continue
            result[Path(path).stem] = path.split("/", 1)[1]
    require(len(result) == 102, "Unexpected build stage set")
    return result


def collect(base, output):
    for filename, checksum in INPUTS.items():
        require(digest(base / filename) == checksum, "Invalid input: " + filename)
    selected = stages(base / "ff-recipes.zip")
    hashes = {}
    manifest = []
    with ZipFile(output, "x", compression=ZIP_STORED, allowZip64=True) as out:
        def add(path, content):
            require(path not in hashes, "Duplicate: " + path)
            hashes[path] = hashlib.sha256(content).hexdigest()
            out.writestr(PREFIX + path, content)

        for name in ("ff-core-aa9f7a5289.zip", "ff-recipes.zip", "rav1e-Cargo.lock"):
            add(name, (base / name).read_bytes())
        for name in ("FFmpeg-GPLv3.txt", "FFmpeg-build.txt"):
            add(name, (base / "runtimes/licenses" / name).read_bytes())
        with ZipFile(base / "ffdeps-51782610304.zip") as cache, cache.open("cache.tar.gz") as gz:
            with tarfile.open(fileobj=gz, mode="r|gz") as archive:
                for member in archive:
                    if not member.isfile():
                        continue
                    filename = Path(member.name).name
                    m = re.fullmatch(r"([a-zA-Z0-9.-]+)_([a-f0-9]{64})\.tar\.xz", filename)
                    if not m or m[1] not in selected:
                        continue
                    raw = archive.extractfile(member).read()
                    require(raw.startswith(b"\xfd7zXZ\x00"), "Unexpected archive " + filename)
                    add("downloads/" + filename, raw)
                    manifest.append(f"{selected.pop(m[1])}\t{filename}\t{len(raw)}")
        require(not selected, "Missing source caches: " + str(selected))
        add("stages.tsv", ("script\tfile\tbytes\n" + "\n".join(sorted(manifest)) + "\n").encode())
        lock = tomllib.loads((base / "rav1e-Cargo.lock").read_text(encoding="utf-8"))
        crates = {p["name"] + "-" + p["version"] + ".crate": p["checksum"]
                  for p in lock["package"] if "checksum" in p}
        extra = json.loads((base / "cc-candidates.json").read_text(encoding="utf-8"))
        require(len(crates) == 273 and len(extra) == 10, "Unexpected Rust package set")
        for folder, packages in (("rav1e-crates", crates), ("compiler-crates", extra)):
            for name, checksum in sorted(packages.items()):
                require(re.fullmatch(r"[\w.+-]+\.crate", name), "Invalid archive name")
                content = (base / folder / name).read_bytes()
                require(hashlib.sha256(content).hexdigest() == checksum, "Invalid Rust crate " + name)
                add(folder + "/" + name, content)
        add("cc-candidates.json", (base / "cc-candidates.json").read_bytes())
        add("DISTRIBUTION.md", (Path(__file__).resolve().parents[1] / "DISTRIBUTION.md").read_bytes())
        add("SHA256SUMS", "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items())).encode())
    print("stages", len(manifest), "files", len(hashes), "bytes", output.stat().st_size, digest(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("output_zip", type=Path)
    args = parser.parse_args()
    collect(args.input_dir, args.output_zip)
