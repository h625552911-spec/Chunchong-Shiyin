# SPDX-License-Identifier: MPL-2.0
"""Local workspace appearance. Keep artwork outside the source registry and media cache."""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import uuid
from io import BytesIO
from pathlib import Path

from .local_store import publish
from .streamer_profiles import COLORS

MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 32_000_000
MAX_CURSOR_BYTES = 1536 * 1024
MAX_REQUEST = 4 * ((MAX_BYTES + MAX_CURSOR_BYTES + 2) // 3) + 16384
IMAGE_NAME = re.compile(r"[0-9a-f]{64}\.(?:png|jpg|webp)")
# Tile order matches cursorRoles in webui/cursors.js.
CURSOR_ROLES = ("default", "pointer", "text", "crosshair", "move", "ew-resize", "ns-resize",
                "nwse-resize", "nesw-resize", "not-allowed", "progress", "wait", "help", "pen", "alternate")
CURSOR_TILE = 128
DISPLAY_RANGES = {
    "x": (0, 100), "y": (0, 100), "blur": (0, 20), "zoom": (100, 200),
    "strength": (0, 100), "reviewOpacity": (0, 100), "cursorSize": (24, 64),
}
SCHEMA = {"mode", "color", "background", "image", "cursor", "cursorPack", *DISPLAY_RANGES}


def asset(root: Path, name: str) -> Path:
    if not isinstance(name, str) or not IMAGE_NAME.fullmatch(name):
        raise ValueError("背景图片编号无效。")
    path = root / name
    if path.resolve().parent != root.resolve():
        raise ValueError("背景图片不在皮肤目录中。")
    return path


def validate_cursors(pack: dict) -> None:
    if not isinstance(pack, dict) or set(pack) != {"image", "name", "hotspots"}:
        raise ValueError("指针套装格式不正确。")
    name, image, spots = pack["name"], pack["image"], pack["hotspots"]
    if (not isinstance(name, str) or not 1 <= len(name) <= 80 or not name.isprintable()
            or not isinstance(image, str) or not re.fullmatch(r"[0-9a-f]{64}\.png", image)
            or not isinstance(spots, dict) or "default" not in spots or not set(spots).issubset(CURSOR_ROLES)):
        raise ValueError("请选择包含正常选择指针的有效套装。")
    for point in spots.values():
        if (not isinstance(point, list) or len(point) != 2
                or not all(type(n) is int and 0 <= n < CURSOR_TILE for n in point)):
            raise ValueError("指针点击位置无效。")


def artwork_names(skin: dict) -> set[str]:
    return {key for key in (skin.get("image"), skin.get("cursorPack", {}).get("image")) if key}


def validate(target: str, skin: dict) -> None:
    if target != "global" and not re.fullmatch(r"[0-9a-f]{16}", target):
        raise ValueError("工作区编号无效。")
    if not isinstance(skin, dict) or set(skin) - SCHEMA:
        raise ValueError("皮肤设置格式不正确。")
    inherit = ("inherit",) if target != "global" else ()
    if skin.get("mode") not in ("light", "dark", "system", *inherit):
        raise ValueError("请选择有效的明暗模式。")
    color = skin.get("color")
    if not isinstance(color, str) or (color not in (*COLORS, *inherit) and not re.fullmatch(r"#[\da-fA-F]{6}", color, re.ASCII)):
        raise ValueError("请选择有效的主题色。")
    if skin.get("background") not in ("image", "solid", *inherit):
        raise ValueError("无效的背景类型。")
    if "image" in skin and (not isinstance(skin["image"], str) or not IMAGE_NAME.fullmatch(skin["image"])):
        raise ValueError("背景图片编号无效。")
    if skin["background"] == "image" and "image" not in skin:
        raise ValueError("请先选择一张背景图片。")
    if skin.get("cursor", "system") not in ("system", "custom", *inherit):
        raise ValueError("无效的指针类型。")
    if "cursorPack" in skin:
        validate_cursors(skin["cursorPack"])
    if skin.get("cursor") == "custom" and "cursorPack" not in skin:
        raise ValueError("请先选择鼠标指针。")
    for key, (low, high) in DISPLAY_RANGES.items():
        if key in skin and (type(skin[key]) is not int or not low <= skin[key] <= high):
            raise ValueError("皮肤显示参数超出范围。")


def read(root: Path) -> dict:
    path = root / "skins.json"
    if not path.is_file():
        return {"version": 1, "revision": "", "items": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("items"), dict)
            or not isinstance(data.get("revision"), str)):
        raise ValueError("皮肤配置损坏。")
    for scope, skin in data["items"].items():
        validate(scope, skin)
    return data


def visible(root: Path, data: dict) -> dict:
    """A partial backup may lack the artwork. Keep the saved reference for later recovery."""
    items = {}
    for scope, skin in data["items"].items():
        item = items[scope] = skin.copy()
        for name in artwork_names(skin):
            try:
                if asset(root, name).is_file():
                    continue
            except (ValueError, OSError):
                pass
            if name == skin.get("image"):
                del item["image"]
                if item["background"] == "image":
                    item["background"] = "solid"
            if name == skin.get("cursorPack", {}).get("image"):
                del item["cursorPack"]
                if item.get("cursor") == "custom":
                    item["cursor"] = "system"
    return {**data, "items": items}


def _decode(upload: str, *, cursor_roles: tuple[str, ...] = ()) -> tuple[str, bytes]:
    from PIL import Image

    cursor = bool(cursor_roles)
    limit = MAX_CURSOR_BYTES if cursor else MAX_BYTES
    if not isinstance(upload, str) or len(upload) > 4 * ((limit + 2) // 3):
        raise ValueError("指针图片过大。" if cursor else "请选择不超过 12 MB 的图片。")
    try:
        raw = base64.b64decode(upload, validate=True)
        if not 0 < len(raw) <= limit:
            raise ValueError
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "is_animated", False):
                raise ValueError
            if cursor and (image.format != "PNG" or image.size != (5 * CURSOR_TILE, 3 * CURSOR_TILE)
                           or image.mode != "RGBA"):
                raise ValueError
            ext = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image.format]
            image.load()
            if cursor:
                alpha = image.getchannel("A")
                for i, role in enumerate(CURSOR_ROLES):
                    if role in cursor_roles:
                        x, y = (i % 5) * CURSOR_TILE, (i // 5) * CURSOR_TILE
                        if alpha.crop((x, y, x + CURSOR_TILE, y + CURSOR_TILE)).getextrema()[1] < 32:
                            raise ValueError
    except (ValueError, OSError, Image.DecompressionBombError, SyntaxError, OverflowError) as exc:
        if cursor:
            raise ValueError("请重新选择有效的鼠标指针。") from exc
        raise ValueError("请选择有效的静态 PNG、JPG 或 WebP（最多 12 MB、3200 万像素）。") from exc
    return hashlib.sha256(raw).hexdigest() + "." + ext, raw


def save(root: Path, scope: str, revision: str, skin: dict | None, upload: str | None = None,
         cursor_upload: dict | None = None) -> dict:
    """Caller holds the source registry lock. Publish the image before referencing it."""
    data = read(root)
    if data["revision"] != revision:
        raise ValueError("皮肤已在其他窗口更新，请重新打开外观设置。")
    items = data["items"]
    previous = items.get(scope, {})
    old = artwork_names(previous)
    assets = {}
    if skin is None:
        if upload is not None or cursor_upload is not None:
            raise ValueError("重置皮肤时不能上传素材。")
        if scope not in items:
            return data
        del items[scope]
    else:
        if not isinstance(skin, dict):
            raise ValueError("无效的皮肤设置。")
        skin = dict(skin)
        if "image" in skin and skin["image"] != previous.get("image"):
            raise ValueError("请重新选择背景图片。")
        if "cursorPack" in skin and skin["cursorPack"] != previous.get("cursorPack"):
            raise ValueError("请重新选择指针套装。")
        if upload is not None:
            name, raw = _decode(upload)
            skin["image"] = name
            assets[name] = raw
        if cursor_upload is not None:
            if not isinstance(cursor_upload, dict) or set(cursor_upload) != {"name", "hotspots", "data"}:
                raise ValueError("指针套装格式不正确。")
            spots = cursor_upload["hotspots"]
            if not isinstance(spots, dict) or "default" not in spots:
                raise ValueError("未找到正常选择指针。")
            name, raw = _decode(cursor_upload["data"], cursor_roles=tuple(spots))
            skin["cursorPack"] = {"image": name, "name": cursor_upload["name"], "hotspots": spots}
            assets[name] = raw
        validate(scope, skin)
        items[scope] = skin
    data["revision"] = uuid.uuid4().hex
    for name, raw in assets.items():
        root.mkdir(parents=True, exist_ok=True)
        destination = asset(root, name)
        tmp = root / (".ocs-" + uuid.uuid4().hex + ".tmp")
        try:
            tmp.write_bytes(raw)
            tmp.replace(destination)
        finally:
            tmp.unlink(missing_ok=True)
    publish(root / "skins.json", json.dumps(data, indent=2, ensure_ascii=False))
    for name in old:
        if any(name in artwork_names(v) for v in items.values()):
            continue
        try:
            asset(root, name).unlink(missing_ok=True)
        except (OSError, ValueError):
            logging.warning("Could not remove unused skin asset: %s", name)
    return data
