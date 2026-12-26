# SPDX-License-Identifier: MPL-2.0
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src import bilisegment_webui as web
from src import local_review, ocs
from src.ced_assist import Scores

VOCAL = Scores(.03, .8, .2)
SPEECH = Scores(.9, .03, .001)
BACKING = Scores(.7, .9, .005)
QUIET = Scores(0, 0, 0)


class LocalEvidenceTests(unittest.TestCase):
    def inspect(self, rows, clips, focus="balanced"):
        draft = dict(revision="r1", fileId="key", segments=clips, duration=len(rows))
        before = copy.deepcopy(draft)
        result = local_review.inspect_draft(draft, rows, focus)
        self.assertEqual(before, draft)
        return result

    def test_gaps_do_not_require_titles_or_merge_on_title_alone(self):
        def gaps(middle, first="", second=""):
            a = dict(id="a", start=0, end=60, name=first)
            b = dict(id="b", start=60 + len(middle), end=120 + len(middle), name=second)
            return self.inspect([VOCAL]*60 + middle + [VOCAL]*60, [a, b])["gaps"]
        self.assertEqual("musicContinues", gaps([BACKING]*53)[0]["reason"])
        self.assertEqual("shortPause", gaps([SPEECH]*10)[0]["reason"])
        self.assertTrue(gaps([BACKING]*10, "曲名 - A", "曲名 - B")[0]["sameTitle"])
        self.assertFalse(gaps([SPEECH]*25, "同名", "同名"))
        self.assertFalse(gaps([BACKING]*53, "曲目1", "曲目2"))
        self.assertFalse(gaps([BACKING]*91))
        self.assertFalse(gaps([QUIET]*10))

    def test_missed_singing_stays_in_free_space(self):
        rows = [VOCAL]*100 + [SPEECH]*40 + [VOCAL]*30
        clips = [dict(id="left", start=0, end=35.4), dict(id="right", start=97.6, end=130)]
        result = self.inspect(rows, clips)
        self.assertFalse(result["gaps"])
        self.assertEqual([(35.4, 97.6)], [(i["start"], i["end"]) for i in result["missed"]])
        self.assertEqual(2, len(self.inspect(rows, clips, "broad")["missed"]))
        self.assertFalse(self.inspect([VOCAL]*40, [], "vocal")["missed"])
        self.assertFalse(self.inspect([BACKING]*100, [])["missed"])
        runs = [VOCAL]*55 + [Scores(.03, .8, .001)]*14 + [VOCAL]*55
        self.assertEqual(1, len(self.inspect(runs, [])["missed"]))

    def test_onset_before_clip_requires_singing_on_both_sides(self):
        rows = [SPEECH]*40 + [Scores(.03, .8, .001)]*10 + [VOCAL]*80
        clips = [dict(id="b", start=59.7, end=130)]
        self.assertEqual([(40, 59.7)], [(s["start"], s["end"]) for s in self.inspect(rows, clips)["leadIns"]])
        for bad in (rows[:60] + [SPEECH]*70, [BACKING]*60 + rows[60:], [VOCAL]*130):
            self.assertFalse(self.inspect(bad, clips)["leadIns"])
        clips.insert(0, dict(id="a", start=0, end=45))
        self.assertFalse(self.inspect(rows, clips)["leadIns"])

    def test_missed_clip_can_also_be_a_truncated_opening(self):
        clips = [dict(id="tail", start=84.1, end=165)]
        hit = self.inspect([VOCAL]*165, clips)["missed"][0]
        self.assertEqual((0, 84, "tail"), (hit["start"], hit["end"], hit["nextId"]))
        for rows in ([VOCAL]*84 + [SPEECH]*81, [VOCAL]*75 + [SPEECH]*9 + [VOCAL]*81):
            self.assertNotIn("nextId", self.inspect(rows, clips)["missed"][0])

    def test_tags_express_occupancy_not_identity(self):
        clips = [dict(id="test", start=0, end=100)]
        rows = [VOCAL]*65 + [BACKING]*35
        evidence = self.inspect(rows, clips)["tags"][0]
        self.assertEqual(("mixed", 65, 35, 100), tuple(evidence[k] for k in ("tag", "vocal", "speech", "music")))
        self.assertTrue(evidence["check"])
        self.assertFalse(self.inspect(rows, clips, "broad")["tags"][0]["check"])
        clips[0]["review"] = {"local": evidence}
        saved = self.inspect([], clips)
        self.assertFalse(saved["available"])
        self.assertEqual(1, len(saved["tags"]))
        clips[0]["start"] = 1
        self.assertFalse(self.inspect([], clips)["tags"])


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        fields = ("ROOT CONFIG_PATH INPUT_DIR OUTPUT_DIR RECYCLE_DIR REPORT_DIR DRAFT_DIR CACHE_DIR "
                  "RECOGNITION_TEMP_DIR EXTERNAL_SOURCES_PATH JOBS FILES").split()
        before = {key: getattr(web, key) for key in fields}
        self.addCleanup(lambda: vars(web).update(before))
        ocs.workspace(root)
        web.INPUT_DIR.mkdir()
        self.a = web.INPUT_DIR / "a.wav"
        self.b = root / "外部" / "b.wav"
        self.b.parent.mkdir()
        for path in (self.a, self.b):
            path.touch()
        self.keys = [web.FILES.fingerprint(p) for p in (self.a, self.b)]
        sources = web.register_external_sources([str(self.b.parent), str(self.b)])["sources"]
        self.folder = next(s["id"] for s in sources if s["path"] == str(self.b.parent))
        self.file = next(s["id"] for s in sources if s["path"] == str(self.b))

    def add(self, name, source_ids, **changes):
        return web.update_profile(dict(revision=web.profile_data()["revision"],
                                  profile=dict(name=name, sourceIds=source_ids, **changes)))

    def test_multiple_sources_most_specific_binding_and_no_rescan(self):
        self.add("默认主播", ["input", self.folder], settings={"connect-gap": 16})
        self.add("单文件", [self.file], outdir="选段", exportFormats=["mp3"])
        with patch.object(web.FILES, "refresh", side_effect=AssertionError("unexpected rescan")):
            self.assertEqual("默认主播", web.file_profile(self.keys[0])["name"])
            self.assertEqual("单文件", web.file_profile(self.keys[1])["name"])
            self.assertEqual("选段", web.export_preferences(self.keys[1], None)["outdir"])
            self.assertEqual("临时", web.export_preferences(self.keys[1], {"outdir": "临时"})["outdir"])
        web.remove_external_source(self.file)
        self.assertEqual("默认主播", web.file_profile(self.keys[1])["name"])
        data = web.profile_data()
        self.assertFalse(data["profiles"][1]["sourceIds"])
        web.update_profile(dict(revision=data["revision"], id=data["profiles"][0]["id"]), remove=True)
        self.assertFalse(web.file_profile(self.keys[1]))
        self.assertTrue(self.b.exists())

    def test_conflicting_or_invalid_changes_rejected(self):
        self.add("主播", [self.folder])
        original = web.profile_path().read_bytes()
        for fields in ({"settings": {"outdir": "abc"}}, {"settings": {"connect-gap": -1}},
                       {"concurrency": 9}, {"allowRecognition": 1}, {"exportFormats": ["exe"]},
                       {"focus": "unknown"}, {"something": "bad"}):
            with self.subTest(fields=fields), self.assertRaises(web.WebUIError):
                self.add("新", ["input"], **fields)
        with self.assertRaises(web.WebUIError):
            self.add("冲突", [self.folder])
        with self.assertRaises(web.WebUIError):
            web.update_profile(dict(revision="", profile={"name": "旧页面", "sourceIds": []}))
        with self.assertRaises(web.WebUIError):
            web.submit_analysis(self.keys, {}, {}, profile_revision="")
        self.assertEqual(original, web.profile_path().read_bytes())

    def test_mixed_batch_freezes_settings_and_cannot_grant_network(self):
        self.add("A", ["input"], settings={"connect-gap": 16}, allowRecognition=False)
        self.add("B", [self.folder], settings={"connect-gap": 17}, concurrency=4)
        captured = []
        def run(job, file_id, params, opts, **kwargs):
            captured.append((file_id, params["connect-gap"], opts["music-recognition-enabled"],
                             opts["music-recognition-concurrency"]))
            return {"draft": {"segments": []}}
        with patch.object(web, "analyze_file", side_effect=run):
            self.assertEqual("completed", ocs.execute("analyze", dict(fileIds=self.keys, recognize=True))["status"])
            self.assertEqual([(self.keys[0], 16, False, 2), (self.keys[1], 17, True, 4)], captured)
            job = ocs.execute("analyze", dict(fileIds=self.keys), mcp=True)["jobId"]
            ocs.job_result(job, False)
            self.assertFalse(any(i[2] for i in captured[2:]))
            with self.assertRaises(ValueError):
                ocs.execute("analyze", dict(fileIds=self.keys, recognize=True), mcp=True)
            self.assertFalse(web.analysis_preferences({"webuiSettings": {"music-recognition-enabled": True}})["music-recognition-enabled"])
            job = web.submit_analysis([self.keys[0]], {"connect-gap": 8}, {}, single=True, use_draft_settings=True)
            ocs.job_result(job, False)
            self.assertEqual(8, captured[-1][1])
            plans = web.JOBS.get(job)["plans"]
            job = web.submit_analysis([self.keys[0]], {}, {}, saved_plans=plans)
            ocs.job_result(job, False)
            self.assertEqual(8, captured[-1][1])

    def test_agent_insights_and_pair_notes_do_not_edit(self):
        self.add("测试", ["input"], focus="vocal")
        key = self.keys[0]
        clips = [dict(id="a", start=0, end=60), dict(id="b", start=70, end=130)]
        draft = web.save_draft(key, self.a, 130, clips, expected="")
        before = web.draft_path(key).read_bytes()
        with patch.object(web, "cached_scores", return_value=[VOCAL]*60 + [SPEECH]*10 + [VOCAL]*60):
            insight = ocs.execute("insights", dict(fileId=key), mcp=True)
        self.assertEqual("vocal", insight["focus"])
        self.assertEqual("shortPause", insight["gaps"][0]["reason"])
        note = dict(fileId=key, segmentId="a", revision=draft["revision"], verdict="mergeNext", note="衔接")
        ocs.execute("suggest", note, mcp=True)
        with self.assertRaises(ValueError):
            ocs.execute("suggest", dict(note, segmentId="b"), mcp=True)
        self.assertEqual(before, web.draft_path(key).read_bytes())
        self.assertEqual("b", ocs.execute("draft", dict(fileId=key))["notes"][0]["next"]["id"])
        clips[1]["start"] += .5
        web.save_draft(key, self.a, 130, clips)
        self.assertFalse(ocs.execute("draft", dict(fileId=key))["notes"])
