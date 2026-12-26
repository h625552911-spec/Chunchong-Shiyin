# 春虫拾音 1.0.1 · 本机便携版

退出旧版托盘再更新。新增 src/review_finish.py 和 src/webui/finish.js，不增加依赖。审阅标记保存在 data/webui-reviewed.json，更新时保留自己的 data、config 和 recycle。不可将这些个人数据打进公开包。仅标记不会处置原片，完成审阅与导出各自独立。回收可在任务记录打开目录；彻底删除不进系统回收站，不能用 Ctrl+Z 恢复。

## 1.0.0

打包请保留 src/webui 下的 guide.css、guide.js、guide-topics.js 和 guide-sample.js。新手引导是否已看过只记录在该浏览器当前站点，不写入一键包。可从顶栏问号重看。审阅区“批量改名”“重新编号”带有文字标签。

原 OneClickSegmenter 2.9.2 更名，版本号从 1.0 重新起算。升级前退出普通与流畅预览的托盘进程，更新后刷新浏览器。保留旧版草稿标识、文件指纹、CLI 和 MCP 工具名。工作台不读取旧版浏览器的文件名栏位和上次审阅记录。

新包携带干净的 config/bilisegment.yaml，webui-auto-input 为 false，music-recognition-enabled 为 true（首次识歌需确认联网），outdir 为留空的字符串。WebUI 的导出位置由用户指定；自动剪切入口继续使用 input 和 output。保留 src/webui/chunchong.png、chunchong.ico 和完整运行时。不要把测试素材、个人配置、日志、缓存和草稿打入分发包。以下为改名前的版本记录。

# Version Notes - 2026-12-25 OneClickSegmenter 2.9.2

Local portable edition. Restart the tray and reload existing tabs. Include src/webui/cursors.js with the updated WebUI and src/skins.py. Legacy skins inherit the global cursor (system by default). The WebUI saves only a static PNG atlas, pack name and click positions alongside the existing local skin settings. Do not distribute personal files from data/webui-skins/. No new dependencies or system-wide changes.

# Version Notes - 2026-12-25 OneClickSegmenter 2.9.1

Local portable edition. Restart the tray and refresh the WebUI. Include src/virtual_media.py and src/webui/joins.js with the updated Python and web assets. No new dependency, recognizer or network endpoint. Preserve data/webui-joins.json with personal sources and profiles, not in a public package. No automatic joining or draft migration. Back up every volume in order along with the exported draft. FLV and MKV cuts spanning a volume boundary re-encode video to avoid keyframe preroll.

# Version Notes - 2026-12-25 OneClickSegmenter 2.9

Local portable edition. Restart the tray and reload existing WebUI tabs. Include src/skins.py, src/webui/skins.js, src/webui/skins.css and the updated web assets. Image validation uses Pillow already in the bundled Python. No external image hosts or additional installation are needed.

Keep data/webui-skins/ with the matching profiles and source registry for personal backups. Omit these personal files from public packages. Missing images fall back to a solid background. Analysis, draft and CLI/MCP formats are unchanged.

# Version Notes - 2026-12-22 OneClickSegmenter 2.8

Local portable edition. Exit the old tray before updating and refresh open tabs. Ship all src modules and web assets, including streamer_profiles.py, local_review.py, profiles.js and insights.js. No new runtime or external service is required. Do not distribute personal data/webui-profiles.json, source registrations, drafts or cache files.

Upgrade in place: preserve the source registry, profiles, drafts, user configuration and analysis cache. Files with no profile inherit existing settings. The workbench, ocs.bat and MCP share per-source profiles. The legacy automatic cutter remains independent. Existing drafts are not re-analyzed. Offline review reuses the pinned CED model scores; percentages show time occupancy, not identity or confidence. Agent notes and online title lookup are optional.

# Version Notes - 2026-12-22 OneClickSegmenter 2.7

Local edition. Includes 2.6 automation and the second UI phase. Exit the previous tray instance before updating and reload old browser tabs. Do not replace existing user config, data, input, output or recycle folders. Source registration v3 preserves explicit file imports; legacy migration keeps a before-v3 copy. Draft schema v1 remains portable. Replaced and conflicting internal edits live under webui-drafts/previous and webui-drafts/conflicts.

For CLI examples, MCP registration, audition privacy, tool restrictions and handoff schemas read [AGENT-API.md](AGENT-API.md). MCP is local stdio only; a compatible agent provides the AI judgement. Neither a new model service nor client registration is bundled. Resume unfinished analyses manually. This is not a network updater or a remote edition.

# Version Notes - 2026-12-21 OneClickSegmenter 2.5

Local edition only. V2 is the only segmentation pipeline. Remove the experimental `--segmentation-mode` argument from scripts. Legacy configuration values are ignored; old draft provenance is metadata only.

- Keep `python/pythonw.exe`, `src/webui_tray.py` and `src/win_tray.py` in the portable package. Both WebUI BATs now use the Windows tray. Closing a browser tab does not stop the service; use the tray menu to exit. The foreground module entry point and automatic CLI remain available.
- Ship the entire `models/ced-tiny` directory, including the pinned [model](https://huggingface.co/mispeech/ced-tiny), class map, license and source notice. Use the bundled ONNX Runtime CPU provider; no downloads, GPU, PyTorch or model repository code required.
- CED samples four-second windows at one-second intervals. V2 starts from the final INA clips, bridges gaps of up to 30 s with sustained singing, and adjusts intros and spoken tails by at most 8 s each. It does not search for new songs.
- Restart the local service when upgrading. The comparison UI is retired. Old `compareOnly: true` requests are rejected before starting a job so a stale browser cannot overwrite a draft by requesting a comparison.
- The WebUI and CLI share `data/webui-cache/<fileId>/analysis/{ina,ced}.json` under the default report directory. Cache keys include the recording identity, model revision and preprocessing inputs, not postprocessing decisions. WebUI cache cleanup removes these files together with previews, not comparisons or drafts.
- WebUI recognition queries up to three non-overlapping samples per segment, sequentially within each worker. Disable song recognition to work offline. Optional segment `review` metadata carries flags, confirmation and matched sample times, titles and artists. Editable `name` remains the export value; portable draft schema 1 is still supported.

---

# Version Notes - 2026-12-21 OneClickSegmenter 2.4

This release updates the local WebUI, low-spec entry point and shared CLI segmentation logic. The bundled INA weights, preview cache layout, file IDs and portable draft schema (v1) remain unchanged.

## Upgrade notes

- Existing drafts are not recalculated. Back up manual edits before choosing to reanalyze.
- Analysis reads the recording sequentially. Each block owns only its core interval. The four seconds of adjacent context are never counted twice.
- `max-segment-length` and `batch-size` now specify upper bounds. The normal ceilings are 600 seconds and 128. Below 4 GiB available they become 300 and 64, below 2 GiB they become 120 and 32. A zero window now means automatic selection, including for old configurations. The runtime never rewrites the configuration on its own.
- The WebUI keeps local verification records in `data/webui-exports`, separate from previews, reports and portable drafts. They contain sampled fingerprints, not complete file checksums. Older unverified outputs require a new name, another directory, or explicit overwrite.
- The WebUI checks all names before cutting. Each file is published separately, so an interrupted batch may leave completed files available for a retry. Only a successful full export can move the original when requested.
- New report entries retain a row per output. `segment_count` and `clip_duration` now describe unique selections. `output_count` describes the number of files. Old report entries are not migrated.
- `flatten-output.bat` now leaves drafts and other non-media content in the source folder instead of clearing the entire output tree.

---

# Version Notes - 2026-09-28 OneClickSegmenter 2.3

This snapshot adds portable per-media draft backup and restore, plus session-only segment undo and redo.

## Included

- Export the current reviewed draft as `<media>.ocs-draft.json` after saving pending edits.
- Restore a draft onto the currently selected source after moving or copying the original recording to another folder or computer.
- Versioned JSON schema containing segment boundaries, editable naming fields, song names, source type, and analysis settings.
- Fast content fingerprinting based on file size plus sampled blocks from the beginning, middle, and end of the recording.
- Confirmation before overwriting an existing draft or forcing a fingerprint mismatch.
- Per-media undo/redo history for segment edits, imports, and analysis replacements, with toolbar buttons and standard keyboard shortcuts.
- Configurable history depth from 1 to 200 steps, defaulting to 20.

## Operational Notes

- Portable draft files do not include source video/audio, preview proxies, waveforms, absolute paths, passwords, or old machine identifiers.
- Keep the exported draft next to the original recording in backups.
- Importing a draft may regenerate preview and waveform caches, but it does not rerun segmentation or online song recognition.
- Internal files under `data/webui-drafts` remain path-bound and are not the supported portable backup format.
- Undo history stays only in the current browser tab. Switching media preserves each media's stack; refreshing or closing the tab clears it without affecting the saved draft.
- Segment columns and export file names use the order `sequence_song-name_source-file-name` when all three fields are selected.
- Manual draft export and full clip export write the portable draft into the same configured per-source output folder as the clips.

---

# Version Notes - 2026-08-19 OneClickSegmenter 2.2

This snapshot records the 2.2 WebUI workflow update.

## Included

- Multi-stage WebUI workflow with material pool, external source registration, preview-first review, and background segmentation jobs.
- Multi-format WebUI export: `MP3`, `WAV`, `MP4`, `FLV`, and `MKV（伪HiRES）`.
- Export file naming through selectable fields: source file name, sequence, and song name.
- Segment sequence editing and one-click renumbering by timeline order.
- Timeline zoom improvements: `-` / `+`, full-length and duration presets, and local range readout.
- Review playback helpers: previous segment, next segment, skip-talk playback, and Media Session previous/next support where browsers expose it.
- Low-spec preview mode for smoother local review on long recordings.
- NetEase fingerprint recognition through bundled Node runtime and vendored dependencies.
- Existing CLI automatic segmentation remains available through `run-bilisegment-once.bat`.

## Operational Notes

- WebUI export formats are chosen in the page and are independent of CLI `audio-only`.
- Reprocessing the current media prompts before overwriting the current draft.
- Project, media, and output paths should preferably avoid Chinese or unusual characters until more UTF-8/decode logs are collected.
- A future updater should use a manifest plus direct-download object storage if incremental online updates are added; Git is not required for end users.

---

# Version Notes - 2026-05-07 Initial Standalone

This snapshot captured the first standalone `bilisegment-deploy` version.

## Included

- Local folder media scanning.
- Explicit file processing with `--media`.
- Music segment detection through `inaSpeechSegmenter`.
- Video clipping through ffmpeg by default.
- Optional MP3 clipping through `--audio-only`.
- Aggregate JSON and CSV timestamp reports.
- Automatic source media move to `recycle/` after successful processing.
- Configurable thresholds in `config/bilisegment.yaml`.
- Python, PowerShell, and `.bat` execution paths.
- `flatten-output.bat` for copying all clips into `upload-ready/`.

## Excluded

- Recording.
- Downloading.
- Bilibili upload.
- Bilibili watcher/list handling.
- Shazam song identification.
