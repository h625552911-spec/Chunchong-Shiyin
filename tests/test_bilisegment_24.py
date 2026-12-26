# SPDX-License-Identifier: MPL-2.0
from __future__ import annotations

import json
import os
import subprocess
import unittest
import wave
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src import bilisegment_core as core
from src import bilisegment_webui as web
from src import flatten_bilisegment_output as flatten


def intervals(labels, **settings):
    return [(s.start, s.end) for s in core.extract_music_segments(labels, **settings)]


class SegmentationTests(unittest.TestCase):
    def test_waveform_streams_peak_groups_and_handles_short_final_group(self):
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "wave.json"
            # 31 s at 400 Hz, with peaks in the first and last partial groups.
            data = b"\0\x80" + bytes(12399 * 2) + b"\0\x40"
            with (
                patch.object(web, "waveform_path", return_value=dest),
                patch.object(web, "decode_pcm") as decode,
            ):
                decode.return_value.__enter__.return_value = BytesIO(data)
                waveform = web.generate_waveform("test", Path("source.wav"), 31.0025)
                self.assertEqual(6201, len(waveform["peaks"]))
                self.assertEqual((1, .5), (waveform["peaks"][0], waveform["peaks"][-1]))
                self.assertEqual(waveform, web.generate_waveform("test", Path("source.wav"), 31.0025))
                decode.assert_called_once()

    def test_analysis_progress_and_end_padding_use_recording_duration(self):
        def analyze(*args, **kwargs):
            kwargs["progress"](600, 700)
            return [("music", 610, 700)]

        with (
            TemporaryDirectory() as temp,
            patch.object(web, "CACHE_DIR", Path(temp)),
            patch.object(web.FILES, "get", return_value=Path(__file__)),
            patch.object(web, "prepare_preview", return_value={"duration": 700}),
            patch.object(web, "generate_waveform"),
            patch("src.analysis_cache.run_ina_segmentation", side_effect=analyze),
            patch("src.analysis_cache.CedAssistant") as ced,
            patch.object(web, "save_draft") as save,
            patch.object(web.JOBS, "update") as update,
        ):
            ced.return_value.scores = [web.Scores(0, 0, 0)] * 700
            web.analyze_file("job", "id", web.CONFIG_DEFAULTS, {"music-recognition-enabled": False})
            self.assertEqual(700, save.call_args.args[3][0]["end"])
            self.assertTrue(any(44 < c.kwargs["progress"] < 72 for c in update.call_args_list))

    def test_song_at_start_is_retained_and_clamped(self):
        self.assertEqual([(0, 184)], intervals([("music", 0, 180)]))
        self.assertEqual([(4, 184)], intervals([("music", 5, 180)]))

    def test_music_split_at_hour_is_joined_before_threshold(self):
        labels = [("music", 3565, 3600), ("music", 3600, 3635)]
        self.assertEqual([(3564, 3639)], intervals(labels, connect_seconds=0))

    def test_connect_uses_unpadded_gap_and_strict_threshold(self):
        for gap in (9.98, 10, 14):
            with self.subTest(gap=gap):
                labels = [("music", 100, 250), ("speech", 250, 250+gap), ("music", 250+gap, 404)]
                expected = [(99, 408)] if gap < 10 else [(99, 254), (249+gap, 408)]
                self.assertEqual(expected, intervals(labels))

    def test_competing_padding_respects_tracks_and_zero_connect(self):
        labels = [("music", 5, 105), ("speech", 105, 107), ("music", 107, 180)]
        self.assertEqual([(0, 106), (106, 183)], intervals(
            labels, start_padding_seconds=20, end_padding_seconds=15,
            connect_seconds=0, duration=183,
        ))
        self.assertEqual([(5, 107), (107, 195)], intervals(
            labels, start_padding_seconds=0, end_padding_seconds=15, connect_seconds=0,
        ))

    def test_silence_bridge_is_consumed_once_and_respects_connect(self):
        labels = [("music", 30, 68), ("noEnergy", 68, 70), ("music", 70, 103)]
        self.assertEqual([(29, 107)], intervals(labels))
        self.assertEqual([], intervals(labels, connect_seconds=0))

    def test_existing_music_and_final_thresholds_are_strict(self):
        self.assertEqual([], intervals([("music", 20, 60)], final_min_seconds=0))
        self.assertEqual([], intervals([("music", 20, 75)]))
        self.assertEqual([(19, 79.02)], intervals([("music", 20, 75.02)]))

    def test_cli_timestamps_keep_subseconds_and_long_hours(self):
        segment, = core.extract_music_segments([("music", 90001.34, 90101.28)])
        self.assertEqual("25:00:00.340", segment.start_timestamp)
        self.assertEqual("25:01:45.280", segment.end_timestamp)

    def test_small_memory_limits_even_with_old_settings(self):
        self.assertEqual((600, 128), core.analysis_limits(3600, 128, available_mb=9000))
        self.assertEqual((300, 64), core.analysis_limits(3600, 128, available_mb=3000))
        self.assertEqual((120, 32), core.analysis_limits(0, 128, available_mb=900))
        self.assertEqual((60, 16), core.analysis_limits(60, 16, available_mb=900))

    def test_stream_windows_retain_context_no_duplicate_or_missing_samples(self):
        for size in (1, 9, 10, 11, 20, 20.125, 49):
            with self.subTest(size=size):
                samples = bytes(range(256)) * int(size*125)
                blocks = list(core.pcm_windows(BytesIO(samples), 10))
                joined = bytearray()
                for i, (start, end, lead, chunk) in enumerate(blocks):
                    self.assertEqual(i*10, start)
                    self.assertLessEqual(end-start, 10)
                    self.assertEqual(min(4, start), lead)
                    self.assertEqual(samples[int((start-lead)*32000):int((end+4)*32000)], chunk)
                    joined.extend(chunk[int(lead*32000):int((end-start+lead)*32000)])
                self.assertEqual(samples, joined)

    def test_ina_discards_context_only_labels_on_both_sides(self):
        import types
        seen = []

        class FakeModel:
            def __init__(self, **kwargs):
                self.ffmpeg = kwargs["ffmpeg"]

            def __call__(self, path):
                with wave.open(path, "rb") as wav:
                    seen.append(wav.getnframes() / wav.getframerate())
                if len(seen) == 1:
                    return [("speech", 0, 5), ("music", 5, 40), ("speech", 40, 44)]
                return [("speech", 0, 4), ("music", 4, 39), ("speech", 39, 44)]

        pcm = BytesIO(bytes(80*32000))
        with (
            patch.dict("sys.modules", {"inaSpeechSegmenter": types.SimpleNamespace(Segmenter=FakeModel)}),
            patch.object(core, "decode_pcm") as decode,
        ):
            decode.return_value.__enter__.return_value = pcm
            labels = core.run_ina_segmentation(Path("input.flv"), max_segment_seconds=40)
        self.assertEqual([44, 44], seen)
        self.assertEqual([(4, 79)], intervals(labels))
        self.assertEqual(1, decode.call_count)


class SafeExportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.media = self.root / "source.wav"
        with wave.open(str(self.media), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(bytes(6 * 32000))
        self.out = self.root / "out"
        self.start_patch(patch.object(web, "REPORT_DIR", self.root / "data"))

    def start_patch(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def clip(self, start=1, end=2, sequence="01"):
        return core.MusicSegment(
            0, start, end, web.format_timestamp(start), web.format_timestamp(end), sequence=sequence
        )

    def export(self, *clips, overwrite=False, formats=("wav",)):
        return web.cut_webui_export_segments(
            self.media, list(clips), self.out, list(formats), ["sequence"], overwrite=overwrite
        )

    def test_reuse_requires_exact_cut_source_and_unchanged_output(self):
        def encode(command):
            Path(command[-1]).write_bytes(b"old")

        with patch.object(web, "run_process", side_effect=encode) as render:
            first, = self.export(self.clip())
            second, = self.export(self.clip())
            self.assertEqual(1, render.call_count)
            self.assertFalse(first.reused)
            self.assertTrue(second.reused)
            with self.assertRaisesRegex(web.WebUIError, "覆盖已有输出"):
                self.export(self.clip(2, 3))
            path = Path(first.output_file)
            path.write_bytes(b"new")
            with self.assertRaises(web.WebUIError):
                self.export(self.clip())
            self.export(self.clip(), overwrite=True)
            self.media.write_bytes(b"different source")
            with self.assertRaises(web.WebUIError):
                self.export(self.clip())

    def test_untracked_file_blocks_whole_batch_before_first_write(self):
        self.out.mkdir()
        existing = self.out / "02.wav"
        existing.write_bytes(b"legacy")
        with patch.object(web, "run_process") as render:
            with self.assertRaisesRegex(web.WebUIError, "02.wav"):
                self.export(self.clip(), self.clip(3, 4, "02"))
            render.assert_not_called()
        self.assertEqual(b"legacy", existing.read_bytes())

    def test_failed_overwrite_preserves_original_for_all_formats(self):
        def broken(command):
            Path(command[-1]).write_bytes(b"partial")
            raise subprocess.CalledProcessError(1, command, stderr=b"fake failure")

        self.out.mkdir()
        for fmt in web.EXPORT_FORMATS:
            target = self.out / ("01" + web.EXPORT_FORMATS[fmt]["ext"])
            target.write_bytes(b"original")
            with (
                self.subTest(fmt=fmt),
                patch.object(web, "probe_primary_audio_sample_rate", return_value=48000),
                patch.object(web, "run_process", side_effect=broken),
            ):
                with self.assertRaises(subprocess.CalledProcessError):
                    self.export(self.clip(), overwrite=True, formats=[fmt])
                self.assertEqual(b"original", target.read_bytes())
        self.assertEqual(len(web.EXPORT_FORMATS), len(list(self.out.iterdir())))

    def test_output_never_overwrites_source(self):
        self.out = self.root
        with patch.object(web, "run_process") as render:
            with self.assertRaisesRegex(web.WebUIError, "源文件"):
                self.export(self.clip(sequence="source"), overwrite=True)
            render.assert_not_called()

    def test_report_counts_each_interval_once(self):
        rows = [web.exported_segment(self.clip(), self.out / ("01."+fmt), fmt) for fmt in ("mp3", "wav")]
        core.write_reports(self.media, rows, self.root)
        report = json.loads((self.root / "bilisegment_segments.json").read_text())["media"][0]
        self.assertEqual(1, report["segment_count"])
        self.assertEqual(1, report["clip_duration"])
        self.assertEqual(2, report["output_count"])
        self.assertEqual(2, len(report["segments"]))

    def test_flatten_only_removes_successfully_copied_clips(self):
        folder = self.out / "source"
        folder.mkdir(parents=True)
        upload = self.root / "ready"
        clip = folder / "01.wav"
        backup = folder / "source.ocs-draft.json"
        note = self.out / "notes.txt"
        for path in (clip, backup, note):
            path.write_bytes(b"original")
        with patch("builtins.print"):
            self.assertEqual(0, flatten.flatten_output(self.out, upload))
        self.assertEqual(b"original", (upload / "1" / "01.wav").read_bytes())
        self.assertFalse(clip.exists())
        self.assertEqual(b"original", backup.read_bytes())
        self.assertEqual(b"original", note.read_bytes())

    def test_flatten_does_not_copy_or_delete_pending_export(self):
        self.out.mkdir()
        temporary = self.out / (".ocs-" + "a"*32 + ".wav")
        temporary.write_bytes(b"in progress")
        self.assertEqual([], flatten.iter_clip_files(self.out, self.root / "ready"))

    def test_flatten_does_not_remove_files_changed_after_copy(self):
        import shutil

        self.out.mkdir()
        clip = self.out / "01.wav"
        clip.write_bytes(b"original")
        copy = shutil.copy2

        def replace_after_copy(src, dst):
            copy(src, dst)
            src.write_bytes(b"new content")

        with patch.object(shutil, "copy2", side_effect=replace_after_copy), patch("builtins.print"):
            flatten.flatten_output(self.out, self.root / "ready")
        self.assertEqual(b"new content", clip.read_bytes())

    def test_no_overlap_between_web_exports(self):
        jobs = web.JobStore()
        jobs._jobs["a"] = {"kind": "cut-one", "status": "running"}
        with self.assertRaisesRegex(web.WebUIError, "导出任务"):
            jobs.create("cut", lambda _: {})

    def test_empty_cut_never_reports_or_moves_source(self):
        with (
            patch.object(web.FILES, "get", return_value=self.media),
            patch.object(web, "media_duration_seconds", return_value=6),
            patch.object(web, "move_to_recycle") as move,
            patch.object(web, "write_reports") as report,
            patch.object(web.JOBS, "update"),
            patch.object(web, "effective_output_dir", return_value=self.out),
        ):
            with self.assertRaisesRegex(web.WebUIError, "没有可导出"):
                web.cut_worker("job", "id", [], overwrite=False, move_source=True,
                               export_formats=["wav"], filename_fields=["sequence"])
            report.assert_not_called()
            move.assert_not_called()

    @unittest.skipUnless(os.environ.get("RUN_FFMPEG_WEBUI_TESTS") == "1", "ffmpeg integration")
    def test_empty_output_does_not_replace_valid_audio(self):
        self.out.mkdir()
        existing = self.out / "01.wav"
        existing.write_bytes(b"keep me")
        with self.assertRaises((web.WebUIError, subprocess.CalledProcessError)):
            self.export(self.clip(7, 8), overwrite=True)
        self.assertEqual(b"keep me", existing.read_bytes())

    @unittest.skipUnless(os.environ.get("RUN_FFMPEG_WEBUI_TESTS") == "1", "ffmpeg integration")
    def test_real_wav_conflict_preserves_report_and_source_until_overwrite(self):
        self.start_patch(patch.object(web.FILES, "get", return_value=self.media))
        self.start_patch(patch.object(web, "DRAFT_DIR", self.root / "drafts"))
        self.start_patch(patch.object(web.JOBS, "update"))
        self.start_patch(patch.object(web, "effective_output_dir", return_value=self.out))
        self.start_patch(patch.object(web, "RECYCLE_DIR", self.root / "recycle"))
        first = [{"id": "a", "start": 1, "end": 2, "sequence": "01"}]
        revised = [dict(first[0], end=5)]
        web.save_draft("test", self.media, 6, first, dict(web.CONFIG_DEFAULTS))
        args = dict(export_formats=["wav"], filename_fields=["sequence"])
        web.cut_one_worker("job", "test", first[0], segment_index=0, overwrite=False, **args)
        result = web.cut_worker("job", "test", first, overwrite=False, move_source=False, **args)
        report = web.REPORT_DIR / "bilisegment_segments.json"
        before = report.read_bytes()
        output = result["outputs"][0]["output_file"]
        with self.assertRaises(web.WebUIError):
            web.cut_worker("job", "test", revised, overwrite=False, move_source=True, **args)
        self.assertTrue(self.media.exists())
        self.assertEqual(before, report.read_bytes())
        with wave.open(output, "rb") as wav:
            self.assertEqual(wav.getframerate(), wav.getnframes())
        final = web.cut_worker("job", "test", revised, overwrite=True, move_source=False, **args)
        with wave.open(output, "rb") as wav:
            self.assertEqual(4*wav.getframerate(), wav.getnframes())
        self.assertEqual(4, json.loads(report.read_bytes())["media"][0]["clip_duration"])
        self.assertEqual(5, json.loads(Path(final["draftFile"]).read_bytes())["draft"]["segments"][0]["end"])
