# SPDX-License-Identifier: MPL-2.0
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import analysis_cache as analysis
from src import bilisegment_core as core
from src import bilisegment_webui as web
from src.ced_assist import CedAssistant, Scores


VOCAL = Scores(0.06, 0.7, 0.04)
UNKNOWN = Scores(0.1, 0.1, 0.0001)


class DetectorTests(unittest.TestCase):
    def test_context_windows_match_one_pass_including_partial_last_second(self):
        import numpy as np
        audio = np.arange(10 * core.PCM_RATE + 7, dtype="<i2").tobytes()

        def scan(seconds):
            assistant = CedAssistant()
            seen = []
            def collect(batch):
                self.assertLessEqual(len(batch), 8)
                seen.extend(batch.copy())
                return [UNKNOWN] * len(batch)
            with patch.object(assistant, "_predict", side_effect=collect):
                for block in core.pcm_windows(io.BytesIO(audio), seconds):
                    assistant.scan(*block)
            return np.array(seen)

        windows = scan(5)
        self.assertEqual((11, 64000), windows.shape)
        np.testing.assert_array_equal(windows, scan(100))
        self.assertAlmostEqual(1 / 32768, windows[0, 24001])

    def test_bundled_onnx_runs_on_cpu_without_network(self):
        assistant = CedAssistant()
        assistant.scan(0, 1.2, 0, bytes(38400))
        self.assertEqual(2, len(assistant.scores))
        for item in assistant.scores:
            self.assertTrue(all(0 <= score <= 1 for score in item))

    def test_missing_model_reports_dependency(self):
        with tempfile.TemporaryDirectory() as temp, patch("src.ced_assist.MODEL_DIR", Path(temp)):
            with self.assertRaisesRegex(core.SegmentDependencyError, "CED-Tiny.*models/ced-tiny"):
                CedAssistant().scan(0, 1, 0, bytes(32000))


class SinglePipelineTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = root / "source.mp4"
        source.touch()
        self.enterContext(patch.object(web, "REPORT_DIR", root))
        self.enterContext(patch.object(web, "CACHE_DIR", root / "cache"))
        self.enterContext(patch.object(web, "DRAFT_DIR", root / "drafts"))
        self.enterContext(patch.object(web.FILES, "get", return_value=source))
        self.enterContext(patch.object(web, "prepare_preview", return_value={"duration": 200}))
        self.enterContext(patch.object(web, "generate_waveform"))
        self.enterContext(patch.object(web.JOBS, "update"))
        self.ina = self.enterContext(patch.object(analysis, "run_ina_segmentation",
            return_value=[("music", 0, 80), ("speech", 80, 120), ("music", 120, 200)]))
        self.assistant = self.enterContext(patch.object(analysis, "CedAssistant"))
        self.assistant.return_value.scores = [VOCAL] * 80 + [UNKNOWN] * 40 + [VOCAL] * 80
        self.old = web.save_draft("abc", source, 200, [{"start": 2, "end": 9, "name": "手改"}],
                                  {"segmentation-mode": "ina-ced"})

    def run_analysis(self, recognize=False):
        settings = web.validate_settings({"segmentation-mode": "ina"})
        return web.analyze_file("j", "abc", settings, {"music-recognition-enabled": recognize})

    def test_only_v2_runs_and_old_drafts_retain_their_provenance(self):
        self.assertNotIn("segmentation-mode", web.validate_settings({"segmentation-mode": "ina-ced"}))
        self.assertEqual(self.old, web.read_draft("abc"))
        self.assertEqual("ina-ced", web.build_portable_draft("abc")["draft"]["settings"]["segmentation-mode"])
        with patch.object(web, "recognize_sample") as identify:
            self.run_analysis()
            result = self.run_analysis()
        identify.assert_not_called()
        self.assertEqual({"ina": True, "ced": True}, result["cacheHits"])
        self.assertEqual("ina-ced-v2", result["draft"]["settings"]["segmentation-mode"])
        self.assertEqual(2, len(result["draft"]["segments"]))
        self.ina.assert_called_once()
        self.assistant.assert_called_once()

    def test_optional_client_unavailable_does_not_abort_segmentation(self):
        with patch.object(web.music_component, "prepare", return_value="组件获取失败") as prepare, \
             patch.object(web, "recognize_sample") as identify:
            self.run_analysis()
            prepare.assert_not_called()
            result = self.run_analysis(recognize=True)
            prepare.assert_called_once()
            identify.assert_not_called()
        self.assertEqual(result["recognitionWarning"], "组件获取失败")
        self.assertEqual(len(web.read_draft("abc")["segments"]), 2)

    def test_review_round_trip_does_not_override_manual_title(self):
        self.enterContext(patch.object(web.music_component, "prepare", return_value=""))
        with patch.object(web, "recognize_sample", return_value={
            "success": True, "title": "识别", "artist": "歌手", "cover": "ignored",
        }) as identify:
            draft = self.run_analysis(recognize=True)["draft"]
        self.assertEqual(4, identify.call_count)
        self.assertEqual("识别 - 歌手", draft["segments"][0]["name"])
        draft["segments"][0]["name"] = "手改"
        draft["segments"][0]["review"]["confirmed"] = True
        web.save_draft("abc", web.FILES.get("abc"), 200, draft["segments"], draft["settings"])
        portable = web.build_portable_draft("abc")
        with patch.object(web, "media_duration_seconds", return_value=200):
            clip = web.import_portable_draft("abc", portable, overwrite=True, force_mismatch=False)["draft"]["segments"][0]
        self.assertEqual("手改", clip["name"])
        self.assertTrue(clip["review"]["confirmed"])
        self.assertEqual("识别", clip["review"]["matches"][0]["title"])
        self.assertNotIn("cover", clip["review"]["matches"][0])

    def test_failure_keeps_existing_draft(self):
        self.ina.side_effect = RuntimeError("CED-Tiny failed")
        with self.assertRaisesRegex(RuntimeError, "CED-Tiny"):
            self.run_analysis()
        self.assertEqual(self.old, web.read_draft("abc"))

    def test_service_failure_does_not_lose_selections(self):
        self.enterContext(patch.object(web.music_component, "prepare", return_value=""))
        with patch.object(web, "recognize_sample", return_value={"success": False, "error": "timeout"}):
            draft = self.run_analysis(recognize=True)["draft"]
        self.assertEqual(2, len(draft["segments"]))
        for clip in draft["segments"]:
            self.assertEqual("", clip["name"])
            self.assertIn("unavailable", clip["review"]["flags"])

    def test_component_download_failure_only_delays_one_item(self):
        with patch.object(web.music_component, "prepare", return_value="下载失败") as prepare:
            result = web.analyze_batch_worker(
                "j", ["def", "ghi"], web.validate_settings({}),
                {"music-recognition-enabled": True}, overwrite_drafts=False)
        prepare.assert_called_once()
        self.assertEqual(["下载失败", "下载失败"], [i["recognitionWarning"] for i in result["items"]])
        self.assertTrue(all(i["status"] == "completed" for i in result["items"]))

    def test_batch_uses_v2_without_replacing_existing_draft(self):
        result = web.analyze_batch_worker(
            "j", ["abc", "def"], web.validate_settings({"segmentation-mode": "ina-ced"}),
            {"music-recognition-enabled": False}, overwrite_drafts=False,
        )
        self.assertEqual(["skipped", "completed"], [row["status"] for row in result["items"]])
        self.assertEqual(self.old, web.read_draft("abc"))
        self.assertEqual("ina-ced-v2", web.read_draft("def")["settings"]["segmentation-mode"])
        self.assertEqual(2, len(web.read_draft("def")["segments"]))
        self.ina.assert_called_once()
