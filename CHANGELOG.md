# Changelog

## 2026-12-26 · 春虫拾音 1.0.1

- 在素材库和审阅页独立完成审阅，无需分段、选段或导出。默认只标记，支持筛选已审阅和取消标记。
- 可回收或永久删除原片，支持外部文件、目录中的单场及虚拟整场。先列出原片路径、数量与总大小，处理前复核文件和共享关系。
- 虚拟整场按顺序处理所有原始分卷，回收保留原路径清单。共享分卷和相关任务占用时阻止处置。保留草稿及切片，导出默认不移动原片。

## 2026-12-25 · 春虫拾音 1.0.0

- 新增可跳过和重看的新手引导，包含快速上手、完整导览和可搜索的功能目录。演示使用独立的只读示例。
- 审阅列表突出显示“批量改名”和“重新编号”，窄窗口自动换行。

- OneClickSegmenter 更名为春虫拾音，主版本从 1.0 开始。工作台、浏览器标签、媒体控制和托盘启用新标识。
- 新包首次进入空素材库，手动登记文件或目录。可在不指定导出位置的情况下本机分段和审阅；导出时必须选择目标目录。联网识歌默认开启，首次请求前仍需确认。
- 审阅时可直接点击或拖动局部波形定位播放光标，整段移动改为拖动顶部标题条，两侧手柄仍用于调整入点和出点。
- 虚拟合并不兼容时，工作台和 CLI 会说明卷号、文件名和具体差异。可重新选卷或保留勾选返回素材库，原文件不变。
- 保留旧版便携草稿、素材指纹、CLI 入口和 MCP 工具名。下方 2.x 记录属于更名前的版本。

## 2026-12-25 - 2.9.2 Workspace cursors

- Import a local CUR, ANI (first frame) or PNG, or a set of role-named pointers. Preview and resize pointers with their hotspots. Keep global and per-workspace cursor choices independent of the wallpaper.
- Use native CSS cursors for timeline scrubbing, moving and resizing segments, text entry and other controls. No system cursor changes or installer required.

## 2026-12-25 - 2.9.1 Virtual recordings and NetEase sampling

- Opt in to joining ordered volumes in the same workspace. Reuse native previews, analyze a single timeline and export across boundaries from originals. Include CLI registration and split video handoff references.
- Rank the encoder's actual six seconds with CED, retry clean accompaniment only after misses and compare common version suffixes when voting. Recheck one selection without overwriting its manually edited title.

## 2026-12-25 - 2.9 Workspace skins

- Adjust the review panel background opacity from 0 to 100 percent (default 55) independently of wallpaper strength. Keep video and waveform data opaque.
- Preview and save global or streamer-specific light, dark and system themes, preset or custom colors, and local image backgrounds. Adjust opacity, zoom, blur and position without modifying the original image or recordings.
- Keep appearance settings separate from profile parameters, drafts and preview caches. Reuse identical images across scopes, and remove unused artwork on reset or deletion.

## 2026-12-22 - 2.8 Streamer workspaces and offline review

- Bind registered sources to streamer presets. Freeze model parameters and optional music lookup policy per file, including mixed batches and recovery. Add theme, review and export presets.
- Inspect cached CED scores offline for segment labels, missed vocals, clipped introductions and gap continuity. Preview and explicitly accept changes with undo; no automatic changes to existing drafts or singer identification.
- Share evidence through CLI `insights` and MCP `ocs_insights`. Add optional mixed and adjacent-pair verdicts. Agent annotations remain separate from drafts.

## 2026-12-22 - 2.7 Local agent tools and studio

- Add a portable stdio MCP tool server, bounded MP3 auditions, advisory agent review records and independent timeline / in-out video handoffs. See [AGENT-API.md](AGENT-API.md).
- Replace the long WebUI with a searchable library, desktop player and review queue, waveform editor, full and single export plans, grouped settings and a task drawer.
- Guard draft writes with revisions, back up replaced drafts and preserve conflicting edits. Retain explicit file imports and all matching source IDs, validate Windows paths on config save and separate same-stem destinations.

## 2.6 Automation foundation (included in 2.7)

- Add ocs.bat, shared V2 jobs, versioned JSON, per-file checkpoints and explicit resume. Use interprocess locks for competing analyses and exports. Preserve both tray modes and the legacy automatic CLI.

## 2026-12-21 - 2.5 V2 segmentation and song review

- Run both local WebUI launchers in the Windows notification area. Reuse the same mode on relaunch, show task progress, reopen the browser, view logs and exit after pending work finishes.
- Use V2 exclusively in the local WebUI, batch jobs and CLI. CED-Tiny runs on CPU over the same bounded PCM windows as INA and corrects gaps, intros and spoken tails after padding.
- Retire the experimental mode selector, V1 fusion, comparison tracks and CLI mode option. Do not recalculate or delete existing drafts.
- Cache INA labels and CED scores separately. Reuse inference across preview modes and postprocessing settings. Missing or corrupt entries are recomputed independently.
- Use up to three separated vocal-weighted samples for WebUI song recognition. Stop after two matching titles. Flag conflicting results instead of splitting clips automatically.
- Flag long clips, weak vocals, sustained mid-song speech and recognition issues. Support sample playback, review navigation, confirmation and undo. Keep original matches separate from manual song names in both local and portable drafts.

## 2026-12-21 - 2.4 segmentation and export reliability

- Keep songs starting in the first five seconds. Stitch continuous music before the length filter, compare original gaps before padding, and keep padded selections disjoint and inside the recording.
- Stream analysis PCM through one decoder, with a default 600-second core and up to four seconds of context on either side. Reduce window and batch limits under memory pressure. Stream waveform peaks separately and show analysis ranges in the WebUI.
- Preserve fractional seconds and hours beyond 24 in CLI cut timestamps.
- Verify same-name WebUI outputs before reuse, preflight the whole batch, and replace each file only after FFmpeg succeeds. Both export actions show generated and reused counts.
- Keep the bundled draft in sync with the submitted cuts. Distinguish unique segment counts and durations from output file counts in new reports.
- Flattening leaves portable drafts, non-media files, in-progress exports and changed source clips in place.
- Normalize the selected output directory before returning it to the browser. No new model, installer or external service is required.

## 2026-09-28 - 2.3 portable draft backup

### Added

- Per-media portable draft export as versioned `*.ocs-draft.json` files.
- Draft import for restoring segments, names, sequences, sources, and analysis settings after moving media or changing computers.
- Fast sampled media fingerprints that are independent of file path, file name, and modification time.
- Explicit confirmation before replacing an existing draft or forcing import onto media with a different fingerprint.
- Per-media undo and redo history in the current browser tab, with `Ctrl+Z`, `Ctrl+Y`, and `Ctrl+Shift+Z` shortcuts.
- Configurable `webui-undo-history-limit` setting from 1 to 200 steps, defaulting to 20.

### Changed

- Portable drafts deliberately exclude absolute paths, old `fileId` values, preview caches, waveforms, credentials, and source media bytes.
- Import binds the portable draft to the currently selected media and prepares preview/waveform caches when needed without rerunning segmentation or music recognition.
- Segment edits, one-step drags, portable-draft imports, and analysis replacements participate in undo history; playback, zoom, export, and settings changes do not.
- Undo history is deliberately session-only and is not written into automatic or portable drafts.
- WebUI columns and selected export file-name fields now use the fixed order: sequence, song name, source file name.
- Portable drafts are written beside the media clips in the configured per-source export folder, and full export now always refreshes the portable draft.

## 2026-08-19 - 2.2 WebUI review workflow update

### Added

- WebUI multi-format export: `MP3`, `WAV`, `MP4`, `FLV`, and `MKV（伪HiRES）`.
- File-name component controls for export: source file name, sequence, and song name.
- One-click sequence renumbering by segment start time.
- Timeline zoom `-` / `+` controls, detail-range readout, and presets for full length, 30 min, 10 min, 5 min, and 1 min.
- Preview-first workflow: prepare preview and waveform without running segmentation.
- Background preview and segmentation jobs so users can keep reviewing processed media while new media is queued.
- Player review helpers: previous segment, next segment, skip-talk playback, and Media Session previous/next handlers where supported.
- Explicit confirmation when reprocessing the current media would overwrite an existing draft.

### Changed

- WebUI export uses selected formats and file-name fields; CLI `audio-only` remains a command-line workflow setting and does not control WebUI export formats.
- Single-segment export and full export share the same export format and file-name field selections.
- Reports include `source_name`, `sequence`, and `export_format` for WebUI exports.

### Notes

- UTF-8 / decode feedback is still being collected before any deeper compatibility fix. Users should keep the project path and media path free of Chinese or unusual characters where possible and provide logs if the issue reappears.

## 2026-05-07 - Initial standalone bilisegment version

### Added

- Standalone local media segmentation command:
  - `python -m src.bilisegment_service`
  - `python -m src.bilisegment_service --media <files>`
- Local folder workflow using `input/`, `output/`, `data/`, and `logs/`.
- `inaSpeechSegmenter` music-region detection adapted from upstream `segment/segment.py`.
- ffmpeg clipping to video by default.
- `--audio-only` mode for optional MP3 output.
- `--dry-run`, `--overwrite`, threshold tuning, and recursive input scanning.
- Aggregate JSON and CSV timestamp reports at `data/bilisegment_segments.json` and `data/bilisegment_segments.csv`.
- Automatic move of successfully processed input media to `recycle/`.
- `--keep-input` option to leave processed media in place.
- One-time merge of the existing 8 per-media report pairs into the aggregate report pair.
- Output flattening command and double-click wrapper:
  - `python -m src.flatten_bilisegment_output`
  - `flatten-output.bat`
- Updated segmentation defaults from the user's older project:
  - `min-music-length: 40`
  - `final-min-length: 60`
  - `connect-gap: 10`
  - `energy-ratio: 0.02`
  - `max-segment-length: 3600`
  - `batch-size: 128`
- PowerShell and double-click batch wrappers.
- Project context and version notes.
- GPU-version requirements log for a future independent project.

### Removed from upstream scope

- Livestream recording.
- Replay/download handling.
- Bilibili upload and watcher flows.
- Shazam/shazamio song recognition.
- Hard-coded timestamp assist files.
