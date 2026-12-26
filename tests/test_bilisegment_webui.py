# SPDX-License-Identifier: MPL-2.0
from __future__ import annotations

import os
import json
import socket
import subprocess
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import src.bilisegment_webui as webui
from src.bilisegment_webui import (
    WebUIHandler,
    WebUIError,
    browser_direct_playable,
    build_portable_draft,
    cleanup_preview_cache,
    cut_one_worker,
    cut_webui_export_segments,
    export_portable_draft,
    find_port,
    format_timestamp,
    low_spec_preview_dir,
    low_spec_preview_metadata_path,
    import_portable_draft,
    prepare_low_spec_preview_file,
    protect_cache,
    sampled_media_fingerprint,
    save_draft,
    save_json,
    save_settings,
    save_webui_settings,
    segment_filename_stem,
    set_low_spec_preview_mode,
    serialize_segments,
    validate_export_formats,
    validate_filename_fields,
    validate_low_spec_settings,
    validate_segments,
    validate_settings,
    validate_webui_settings,
)
from src.bilisegment_core import MusicSegment, cut_segments


class WebUIValidationTests(unittest.TestCase):
    def test_find_port_skips_an_active_listener(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            occupied_port = listener.getsockname()[1]
            selected_port = find_port(occupied_port)
        self.assertGreater(selected_port, occupied_port)

    def test_validate_segments_sorts_and_preserves_manual_segments(self) -> None:
        result = validate_segments(
            [
                {"id": "second", "start": 2, "end": 3, "name": "Song B", "source": "manual"},
                {"id": "first", "start": 0.25, "end": 1.5, "source": "auto"},
            ],
            duration=4,
            source=Path("recording-20260601.flv"),
        )
        self.assertEqual(["first", "second"], [segment["id"] for segment in result])
        self.assertEqual(["01", "02"], [segment["sequence"] for segment in result])
        self.assertEqual(["recording-20260601", "recording-20260601"], [segment["sourceName"] for segment in result])
        self.assertEqual("manual", result[1]["source"])
        self.assertEqual("Song B", result[1]["name"])

    def test_validate_segments_rejects_overlap(self) -> None:
        with self.assertRaisesRegex(WebUIError, "重叠"):
            validate_segments([{"start": 0, "end": 2}, {"start": 1.9, "end": 3}], duration=4)

    def test_validate_segments_rejects_out_of_bounds(self) -> None:
        with self.assertRaisesRegex(WebUIError, "超出视频范围"):
            validate_segments([{"start": 0, "end": 5}], duration=4)

    def test_validate_settings_accepts_numeric_strings(self) -> None:
        result = validate_settings({"batch-size": "64", "energy-ratio": "0.015", "webui-seek-step": "0.2"}, partial=True)
        self.assertEqual({"batch-size": 64, "energy-ratio": 0.015, "webui-seek-step": 0.2}, result)

    def test_validate_settings_rejects_invalid_range(self) -> None:
        with self.assertRaisesRegex(WebUIError, "必须在"):
            validate_settings({"batch-size": 0}, partial=True)

    def test_save_settings_persists_webui_seek_step(self) -> None:
        with TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "bilisegment.yaml"
            config_path.write_text("webui-seek-step: 0.2\n", encoding="utf-8")
            with patch("src.bilisegment_webui.CONFIG_PATH", config_path):
                values = save_settings({"webui-seek-step": "0.35"})
            self.assertEqual(0.35, values["webui-seek-step"])
            self.assertIn("webui-seek-step: 0.35", config_path.read_text(encoding="utf-8"))

    def test_validate_webui_undo_history_limit_accepts_boundaries(self) -> None:
        self.assertEqual(
            {"webui-undo-history-limit": 1},
            validate_webui_settings({"webui-undo-history-limit": "1"}, partial=True),
        )
        self.assertEqual(
            {"webui-undo-history-limit": 200},
            validate_webui_settings({"webui-undo-history-limit": 200}, partial=True),
        )

    def test_validate_webui_undo_history_limit_rejects_invalid_values(self) -> None:
        for value in (0, -1, 201, 20.5, "not-a-number", True):
            with self.subTest(value=value), self.assertRaises(WebUIError):
                validate_webui_settings({"webui-undo-history-limit": value}, partial=True)

    def test_save_webui_settings_persists_undo_history_limit(self) -> None:
        with TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "bilisegment.yaml"
            config_path.write_text(
                "outdir: output\nmusic-recognition-enabled: true\nmusic-recognition-concurrency: 2\nwebui-undo-history-limit: 20\n",
                encoding="utf-8",
            )
            with patch("src.bilisegment_webui.CONFIG_PATH", config_path):
                values = save_webui_settings(
                    {
                        "outdir": "output",
                        "music-recognition-enabled": True,
                        "music-recognition-concurrency": 2,
                        "webui-undo-history-limit": "50",
                    }
                )
            self.assertEqual(50, values["webui-undo-history-limit"])
            self.assertIn("webui-undo-history-limit: 50", config_path.read_text(encoding="utf-8"))

    def test_sampled_fingerprint_survives_move_rename_and_mtime_change(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            original = root / "original.flv"
            moved_dir = root / "moved"
            moved_dir.mkdir()
            moved = moved_dir / "renamed.flv"
            content = (b"portable-draft-test" * 200_000)[:3_500_000]
            original.write_bytes(content)
            moved.write_bytes(content)
            os.utime(moved, (1234, 1234))
            self.assertEqual(sampled_media_fingerprint(original), sampled_media_fingerprint(moved))

    def test_portable_draft_imports_after_source_move_without_paths_or_old_id(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "old" / "recording.flv"
            target = root / "new" / "renamed.flv"
            source.parent.mkdir()
            target.parent.mkdir()
            source.write_bytes(b"same recording bytes")
            target.write_bytes(source.read_bytes())
            drafts = root / "drafts"

            def file_for_id(file_id: str) -> Path:
                return source if file_id == "old-file-id" else target

            with (
                patch.object(webui, "DRAFT_DIR", drafts),
                patch.object(webui.FILES, "get", side_effect=file_for_id),
                patch.object(webui, "media_duration_seconds", return_value=30.0),
            ):
                save_draft(
                    "old-file-id",
                    source,
                    30.0,
                    [{"id": "segment", "start": 1, "end": 5, "sourceName": "edited", "sequence": "07", "name": "Song", "source": "manual"}],
                    dict(webui.CONFIG_DEFAULTS),
                )
                portable = build_portable_draft("old-file-id")
                serialized = json.dumps(portable, ensure_ascii=False)
                self.assertNotIn(str(source), serialized)
                self.assertNotIn("old-file-id", serialized)

                result = import_portable_draft(
                    "new-file-id",
                    portable,
                    overwrite=False,
                    force_mismatch=False,
                )

            self.assertTrue(result["imported"])
            self.assertFalse(result["forced"])
            self.assertEqual("Song", result["draft"]["segments"][0]["name"])
            self.assertEqual("07", result["draft"]["segments"][0]["sequence"])
            self.assertEqual(str(target), result["draft"]["sourcePath"])
            self.assertTrue((drafts / "new-file-id.json").is_file())

    def test_portable_draft_mismatch_requires_force_before_writing(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.flv"
            target = root / "target.flv"
            source.write_bytes(b"source bytes")
            target.write_bytes(b"target bytes")
            drafts = root / "drafts"

            def file_for_id(file_id: str) -> Path:
                return source if file_id == "source" else target

            with (
                patch.object(webui, "DRAFT_DIR", drafts),
                patch.object(webui.FILES, "get", side_effect=file_for_id),
                patch.object(webui, "media_duration_seconds", return_value=10.0),
            ):
                save_draft("source", source, 10.0, [{"start": 1, "end": 4}], dict(webui.CONFIG_DEFAULTS))
                portable = build_portable_draft("source")
                warning = import_portable_draft("target", portable, overwrite=False, force_mismatch=False)
                self.assertFalse(warning["imported"])
                self.assertTrue(warning["requiresForce"])
                self.assertIn("素材内容指纹不同", warning["differences"])
                self.assertFalse((drafts / "target.json").exists())

                imported = import_portable_draft("target", portable, overwrite=False, force_mismatch=True)

            self.assertTrue(imported["imported"])
            self.assertTrue(imported["forced"])

    def test_portable_draft_force_does_not_bypass_segment_bounds(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.flv"
            target = root / "target.flv"
            source.write_bytes(b"source")
            target.write_bytes(b"target")
            drafts = root / "drafts"

            def file_for_id(file_id: str) -> Path:
                return source if file_id == "source" else target

            with (
                patch.object(webui, "DRAFT_DIR", drafts),
                patch.object(webui.FILES, "get", side_effect=file_for_id),
                patch.object(webui, "media_duration_seconds", return_value=10.0),
            ):
                save_draft("source", source, 20.0, [{"start": 1, "end": 15}], dict(webui.CONFIG_DEFAULTS))
                portable = build_portable_draft("source")
                with self.assertRaisesRegex(WebUIError, "超出视频范围"):
                    import_portable_draft("target", portable, overwrite=False, force_mismatch=True)

    def test_portable_draft_requires_explicit_overwrite(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.flv"
            source.write_bytes(b"same source")
            drafts = root / "drafts"
            with (
                patch.object(webui, "DRAFT_DIR", drafts),
                patch.object(webui.FILES, "get", return_value=source),
                patch.object(webui, "media_duration_seconds", return_value=10.0),
            ):
                save_draft("export", source, 10.0, [{"start": 1, "end": 4}], dict(webui.CONFIG_DEFAULTS))
                portable = build_portable_draft("export")
                save_draft("target", source, 10.0, [{"start": 5, "end": 8}], dict(webui.CONFIG_DEFAULTS))
                with self.assertRaisesRegex(WebUIError, "确认覆盖"):
                    import_portable_draft("target", portable, overwrite=False, force_mismatch=False)
                imported = import_portable_draft("target", portable, overwrite=True, force_mismatch=False)
            self.assertEqual(1.0, imported["draft"]["segments"][0]["start"])

    def test_portable_draft_rejects_wrong_format_and_version(self) -> None:
        with self.assertRaisesRegex(WebUIError, "不是春虫拾音"):
            webui.validate_portable_draft({"format": "other", "schemaVersion": 1})
        with self.assertRaisesRegex(WebUIError, "不支持这个草稿版本"):
            webui.validate_portable_draft({"format": webui.PORTABLE_DRAFT_FORMAT, "schemaVersion": 999})

    def test_export_portable_draft_writes_next_to_media_clips(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "recording.flv"
            source.write_bytes(b"portable draft source")
            drafts = root / "drafts"
            export_root = root / "exports"
            config_path = root / "bilisegment.yaml"
            config_path.write_text("outdir: output\n", encoding="utf-8")
            with (
                patch.object(webui, "DRAFT_DIR", drafts),
                patch.object(webui, "CONFIG_PATH", config_path),
                patch.object(webui.FILES, "get", return_value=source),
            ):
                save_draft(
                    "file-id",
                    source,
                    30.0,
                    [{"id": "segment", "start": 1, "end": 5, "sequence": "01", "name": "Song"}],
                    webui.CONFIG_DEFAULTS,
                )
                output = export_portable_draft(
                    "file-id",
                    {**webui.WEBUI_CONFIG_DEFAULTS, "outdir": str(export_root)},
                )
            self.assertEqual(export_root / "recording" / "recording.ocs-draft.json", output)
            self.assertEqual(webui.PORTABLE_DRAFT_FORMAT, json.loads(output.read_text(encoding="utf-8"))["format"])

    def test_job_store_tracks_metadata_and_active_jobs(self) -> None:
        store = webui.JobStore()
        release = threading.Event()

        def worker(_: str) -> dict[str, object]:
            release.wait(1)
            return {"ok": True}

        job_id = store.create("analyze", worker, fileId="file-1", title="处理测试素材")
        for _ in range(20):
            if store.get(job_id)["status"] == "running":
                break
            time.sleep(0.01)
        self.assertTrue(store.has_active({"analyze", "analyze-batch"}))
        active = store.find_active("analyze", fileId="file-1")
        self.assertIsNotNone(active)
        self.assertEqual("处理测试素材", active["title"])
        listed = store.list()
        self.assertEqual(job_id, listed[0]["id"])
        self.assertEqual("file-1", listed[0]["fileId"])
        release.set()
        for _ in range(20):
            if store.get(job_id)["status"] == "completed":
                break
            time.sleep(0.01)
        self.assertFalse(store.has_active({"analyze", "analyze-batch"}))

    def test_external_sources_migrates_legacy_paths(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            media = root / "clip.mp4"
            media.write_bytes(b"media")
            registry = root / "webui-sources.json"
            registry.write_text(json.dumps({"paths": [str(media)]}), encoding="utf-8")
            with patch.object(webui, "EXTERNAL_SOURCES_PATH", registry):
                sources = webui.load_external_sources()
            saved = json.loads(registry.read_text(encoding="utf-8"))
            self.assertEqual(1, len(sources))
            self.assertEqual("file", sources[0]["type"])
            self.assertEqual(str(media.resolve()), sources[0]["path"])
            self.assertEqual(3, saved["version"])
            self.assertEqual("file", saved["sources"][0]["type"])

    def test_external_sources_compacts_sibling_file_sources_to_directory(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            media_a = root / "a.flv"
            media_b = root / "b.flv"
            media_a.write_bytes(b"a")
            media_b.write_bytes(b"b")
            registry = root / "webui-sources.json"
            registry.write_text(
                json.dumps(
                    {
                        "version": 2,
                        "sources": [
                            webui.make_external_source(media_a, "file"),
                            webui.make_external_source(media_b, "file"),
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with patch.object(webui, "EXTERNAL_SOURCES_PATH", registry):
                sources = webui.load_external_sources()
            saved = json.loads(registry.read_text(encoding="utf-8"))
            self.assertEqual(1, len(sources))
            self.assertEqual("directory", sources[0]["type"])
            self.assertEqual(str(root.resolve()), sources[0]["path"])
            self.assertEqual("directory", saved["sources"][0]["type"])

    def test_external_directory_source_can_be_removed_without_deleting_files(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            external_dir = root / "external"
            input_dir.mkdir()
            external_dir.mkdir()
            media = external_dir / "clip.mp4"
            media.write_bytes(b"media")
            config_path = root / "bilisegment.yaml"
            config_path.write_text("recursive: false\n", encoding="utf-8")
            registry = root / "webui-sources.json"
            with (
                patch.object(webui, "INPUT_DIR", input_dir),
                patch.object(webui, "CONFIG_PATH", config_path),
                patch.object(webui, "EXTERNAL_SOURCES_PATH", registry),
                patch.object(webui, "DRAFT_DIR", root / "drafts"),
                patch.object(webui, "CACHE_DIR", root / "cache"),
            ):
                payload = webui.register_external_sources([str(external_dir)])
                external_source = next(source for source in payload["sources"] if source["removable"])
                self.assertEqual("directory", external_source["type"])
                self.assertEqual(1, external_source["mediaCount"])
                self.assertEqual(str(media.resolve()), payload["files"][0]["displayPath"])
                source_id = external_source["id"]
                removed = webui.remove_external_source(source_id)
            self.assertTrue(media.exists())
            self.assertEqual([], [source for source in removed["sources"] if source["removable"]])
            self.assertEqual([], removed["files"])

    def test_missing_external_directory_is_reported_without_failing_file_list(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir()
            missing = root / "missing-folder"
            config_path = root / "bilisegment.yaml"
            config_path.write_text("recursive: false\n", encoding="utf-8")
            registry = root / "webui-sources.json"
            with (
                patch.object(webui, "INPUT_DIR", input_dir),
                patch.object(webui, "CONFIG_PATH", config_path),
                patch.object(webui, "EXTERNAL_SOURCES_PATH", registry),
                patch.object(webui, "DRAFT_DIR", root / "drafts"),
                patch.object(webui, "CACHE_DIR", root / "cache"),
            ):
                payload = webui.register_external_sources([str(missing)])
            external_source = next(source for source in payload["sources"] if source["removable"])
            self.assertEqual([], payload["files"])
            self.assertEqual("directory", external_source["type"])
            self.assertEqual("missing", external_source["status"])
            self.assertEqual(0, external_source["mediaCount"])

    def test_files_payload_includes_fixed_input_source(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_dir = root / "input"
            input_dir.mkdir()
            config_path = root / "bilisegment.yaml"
            config_path.write_text("recursive: false\n", encoding="utf-8")
            with (
                patch.object(webui, "INPUT_DIR", input_dir),
                patch.object(webui, "CONFIG_PATH", config_path),
                patch.object(webui, "EXTERNAL_SOURCES_PATH", root / "webui-sources.json"),
                patch.object(webui, "DRAFT_DIR", root / "drafts"),
                patch.object(webui, "CACHE_DIR", root / "cache"),
            ):
                payload = webui.files_payload()
            self.assertEqual("input", payload["sources"][0]["id"])
            self.assertEqual("input", payload["sources"][0]["displayPath"])
            self.assertFalse(payload["sources"][0]["removable"])
            self.assertEqual(0, payload["sources"][0]["mediaCount"])

    def test_browse_output_directory_returns_project_relative_config_value(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = root / "bilisegment.yaml"
            config_path.write_text("outdir: output\n", encoding="utf-8")
            selected = root / "exports"
            with (
                patch.object(webui, "ROOT", root),
                patch.object(webui, "CONFIG_PATH", config_path),
                patch.object(webui, "browse_for_directory", return_value=selected),
            ):
                payload = webui.browse_output_directory()
            self.assertFalse(payload["cancelled"])
            self.assertEqual("exports", payload["outdir"])
            self.assertEqual(str(selected.resolve()), payload["selectedPath"])

    def test_validate_segments_rejects_overlong_name(self) -> None:
        with self.assertRaisesRegex(WebUIError, "名称不能超过"):
            validate_segments([{"start": 0, "end": 2, "name": "x" * 121}], duration=4)

    def test_format_timestamp_preserves_milliseconds(self) -> None:
        self.assertEqual("1:01:02.346", format_timestamp(3662.3456))

    def test_browser_direct_playable_checks_container_and_codecs(self) -> None:
        compatible = {"kind": "video", "videoCodec": "h264", "audioCodec": "aac"}
        self.assertTrue(browser_direct_playable(Path("sample.mp4"), compatible))
        self.assertFalse(browser_direct_playable(Path("sample.flv"), compatible))

    def test_serialize_segments_clamps_auto_padding_to_media_duration(self) -> None:
        result = serialize_segments(
            [
                MusicSegment(
                    index=0,
                    start=50,
                    end=64,
                    start_timestamp="0:00:50",
                    end_timestamp="0:01:04",
                )
            ],
            duration=60,
            source=Path("source.mp4"),
        )
        self.assertEqual(60, result[0]["end"])
        self.assertEqual(10, result[0]["end"] - result[0]["start"])
        self.assertIn("source_00_", result[0]["label"])
        self.assertEqual("source", result[0]["sourceName"])
        self.assertEqual("01", result[0]["sequence"])

    def test_send_file_ignores_client_disconnect_during_streaming(self) -> None:
        class DisconnectingWriter:
            def write(self, _: bytes) -> None:
                raise ConnectionResetError("browser cancelled range request")

        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "preview.mp4"
            path.write_bytes(b"preview data")
            handler = object.__new__(WebUIHandler)
            handler.headers = {}
            handler.wfile = DisconnectingWriter()
            handler.send_response = lambda _: None
            handler.send_header = lambda *_: None
            handler.end_headers = lambda: None
            handler.send_file(path, range_enabled=True)

    def test_cut_segments_appends_sanitized_optional_name(self) -> None:
        with TemporaryDirectory() as temp_dir:
            media = Path(temp_dir) / "source.mp4"
            media.write_bytes(b"")
            output_dir = Path(temp_dir) / "output"
            result = cut_segments(
                media,
                [
                    MusicSegment(
                        index=0,
                        start=1,
                        end=2,
                        start_timestamp="0:00:01",
                        end_timestamp="0:00:02",
                        name="Song: Name?",
                    )
                ],
                output_dir,
                audio_only=False,
                dry_run=True,
            )
            self.assertTrue(result[0].output_file.endswith("_Song_ Name_.mp4"))

    def test_cut_segments_can_reuse_existing_output_for_webui(self) -> None:
        with TemporaryDirectory() as temp_dir:
            media = Path(temp_dir) / "source.mp4"
            media.write_bytes(b"")
            output_dir = Path(temp_dir) / "output"
            output_dir.mkdir()
            existing = output_dir / "source_02_0-00-01_0-00-02.mp4"
            existing.write_bytes(b"already exported")
            segment = MusicSegment(
                index=2,
                start=1,
                end=2,
                start_timestamp="0:00:01",
                end_timestamp="0:00:02",
            )
            with patch("src.bilisegment_core.run_checked") as run_checked:
                result = cut_segments(
                    media,
                    [segment],
                    output_dir,
                    audio_only=False,
                    skip_existing=True,
                )
            run_checked.assert_not_called()
            self.assertEqual(str(existing), result[0].output_file)

    def test_cut_segments_cli_default_does_not_reuse_existing_output(self) -> None:
        with TemporaryDirectory() as temp_dir:
            media = Path(temp_dir) / "source.mp4"
            media.write_bytes(b"")
            output_dir = Path(temp_dir) / "output"
            output_dir.mkdir()
            (output_dir / "source_02_0-00-01_0-00-02.mp4").write_bytes(b"already exported")
            segment = MusicSegment(
                index=2,
                start=1,
                end=2,
                start_timestamp="0:00:01",
                end_timestamp="0:00:02",
            )
            with patch("src.bilisegment_core.run_checked") as run_checked:
                cut_segments(media, [segment], output_dir, audio_only=False)
            run_checked.assert_called_once()

    def test_cut_pseudo_hires_segments_outputs_mkv_with_flac_audio(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            media = root / "source.flv"
            media.write_bytes(b"source")
            output_dir = root / "output"
            commands = []

            def fake_run_process(command, *, capture=False):
                commands.append(command)
                if command[0] == "ffprobe":
                    return subprocess.CompletedProcess(
                        command,
                        0,
                        stdout=b'{"streams":[{"sample_rate":"44100"}]}',
                        stderr=b"",
                    )
                Path(command[-1]).write_bytes(b"mkv")
                return subprocess.CompletedProcess(command, 0, stdout=b"", stderr=b"")

            segment = MusicSegment(
                index=0,
                start=1,
                end=2,
                start_timestamp="0:00:01",
                end_timestamp="0:00:02",
                label="source_00_0-00-01_0-00-02",
                name="Song A",
            )
            with (
                patch.object(webui, "REPORT_DIR", root / "data"),
                patch.object(webui, "run_process", side_effect=fake_run_process),
            ):
                result = webui.cut_pseudo_hires_segments(media, [segment], output_dir, overwrite=False)
            ffmpeg_command = commands[1]
            self.assertTrue(result[0].output_file.endswith("source_00_0-00-01_0-00-02_Song A.mkv"))
            self.assertIn("-c:v", ffmpeg_command)
            self.assertIn("copy", ffmpeg_command)
            self.assertIn("-c:a", ffmpeg_command)
            self.assertIn("flac", ffmpeg_command)
            self.assertIn("-sample_fmt", ffmpeg_command)
            self.assertIn("s32", ffmpeg_command)
            self.assertIn("-ar", ffmpeg_command)
            self.assertIn("96000", ffmpeg_command)
            self.assertIn("0:v:0?", ffmpeg_command)
            self.assertIn("0:a:0", ffmpeg_command)
            self.assertEqual("mkv-hires", result[0].export_format)

    def test_validate_export_formats_rejects_empty_and_deduplicates(self) -> None:
        self.assertEqual(["mp4", "mkv-hires"], validate_export_formats(["MP4", "mkv", "mp4"]))
        self.assertEqual(["mkv-hires"], validate_export_formats(None, pseudo_hires=True))
        with self.assertRaisesRegex(WebUIError, "至少一种"):
            validate_export_formats([])
        with self.assertRaisesRegex(WebUIError, "不支持"):
            validate_export_formats(["avi"])

    def test_validate_filename_fields_rejects_empty_and_deduplicates(self) -> None:
        self.assertEqual(["sequence", "name", "sourceName"], validate_filename_fields(["source_name", "sequence", "name", "sequence"]))
        with self.assertRaisesRegex(WebUIError, "至少一个"):
            validate_filename_fields([])
        with self.assertRaisesRegex(WebUIError, "不支持"):
            validate_filename_fields(["label"])

    def test_segment_filename_stem_uses_sequence_song_source_order(self) -> None:
        segment = MusicSegment(
            index=1,
            start=0,
            end=60,
            start_timestamp="0:00:00",
            end_timestamp="0:01:00",
            label="unused",
            source_name="recording-20260928",
            sequence="01",
            name="Song A",
        )
        self.assertEqual(
            "01_Song A_recording-20260928",
            segment_filename_stem(Path("source.flv"), segment, ["sourceName", "sequence", "name"]),
        )

    def test_cut_webui_export_segments_outputs_one_record_per_format(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            media = root / "source.flv"
            media.write_bytes(b"source")
            output_dir = root / "output"
            commands = []

            def fake_run_process(command, *, capture=False):
                commands.append(command)
                Path(command[-1]).write_bytes(command[-1].encode("utf-8"))
                return subprocess.CompletedProcess(command, 0, stdout=b"", stderr=b"")

            segment = MusicSegment(
                index=0,
                start=1,
                end=2,
                start_timestamp="0:00:01",
                end_timestamp="0:00:02",
                label="source_00_0-00-01_0-00-02",
                source_name="source",
                sequence="01",
                name="Song A",
            )
            with (
                patch.object(webui, "REPORT_DIR", root / "data"),
                patch.object(webui, "run_process", side_effect=fake_run_process),
            ):
                result = cut_webui_export_segments(
                    media,
                    [segment],
                    output_dir,
                    ["mp3", "wav", "mp4"],
                    ["sequence", "name"],
                    overwrite=False,
                )
            self.assertEqual(["mp3", "wav", "mp4"], [item.export_format for item in result])
            self.assertTrue(result[0].output_file.endswith("01_Song A.mp3"))
            self.assertTrue(result[1].output_file.endswith("01_Song A.wav"))
            self.assertTrue(result[2].output_file.endswith("01_Song A.mp4"))
            self.assertIn("libmp3lame", commands[0])
            self.assertIn("pcm_s16le", commands[1])
            self.assertIn("-c:v", commands[2])
            self.assertIn("copy", commands[2])

    def test_cut_webui_export_segments_rejects_duplicate_targets(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            media = root / "source.flv"
            media.write_bytes(b"source")
            segments = [
                MusicSegment(index=0, start=1, end=2, start_timestamp="0:00:01", end_timestamp="0:00:02", name="Same"),
                MusicSegment(index=1, start=3, end=4, start_timestamp="0:00:03", end_timestamp="0:00:04", name="Same"),
            ]
            with self.assertRaisesRegex(WebUIError, "重复"):
                cut_webui_export_segments(media, segments, root / "output", ["mp3"], ["name"], overwrite=False)

    def test_cut_worker_also_exports_portable_draft(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            media = root / "source.mp4"
            media.write_bytes(b"source")
            exported = MusicSegment(
                index=0,
                start=1,
                end=2,
                start_timestamp="0:00:01",
                end_timestamp="0:00:02",
                output_file=str(root / "output" / "source" / "01_Song.mp4"),
            )
            draft_output = root / "output" / "source" / "source.ocs-draft.json"
            webui_settings = {**webui.WEBUI_CONFIG_DEFAULTS, "outdir": str(root / "output")}
            with (
                patch.object(webui, "DRAFT_DIR", root / "data" / "webui-drafts"),
                patch.object(webui.FILES, "get", return_value=media),
                patch.object(webui, "media_duration_seconds", return_value=10),
                patch.object(webui, "effective_output_dir", return_value=root / "output"),
                patch.object(webui, "cut_webui_export_segments", return_value=[exported]),
                patch.object(webui, "read_draft", return_value=None),
                patch.object(webui, "write_reports"),
                patch.object(webui, "export_portable_draft", return_value=draft_output) as export_draft,
                patch.object(webui.JOBS, "update"),
            ):
                result = webui.cut_worker(
                    "job-id",
                    "file-id",
                    [{"id": "segment", "start": 1, "end": 2, "sequence": "01", "name": "Song"}],
                    overwrite=False,
                    move_source=False,
                    export_formats=["mp4"],
                    filename_fields=["sequence", "name"],
                    webui_settings=webui_settings,
                )
            export_draft.assert_called_once()
            self.assertEqual(("file-id", webui_settings), export_draft.call_args.args)
            self.assertEqual("Song", export_draft.call_args.kwargs["snapshot"]["segments"][0]["name"])
            self.assertEqual(str(draft_output), result["draftFile"])

    def test_cut_one_worker_exports_only_requested_segment_without_report_or_recycle(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            media = root / "source.mp4"
            media.write_bytes(b"source")
            config_path = root / "bilisegment.yaml"
            config_path.write_text("audio-only: false\n", encoding="utf-8")
            exported = MusicSegment(
                index=3,
                start=1,
                end=2,
                start_timestamp="0:00:01",
                end_timestamp="0:00:02",
                name="Song A",
                output_file=str(root / "output" / "source_03_0-00-01_0-00-02_Song A.mp4"),
            )
            with (
                patch.object(webui, "DRAFT_DIR", root / "data" / "webui-drafts"),
                patch.object(webui.FILES, "get", return_value=media),
                patch.object(webui, "media_duration_seconds", return_value=10),
                patch.object(webui, "CONFIG_PATH", config_path),
                patch.object(webui, "OUTPUT_DIR", root / "output"),
                patch.object(webui.JOBS, "update"),
                patch.object(webui, "cut_webui_export_segments", return_value=[exported]) as cut,
                patch.object(webui, "write_reports") as write_reports,
                patch.object(webui, "move_to_recycle") as move_to_recycle,
            ):
                result = cut_one_worker(
                    "job-id",
                    "file-id",
                    {
                        "id": "segment-id",
                        "start": 1,
                        "end": 2,
                        "label": "source_03_0-00-01_0-00-02",
                        "sourceName": "source",
                        "sequence": "04",
                        "name": "Song A",
                        "source": "manual",
                    },
                    segment_index=3,
                    overwrite=False,
                    export_formats=["mp4"],
                    filename_fields=["sequence", "name"],
                    webui_settings={"outdir": str(root / "output")},
                )
            exported_segment = cut.call_args.args[1][0]
            self.assertEqual(3, exported_segment.index)
            self.assertEqual("source_03_0-00-01_0-00-02", exported_segment.label)
            self.assertEqual("source", exported_segment.source_name)
            self.assertEqual("04", exported_segment.sequence)
            self.assertEqual("Song A", exported_segment.name)
            self.assertTrue(cut.call_args.kwargs["skip_existing"])
            self.assertFalse(cut.call_args.kwargs["overwrite"])
            self.assertEqual(["mp4"], cut.call_args.kwargs["export_formats"])
            self.assertEqual(["sequence", "name"], cut.call_args.kwargs["filename_fields"])
            write_reports.assert_not_called()
            move_to_recycle.assert_not_called()
            self.assertEqual(3, result["segmentIndex"])

    def test_cut_one_worker_uses_selected_export_formats(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            media = root / "source.mp4"
            media.write_bytes(b"source")
            config_path = root / "bilisegment.yaml"
            config_path.write_text("audio-only: false\n", encoding="utf-8")
            exported = MusicSegment(
                index=1,
                start=1,
                end=2,
                start_timestamp="0:00:01",
                end_timestamp="0:00:02",
                label="source_01_0-00-01_0-00-02",
                source_name="source",
                sequence="02",
                name="Song A",
                output_file=str(root / "output" / "source_01_0-00-01_0-00-02_Song A.mkv"),
            )
            with (
                patch.object(webui, "DRAFT_DIR", root / "data" / "webui-drafts"),
                patch.object(webui.FILES, "get", return_value=media),
                patch.object(webui, "media_duration_seconds", return_value=10),
                patch.object(webui, "CONFIG_PATH", config_path),
                patch.object(webui.JOBS, "update"),
                patch.object(webui, "cut_webui_export_segments", return_value=[exported]) as cut,
            ):
                result = cut_one_worker(
                    "job-id",
                    "file-id",
                    {
                        "id": "segment-id",
                        "start": 1,
                        "end": 2,
                        "label": "source_01_0-00-01_0-00-02",
                        "sourceName": "source",
                        "sequence": "02",
                        "name": "Song A",
                        "source": "manual",
                    },
                    segment_index=1,
                    overwrite=True,
                    export_formats=["mkv-hires"],
                    filename_fields=["sourceName", "sequence", "name"],
                    webui_settings={"outdir": str(root / "output")},
                )
            cut.assert_called_once()
            self.assertTrue(cut.call_args.kwargs["overwrite"])
            self.assertEqual(["mkv-hires"], cut.call_args.kwargs["export_formats"])
            self.assertEqual(["sourceName", "sequence", "name"], cut.call_args.kwargs["filename_fields"])
            self.assertEqual(str(root / "output" / "source_01_0-00-01_0-00-02_Song A.mkv"), result["outputs"][0]["output_file"])

    def test_cleanup_preview_cache_removes_only_expired_entries(self) -> None:
        with TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            expired = cache_dir / "expired"
            recent = cache_dir / "recent"
            expired.mkdir()
            recent.mkdir()
            (expired / "preview.mp4").write_bytes(b"old")
            (recent / "preview.mp4").write_bytes(b"new")
            os.utime(expired, (100, 100))
            os.utime(expired / "preview.mp4", (100, 100))
            os.utime(recent, (190, 190))
            os.utime(recent / "preview.mp4", (190, 190))
            with patch("src.bilisegment_webui.CACHE_DIR", cache_dir):
                result = cleanup_preview_cache(max_age_seconds=50, now=200)
            self.assertEqual(1, result["removedEntries"])
            self.assertFalse(expired.exists())
            self.assertTrue(recent.exists())

    def test_cleanup_preview_cache_preserves_active_entry(self) -> None:
        with TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            active = cache_dir / "active"
            active.mkdir()
            (active / "preview.mp4").write_bytes(b"old but playing")
            os.utime(active, (100, 100))
            os.utime(active / "preview.mp4", (100, 100))
            with patch("src.bilisegment_webui.CACHE_DIR", cache_dir):
                with protect_cache("active"):
                    result = cleanup_preview_cache(max_age_seconds=50, now=200)
            self.assertEqual(0, result["removedEntries"])
            self.assertTrue(active.exists())

    def test_low_spec_settings_validate_range(self) -> None:
        self.assertEqual(
            {"low-spec-preview-video-maxrate-kbps": 550},
            validate_low_spec_settings({"low-spec-preview-video-maxrate-kbps": "550"}),
        )
        with self.assertRaises(WebUIError):
            validate_low_spec_settings({"low-spec-preview-video-maxrate-kbps": 100})

    def test_low_spec_cache_is_separate_from_legacy_preview(self) -> None:
        with TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            config_path = cache_dir / "bilisegment.yaml"
            config_path.write_text("low-spec-preview-video-maxrate-kbps: 700\n", encoding="utf-8")
            file_id = "sample"
            legacy_dir = cache_dir / file_id
            legacy_dir.mkdir()
            (legacy_dir / "preview.mp4").write_bytes(b"legacy")
            save_json(legacy_dir / "preview.json", {"mediaFile": "preview.mp4", "direct": False})
            smooth_dir = legacy_dir / "low-spec"
            smooth_dir.mkdir()
            (smooth_dir / "preview.mp4").write_bytes(b"smooth")
            save_json(
                smooth_dir / "preview.json",
                {"mediaFile": "preview.mp4", "direct": False, "videoMaxrateKbps": 700},
            )
            with patch.object(webui, "CACHE_DIR", cache_dir), patch.object(webui, "CONFIG_PATH", config_path):
                set_low_spec_preview_mode(False)
                self.assertTrue(webui.preview_is_ready(file_id))
                set_low_spec_preview_mode(True)
                self.assertTrue(webui.preview_is_ready(file_id))
                self.assertEqual(smooth_dir, low_spec_preview_dir(file_id))
                self.assertEqual(smooth_dir / "preview.json", low_spec_preview_metadata_path(file_id))
            set_low_spec_preview_mode(False)

    def test_low_spec_preview_falls_back_to_next_encoder(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = root / "bilisegment.yaml"
            config_path.write_text("low-spec-preview-video-maxrate-kbps: 700\n", encoding="utf-8")
            source = root / "source.flv"
            source.write_bytes(b"source")
            attempts = []

            def fake_ffmpeg(command, **_):
                attempts.append(command[command.index("-c:v") + 1])
                if len(attempts) == 1:
                    raise subprocess.CalledProcessError(1, command, stderr=b"encoder unavailable")
                Path(command[-1]).write_bytes(b"preview")

            with (
                patch.object(webui, "CACHE_DIR", root / "cache"),
                patch.object(webui, "CONFIG_PATH", config_path),
                patch.object(webui, "probe_media", return_value={"duration": 1.0, "kind": "video", "videoCodec": "h264", "audioCodec": "aac"}),
                patch.object(webui, "low_spec_encoder_candidates", return_value=[("First", "h264_nvenc", []), ("CPU", "libx264", [])]),
                patch.object(webui, "run_ffmpeg_with_progress", side_effect=fake_ffmpeg),
            ):
                metadata = prepare_low_spec_preview_file("fallback", source)
            self.assertEqual(["h264_nvenc", "libx264"], attempts)
            self.assertEqual("libx264", metadata["videoEncoder"])

    @unittest.skipUnless(os.environ.get("RUN_FFMPEG_WEBUI_TESTS") == "1", "set RUN_FFMPEG_WEBUI_TESTS=1 for ffmpeg integration")
    def test_low_spec_proxy_is_480p_and_preserves_aac(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = root / "bilisegment.yaml"
            config_path.write_text("low-spec-preview-video-maxrate-kbps: 700\n", encoding="utf-8")
            cache_dir = root / "cache"
            aac_source = root / "aac.flv"
            mp3_source = root / "mp3.mkv"
            common = [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=12",
                "-f", "lavfi", "-i", "sine=frequency=1000", "-t", "1.5",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
            ]
            subprocess.run([*common, "-c:a", "aac", "-b:a", "320k", str(aac_source)], check=True)
            subprocess.run([*common, "-c:a", "mp3", "-b:a", "192k", str(mp3_source)], check=True)
            with (
                patch.object(webui, "CONFIG_PATH", config_path),
                patch.object(webui, "CACHE_DIR", cache_dir),
                patch.object(webui, "low_spec_encoder_candidates", return_value=[("CPU", "libx264", ["-preset", "veryfast", "-crf", "28"])]),
            ):
                aac = prepare_low_spec_preview_file("aac", aac_source)
                fallback = prepare_low_spec_preview_file("mp3", mp3_source)
            self.assertEqual("copy", aac["audioMode"])
            self.assertEqual("aac-320k", fallback["audioMode"])
            output = cache_dir / "aac" / "low-spec" / "preview.mp4"
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,height", "-of", "json", str(output)],
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            )
            streams = json.loads(probe.stdout)["streams"]
            video = next(stream for stream in streams if stream["codec_type"] == "video")
            audio = next(stream for stream in streams if stream["codec_type"] == "audio")
            self.assertEqual("h264", video["codec_name"])
            self.assertLessEqual(video["height"], 480)
            self.assertEqual("aac", audio["codec_name"])


if __name__ == "__main__":
    unittest.main()
