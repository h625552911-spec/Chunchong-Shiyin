# SPDX-License-Identifier: MPL-2.0
import unittest
from unittest.mock import Mock

from src.ced_assist import Scores
from src.song_review import fingerprint_start, recognition_windows, recognize_clip, review_flags, sanitize_review


VOICE = Scores(.02, .9, .25)
TALK = Scores(.8, .6, .001)
MUSIC = Scores(.01, .9, .0002)
MISS = {"success": False, "error": "no match"}
A = {"success": True, "title": "第一首", "artist": "歌手"}
B = {"success": True, "title": "第二首", "artist": "歌手"}


class SongReviewTests(unittest.TestCase):
    def test_focus_and_evidence_match_netease_actual_six_seconds(self):
        scores = [TALK] * 12 + [VOICE] * 6 + [TALK] * 12
        identify = Mock(side_effect=[A, MISS])
        _, review = recognize_clip(scores[:29], 0, 29, identify)
        identify.assert_called_once_with(8, 15)
        self.assertEqual(12, review["matches"][0]["start"])
        self.assertEqual([2, 2, 4, 6], [fingerprint_start(2, n) for n in (1, 6, 8, 15)])

    def test_only_total_misses_retry_separate_accompaniment(self):
        scores = ([VOICE] * 30 + [MUSIC] * 30) * 3
        identify = Mock(side_effect=[MISS] * 3 + [A, A])
        name, review = recognize_clip(scores, 0, 180, identify)
        self.assertEqual("第一首 - 歌手", name)
        self.assertEqual(5, identify.call_count)
        pos = sorted(call.args[0] for call in identify.call_args_list)
        self.assertTrue(all(b >= a + 15 for a, b in zip(pos, pos[1:])))
        self.assertTrue(all(scores[r["start"]] == MUSIC for r in review["matches"]))
        for results in ([A, MISS, MISS], [MISS] * 3 + [OSError()]):
            identify = Mock(side_effect=results)
            recognize_clip(scores, 0, 180, identify)
            self.assertEqual(len(results), identify.call_count)

    def test_versions_vote_together_but_retain_each_original(self):
        variant = {**A, "title": "第一首（伴奏）"}
        name, review = recognize_clip([VOICE] * 99, 0, 99, Mock(side_effect=[variant, A]))
        self.assertEqual("第一首 - 歌手", name)
        self.assertEqual([], review["flags"])
        self.assertIn(variant["title"], [m["title"] for m in review["matches"]])

    def test_too_short_does_not_send_a_truncated_fingerprint(self):
        identify = Mock()
        name, review = recognize_clip([VOICE] * 5, 0, 5, identify)
        self.assertFalse(name)
        self.assertEqual(["unmatched"], review["flags"])
        identify.assert_not_called()

    def test_windows_are_separate_in_bounds_and_favor_vocals(self):
        scores = [TALK] * 20 + [VOICE] * 15 + [TALK] * 145
        windows = recognition_windows(scores, 1.2, 175.75)
        self.assertEqual(3, len(windows))
        self.assertEqual((20, 15), windows[0])
        self.assertGreater(windows[1][0], 115)
        for length in (0.1, 5, 15, 16, 29.999, 30, 44, 45, 79.14, 500):
            windows = sorted(recognition_windows([], 10.35, 10.35 + length))
            self.assertGreaterEqual(len(windows), 1)
            self.assertLessEqual(len(windows), 3)
            self.assertTrue(all(10.35 <= a and 0 < b <= 15 and a + b <= 10.35 + length + 1e-5
                                for a, b in windows))
            self.assertTrue(all(a + length <= b + 1e-5 for (a, length), (b, _) in zip(windows, windows[1:])))

    def test_matching_samples_stop_early(self):
        identify = Mock(side_effect=[A, A])
        name, review = recognize_clip([VOICE] * 160, 0, 160, identify)
        self.assertEqual("第一首 - 歌手", name)
        self.assertEqual(2, identify.call_count)
        self.assertEqual([], review["flags"])
        self.assertEqual(2, len(review["matches"]))
        self.assertEqual("歌手", review["matches"][0]["artist"])

    def test_miss_retry_conflict_and_majority(self):
        for responses, name, flags in (
            ([MISS, MISS, A], "第一首 - 歌手", []),
            ([A, B, B], "第二首 - 歌手", ["conflict"]),
            ([A, B, MISS], "", ["conflict"]),
            ([MISS] * 3, "", ["unmatched"]),
        ):
            identify = Mock(side_effect=responses)
            result, review = recognize_clip([VOICE] * 95, 0, 95, identify)
            self.assertEqual(name, result)
            self.assertEqual(flags, review["flags"])
            self.assertEqual(3, identify.call_count)

    def test_network_errors_stop_without_exposing_error_text(self):
        for error in (OSError("private path"), {"success": False, "error": "private path"}):
            identify = Mock(side_effect=[error])
            name, review = recognize_clip([VOICE] * 100, 0, 100, identify)
            self.assertEqual("", name)
            self.assertEqual(["unavailable"], review["flags"])
            self.assertNotIn("private", str(review))
            self.assertEqual(1, identify.call_count)

    def test_local_flags_ignore_short_intro_and_keep_long_instrumental(self):
        self.assertEqual([], review_flags([TALK] * 12 + [VOICE] * 88, 0, 100))
        self.assertEqual(["speech"], review_flags([VOICE] * 40 + [TALK] * 15 + [VOICE] * 45, 0, 100))
        self.assertEqual(["weakVocal"], review_flags([MUSIC] * 90, 0, 90))
        self.assertEqual(["long"], review_flags([VOICE] * 550, 0, 550))

    def test_review_only_retains_safe_bounded_evidence(self):
        self.assertIsNone(sanitize_review({"flags": [None, [], "untrusted"]}, 50))
        record = sanitize_review({"flags": ["long", "long", "unknown"], "confirmed": "false",
                                  "matches": [{"start": -1}, {"start": 55}, {"start": float("nan")},
                                              {"start": 10, "title": "题", "artist": "人", "raw": "unsafe"}]}, 50)
        self.assertEqual(["long"], record["flags"])
        self.assertFalse(record.get("confirmed"))
        self.assertNotIn("unsafe", str(record))
        self.assertEqual(1, len(record["matches"]))
