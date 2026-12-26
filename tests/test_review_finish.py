# SPDX-License-Identifier: MPL-2.0
import http.client
import json
import os
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src import bilisegment_webui as web, ocs, review_finish


class FinishTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        keys = ("ROOT CONFIG_PATH INPUT_DIR OUTPUT_DIR RECYCLE_DIR REPORT_DIR DRAFT_DIR CACHE_DIR "
                "RECOGNITION_TEMP_DIR EXTERNAL_SOURCES_PATH JOBS FILES").split()
        self.addCleanup(vars(web).update, {k: getattr(web, k) for k in keys})
        ocs.workspace(root / "软件")
        web.INPUT_DIR.mkdir(parents=True)
        self.external = root / "外部录播"
        self.external.mkdir()
        self.paths = [web.INPUT_DIR / "同名.mp4", self.external / "同名.mp4", self.external / "第三卷.mp4"]
        for i, p in enumerate(self.paths):
            p.write_bytes(bytes([i]) * (200+i))
        web.register_external_sources([str(self.external)])
        self.ids = [web.FILES.fingerprint(p) for p in self.paths]

    def join(self, start=0):
        ids = self.ids[start:start+2]
        probe = {"duration": 4., "audioCodec": "aac", "format": "mp4",
                 "layout": [{"codec_type": "audio", "codec_name": "aac"}]}
        with patch.object(web, "probe_media", return_value=probe):
            return web.create_join({"fileIds": ids, "name": f"整场{start}"})["joinedId"]

    def request(self, key, action, plan=None):
        plan = plan or web.finish_preview({"fileId": key})
        return {"fileId": key, "action": action, "revision": plan["revision"],
                "confirmation": {"recycle": "移至回收目录", "delete": "永久删除"}.get(action)}

    def run_finish(self, key, action, expected="completed"):
        task = web.finish_review(self.request(key, action))
        for _ in range(250):
            job = web.JOBS.get(task["jobId"])
            if job["status"] not in ("queued", "running"):
                self.assertEqual(expected, job["status"], job.get("error"))
                return job.get("result") or job["error"]
            time.sleep(.02)
        self.fail("finish job timed out")

    def reviewed(self):
        return {f["id"] for f in web.files_payload()["files"] if f["reviewed"]}

    def test_mark_and_reopen_without_draft_or_export(self):
        key = self.join()
        web.finish_review(self.request(self.ids[0], "mark"))
        web.finish_review(self.request(key, "mark"))
        web.FILES = web.FileRegistry()
        self.assertEqual(self.reviewed(), {key, *self.ids[:2]})
        web.finish_review(self.request(key, "reopen"))
        self.assertEqual(self.reviewed(), {self.ids[0]})
        web.finish_review(self.request(self.ids[0], "reopen"))
        self.assertFalse(self.reviewed())
        self.assertTrue(all(p.exists() for p in self.paths))
        self.assertFalse(web.OUTPUT_DIR.exists())
        self.assertFalse(web.DRAFT_DIR.exists())

    def test_recycle_same_names_and_restore_original_draft(self):
        key = self.join()
        web.save_draft(key, web.FILES.get(key), 8, [{"start": 0, "end": 4, "name": "保留"}])
        plan = web.finish_preview({"fileId": key})
        self.assertEqual(401, plan["size"])
        self.assertEqual([v["path"] for v in plan["volumes"]], list(map(str, self.paths[:2])))
        folder = Path(self.run_finish(key, "recycle")["folder"])
        self.assertEqual(folder.parent, web.RECYCLE_DIR)
        self.assertFalse(web.read_joins())
        self.assertTrue(web.draft_path(key).is_file())
        self.assertEqual([self.ids[2]], [r["id"] for r in web.files_payload()["files"]])
        manifest = web.load_json(folder / "原片清单.json")
        self.assertEqual(2, len(manifest["volumes"]))
        for i, entry in enumerate(manifest["volumes"]):
            self.assertEqual(str(self.paths[i]), entry["original"])
            self.assertFalse(self.paths[i].exists())
            saved = folder / entry["saved"]
            self.assertEqual(bytes([i]) * (200+i), saved.read_bytes())
            saved.rename(self.paths[i])
        self.assertEqual(self.join(), key)
        self.assertEqual(web.read_draft(key)["segments"][0]["name"], "保留")

    def test_shared_blocks_join_and_original_but_allows_mark(self):
        first, other = self.join(), self.join(1)
        for key in [first, other, self.ids[1]]:
            self.assertTrue(web.finish_preview({"fileId": key})["shared"])
            for action in ["recycle", "delete"]:
                with self.assertRaisesRegex(web.WebUIError, "引用"):
                    web.finish_review(self.request(key, action))
        web.finish_review(self.request(first, "mark"))
        self.assertTrue(all(p.exists() for p in self.paths))
        web.remove_join(other)
        result = self.run_finish(first, "delete")
        self.assertEqual(result["count"], 2)
        self.assertEqual([p.exists() for p in self.paths], [False, False, True])
        self.assertFalse(web.RECYCLE_DIR.exists())
        self.assertFalse(web.read_joins())

    def test_external_file_only_and_neighbour_exports_untouched(self):
        web.register_external_sources([str(self.paths[1])])
        web.OUTPUT_DIR.mkdir()
        clip = web.OUTPUT_DIR / self.paths[1].name
        clip.write_bytes(b"keep")
        self.run_finish(self.ids[1], "delete")
        self.assertEqual([p.exists() for p in self.paths], [True, False, True])
        self.assertEqual(clip.read_bytes(), b"keep")
        self.assertEqual([str(self.external)], [s["path"] for s in web.load_external_sources()])

    def test_confirmation_snapshot_and_invalid_input(self):
        key = self.ids[1]
        req = self.request(key, "delete")
        for args in ({"confirmation": True}, {"action": "purge"}, {"fileId": str(self.paths[1])},
                     {"path": str(self.paths[2])}, {"revision": ""}):
            with self.assertRaises(web.WebUIError):
                web.finish_review({**req, **args})
        stat = self.paths[1].stat()
        replaced = self.paths[1].with_suffix(".old")
        self.paths[1].rename(replaced)
        self.paths[1].write_bytes(b"x" * stat.st_size)
        os.utime(self.paths[1], ns=(stat.st_atime_ns, stat.st_mtime_ns))
        with self.assertRaises(web.WebUIError):
            web.finish_review(req)
        self.assertTrue(self.paths[1].exists())

    def test_new_reference_or_changed_volume_after_dialog_open(self):
        key = self.join()
        req = self.request(key, "delete")
        other = self.join(1)
        with self.assertRaises(web.WebUIError):
            web.finish_review(req)
        web.remove_join(other)
        self.paths[1].write_bytes(b"new")
        with self.assertRaises(web.WebUIError):
            web.finish_review(req)
        self.assertTrue(all(p.exists() for p in self.paths))

    def test_other_process_processing_one_volume_blocks_whole(self):
        key = self.join()
        store = web.JobStore(web.JOBS.directory)
        event, done = threading.Event(), threading.Event()
        def worker(job):
            event.set()
            done.wait(5)
            return {}
        job = store.create("analyze-batch", worker, fileIds=[self.ids[0]])
        try:
            self.assertTrue(event.wait(3))
            with self.assertRaisesRegex(web.WebUIError, "处理中"):
                web.finish_review(self.request(key, "delete"))
        finally:
            done.set()
            for _ in range(100):
                if store.get(job)["status"] == "completed":
                    break
                time.sleep(.02)
        self.assertTrue(all(p.exists() for p in self.paths))

    def test_locked_second_volume_restores_first(self):
        key = self.join()
        rename = Path.rename
        def fail(src, dst):
            if src == self.paths[1]:
                raise PermissionError("occupied")
            return rename(src, dst)
        with patch.object(Path, "rename", fail), self.assertLogs(level="ERROR"):
            for action in ("delete", "recycle"):
                self.assertIn("occupied", self.run_finish(key, action, "failed"))
                self.assertTrue(all(p.exists() for p in self.paths))
                self.assertEqual(web.read_joins()[0]["id"], key)

    def test_cross_device_copy_failure_preserves_all(self):
        key = self.join()
        real = review_finish.identity
        def identity(path):
            stamp = real(path)
            return (-1, *stamp[1:]) if path.parent == self.external else stamp
        with patch.object(review_finish, "identity", side_effect=identity):
            with patch.object(review_finish.shutil, "copystat", side_effect=OSError("full")), self.assertLogs(level="ERROR"):
                self.assertIn("full", self.run_finish(key, "recycle", "failed"))
                self.assertTrue(all(p.exists() for p in self.paths))
            folder = Path(self.run_finish(key, "recycle")["folder"])
            self.assertEqual((folder / "002" / self.paths[1].name).read_bytes(), bytes([1])*201)
            self.assertEqual([p.exists() for p in self.paths], [False, False, True])

    def test_http_requires_local_origin_and_json(self):
        server = self.enterContext(web.ThreadingHTTPServer(("127.0.0.1", 0), web.WebUIHandler))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        host = "127.0.0.1:" + str(server.server_port)
        def post(path, data, origin, mime="application/json"):
            c = http.client.HTTPConnection(host, timeout=4)
            c.request("POST", "/api/review/" + path, json.dumps(data), {"Content-Type": mime, "Origin": origin})
            r = c.getresponse()
            body = json.loads(r.read())
            c.close()
            return r.status, body
        key = self.ids[1]
        origin = "http://" + host
        self.assertEqual(post("plan", {"fileId": key}, "https://example.org")[0], 400)
        status, plan = post("plan", {"fileId": key}, origin)
        self.assertEqual(status, 200)
        req = self.request(key, "mark", plan)
        self.assertEqual(post("finish", req, origin, "text/plain")[0], 400)
        self.assertEqual(post("finish", req, "null")[0], 400)
        self.assertEqual(post("finish", req, origin), (200, {"reviewed": True}))
        self.assertEqual(post("finish", req, origin)[0], 400)
