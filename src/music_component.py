# SPDX-License-Identifier: MPL-2.0
"""Optional client installed from the original npm release, never from a caller URL."""
from __future__ import annotations

import base64
import hashlib
import http.client
import io
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from .local_store import exclusive

PACKAGE = "ncm-audio-recognize"
VERSION = "1.3.0"
ROOT = Path(__file__).resolve().parents[1] / "music" / "optional"
URL = f"https://registry.npmjs.org/{PACKAGE}/-/{PACKAGE}-{VERSION}.tgz"
INTEGRITY = "iyPkn+bjNo+9GtHemBra8zIIGaqHaJ/cvxGoqq+xNI8e5/RaCRDuAP/gVTIXo8zFTHd7MStbGtER84buAQWZWw=="
FILES = {
    "package.json": "f1a99e7040bbc32f7389e6ccf4c4d1dd311ca5a9df0f64ada9fa36c03d2bcec7",
    "README.md": "67342795d004310cbeeeaa901a37a39e10ff85b95e9cdefd50d129d7b5e129f8",
    "src/lib.js": "ccab6be25d0ca3313e9d98f4f4bf6bde84f70927cb26d5755fbed4b5d7e2e601",
    "src/sandbox.bundle.cjs": "ac81ef0d783e9048c5eebcaac0b367d330149d72aa1a6d8f2f30fb99e3ad46b3",
    "src/afp.wasm": "8064415bb66e45410e88877f07cd007a3ae62ebf463aac13c159a8f13e4c8fe8",
}
LIMIT = 512 * 1024


def location() -> Path:
    return ROOT / f"{PACKAGE}-{VERSION}"


def ready() -> bool:
    try:
        for filename, digest in FILES.items():
            path = location() / filename
            if not path.is_file() or path.stat().st_size > LIMIT:
                return False
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                return False
        return True
    except OSError:
        return False


def _install(data: bytes) -> None:
    if len(data) > LIMIT or hashlib.sha512(data).digest() != base64.b64decode(INTEGRITY):
        raise ValueError("识歌组件校验未通过。")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            staged = Path(tmp) / "checked"
            for filename, digest in FILES.items():
                item = archive.getmember("package/" + filename)
                if not item.isfile() or item.size > LIMIT:
                    raise ValueError("识歌组件内容异常。")
                content = archive.extractfile(item).read()
                if hashlib.sha256(content).hexdigest() != digest:
                    raise ValueError("识歌组件文件校验未通过。")
                path = staged / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            staged.rename(location())


def prepare() -> str:
    """Call only for explicitly authorized network recognition. Return a non-fatal warning."""
    if ready():
        return ""
    try:
        with exclusive(ROOT / ".install.lock", timeout=20):
            if ready():
                return ""
            if location().exists():
                return "识歌组件已损坏，请移走 music/optional 内的组件目录后重试。"
            with urllib.request.urlopen(URL, timeout=12) as response:
                data = response.read(LIMIT + 1)
            _install(data)
    except ValueError:
        return "识歌组件校验未通过，未加载。"
    except (OSError, http.client.HTTPException, RuntimeError, tarfile.TarError, KeyError):
        return "识歌组件获取失败，请检查网络及程序目录写入权限后重试。"
    return ""
