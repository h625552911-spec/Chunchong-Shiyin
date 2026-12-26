# SPDX-License-Identifier: MPL-2.0
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
import wave

from src import bilisegment_webui as web
from src import ocs
from src.local_store import exclusive


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        fields = ("ROOT CONFIG_PATH INPUT_DIR OUTPUT_DIR RECYCLE_DIR REPORT_DIR DRAFT_DIR CACHE_DIR "
                  "RECOGNITION_TEMP_DIR EXTERNAL_SOURCES_PATH JOBS FILES").split()
        before = {key: getattr(web, key) for key in fields}
        self.addCleanup(lambda: vars(web).update(before))
        ocs.workspace(self.root)
        web.INPUT_DIR.mkdir()
        self.media = self.new_media(web.INPUT_DIR / "录播.wav")
        self.key = web.FILES.fingerprint(self.media)
        self.args = {"fileId": self.key}
        self.clips = [{"id": "a", "start": 0, "end": 0.8, "review": {"flags": ["weakVocal"]}},
                      {"id": "b", "start": 1, "end": 2, "name": "曲名"}]

    @staticmethod
    def new_media(path):
        path.parent.mkdir(exist_ok=True, parents=True)
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(b"\0\0" * 32000)
        return path

    def draft(self):
        return web.save_draft(self.key, self.media, 2, self.clips, expected="")

    def test_fresh_library_requires_explicit_registration_even_for_input(self):
        web.CONFIG_PATH.parent.mkdir()
        web.CONFIG_PATH.write_text("webui-auto-input: false\n", encoding="utf8")
        payload = web.files_payload()
        for key in ("sources", "profiles", "files", "joins"):
            self.assertEqual([], payload[key])
        with self.assertRaises(web.WebUIError):
            web.FILES.get(self.key)
        self.assertEqual([], self.command("list")[0]["result"]["sources"])
        with self.assertRaises(web.WebUIError):
            web.update_profile({"revision": "", "profile": {"name": "测试", "sourceIds": ["input"]}})
        payload = web.register_external_sources([str(web.INPUT_DIR)])
        source, = payload["sources"]
        self.assertTrue(source["removable"])
        self.assertEqual(self.key, payload["files"][0]["id"])
        self.assertEqual("input", payload["files"][0]["sourceType"])
        self.assertEqual(1, len(web.files_payload()["sources"]))
        self.assertEqual([], web.remove_external_source(source["id"])["files"])
        self.assertTrue(self.media.is_file())

    def test_recognition_defaults_on_but_requires_network_consent(self):
        key = "music-recognition-enabled"
        self.assertTrue(web.effective_webui_settings()[key])
        self.assertFalse(web.analysis_preferences({})[key])
        self.assertTrue(web.analysis_preferences({"allowNetwork": True})[key])
        self.assertFalse(web.analysis_preferences({"allowNetwork": True, "webuiSettings": {key: False}})[key])

    def test_unset_destination_allows_review_but_never_writes_to_root(self):
        self.draft()
        prefs = web.effective_webui_settings()
        self.assertEqual("", prefs["outdir"])
        with self.assertRaisesRegex(web.WebUIError, "导出目录"):
            web.export_portable_draft(self.key)
        with self.assertRaisesRegex(web.WebUIError, "导出目录"):
            web.preview_export(dict(self.args, webuiSettings=prefs))
        self.assertFalse((self.root / self.media.stem).exists())
        self.assertFalse(web.OUTPUT_DIR.exists())
        with patch.object(web, "browse_for_directory", return_value=None):
            self.assertEqual({"cancelled": True, "outdir": ""}, web.browse_output_directory())
        web.save_configuration({"webuiSettings": {"outdir": "", "webui-undo-history-limit": 23}})
        self.assertEqual("", web.effective_webui_settings()["outdir"])
        exported = web.export_portable_draft(self.key, {"outdir": "导出"})
        self.assertEqual(self.root / "导出" / self.media.stem, exported.parent)
        portable = web.load_json(exported)
        self.assertEqual("春虫拾音", portable["createdBy"]["app"])
        self.assertEqual("oneclicksegmenter-draft", portable["format"])
        portable["createdBy"] = {"app": "OneClickSegmenter", "version": "2.9.2"}
        web.validate_portable_draft(portable)

    def test_unattended_cli_retains_its_input_and_output_folders(self):
        from src import bilisegment_service as service
        with patch.object(service, "ROOT", self.root):
            files, out, _, _ = service.resolve_paths(service.build_parser().parse_args([]),
                                                      {"webui-auto-input": False, "outdir": ""})
        self.assertEqual([self.media], files)
        self.assertEqual(self.root / "output", out)

    def command(self, *args, input_text=None):
        proc = subprocess.run([sys.executable, "-B", "-s", "-X", "utf8", str(ocs.ROOT / "src/ocs.py"),
                               "--workspace", str(self.root), *args],
                              input=input_text, cwd=self.root, capture_output=True, encoding="utf-8",
                              timeout=40, env={**os.environ, "PATH": str(ocs.ROOT / "bin")})
        self.assertEqual(0, proc.returncode, proc.stderr[-1000:])
        return [json.loads(line) for line in proc.stdout.splitlines()]

    def test_config_round_trip_and_failed_commit(self):
        web.CONFIG_PATH.parent.mkdir()
        web.CONFIG_PATH.write_text("# test\nrecursive: true\n", encoding="utf8")
        for value in [r"F:\music", r"F:\new\test", r"F:\示例 # 主播", r"相对路径\#1"]:
            web.save_configuration({"webuiSettings": {"outdir": value}})
            self.assertEqual(value, web.effective_webui_settings()["outdir"])
        self.assertTrue(web.load_config(web.CONFIG_PATH)["recursive"])
        original = web.CONFIG_PATH.read_bytes()
        web.save_configuration({"settings": {"batch-size": 17}}, persist=False)
        with self.assertRaises(web.WebUIError):
            web.save_configuration({"settings": {"batch-size": 17}, "webuiSettings": {"webui-undo-history-limit": 0}})
        self.assertEqual(original, web.CONFIG_PATH.read_bytes())

    def test_explicit_files_do_not_expand_and_directory_membership(self):
        paths = [self.new_media(self.root / "extra" / (i + ".wav")) for i in "abc"]
        web.register_external_sources([str(p) for p in paths[:2]])
        self.assertEqual(3, len(web.files_payload()["files"]))
        web.register_external_sources([str(paths[0].parent)])
        files = web.files_payload()["files"]
        self.assertEqual(4, len(files))
        self.assertEqual(2, len(next(f for f in files if f["name"] == "a.wav")["sourceIds"]))

    def test_range_lookup_avoids_directory_scan_but_not_validation(self):
        extra = self.new_media(self.root / "主播" / "外部.wav")
        item = web.register_external_sources([str(extra)])["files"][-1]
        with patch.object(web.FILES, "refresh", side_effect=AssertionError("unexpected rescan")):
            self.assertEqual(extra, web.FILES.get(item["id"]))
            self.media.write_bytes(b"changed")
            with self.assertRaises(web.WebUIError):
                web.FILES.get(self.key)
        web.save_external_sources([])
        with self.assertRaises(web.WebUIError):
            web.FILES.get(item["id"])
        self.assertTrue(extra.is_file())

    def test_conflict_both_drafts_retained(self):
        first = self.draft()
        self.clips[1]["name"] = "另一窗口"
        with self.assertRaisesRegex(web.WebUIError, "冲突|其他任务"):
            web.save_draft(self.key, self.media, 2, self.clips, expected="")
        self.assertEqual(first["revision"], web.read_draft(self.key)["revision"])
        conflict = next((web.DRAFT_DIR / "conflicts").glob("*.json"))
        self.assertEqual("另一窗口", web.load_json(conflict)["segments"][1]["name"])
        with self.assertRaises(web.WebUIError):
            web.submit_analysis([self.key], {}, {}, revisions={self.key: ""}, overwrite=True)

    def test_same_stem_never_overwrites_portable_draft(self):
        web.save_configuration({"webuiSettings": {"outdir": "output"}})
        self.draft()
        other = self.new_media(self.root / "extra" / self.media.name)
        web.register_external_sources([str(other)])
        key = web.FILES.fingerprint(other)
        web.save_draft(key, other, 2, [self.clips[1]])
        first = web.export_portable_draft(self.key)
        original = first.read_bytes()
        planned = web.output_directory(other, None)
        second = web.export_portable_draft(key)
        self.assertNotEqual(first.parent, second.parent)
        self.assertEqual(planned, second.parent)
        self.assertEqual(original, first.read_bytes())
        self.assertEqual(second, web.export_portable_draft(key))

    def test_agent_may_annotate_but_not_edit(self):
        draft = self.draft()
        original = web.draft_path(self.key).read_bytes()
        args = dict(self.args, segmentId="a", revision=draft["revision"],
                    verdict="singing", note="试听后建议复核", name="建议名")
        for name, invalid in [("add", {"paths": ["C:\\"]}), ("export", self.args),
                              ("draft", dict(self.args, path="unregistered")),
                              ("analyze", {"fileIds": [self.key], "overwrite": True}),
                              ("suggest", dict(args, revision="stale")),
                              ("audition", dict(self.args, seconds=31))]:
            with self.assertRaises(ValueError):
                ocs.execute(name, invalid, mcp=True)
        ocs.execute("suggest", args, mcp=True)
        result = ocs.execute("review", self.args, mcp=True)
        self.assertEqual(1, len(result["draft"]["segments"]))
        self.assertEqual("建议名", result["notes"][0]["name"])
        self.assertEqual(original, web.draft_path(self.key).read_bytes())
        self.assertNotIn("建议名", json.dumps(web.build_portable_draft(self.key), ensure_ascii=False))
        self.clips[0]["start"] = 0.2
        web.save_draft(self.key, self.media, 2, self.clips)
        self.assertFalse(ocs.execute("draft", self.args)["notes"])

    def test_video_handoff_profiles_do_not_touch_project(self):
        self.draft()
        paths = []
        for profile, keys in [("timeline", ["start", "end"]), ("in-out", ["in", "out"])]:
            result = ocs.execute("handoff", dict(self.args, segmentIds=["b"], profile=profile))
            paths.append(result["cuts"])
            self.assertEqual({"S01": {"file": str(self.media), keys[0]: 1, keys[1]: 2}},
                             web.load_json(Path(result["cuts"])))
            self.assertEqual("b", web.load_json(Path(result["manifest"]))["shots"]["S01"]["id"])
            self.assertFalse(web.OUTPUT_DIR.exists())
        self.assertNotEqual(*paths)

    def test_cross_process_lock(self):
        with exclusive(self.root / "analysis.lock"):
            r = subprocess.run([sys.executable, "-B", "-c",
                                "from src.local_store import exclusive;from pathlib import Path;import sys\n"
                                "with exclusive(Path(sys.argv[1]),0): pass", str(self.root / "analysis.lock")],
                               cwd=ocs.ROOT, capture_output=True, timeout=10)
            self.assertNotEqual(0, r.returncode)
            self.assertIn(b"RuntimeError", r.stderr)

    def test_interruption_resumes_only_unfinished_items(self):
        self.draft()
        other = self.new_media(web.INPUT_DIR / "second.wav")
        key = web.FILES.fingerprint(other)
        job_id = "a" * 32
        job = dict(id=job_id, pid=123456789, kind="analyze-batch", created=time.time(), status="running",
                   items=[{"fileId": self.key, "status": "completed"}], fileIds=[self.key, key],
                   settings=web.effective_settings(), withPreview=False, recognition=True, overwriteDrafts=False,
                   concurrency=2, revisions={self.key: "", key: ""})
        web.save_json(web.JOBS.directory / (job_id + ".json"), job)
        self.assertEqual("interrupted", web.JOBS.get(job_id)["status"])
        with patch.object(web, "analyze_file", return_value={"draft": {"segments": []}}) as analyze:
            done = ocs.job_result(web.resume_analysis(job_id, allow_network=False), False)
            self.assertEqual("completed", done["status"])
            analyze.assert_called_once()
            self.assertEqual(key, analyze.call_args.args[1])
            self.assertFalse(analyze.call_args.args[3]["music-recognition-enabled"])
        new_store = web.JobStore(web.JOBS.directory)
        self.assertEqual("completed", new_store.get(done["jobId"])["status"])
        with self.assertRaises(web.WebUIError):
            web.resume_analysis(done["jobId"])

    def test_json_cli_from_other_directory(self):
        self.draft()
        result, = self.command("analyze", "--file-ids", self.key)
        self.assertTrue(result["ok"])
        self.assertEqual("skipped", result["result"]["items"][0]["status"])
        result, = self.command("status", "--job-id", result["result"]["jobId"])
        self.assertEqual("completed", result["result"]["status"])
        self.assertFalse(web.OUTPUT_DIR.exists())

    @unittest.skipUnless(os.environ.get("RUN_FFMPEG_WEBUI_TESTS"), "requires ffmpeg")
    def test_cli_and_real_mcp_stdio(self):
        self.draft()
        requests = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "ocs_audition",
                "arguments": dict(self.args, segmentId="b")}},
            {"id": 4, "method": "tools/call", "params": {"name": "ocs_add"}},
            {"id": 5, "method": "tools/call", "params": {"name": "ocs_draft", "arguments": self.args}},
        ]
        lines = "".join(json.dumps(dict(r, jsonrpc="2.0")) + "\n" for r in requests)
        init, tools, audio, denied, data = self.command("mcp", input_text=lines)
        self.assertEqual("2025-11-25", init["result"]["protocolVersion"])
        self.assertEqual(set(ocs.ACTIONS), {t["name"][4:] for t in tools["result"]["tools"]})
        self.assertEqual(-32602, denied["error"]["code"])
        self.assertGreater(len(base64.b64decode(audio["result"]["content"][1]["data"])), 12000)
        self.assertEqual(self.key, data["result"]["structuredContent"]["draft"]["fileId"])
        options = ("export", "--file-id", self.key, "--formats", "wav", "mp3")
        planned, = self.command(*options, "--plan")
        self.assertFalse(web.OUTPUT_DIR.exists())
        actual, = self.command(*options)
        files = [Path(row["output_file"]) for row in actual["result"]["result"]["outputs"]]
        self.assertEqual([p.name for p in files], planned["result"]["files"])
        self.assertTrue(all(p.is_file() for p in files))
        self.assertTrue(self.media.exists())
