# SPDX-License-Identifier: MPL-2.0
import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src import bilisegment_webui as web, ocs, streamer_profiles
from src.virtual_media import VirtualMedia, clip_input


class VirtualTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        fields = ("ROOT CONFIG_PATH INPUT_DIR OUTPUT_DIR RECYCLE_DIR REPORT_DIR DRAFT_DIR CACHE_DIR "
                  "RECOGNITION_TEMP_DIR EXTERNAL_SOURCES_PATH JOBS FILES LOW_SPEC_PREVIEW_MODE").split()
        before = {key: getattr(web, key) for key in fields}
        self.addCleanup(lambda: vars(web).update(before))
        ocs.workspace(self.root)
        web.set_low_spec_preview_mode(False)
        web.INPUT_DIR.mkdir()
        self.paths = [web.INPUT_DIR / name for name in ("第一'卷.mp4", "第二 卷.mp4")]
        for n, path in enumerate(self.paths):
            path.write_bytes(bytes([n]) * 120)
        self.ids = [web.FILES.fingerprint(p) for p in self.paths]
        self.options = {"fileIds": self.ids, "name": "测试整场"}
        self.probe = {"duration": 4.0, "audioCodec": "aac", "format": "mp4",
                      "layout": [{"codec_type": "video", "codec_name": "h264"},
                                 {"codec_type": "audio", "codec_name": "aac"}]}

    def join(self):
        with patch.object(web, "probe_media", return_value=self.probe):
            return ocs.execute("join", self.options)["joinedId"]

    def test_registration_rebinds_only_exact_members_and_order(self):
        key = self.join()
        web.FILES = web.FileRegistry()
        source = web.FILES.get(key)
        self.assertIsInstance(source, VirtualMedia)
        self.assertEqual(8, web.media_duration_seconds(source))
        self.assertEqual(3, len(web.files_payload()["files"]))
        self.assertFalse(web.CACHE_DIR.exists())
        self.assertEqual([(self.paths[0], 3, 4), (self.paths[1], 0, 1)], list(source.slices(3, 5)))
        self.assertEqual(str(self.paths[1]), clip_input(source, 4, 5)[-1])
        self.assertFalse(source.manifest.exists())
        self.assertNotIn("-f", clip_input(source, 1, 4))
        self.assertIn("concat", clip_input(source, 3, 5))
        self.assertIn("第一'\\''卷", source.manifest.read_text(encoding="utf-8"))
        original = web.sampled_media_fingerprint(source)
        web.save_draft(key, source, 8, [{"id": "a", "start": 3, "end": 6, "name": "保留"}])
        portable = web.build_portable_draft(key)
        self.assertEqual(original, portable["media"]["fingerprint"])
        self.assertNotIn(str(self.root), str(portable))
        self.assertIsNone(web.read_draft(self.ids[0]))
        ocs.execute("unjoin", {"fileId": key})
        self.assertEqual(2, len(web.files_payload()["files"]))
        self.assertTrue(all(p.exists() for p in self.paths))
        self.assertTrue(web.draft_path(key).is_file())
        self.assertEqual(key, self.join())
        self.assertEqual("保留", web.read_draft(key)["segments"][0]["name"])
        self.ids.reverse()
        other = self.join()
        self.assertNotEqual(key, other)
        self.assertNotEqual(original, web.sampled_media_fingerprint(web.FILES.get(other)))
        self.paths[0].write_bytes(b"different")
        with self.assertRaises(web.WebUIError):
            web.FILES.get(other)
        self.assertTrue(all(row["offline"] for row in web.files_payload()["joins"]))
        self.assertEqual(2, len(web.files_payload()["files"]))
        web.remove_join(key)

    def test_failure_paths_and_backend_guards(self):
        for ids in [[], self.ids[:1], [self.ids[0]] * 2, [str(p) for p in self.paths], [None, 3]]:
            with self.assertRaises(web.WebUIError):
                web.create_join({"fileIds": ids})
        audio = {"codec_type": "audio", "codec_name": "opus"}
        with patch.object(web, "probe_media", side_effect=[self.probe, {**self.probe, "layout": [audio]}]):
            with self.assertRaisesRegex(web.WebUIError, "参数不一致"):
                web.create_join(self.options)
        key = self.join()
        with self.assertRaisesRegex(web.WebUIError, "已存在"):
            self.join()
        with self.assertRaisesRegex(web.WebUIError, "再次合并"):
            web.create_join({"fileIds": [key, self.ids[0]]})
        with self.assertRaisesRegex(web.WebUIError, "不支持移动"):
            web.cut_worker("x", key, [], overwrite=False, move_source=True,
                           export_formats=["mp4"], filename_fields=["sequence"])
        with self.assertRaises(web.WebUIError):
            web.resolve_preview_file(key, -1)
        with self.assertRaises(web.WebUIError):
            web.resolve_preview_file(key, 2)
        with patch.object(web.JOBS, "list", return_value=[{"status": "running", "fileIds": [key]}]):
            with self.assertRaisesRegex(web.WebUIError, "处理中"):
                web.remove_join(key)

    def test_incompatible_volumes_explain_the_difference_without_joining(self):
        video = dict(index=0, codec_type="video", codec_name="h264", width=1920, height=1080)
        audio = dict(index=1, codec_type="audio", codec_name="aac", sample_rate="48000", channels=2)
        first = {**self.probe, "layout": [video, audio]}
        cases = [
            ([dict(video, width=1600, height=1280), audio], ("分辨率", "1920×1080", "1600×1280")),
            ([dict(audio, index=0), dict(video, index=1)], ("轨道顺序", "视频、音频", "音频、视频")),
            ([video, dict(audio, sample_rate="44100")], ("采样率", "48000", "44100")),
            ([video, dict(audio, channels=1)], ("声道", "2", "1")),
            ([dict(video, codec_name="hevc"), audio], ("编码", "h264", "hevc")),
            ([dict(video, time_base="1/90000"), audio], ("时间基", "1/90000")),
            ([dict(audio, index=0)], ("轨道数量",)),
        ]
        for layout, expected in cases:
            with self.subTest(layout=layout), patch.object(web, "probe_media", side_effect=[first, {**first, "layout": layout}]):
                with self.assertRaises(web.WebUIError) as exc:
                    ocs.execute("join", self.options)
                message = str(exc.exception)
                for item in (*expected, "未合并", "分开处理", "第 1 卷", "第 2 卷", *(p.name for p in self.paths)):
                    self.assertIn(item, message)
                self.assertNotIn(str(self.root), message)
                self.assertFalse(web.joins_path().exists())
        self.assertTrue(all(p.stat().st_size == 120 for p in self.paths))

    def test_unusable_volume_is_identified_before_creating_a_join(self):
        for bad in (ValueError("missing format"), {**self.probe, "audioCodec": None}, {**self.probe, "duration": 0}):
            with self.subTest(bad=bad), patch.object(web, "probe_media", side_effect=[self.probe, bad]):
                with self.assertRaises(web.WebUIError) as exc:
                    web.create_join(self.options)
                for item in ("第 2 卷", self.paths[1].name, "未合并", "分开处理"):
                    self.assertIn(item, str(exc.exception))
                self.assertFalse(web.joins_path().exists())

    def test_single_recognition_requires_consent_and_only_returns_suggestions(self):
        prepare = self.enterContext(patch.object(web.music_component, "prepare", return_value=""))
        key = self.join()
        draft = web.save_draft(key, web.FILES.get(key), 8, [{"id": "a", "start": 0, "end": 8, "name": "手填"}])
        payload = {"fileId": key, "segmentId": "a", "revision": draft["revision"]}
        with patch.object(web, "recognize_sample", return_value={"success": True, "title": "自动"}) as lookup:
            with self.assertRaises(web.WebUIError):
                web.recognize_one(payload)
            payload["allowNetwork"] = True
            with patch.object(web, "file_profile", return_value={"allowRecognition": False}):
                with self.assertRaises(web.WebUIError):
                    web.recognize_one(payload)
            with self.assertRaises(web.WebUIError):
                web.recognize_one({**payload, "revision": "stale"})
            lookup.assert_not_called()
            prepare.assert_not_called()
            self.assertEqual("自动", web.recognize_one(payload)["name"])
            prepare.assert_called_once()
            lookup.assert_called_once()
        self.assertEqual("手填", web.read_draft(key)["segments"][0]["name"])
        self.assertEqual(draft["revision"], web.draft_revision(key))

    def test_profiles_and_handoff_follow_original_volumes(self):
        outside = self.root / "other.mp4"
        self.paths[1].rename(outside)
        self.ids[1] = web.FILES.fingerprint(outside)
        self.paths[1] = outside
        result = web.register_external_sources([str(outside)])
        sid = next(s["id"] for s in result["sources"] if s["id"] != "input")
        profile = {"name": "主播", "sourceIds": ["input"], "id": "a" * 16, "settings": {},
                   "color": "teal", "allowRecognition": False}
        streamer_profiles.write(web.profile_path(), [profile])
        with self.assertRaisesRegex(web.WebUIError, "同一个工作区"):
            self.join()
        streamer_profiles.write(web.profile_path(), [{**profile, "sourceIds": ["input", sid]}])
        key = self.join()
        self.assertFalse(web.file_profile(key)["allowRecognition"])
        source = web.FILES.get(key)
        web.save_draft(key, source, 8, [{"id": "a", "start": 3, "end": 6}])
        result = ocs.execute("handoff", {"fileId": key}, mcp=True)
        cuts = web.load_json(Path(result["cuts"]))
        self.assertEqual([{"file": str(self.paths[0]), "start": 3, "end": 4},
                          {"file": str(outside), "start": 0, "end": 2}], list(cuts.values()))
        streamer_profiles.write(web.profile_path(), [profile])
        self.assertTrue(web.files_payload()["joins"][0]["offline"])

    @unittest.skipUnless(os.environ.get("RUN_FFMPEG_WEBUI_TESTS"), "requires ffmpeg")
    def test_real_preview_waveform_and_export_crossing_boundary(self):
        web.save_configuration({"webuiSettings": {"outdir": "output"}})
        for color, path in zip(("red", "blue"), self.paths):
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "lavfi",
                            "-i", f"color=c={color}:s=320x180:r=25:d=4", "-f", "lavfi",
                            "-i", "anullsrc=r=48000:cl=stereo", "-t", "4", "-c:v", "libx264",
                            "-bf", "0", "-g", "25", "-c:a", "aac", str(path)], check=True)
        self.ids[:] = [web.FILES.fingerprint(p) for p in self.paths]
        key = web.create_join(self.options)["joinedId"]
        media = web.FILES.get(key)
        self.assertEqual(8, web.prepare_preview(key, media)["duration"])
        self.assertEqual(self.paths[1], web.resolve_preview_file(key, 1)[0])
        self.assertTrue(web.preview_is_ready(key))
        self.assertFalse(list(web.CACHE_DIR.rglob("*.mp4")))
        self.assertEqual(3200, len(web.generate_waveform(key, media, 8)["peaks"]))
        ready = [f["id"] for f in web.files_payload()["files"] if f["hasPreview"]]
        self.assertEqual([key], ready)
        self.assertFalse(web.OUTPUT_DIR.exists())
        self.assertFalse(web.draft_path(key).exists())
        web.set_low_spec_preview_mode(True)
        self.assertFalse(web.preview_is_ready(key))
        web.set_low_spec_preview_mode(False)
        with patch.object(web, "recognize_audio_with_netease", side_effect=web.media_duration_seconds) as lookup:
            self.assertAlmostEqual(10, web.recognize_sample(media, 1, 6), delta=.05)
            lookup.assert_called_once()
        clip = {"id": "a", "start": 3, "end": 6, "name": "跨卷"}
        web.save_draft(key, media, 8, [clip])
        with patch.object(web.JOBS, "update"):
            result = web.cut_worker("export", key, [clip], overwrite=False, move_source=False,
                                    export_formats=["wav", "mp4", "flv", "mkv-hires"], filename_fields=["name"])
        self.assertEqual(4, len(result["outputs"]))
        self.assertTrue(Path(result["draftFile"]).is_file())
        wav, video, flv, mkv = (Path(row["output_file"]) for row in result["outputs"])
        self.assertAlmostEqual(3, web.media_duration_seconds(wav), delta=.05)
        self.assertAlmostEqual(3, web.media_duration_seconds(flv), delta=.1)
        self.assertAlmostEqual(3, web.media_duration_seconds(mkv), delta=.1)
        for time, channel in [(.4, 0), (2, 2)]:
            rgb = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(time), "-i", str(video),
                                           "-frames:v", "1", "-vf", "scale=1:1", "-pix_fmt", "rgb24",
                                           "-f", "rawvideo", "pipe:1"])
            self.assertGreater(rgb[channel], 200)
        web.clear_preview_cache()
        self.assertFalse(web.preview_is_ready(key))
        self.assertEqual("跨卷", web.read_draft(key)["segments"][0]["name"])

    def test_flv_tail_uses_actual_packets_and_stream_origin(self):
        data = {"format": {"start_time": "0.006"},
                "packets": [{"pts_time": "3600.293", "duration_time": "0.016"},
                            {"pts_time": "3600.283", "duration_time": "0.021"}]}
        with patch.object(web, "run_process") as probe:
            probe.return_value.stdout = json.dumps(data)
            self.assertEqual(3600.303, web.volume_duration(self.paths[0], {"duration": 3600, "format": "flv"}))
