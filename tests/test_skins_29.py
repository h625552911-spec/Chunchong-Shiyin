# SPDX-License-Identifier: MPL-2.0
import base64
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

from PIL import Image

from src import bilisegment_webui as web, ocs, skins


def picture(fmt="PNG", color="green"):
    with BytesIO() as out:
        Image.new("RGB", (12, 8), color).save(out, format=fmt)
        return base64.b64encode(out.getvalue()).decode("ascii")


def cursor_upload():
    with BytesIO() as out:
        atlas = Image.new("RGBA", (640, 384))
        atlas.paste((170, 80, 130, 255), (0, 0, 256, 128))
        atlas.save(out, format="PNG")
        return {"name": "自定义指针", "hotspots": {"default": [1, 2], "pointer": [127, 0]},
                "data": base64.b64encode(out.getvalue()).decode("ascii")}


class SkinTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.presets = {"mode": "dark", "color": "green", "background": "solid"}
        self.custom = {"mode": "inherit", "color": "#72394e", "background": "image",
                       "strength": 86, "x": 50, "y": 30, "blur": 0}
        self.key = "ab" * 8

    def save(self, target, skin, upload=None, cursors=None):
        return skins.save(self.root, target, skins.read(self.root)["revision"], skin, upload, cursors)

    def test_cursor_pack_is_separate_from_wallpaper_and_shared_across_scopes(self):
        legacy = self.save(self.key, self.custom, picture())["items"][self.key]
        pack = cursor_upload()
        row = self.save(self.key, dict(legacy, cursor="custom", cursorSize=24), cursors=pack)["items"][self.key]
        self.assertEqual(legacy["image"], row["image"])
        self.assertEqual(row["cursorPack"]["hotspots"], pack["hotspots"])
        image = self.root / row["cursorPack"]["image"]
        self.assertEqual(image.read_bytes(), base64.b64decode(pack["data"]))
        self.assertNotIn(pack["data"], (self.root / "skins.json").read_text(encoding="utf-8"))
        self.save("global", dict(self.presets, cursor="custom", cursorSize=64), cursors=pack)
        self.save(self.key, dict(row, cursor="system"))
        self.assertTrue(image.exists())
        self.save(self.key, dict(legacy, cursor="inherit"))
        self.assertTrue(image.exists())
        self.save("global", None)
        self.assertFalse(image.exists())
        self.assertTrue((self.root / legacy["image"]).exists())

    def test_invalid_cursor_settings_do_not_replace_an_existing_skin(self):
        before = self.save(self.key, self.custom, picture())
        legacy = before["items"][self.key]
        active = dict(legacy, cursor="custom")
        pack = cursor_upload()
        for invalid in ({"cursor": "url"}, {"cursor": "custom"}, {"cursorPack": {"image": "../picture.png"}},
                        {"cursorSize": 23}, {"cursorSize": 65}, {"cursorSize": 32.5}, {"cursorSize": True}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.save(self.key, {**legacy, **invalid})
        for invalid in ({"name": ""}, {"data": picture()}, {"data": "@"}, {"file": "D:/cursor.cur"},
                        {"hotspots": {}}, {"hotspots": {"default": [False, 0]}}, {"hotspots": {"default": [128, 0]}},
                        {"hotspots": {"default": [-1, 0]}}, {"hotspots": {"default": [0, 1], "fake": [0, 1]}},
                        {"hotspots": {"default": [0, 1], "wait": [0, 1]}}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.save(self.key, active, cursors={**pack, **invalid})
        with patch.object(skins, "MAX_CURSOR_BYTES", 1), self.assertRaises(ValueError):
            self.save(self.key, active, cursors=pack)
        with self.assertRaises(ValueError):
            self.save("global", dict(self.presets, cursor="inherit"))
        self.assertEqual(before, skins.read(self.root))
        self.assertEqual([self.root / legacy["image"]], list(self.root.glob("*.png")))

    def test_missing_cursor_pack_keeps_the_background(self):
        stored = self.save(self.key, dict(self.custom, cursor="custom"), picture(), cursor_upload())
        row = stored["items"][self.key]
        (self.root / row["cursorPack"]["image"]).unlink()
        visible = skins.visible(self.root, stored)["items"][self.key]
        self.assertEqual(row["image"], visible["image"])
        self.assertEqual("system", visible["cursor"])
        self.assertNotIn("cursorPack", visible)
        self.assertEqual("custom", skins.read(self.root)["items"][self.key]["cursor"])

    def test_skins_survive_restart_and_share_images_without_leaking(self):
        raw = picture()
        data = self.save("global", self.presets)
        result = self.save(self.key, self.custom, raw)
        self.assertEqual(self.presets, result["items"]["global"])
        key = result["items"][self.key]["image"]
        self.assertEqual(skins.read(self.root), result)
        self.assertEqual(skins.asset(self.root, key).read_bytes(), base64.b64decode(raw))
        self.assertNotIn(str(self.root), json.dumps(result))
        with self.assertRaises(ValueError):
            skins.save(self.root, "global", data["revision"], self.presets)
        self.save("global", dict(self.custom, mode="light"), raw)
        self.save(self.key, None)
        self.assertTrue(skins.asset(self.root, key).is_file())
        self.save("global", self.presets)
        self.assertFalse((self.root / key).exists())

    def test_review_opacity_is_per_skin_optional_and_bounded(self):
        self.save("global", dict(self.custom, mode="light", reviewOpacity=90), picture())
        legacy = self.save(self.key, self.custom, picture())["items"][self.key]
        self.assertNotIn("reviewOpacity", legacy)
        for alpha in (0, 55, 100):
            self.save(self.key, dict(legacy, reviewOpacity=alpha))
            items = skins.read(self.root)["items"]
            self.assertEqual(alpha, items[self.key]["reviewOpacity"])
            self.assertEqual(90, items["global"]["reviewOpacity"])
            self.assertEqual(legacy["image"], items[self.key]["image"])
        for invalid in (-1, 101, True, 2.5, None, "20"):
            with self.subTest(alpha=invalid), self.assertRaises(ValueError):
                self.save(self.key, dict(legacy, reviewOpacity=invalid))
        self.assertEqual(items, skins.read(self.root)["items"])

    def test_formats_and_strict_validation(self):
        for fmt in ("JPEG", "WEBP", "PNG"):
            result = self.save(self.key, self.custom, picture(fmt))
            image = result["items"][self.key]["image"]
            self.assertTrue(skins.asset(self.root, image).is_file())
        before = skins.read(self.root)
        for invalid in ({"color": "url(http://host)"}, {"image": "../file.png"}, {"x": -1},
                        {"blur": 21}, {"y": True}, {"strength": 105}, {"zoom": 201}, {"zoom": 99}, {"mode": "raw"},
                        {"script": "alert"}, {"background": "url"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.save(self.key, {**self.custom, **invalid})
        for raw in ("invalid", picture()[:40], "PHN2Zy8+", picture("GIF")):
            with self.assertRaises(ValueError):
                self.save(self.key, self.custom, raw)
        with patch.object(skins, "MAX_BYTES", 10), self.assertRaises(ValueError):
            self.save(self.key, self.custom, picture())
        with patch.object(skins, "MAX_PIXELS", 10), self.assertRaises(ValueError):
            self.save(self.key, self.custom, picture())
        self.assertEqual(before, skins.read(self.root))
        with self.assertRaises(ValueError):
            skins.asset(self.root, "../webui-profiles.json")
        with self.assertRaises(ValueError):
            self.save("global", {"mode": "inherit", "color": "teal", "background": "inherit"})

    def test_missing_assets_degrade_without_corrupting_preferences(self):
        data = self.save(self.key, self.custom, picture())
        row = data["items"][self.key]
        self.save(self.key, dict(row, x=85))
        skins.asset(self.root, row["image"]).unlink()
        self.assertEqual(85, skins.read(self.root)["items"][self.key]["x"])
        self.assertEqual({}, self.save(self.key, None)["items"])

    def test_live_endpoints_preserve_profile_revision_and_drafts(self):
        names = ("ROOT CONFIG_PATH INPUT_DIR OUTPUT_DIR RECYCLE_DIR REPORT_DIR DRAFT_DIR CACHE_DIR "
                 "RECOGNITION_TEMP_DIR EXTERNAL_SOURCES_PATH JOBS FILES").split()
        previous = {k: getattr(web, k) for k in names}
        self.addCleanup(lambda: vars(web).update(previous))
        ocs.workspace(self.root)
        web.INPUT_DIR.mkdir()
        lib = web.update_profile({"revision": "", "profile": {"name": "测试", "sourceIds": ["input"]}})
        key = lib["profiles"][0]["id"]
        server = self.enterContext(web.ThreadingHTTPServer(("127.0.0.1", 0), web.WebUIHandler))
        thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        url = "http://127.0.0.1:" + str(server.server_port) + "/api/skins"
        client = build_opener(ProxyHandler({}))

        def put(scope, **overrides):
            obj = {"scope": scope, "revision": "", "skin": self.custom, "upload": picture(), **overrides}
            req = Request(url, data=json.dumps(obj).encode(), method="PUT", headers={"Content-Type": "application/json"})
            with client.open(req) as response:
                return json.load(response)

        with self.assertRaises(HTTPError) as exc:
            put(self.key)
        self.assertEqual(400, exc.exception.code)
        saved = put(key, skin=dict(self.custom, cursor="custom"), cursorUpload=cursor_upload())
        with client.open(url) as response:
            self.assertEqual(saved, json.load(response))
        name = saved["items"][key]["image"]
        pointer = saved["items"][key]["cursorPack"]["image"]
        with client.open(url + "/" + pointer) as response:
            self.assertEqual("image/png", response.headers.get_content_type())
            self.assertEqual(base64.b64decode(cursor_upload()["data"]), response.read())
        with client.open(url + "/" + name) as response:
            self.assertEqual("image/png", response.headers.get_content_type())
            self.assertEqual(base64.b64decode(picture()), response.read())
        with self.assertRaises(HTTPError):
            client.open(url + "/..%2Fwebui-profiles.json")
        self.assertFalse(web.DRAFT_DIR.exists())
        self.assertEqual(lib["profileRevision"], web.profile_data()["revision"])
        skins.asset(web.skin_dir(), name).unlink()
        with client.open(url) as response:
            visible = json.load(response)["items"][key]
        self.assertEqual("solid", visible["background"])
        self.assertEqual("custom", visible["cursor"])
        self.assertNotIn("image", visible)
        self.assertEqual(name, skins.read(web.skin_dir())["items"][key]["image"])
        web.update_profile({"id": key, "revision": lib["profileRevision"]}, remove=True)
        self.assertFalse((web.skin_dir() / pointer).exists())
        with client.open(url) as response:
            self.assertEqual({}, json.load(response)["items"])
