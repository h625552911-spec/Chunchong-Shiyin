# SPDX-License-Identifier: MPL-2.0
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import analysis_cache as analysis
from src import bilisegment_core as core
from src import bilisegment_webui as web
from src.ced_assist import Scores, correct_segments


VOICE = Scores(0.05, 0.85, 0.09)
PIANO = Scores(0.02, 0.84, 0.001)
CHAT = Scores(0.8, 0.77, 0.002)
QUIET = Scores(0.03, 0.04, 0.001)


def clip(a, b, i=0):
    return core.MusicSegment(i, a, b, core.sec_to_timestamp(a), core.sec_to_timestamp(b))


def bounds(segments):
    return [(s.start, s.end) for s in segments]


class CorrectionTests(unittest.TestCase):
    def test_sustained_song_fills_gap_without_changing_baseline(self):
        base = [clip(0, 80.2), clip(94.28, 180, 1), clip(280, 355, 2)]
        scores = [VOICE] * 180 + [QUIET] * 100 + [VOICE] * 75
        result = correct_segments(base, scores)
        self.assertEqual([(0, 180), (280, 355)], bounds(result))
        self.assertEqual([0, 1], [s.index for s in result])
        self.assertEqual("0:03:00", result[0].end_timestamp)
        self.assertEqual(80.2, base[0].end)

    def test_no_bridge_over_talk_silence_or_long_gap(self):
        for gap in ([CHAT] * 14, [QUIET] * 14, [VOICE] * 31,
                    [VOICE] * 8 + [CHAT] * 3 + [VOICE] * 6, [PIANO] * 15):
            base = [clip(0, 80), clip(80 + len(gap), 200, 1)]
            result = correct_segments(base, [VOICE] * 80 + gap + [VOICE] * 120)
            self.assertEqual(2, len(result))
            self.assertLess(result[0].end, result[1].start)

    def test_intro_stops_on_speech_and_never_adds_more_than_eight_seconds(self):
        base = [clip(30.74, 120)]
        scores = [PIANO] * 30 + [VOICE] * 90
        self.assertEqual([(22.74, 120)], bounds(correct_segments(base, scores)))
        scores[25] = CHAT
        self.assertEqual([(26, 120)], bounds(correct_segments(base, scores)))
        scores[30] = CHAT
        self.assertEqual(bounds(base), bounds(correct_segments(base, scores)))

    def test_no_tail_growth_and_trim_only_contiguous_talk(self):
        base = [clip(0, 90.58)]
        self.assertEqual([(0, 90.58)], bounds(correct_segments(base, [VOICE] * 120)))
        self.assertEqual([(0, 86)], bounds(correct_segments(base, [VOICE] * 86 + [CHAT] * 20)))
        self.assertEqual([(0, 90.58)], bounds(correct_segments(base, [VOICE] * 89 + [CHAT] * 20)))
        self.assertEqual([(0, 90.58)], bounds(correct_segments(base, [VOICE] * 86 + [CHAT] * 20,
                                                                  final_min_seconds=88)))

    def test_no_new_songs_and_no_change_without_evidence(self):
        self.assertEqual([], correct_segments([], [VOICE] * 300))
        base = [clip(0.2, 65.34), clip(80, 149.3, 1)]
        self.assertEqual(bounds(base), bounds(correct_segments(base, [QUIET] * 150)))
        with self.assertRaises(core.SegmentDependencyError):
            correct_segments(base, [])


class RawCacheTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "test.mp4"
        self.source.write_bytes(b"media")
        self.ina = self.enterContext(patch.object(analysis, "run_ina_segmentation",
            return_value=[("music", 0, 80), ("speech", 80, 94), ("music", 94, 175)]))
        self.ced = self.enterContext(patch.object(analysis, "CedAssistant"))
        self.ced.return_value.scores = [VOICE] * 175
        self.settings = dict(web.CONFIG_DEFAULTS)
        self.cache = self.root / "cache"

    def run_models(self):
        return analysis.analyze_recording(self.source, duration=175, settings=self.settings,
                                          cache_dir=self.cache)

    def test_v2_one_inference_reuse_across_postprocessing(self):
        results = self.run_models()
        self.assertEqual({"ina": False, "ced": False}, results.cache_hits)
        self.assertEqual([(0, 175)], bounds(results.segments))
        self.settings.update({"start-padding": 0, "end-padding": 0, "connect-gap": 2,
                              "min-music-length": 3, "final-min-length": 1})
        self.settings["min-music-length"] = 90
        changed = self.run_models()
        self.assertEqual({"ina": True, "ced": True}, changed.cache_hits)
        self.assertEqual(results.scores, changed.scores)
        self.assertEqual([], changed.segments)
        self.ina.assert_called_once()
        self.ced.assert_called_once()

    def test_existing_ina_only_cache_can_add_ced(self):
        self.run_models()
        (self.cache / "ced.json").unlink()
        with patch.object(analysis, "decode_pcm") as decode, patch.object(analysis, "pcm_windows", return_value=[]):
            hits = self.run_models().cache_hits
            decode.assert_called_once()
        self.assertEqual({"ina": True, "ced": False}, hits)
        self.ina.assert_called_once()

    def test_changed_inference_and_source_invalidate_required_parts_only(self):
        self.run_models()
        self.settings["energy-ratio"] = 0.03
        self.assertEqual({"ina": False, "ced": True}, self.run_models().cache_hits)
        self.source.write_bytes(b"another media")
        self.assertEqual({"ina": False, "ced": False}, self.run_models().cache_hits)
        self.assertEqual(3, self.ina.call_count)
        self.assertEqual(2, self.ced.call_count)

    def test_bad_cache_is_recomputed_not_used_as_a_draft(self):
        self.run_models()
        (self.cache / "ina.json").write_bytes(b"{broken")
        self.assertEqual({"ina": False, "ced": True}, self.run_models().cache_hits)
        (self.cache / "ced.json").write_bytes(b"{}")
        with patch.object(analysis, "decode_pcm"), patch.object(analysis, "pcm_windows", return_value=[]):
            self.assertEqual({"ina": True, "ced": False}, self.run_models().cache_hits)
        self.assertEqual({"ina": True, "ced": True}, self.run_models().cache_hits)
