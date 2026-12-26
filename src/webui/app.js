// SPDX-License-Identifier: MPL-2.0
const $ = (id) => document.getElementById(id);
const appName = document.querySelector(".brand strong").textContent;

const modelSettingSpecs = [
  { key: "batch-size", label: "推理批大小上限", type: "number", step: 1, min: 1 },
  { key: "energy-ratio", label: "能量阈值", type: "number", step: 0.001 },
  { key: "max-segment-length", label: "分块上限（秒，0 自动）", type: "number", step: 1, min: 0 },
  { key: "min-music-length", label: "候选最短秒数", type: "number", step: 1 },
  { key: "final-min-length", label: "最终最短秒数", type: "number", step: 1 },
  { key: "connect-gap", label: "合并间隔秒数", type: "number", step: 1 },
  { key: "start-padding", label: "开头补偿秒数", type: "number", step: 1 },
  { key: "end-padding", label: "结尾补偿秒数", type: "number", step: 1 },
  { key: "webui-seek-step", label: "方向键步长秒数", type: "number", step: 0.05, min: 0.05, max: 10 },
];
const lowSpecSettingSpecs = [
  { key: "low-spec-preview-video-maxrate-kbps", label: "流畅预览视频最大码率 (kbps)", type: "number", step: 50, min: 250, max: 3000 },
];
const webuiSettingSpecs = [
  { key: "outdir", label: "导出文件夹", type: "text" },
  { key: "music-recognition-enabled", label: "启用歌曲识别", type: "checkbox" },
  { key: "music-recognition-concurrency", label: "歌曲识别并发数", type: "number", step: 1, min: 1, max: 8 },
  { key: "webui-undo-history-limit", label: "撤回历史步数", type: "number", step: 1, min: 1, max: 200 },
];
const filenameFieldStorageKey = "chunchong-shiyin.filenameFields";
const lastRecordingKey = "chunchong-shiyin.last";
const defaultFilenameFields = ["sequence", "name"];
const allowedFilenameFields = ["sequence", "name", "sourceName"];
const reviewLabels = {
  conflict: "歌名冲突，疑似串歌", weakVocal: "歌声较少", speech: "中途讲话",
  long: "长选段", unmatched: "未匹配歌名", unavailable: "识歌不可用",
};

const state = {
  files: [],
  sources: [],
  checkedFileIds: new Set(),
  partIndex: 0,
  selected: null,
  duration: 0,
  segments: [],
  draftSettings: null,
  waveform: [],
  settings: {},
  defaults: {},
  lowSpecPreviewMode: false,
  busy: false,
  jobs: {},
  fileJobs: {},
  pollingJobs: new Set(),
  detailStart: 0,
  detailDuration: 0,
  saveTimer: null,
  draftWrite: Promise.resolve(),
  histories: new Map(),
  drag: null,
  scrub: null,
  selectedSegmentId: null,
  skipTalk: false,
  playbackSegmentId: null,
};

function activeSettingSpecs() {
  return [
    ...modelSettingSpecs,
    ...(state.lowSpecPreviewMode ? lowSpecSettingSpecs : []),
    ...webuiSettingSpecs,
  ];
}

function pickSettings(specs) {
  return Object.fromEntries(specs.map((spec) => [spec.key, state.settings[spec.key]]));
}

function modelSettings() {
  return pickSettings(modelSettingSpecs);
}

function webuiSettings() {
  return pickSettings(webuiSettingSpecs);
}

function lowSpecSettings() {
  return pickSettings(lowSpecSettingSpecs);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: options.body ? { "Content-Type": "application/json", ...(options.headers || {}) } : options.headers,
  });
  let payload = {};
  try {
    payload = await response.json();
  } catch {
    payload = {};
  }
  if (!response.ok) {
    const error = new Error(payload.error || `请求失败 (${response.status})`);
    error.code = payload.code;
    throw error;
  }
  return payload;
}

function formatBytes(bytes) {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function formatTime(seconds, precise = false) {
  const safe = Math.max(0, Number(seconds) || 0);
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const secs = safe % 60;
  const secondsText = precise ? secs.toFixed(2).padStart(5, "0") : Math.floor(secs).toString().padStart(2, "0");
  return `${hours.toString().padStart(2, "0")}:${minutes.toString().padStart(2, "0")}:${secondsText}`;
}

function parseTime(value) {
  const text = String(value).trim();
  if (/^\d+(\.\d+)?$/.test(text)) return Number(text);
  const parts = text.split(":").map(Number);
  if (parts.some((part) => !Number.isFinite(part))) return NaN;
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  return NaN;
}

function jobIsActive(job) {
  return job && (job.status === "queued" || job.status === "running");
}

function jobFileIds(job) {
  if (!job) return [];
  if (Array.isArray(job.fileIds)) return job.fileIds;
  return job.fileId ? [job.fileId] : [];
}

function analysisJobRunning() {
  return Object.values(state.jobs).some((job) => jobIsActive(job) && ["analyze", "analyze-batch"].includes(job.kind));
}

function fileHasActiveJob(fileId, kinds = null) {
  return Object.values(state.jobs).some((job) => (
    jobIsActive(job)
    && (!kinds || kinds.includes(job.kind))
    && jobFileIds(job).includes(fileId)
  ));
}

function rememberJob(job, label = "") {
  const previous = state.jobs[job.id] || {};
  state.jobs[job.id] = {
    ...previous,
    ...job,
    label: label || previous.label || job.title || job.kind || "后台任务",
  };
  renderJobPanel();
  if (previous.status !== job.status || previous.items?.length !== job.items?.length) renderFiles();
  else updateActionButtons();
}

function beginJobPolling(jobId, label, metadata = {}) {
  rememberJob({ id: jobId, status: "queued", progress: 0, message: "任务已加入队列", ...metadata }, label);
  pollJob(jobId, label, { blocking: false }).catch((error) => showResult(error.message, true));
}

async function handleCompletedJob(job, label, { blocking = true } = {}) {
  if (job.kind === "finish") {
    await refreshFiles();
    const result = job.result;
    const message = result.folder ? `已移入回收目录：${result.folder}` : "已彻底删除原片";
    showResult(result.warning || `${message} · ${result.count} 个文件 · ${formatBytes(result.size)}`, !!result.warning);
    return;
  }
  if (job.kind === "analyze") {
    await refreshFiles();
    const fileId = job.result?.fileId;
    const storedJob = state.jobs[job.id] || job;
    const warning = job.result.recognitionWarning || "";
    if (!studio.dirty && state.selected?.revision === job.result.draft.revision && state.selected?.id === fileId && (storedJob.overwriteCurrentDraft || job.overwriteDrafts || state.segments.length === 0)) {
      applyDraft(job.result.draft, { historyMode: storedJob.overwriteCurrentDraft ? "replace" : "load" });
      await loadPreparedMedia();
      showResult(`处理完成，生成 ${state.segments.length} 个候选选段。${cacheSummary(job.result.cacheHits)}${warning}`, !!warning);
    } else {
      showResult("后台处理完成，草稿已生成。" + warning, !!warning);
    }
  } else if (job.kind === "analyze-batch") {
    const items = job.result.items || [];
    const done = items.filter((item) => item.status === "completed").length;
    const skipped = items.filter((item) => item.status === "skipped").length;
    const failed = items.filter((item) => item.status === "failed").length;
    const storedJob = state.jobs[job.id] || job;
    await refreshFiles();
    const currentItem = items.find((item) => item.fileId === state.selected?.id && item.status === "completed");
    if (!studio.dirty && currentItem && (storedJob.overwriteDrafts || !state.segments.length)) {
      const payload = await api(`/api/drafts/${encodeURIComponent(currentItem.fileId)}`);
      if (!studio.dirty && state.selected?.id === currentItem.fileId && payload.draft && (storedJob.overwriteDrafts || !state.segments.length)) {
        applyDraft(payload.draft, { historyMode: storedJob.overwriteDrafts ? "replace" : "load" });
        if (!$("mediaPlayer").hasAttribute("src")) await ensurePreparedMedia();
      }
    }
    const warning = items.find(item => item.recognitionWarning)?.recognitionWarning || "";
    showResult(`批量处理完成：${done} 个完成，${skipped} 个跳过，${failed} 个失败。${warning}`, failed > 0 || !!warning);
  } else if (job.kind === "preview") {
    await refreshFiles();
    const fileId = job.result?.fileId;
    if (state.selected?.id === fileId) {
      state.selected = state.files.find((file) => file.id === fileId) || state.selected;
      await loadPreparedMedia();
      showResult("预览准备完成。");
    } else {
      showResult("后台预览准备完成。");
    }
  } else {
    const outputs = job.result.outputs || [];
    const reused = outputs.filter((item) => item.reused).length;
    const title = job.kind === "cut-one" ? `第 ${job.result.segmentIndex + 1} 段导出` : (blocking ? "整体导出" : label);
    const draftNote = job.result.draftFile ? "，并已导出便携草稿" : "";
    showResult(`${title}完成，新生成 ${outputs.length - reused} 个文件，复用 ${reused} 个文件${draftNote}。`);
    if (job.result.recycledTo && job.fileId === state.selected?.id) {
      clearSelectedFile();
      await refreshFiles();
    }
  }
}

async function loadJobs() {
  const {jobs} = await api("/api/jobs");
  for (const job of jobs) {
    if (state.pollingJobs.has(job.id)) continue;
    state.jobs[job.id] = job;
    if (jobIsActive(job)) beginJobPolling(job.id, job.title || job.kind, job);
  }
  renderJobPanel();
  renderFiles();
}

function selectedExportFormats() {
  return Array.from(document.querySelectorAll(".export-format:checked")).map((input) => input.value);
}

function selectedFilenameFields() {
  return Array.from(document.querySelectorAll(".filename-field:checked")).map((input) => input.value);
}

function loadFilenameFieldSelection() {
  let fields = defaultFilenameFields;
  try {
    const parsed = JSON.parse(localStorage.getItem(filenameFieldStorageKey) || "null");
    if (Array.isArray(parsed)) {
      const filtered = parsed.filter((field) => allowedFilenameFields.includes(field));
      if (filtered.length) fields = filtered;
    }
  } catch {
    fields = defaultFilenameFields;
  }
  document.querySelectorAll(".filename-field").forEach((input) => {
    input.checked = fields.includes(input.value);
  });
}

function saveFilenameFieldSelection() {
  if (profileOf()) return;
  localStorage.setItem(filenameFieldStorageKey, JSON.stringify(selectedFilenameFields()));
}

function updateActionButtons() {
  const selectedId = state.selected?.id;
  const selectedPreviewing = Boolean(selectedId && fileHasActiveJob(selectedId, ["preview"]));
  const selectedAnalyzing = Boolean(selectedId && editLocked());
  const analysisRunning = analysisJobRunning();
  $("clearCache").disabled = state.busy || analysisRunning || Object.values(state.jobs).some(
    (job) => job.kind === "preview" && ["queued", "running"].includes(job.status)
  );
  $("importDraftButton").disabled = state.busy || !state.selected || selectedAnalyzing;
  $("exportDraftButton").disabled = state.busy || !state.selected || !state.duration || !state.segments.length;
  $("previewButton").disabled = state.busy || !state.selected || selectedPreviewing || selectedAnalyzing;
  $("previewButton").textContent = selectedPreviewing ? "预览准备中" : (state.selected?.hasPreview ? "加载预览" : "预览当前素材");
  $("analyzeButton").disabled = state.busy || !state.selected || analysisRunning || selectedPreviewing || selectedAnalyzing;
  updateReviewControls();
  $("addSegmentButton").disabled = state.busy || !state.selected || !state.duration;
  $("batchAnalyzeButton").disabled = state.busy || state.checkedFileIds.size === 0 || analysisRunning;
  $("addSourcesButton").disabled = state.busy;
  $("browseSourceFolderButton").disabled = state.busy;
  $("browseOutputDirButton").disabled = state.busy;
  document.querySelectorAll(".export-format").forEach((input) => { input.disabled = state.busy; });
  document.querySelectorAll(".filename-field").forEach((input) => { input.disabled = state.busy; });
  updateExportButtons();
  updateSelectAllControl();
  updateMarkButtons();
  updatePlaybackControls();
  updateHistoryButtons();
  updateStudioControls();
}

function setBusy(value) {
  state.busy = value;
  document.documentElement.classList.toggle("workspace-busy",value);
  updateActionButtons();
}

async function loadConfig() {
  const payload = await api("/api/config");
  if (payload.segmentationModes) {
    throw new Error("这是升级前的服务。请重新启动 WebUI，使用新窗口提供的地址。");
  }
  state.lowSpecPreviewMode = Boolean(payload.lowSpecPreviewMode);
  state.recognitionInstalled = Boolean(payload.recognitionInstalled);
  state.settings = {
    ...payload.settings,
    ...(payload.lowSpecSettings || {}),
    ...(payload.webuiSettings || {}),
  };
  state.defaults = {
    ...payload.defaults,
    ...(payload.lowSpecDefaults || {}),
    ...(payload.webuiDefaults || {}),
  };
  const mode = state.lowSpecPreviewMode ? "流畅预览模式" : "本机服务";
  $("serverBadge").textContent = payload.version ? mode + " · " + payload.version : mode;
  resetRisk();
  renderSettings();
  trimAllHistories();

}

function readSettingsForm() {

  const settings = {};
  for (const spec of activeSettingSpecs()) {
    const input = $(`setting-${spec.key}`);
    if (spec.type === "checkbox") settings[spec.key] = input.checked;
    else if (spec.type === "text") settings[spec.key] = input.value.trim();
    else settings[spec.key] = Number(input.value);
  }
  const requestedHistoryLimit = settings["webui-undo-history-limit"];
  if (!Number.isInteger(requestedHistoryLimit) || requestedHistoryLimit < 1 || requestedHistoryLimit > 200) {
    throw new Error("撤回历史步数必须是 1 到 200 之间的整数。");
  }
  return settings;
}

function applyFilesPayload(payload) {
  const previous = profileOf();
  state.files = payload.files || [];
  studio.joins = payload.joins ?? studio.joins ?? [];
  state.sources = payload.sources || [];
  receiveProfiles(payload);
  const validIds = new Set(state.files.map((file) => file.id));
  state.checkedFileIds = new Set([...state.checkedFileIds].filter((id) => validIds.has(id)));
  if (state.selected) {
    const refreshedSelected = state.files.find((file) => file.id === state.selected.id);
    if (refreshedSelected) {
      state.selected = refreshedSelected;
      if (JSON.stringify(previous) !== JSON.stringify(profileOf())) {
        updateProfileContext();
        if (studio.revision && !studio.dirty) refreshInsights();
      }
    }
    else if (!studio.dirty) clearSelectedFile();
    else showResult("原片不在素材库，已保留当前未保存内容。", true);
  }
  renderSources();
  renderFiles();
}

async function refreshFiles() {
  const [files] = await Promise.all([api("/api/files"), loadSkins()]);
  applyFilesPayload(files);
}

function clearSelectedFile() {
  showInsights(false);
  state.selected = null;
  studio.revision = "";
  studio.notes = [];
  if (["review","export"].includes(studio.page)) pageView("library");
  state.draftSettings = null;
  state.duration = 0;
  state.segments = [];
  state.waveform = [];
  state.detailStart = 0;
  state.detailDuration = 0;
  state.selectedSegmentId = null;
  state.playbackSegmentId = null;
  state.skipTalk = false;
  $("selectedName").textContent = "阶段二 · 请选择素材审阅";
  $("selectedMeta").textContent = "可先预览素材，也可以让分段任务在后台运行";
  $("emptyPlayer").hidden = false;
  $("mediaPlayer").removeAttribute("src");
  $("mediaPlayer").load();
  renderSegments();
  renderTimelines();
  updateActionButtons();
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function selectedStem() {
  return (state.selected?.name || "media").replace(/\.[^.]+$/, "");
}

function defaultSourceName() {
  return selectedStem();
}

function defaultSequence(index) {
  return String(index + 1).padStart(2, "0");
}

function defaultLabel(index, start, end) {
  return `${selectedStem()}_${String(index).padStart(2, "0")}_${formatTime(start, true).replaceAll(":", "-")}_${formatTime(end, true).replaceAll(":", "-")}`;
}

function cloneSegments(segments) {
  return JSON.parse(JSON.stringify(segments || []));
}

function cloneDraftSnapshot(snapshot) {
  return {
    draftSettings: snapshot?.draftSettings || null,
    segments: cloneSegments(snapshot?.segments),
    selectedSegmentId: snapshot?.selectedSegmentId || null,
  };
}

function captureDraftSnapshot() {
  return {
    draftSettings: state.draftSettings,
    segments: cloneSegments(state.segments),
    selectedSegmentId: state.selectedSegmentId || null,
  };
}

function draftSnapshotSignature(snapshot) {
  return JSON.stringify([snapshot?.draftSettings?.["segmentation-mode"] || "ina", snapshot?.segments || []]);
}

function draftSnapshotsEqual(left, right) {
  return draftSnapshotSignature(left) === draftSnapshotSignature(right);
}

function undoHistoryLimit() {
  const value = Number(state.settings["webui-undo-history-limit"]);
  if (!Number.isInteger(value)) return 20;
  return clamp(value, 1, 200);
}

function trimHistory(history) {
  const limit = undoHistoryLimit();
  if (history.past.length > limit) history.past.splice(0, history.past.length - limit);
  if (history.future.length > limit) history.future.splice(0, history.future.length - limit);
}

function trimAllHistories() {
  state.histories.forEach(trimHistory);
  updateHistoryButtons();
}

function currentHistory() {
  return state.selected ? state.histories.get(state.selected.id) : null;
}

function updateHistoryButtons() {
  const history = currentHistory();
  const blocked = editLocked();
  const undoButton = $("undoButton");
  const redoButton = $("redoButton");
  if (undoButton) undoButton.disabled = blocked || !history?.past.length;
  if (redoButton) redoButton.disabled = blocked || !history?.future.length;
}

function syncHistorySelection() {
  const history = currentHistory();
  if (!history?.present) return;
  history.present.selectedSegmentId = state.selectedSegmentId || null;
}

function syncLoadedDraftHistory() {
  if (!state.selected) return;
  const fileId = state.selected.id;
  const loaded = captureDraftSnapshot();
  const history = state.histories.get(fileId);
  if (!history) {
    state.histories.set(fileId, { past: [], present: loaded, future: [] });
  } else if (draftSnapshotsEqual(history.present, loaded)) {
    const previousSelection = history.present?.selectedSegmentId;
    state.selectedSegmentId = state.segments.some((segment) => segment.id === previousSelection) ? previousSelection : null;
    history.present = captureDraftSnapshot();
  } else {
    if (history.present) history.past.push(cloneDraftSnapshot(history.present));
    history.present = loaded;
    history.future = [];
    trimHistory(history);
  }
  updateHistoryButtons();
}

function recordDraftChange(before) {
  if (!state.selected || !before) return false;
  const after = captureDraftSnapshot();
  let history = state.histories.get(state.selected.id);
  if (!history) {
    history = { past: [], present: cloneDraftSnapshot(before), future: [] };
    state.histories.set(state.selected.id, history);
  }
  if (draftSnapshotsEqual(before, after)) {
    history.present = after;
    updateHistoryButtons();
    return false;
  }
  history.past.push(cloneDraftSnapshot(before));
  history.present = after;
  history.future = [];
  trimHistory(history);
  updateHistoryButtons();
  return true;
}

function restoreDraftSnapshot(snapshot) {
  restoreDraftSettings(snapshot?.draftSettings);
  state.segments = cloneSegments(snapshot?.segments);
  normalizeSegments();
  const selectedId = snapshot?.selectedSegmentId;
  state.selectedSegmentId = state.segments.some((segment) => segment.id === selectedId) ? selectedId : null;
  state.playbackSegmentId = null;
  renderSegments();
  renderTimelines();
  updateActionButtons();
  queueSaveDraft();
}

function undoDraft() {
  const history = currentHistory();
  if (editLocked() || !history?.past.length) return;
  const current = captureDraftSnapshot();
  const target = history.past.pop();
  history.future.push(current);
  history.present = cloneDraftSnapshot(target);
  trimHistory(history);
  restoreDraftSnapshot(target);
  showResult("已撤回上一步选段修改。");
}

function redoDraft() {
  const history = currentHistory();
  if (editLocked() || !history?.future.length) return;
  const current = captureDraftSnapshot();
  const target = history.future.pop();
  history.past.push(current);
  history.present = cloneDraftSnapshot(target);
  trimHistory(history);
  restoreDraftSnapshot(target);
  showResult("已重做选段修改。");
}

async function selectFile(fileId) {
  if (state.busy || studio.loading) return;
  if (fileHasActiveJob(fileId, ["finish"])) return showResult("正在处理这份原片，请稍候。");
  const file = state.files.find(f => f.id === fileId);
  if (!file) return;
  studio.loading = true;
  updateActionButtons();
  try {
    await saveDraftNow();
    const data = await api("/api/drafts/" + encodeURIComponent(fileId));
    const player = $("mediaPlayer");
    const keep = state.selected?.id === fileId && player.hasAttribute("src") && !player.error;
    if (!keep) {
      if (state.selected) studio.positions.set(state.selected.id, {
        time:playbackTime(), start:state.detailStart, duration:state.detailDuration, pending:studio.pending,
      });
      player.removeAttribute("src");
      player.load();
      state.partIndex = 0;
      $("volumeIndex").hidden = $("sessionSeek").hidden = true;
      $("emptyPlayer").hidden = false;
      $("mediaStatus").hidden = true;
      $("zoomRange").value = 1;
      state.detailStart = state.detailDuration = state.duration = 0;
      state.segments = state.waveform = [];
      state.selectedSegmentId = state.playbackSegmentId = state.draftSettings = null;
      $("draftPreset").checked = false;
      studio.pending = studio.table = false;
      showInsights(false);
      studio.destination = null;
      studio.revision = "";
      resetRisk();
    }
    studio.last = fileId;
    try { localStorage.setItem(lastRecordingKey, fileId); } catch {}
    state.selected = file;
    state.selected.hasDraft = !!data.draft;
    studio.notes = data.notes || [];
    $("selectedName").textContent = file.name;
    updateProfileContext();
    $("selectedName").title = $("selectedMeta").title = file.displayPath;
    $("mediaPlayer").closest(".preview").classList.toggle("audio", /\.(mp3|wav|flac|m4a|aac|ogg|opus)$/i.test(file.name));
    pageView("review");
    showResult("");
    if (data.draft && (!keep || data.draft.revision !== studio.revision)) applyDraft(data.draft);
    else if (!data.draft) syncLoadedDraftHistory();
    renderSegments();
    renderTimelines();
    if (!keep && (file.hasPreview || data.draft && !fileHasActiveJob(fileId, ["analyze", "analyze-batch"]))) {
      await ensurePreparedMedia();
    }
  } catch (error) { report(error); }
  finally { studio.loading = false; updateActionButtons(); }
}

async function ensurePreparedMedia() {
  if (!state.selected) return;
  if (state.selected.hasPreview) {
    await loadPreparedMedia();
    return;
  }
  showResult("正在准备预览，草稿内容会在完成后继续保留。");
  await startPreviewJob(state.selected.id, { autoLoad: true });
}

async function startPreviewJob(fileId, { autoLoad = false } = {}) {
  if (fileHasActiveJob(fileId, ["preview"])) {
    showResult("这个素材的预览正在后台准备。");
    return;
  }
  const payload = await api("/api/preview", {
    method: "POST",
    body: JSON.stringify({ fileId }),
  });
  const file = state.files.find((item) => item.id === fileId);
  beginJobPolling(payload.jobId, "准备预览", { kind: "preview", fileId, title: file ? `预览：${file.name}` : "准备预览" });
  showResult(autoLoad ? "正在后台准备预览，完成后会自动加载当前素材。" : "已开始在后台准备预览。");
}

async function startPreviewCurrent() {
  if (!state.selected) return;
  showResult("");
  try {
    if (state.selected.hasPreview && $("mediaStatus").hidden) {
      await loadPreparedMedia();
      showResult("已加载预览。");
      return;
    }
    await startPreviewJob(state.selected.id);
  } catch (error) {
    showResult(error.message, true);
  }
}

function restoreDraftSettings(settings) {
  state.draftSettings = settings || null;
}

function applyDraft(draft, { historyMode = "load" } = {}) {
  const before = historyMode === "replace" ? captureDraftSnapshot() : null;
  studio.revision = draft.revision || "";
  if (state.selected) {
    state.selected.hasDraft = true;
    state.selected.revision = studio.revision;
  }
  state.duration = Number(draft.duration) || 0;
  state.segments = (draft.segments || []).map((segment, index) => ({
    label: defaultLabel(index, Number(segment.start) || 0, Number(segment.end) || 0),
    sourceName: defaultSourceName(),
    sequence: defaultSequence(index),
    name: "",
    ...segment,
  }));
  state.selectedSegmentId = null;
  state.playbackSegmentId = null;
  restoreDraftSettings({ ...modelSettings(), ...draft.settings });
  refreshInsights();
  if (historyMode === "replace") recordDraftChange(before);
  else syncLoadedDraftHistory();
  resetDetailWindow();
  renderSegments();
  renderTimelines();
  updateActionButtons();
}

async function loadPreparedMedia() {
  if (!state.selected) return;
  const fileId = state.selected.id;
  $("mediaStatus").hidden = true;
  loadVolume(0);
  $("emptyPlayer").hidden = true;
  try {
    const waveform = await api(`/api/waveform/${encodeURIComponent(state.selected.id)}`);
    if (state.selected?.id !== fileId) return;
    state.waveform = waveform.peaks || [];
    state.duration = Number(waveform.duration) || state.duration;
    const pos = studio.positions.get(fileId);
    if (pos?.duration) {
      seekMedia(pos.time);
      studio.pending = pos.pending;
      setDetailWindow(pos.start, pos.duration);
      studio.positions.delete(fileId);
    } else resetDetailWindow();
    renderTimelines();
    renderSegments();
    setBusy(state.busy);
  } catch {
    if (state.selected?.id !== fileId) return;
    state.waveform = [];
    $("mediaStatus").hidden = false;
    $("mediaStatus").textContent = "波形载入失败，请重试预览。";
    renderTimelines();
  }
}

function resetDetailWindow() {
  updateDetailWindowFromZoom({ keepCenter: false });
}

function detailWindowCenter() {
  if (state.duration && state.detailDuration >= state.duration) {
    const time = playbackTime();
    return time || selectedSegment()?.start || 0;
  }
  return state.detailStart + (state.detailDuration || state.duration || 0) / 2;
}

function syncPanRange() {
  $("panRange").max = Math.max(0, state.duration - state.detailDuration);
  $("panRange").value = state.detailStart;
}

function setDetailWindow(start, duration) {
  if (!state.duration) return;
  state.detailDuration = clamp(duration, Math.min(5, state.duration), state.duration);
  state.detailStart = clamp(start, 0, Math.max(0, state.duration - state.detailDuration));
  syncPanRange();
  updateZoomControls();
}

function updateDetailWindowFromZoom({ keepCenter = true } = {}) {
  if (!state.duration) {
    updateZoomControls();
    return;
  }
  const center = keepCenter ? detailWindowCenter() : state.duration / (2 * Number($("zoomRange").value));
  const zoom = clamp(Number($("zoomRange").value) || 1, 1, Number($("zoomRange").max));
  $("zoomRange").value = zoom;
  const duration = Math.min(state.duration, Math.max(5, state.duration / zoom));
  setDetailWindow(center - duration / 2, duration);
}

function setZoomValue(value, { keepCenter = true, render = true } = {}) {
  $("zoomRange").value = clamp(Number(value) || 1, 1, Number($("zoomRange").max));
  updateDetailWindowFromZoom({ keepCenter });
  if (render) renderTimelines();
}

function setDetailWindowDuration(targetDuration) {
  if (!state.duration) return;
  const center = detailWindowCenter();
  const duration = clamp(targetDuration, Math.min(5, state.duration), state.duration);

  setDetailWindow(center - duration / 2, duration);
  renderTimelines();
}

function updateZoomControls() {
  const hasMedia = Boolean(state.duration);
  const zoom = state.detailDuration ? state.duration / state.detailDuration : 1;
  const cap = Math.min(Math.max(1, state.duration / 5), Math.max(80, Math.ceil(state.duration / 60), Math.ceil(zoom)));
  $("zoomRange").max = cap;
  $("zoomRange").value = zoom;
  all(".zoom-preset").forEach(el => el.setAttribute("aria-pressed", String(hasMedia && Math.abs((el.dataset.duration === "full" ? state.duration : Number(el.dataset.duration)) - state.detailDuration) < 0.02 && (el.dataset.duration === "full" || zoom > 1))));
  $("zoomRange").disabled = !hasMedia;
  $("zoomOutButton").disabled = !hasMedia || zoom <= 1;
  $("zoomInButton").disabled = !hasMedia || zoom >= cap;
  $("panRange").disabled = !hasMedia || state.detailDuration >= state.duration;
  document.querySelectorAll(".zoom-preset").forEach((button) => { button.disabled = !hasMedia; });
  $("zoomValueReadout").textContent = `${+zoom.toFixed(2)}×`;
  if (!hasMedia) {
    $("detailRangeReadout").textContent = "局部：00:00:00 - 00:00:00 / 00:00";
    return;
  }
  const end = Math.min(state.duration, state.detailStart + state.detailDuration);
  $("detailRangeReadout").textContent = `${formatTime(state.detailStart)} - ${formatTime(end)}`;
}

function cacheSummary(hits) {
  if (!hits) return "";
  const models = [hits.ina && "INA", hits.ced && "CED"].filter(Boolean);
  return models.length ? `已复用 ${models.join("、")} 分析缓存` : "本次重新分析";
}

function listenAt(time) {
  const player = $("mediaPlayer");
  if (!state.duration || !player.hasAttribute("src")) return;
  state.playbackSegmentId = null;
  state.skipTalk = false;
  updatePlaybackControls();
  seekMedia(time, false);
  centerDetailAt(playbackTime());
  updatePlayhead();
  player.play().catch((error) => {
    if (error.name !== "AbortError") showResult(`无法试听：${error.message}`, true);
  });
}

async function startAnalyze() {
  if (!state.selected) return;
  showResult("");
  try {
    if (analysisJobRunning()) {
      showResult("已有分段任务正在后台运行，请等待完成后再启动新的分段。", true);
      return;
    }
    const file = state.selected;
    const overwriteCurrentDraft = Boolean(state.segments.length || file.hasDraft);
    if (overwriteCurrentDraft) {
      const confirmed = window.confirm(
        "当前素材已有草稿或选段。\n\n重新处理会覆盖当前草稿；任务完成后，当前页面中的选段也会替换为新的识别结果。\n\n确定继续吗？"
      );
      if (!confirmed) return;
      await saveDraftNow();
      if (state.selected?.id !== file.id) return;
    }
    checkRecognition([file]);
    const payload = await api("/api/analyze", {
      method: "POST",
      body: JSON.stringify({ fileId: file.id, revision:studio.revision, overwriteDrafts:overwriteCurrentDraft,
        settings: activeAnalysisSettings(), webuiSettings: webuiSettings(), allowNetwork:!!studio.consent,
        profileRevision:profiles.revision, useDraftSettings:!!state.draftSettings && $("draftPreset").checked }),
    });
    beginJobPolling(payload.jobId, "处理当前素材", {
      kind: "analyze",
      fileId: file.id,
      title: `处理：${file.name}`,
      overwriteCurrentDraft,
    });
    showResult(overwriteCurrentDraft
      ? "已在后台重新处理当前素材，完成后会覆盖当前草稿。"
      : "已在后台开始处理当前素材，可以继续筛选或校对其他素材。");
  } catch (error) {
    showResult(error.message, true);
  }
}

async function startBatchAnalyze() {
  const fileIds = [...state.checkedFileIds];
  if (!fileIds.length) return;
  showResult("");
  try {
    if (analysisJobRunning()) {
      showResult("已有分段任务正在后台运行，请等待完成后再启动新的分段。", true);
      return;
    }
    await saveDraftNow();
    const duplicate = state.files.some(f => fileIds.includes(f.id) && f.parts?.some(p => fileIds.includes(p.id)));
    if (duplicate && !confirm("同时选中了虚拟整场和它的原始分卷，会重复分析这部分录播。仍要继续吗？")) return;
    const replaced = state.files.filter(f => fileIds.includes(f.id) && f.hasDraft);
    if ($("overwriteDrafts").checked && replaced.length &&
        !confirm("以下 " + replaced.length + " 份草稿将被替换：\n" + replaced.map(f => f.name).join("\n") + "\n是否继续？")) return;
    checkRecognition(state.files.filter(f => fileIds.includes(f.id)));
    const payload = await api("/api/analyze-batch", {
      method: "POST",
      body: JSON.stringify({
        fileIds,
        profileRevision:profiles.revision, allowNetwork:!!studio.consent,
        settings: modelSettings(),
        webuiSettings: webuiSettings(),
        overwriteDrafts: $("overwriteDrafts").checked,
        revisions: Object.fromEntries(state.files.filter(f => fileIds.includes(f.id)).map(f => [f.id, f.revision || ""])),
      }),
    });
    beginJobPolling(payload.jobId, "批量处理素材", {
      kind: "analyze-batch",
      fileIds,
      title: `批量处理 ${fileIds.length} 个素材`,
      overwriteDrafts: $("overwriteDrafts").checked,
    });
    state.checkedFileIds.clear();
    renderFiles();
    showResult("已在后台开始批量处理，可以继续筛选或校对已处理素材。");
  } catch (error) {
    showResult(error.message, true);
  }
}

async function pollJob(jobId, label, { blocking = true } = {}) {
  if (!blocking && state.pollingJobs.has(jobId)) return state.jobs[jobId];
  state.pollingJobs.add(jobId);
  try {
    while (true) {
      const payload = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
      const job = payload.job;
      rememberJob(job, label);
      if (job.status === "completed") {
        await handleCompletedJob(job, label, { blocking });
        if (blocking) setBusy(false);
        return job;
      }
      if (job.status === "failed" || job.status === "interrupted") {
        if (job.kind === "finish") await refreshFiles();
        if (blocking) setBusy(false);
        const error = new Error(job.items?.find(i => i.error)?.error || job.error || job.message || "任务失败。");
        if (!blocking) showResult(`${label}失败：${error.message}`, true);
        if (blocking) throw error;
        return job;
      }
      await new Promise((resolve) => setTimeout(resolve, 700));
    }
  } finally {
    state.pollingJobs.delete(jobId);
  }
}

function queueSaveDraft() {
  if (!state.selected || !state.duration) return;
  studio.dirty = true;
  renderInsights();
  studio.change++;
  studio.failedSave = false;
  updateStudioControls();
  clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(() => saveDraftNow().catch(report), 450);
}

async function saveDraftNow() {
  clearTimeout(state.saveTimer);
  state.saveTimer = null;
  if (!studio.dirty) return;
  const version = studio.change;
  const fileId = state.selected.id;
  const payload = {duration:state.duration, segments:cloneSegments(state.segments), settings:state.draftSettings || activeAnalysisSettings()};
  async function write() {
    if (!studio.dirty || fileId !== state.selected?.id || version !== studio.change) return;
    try {
      const result = await api("/api/drafts/" + encodeURIComponent(fileId), {
        method:"PUT", body:JSON.stringify({...payload, revision:studio.revision}),
      });
      state.selected.revision = studio.revision = result.draft.revision;
      state.selected.hasDraft = true;
      state.selected.segmentCount = payload.segments.length;
      state.selected.pending = payload.segments.filter(pendingReview).length;
      if (version === studio.change) {
        studio.dirty = studio.failedSave = studio.conflict = false;
        refreshInsights();
      }
    } catch (e) {
      studio.failedSave = true;
      studio.conflict = e.message.includes("webui-drafts/conflicts");
      throw e;
    } finally { updateActionButtons(); }
  }
  state.draftWrite = state.draftWrite.then(write, write);
  await state.draftWrite;
  if (studio.dirty && studio.change !== version) await saveDraftNow();
}

async function exportPortableDraft() {
  if (!state.selected || !state.duration || !state.segments.length) return;
  showResult("");
  setBusy(true);
  try {
    await saveDraftNow();
    if (!studio.destination && !profileDirectory()) {
      const choice = await post("/api/config/browse-output-dir");
      if (choice.cancelled) return;
      studio.destination = choice.outdir;
    }
    const payload = await api("/api/drafts/export", {
      method: "POST",
      body: JSON.stringify({
        fileId: state.selected.id,
        webuiSettings: {...webuiSettings(),outdir:studio.destination || profileDirectory()},
      }),
    });
    await refreshFiles();
    showResult(`便携草稿已导出到：${payload.outputFile}`);
  } catch (error) {
    showResult(error.message, true);
  } finally {
    setBusy(false);
  }
}

function portableDraftMismatchMessage(payload) {
  const differences = (payload.differences || []).map((item) => `- ${item}`).join("\n");
  return [
    "草稿记录的原素材与当前素材不一致。",
    differences || "- 素材内容指纹不同",
    "",
    "强制导入可能导致选段对应错误。仍要继续吗？",
  ].join("\n");
}

async function importPortableDraftFile(file) {
  if (!state.selected || !file) return;
  if (file.size > 2_000_000) {
    showResult("草稿文件不能超过 2 MB。", true);
    return;
  }
  let portableDraft;
  try {
    portableDraft = JSON.parse(await file.text());
  } catch {
    showResult("草稿文件不是有效的 JSON。", true);
    return;
  }
  if (!portableDraft || Array.isArray(portableDraft) || typeof portableDraft !== "object") {
    showResult("草稿文件格式不正确。", true);
    return;
  }
  const overwrite = Boolean(state.selected.hasDraft || state.segments.length);
  if (overwrite) {
    const confirmed = window.confirm(
      "当前素材已有草稿或选段。\n\n导入会完整覆盖当前草稿，不会自动合并。\n\n确定继续吗？"
    );
    if (!confirmed) return;
  }
  showResult("");
  setBusy(true);
  try {
    await saveDraftNow();
    const requestImport = (forceMismatch) => api("/api/drafts/import", {
      method: "POST",
      body: JSON.stringify({
        fileId: state.selected.id,
        portableDraft,
        revision: studio.revision,
        overwrite,
        forceMismatch,
      }),
    });
    let payload = await requestImport(false);
    if (payload.requiresForce) {
      if (!window.confirm(portableDraftMismatchMessage(payload))) {
        showResult("已取消导入，当前草稿没有改变。");
        return;
      }
      payload = await requestImport(true);
    }
    if (!payload.imported || !payload.draft) throw new Error("草稿导入失败。");
    const hadPreview = Boolean(state.selected.hasPreview);
    studio.notes = [];
    applyDraft(payload.draft, { historyMode: "replace" });
    await refreshFiles();
    await ensurePreparedMedia();
    showResult(hadPreview ? "便携草稿已导入并恢复。" : "便携草稿已导入，正在后台准备预览和波形。");
  } catch (error) {
    showResult(error.message, true);
  } finally {
    setBusy(false);
  }
}

function addSegment() {
  if (!state.duration) return;
  const before = captureDraftSnapshot();
  const current = Number(playbackTime().toFixed(3));
  const sorted = sortedSegments();
  const hit = sorted.find(s => current >= s.start && current < s.end);
  if (hit) {
    selectSegment(hit.id);
    return showResult("光标位于已有选段内，已选中该段。", true);
  }
  let number = sorted.length;
  while (sorted.some(s => s.sequence === defaultSequence(number))) number++;
  const next = sorted.find((segment) => segment.start > current);
  const start = clamp(current, 0, state.duration);
  const end = Math.min(next?.start ?? state.duration, start + 30);
  if (end - start < 0.1) {
    showResult("当前播放位置没有足够空间新增选段。", true);
    return;
  }
  const segment = {
    id: crypto.randomUUID().slice(0, 12),
    start,
    end,
    label: defaultLabel(state.segments.length, start, end),
    sourceName: defaultSourceName(),
    sequence: defaultSequence(number),
    name: "",
    source: "manual",
  };
  state.segments.push(segment);
  state.selectedSegmentId = segment.id;
  normalizeSegments();
  recordDraftChange(before);
  renderSegments();
  renderTimelines();
  queueSaveDraft();
}

function deleteSegment(id) {
  const before = captureDraftSnapshot();
  state.segments = state.segments.filter((segment) => segment.id !== id);
  if (state.selectedSegmentId === id) state.selectedSegmentId = null;
  recordDraftChange(before);
  renderSegments();
  renderTimelines();
  setBusy(state.busy);
  queueSaveDraft();
}

function sortedSegments() {
  return [...state.segments].sort((a, b) => a.start - b.start);
}

function normalizeSegments() {
  state.segments = sortedSegments();
}

function renumberSegments() {
  const before = captureDraftSnapshot();
  normalizeSegments();
  state.segments.forEach((segment, index) => {
    segment.sequence = defaultSequence(index);
  });
  recordDraftChange(before);
  renderSegments();
  renderTimelines();
  setBusy(state.busy);
  queueSaveDraft();
  showResult("已按时间顺序重新排序选段序号。");
}

function selectedSegment() {
  return state.segments.find((segment) => segment.id === state.selectedSegmentId) || null;
}

function selectSegment(id) {
  state.selectedSegmentId = state.segments.some((segment) => segment.id === id) ? id : null;
  syncHistorySelection();
  document.querySelectorAll(".segment-row").forEach((row) => {
    row.classList.toggle("active", row.dataset.id === state.selectedSegmentId);
  });
  document.querySelectorAll(".segment-block").forEach((block) => {
    block.classList.toggle("active", block.dataset.id === state.selectedSegmentId);
  });
  updateMarkButtons();
  renderInspector();
  const row = $("segmentRows").querySelector(".active");
  if (row && !studio.table) row.scrollIntoView({block:"nearest"});
}

function updateMarkButtons() {
  const disabled = editLocked() || !state.duration || !selectedSegment() || !$("mediaPlayer").hasAttribute("src");
  $("setInPointButton").disabled = disabled;
  $("setOutPointButton").disabled = disabled;
}

function setSelectedBoundary(field) {
  const segment = selectedSegment();
  if (!segment || !state.duration) return;
  const before = captureDraftSnapshot();
  const current = clamp(playbackTime(), 0, state.duration);
  const sorted = sortedSegments();
  const index = sorted.findIndex((item) => item.id === segment.id);
  const previousEnd = index > 0 ? sorted[index - 1].end : 0;
  const nextStart = index < sorted.length - 1 ? sorted[index + 1].start : state.duration;
  const applied = field === "start"
    ? clamp(current, previousEnd, segment.end - 0.1)
    : clamp(current, segment.start + 0.1, nextStart);
  segment[field] = applied;
  normalizeSegments();
  recordDraftChange(before);
  renderSegments();
  renderTimelines();
  queueSaveDraft();
  const label = field === "start" ? "入点" : "出点";
  const limited = Math.abs(applied - current) > 0.001 ? "，已限制到最近合法位置" : "";
  showResult(`${label}已设置为 ${formatTime(applied, true)}${limited}。`);
}

function updateSegmentFromInput(id, field, value) {
  const segment = state.segments.find((item) => item.id === id);
  if (!segment) return;
  const before = captureDraftSnapshot();
  if (["name", "label", "sourceName", "sequence"].includes(field)) {
    const limits = { label: 160, sourceName: 160, sequence: 32, name: 120 };
    segment[field] = String(value).trim().slice(0, limits[field] || 120);
    recordDraftChange(before);
    renderTimelines();
    queueSaveDraft();
    return;
  }
  const parsed = parseTime(value);
  if (!Number.isFinite(parsed)) {
    renderSegments();
    showResult("时间格式不正确。", true);
    return;
  }
  const sorted = sortedSegments();
  const index = sorted.findIndex((item) => item.id === id);
  const previousEnd = index > 0 ? sorted[index - 1].end : 0;
  const nextStart = index < sorted.length - 1 ? sorted[index + 1].start : state.duration;
  if (field === "start") segment.start = clamp(parsed, previousEnd, segment.end - 0.1);
  else segment.end = clamp(parsed, segment.start + 0.1, nextStart);
  normalizeSegments();
  recordDraftChange(before);
  renderSegments();
  renderTimelines();
  queueSaveDraft();
}

function pendingReview(segment) {
  return Boolean(segment.review?.flags.length && !segment.review.confirmed);
}

function nextPendingReview() {
  const segments = sortedSegments();
  const from = segments.findIndex((item) => item.id === state.selectedSegmentId) + 1;
  const next = [...segments.slice(from), ...segments.slice(0, from)].find(pendingReview);
  if (!next || state.busy) return;
  jumpToPlaybackSegment(next);
  const row = $("segmentRows").querySelector(".segment-row.active");
  row?.scrollIntoView({ block: "center" });
}

function renderTimelines() {
  if (studio.page !== "review") return;
  drawWaveform($("overviewCanvas"), 0, state.duration, true);
  drawWaveform($("detailCanvas"), state.detailStart, state.detailDuration || state.duration, false);
  renderSegmentLayer();
  updatePlayhead();
  updateZoomControls();
}

function drawWaveform(canvas, windowStart, windowDuration, overview) {
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  const width = Math.max(1, Math.round(rect.width * ratio));
  const height = Math.max(1, Math.round(rect.height * ratio));
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const ctx = canvas.getContext("2d");
  // The panel behind the canvas supplies the background, including live skin changes.
  ctx.clearRect(0, 0, width, height);
  const palette = getComputedStyle(canvas);
  if (!state.duration) return;
  const center = height / 2;
  const peaks = state.waveform;
  ctx.fillStyle = palette.getPropertyValue("--wave");
  for (let x = 0; x < width; x += Math.max(1, ratio)) {
    const time = windowStart + (x / width) * windowDuration;
    const peakIndex = Math.floor((time / state.duration) * peaks.length);
    const peak = peaks[peakIndex] || 0;
    const bar = Math.max(1, Math.sqrt(peak) * height * 0.46);
    ctx.fillRect(x, center - bar, Math.max(1, ratio), bar * 2);
  }
  ctx.strokeStyle = palette.getPropertyValue("--line");
  ctx.lineWidth = ratio;
  ctx.beginPath();
  ctx.moveTo(0, center);
  ctx.lineTo(width, center);
  ctx.stroke();
  if (state.selected?.parts && windowDuration) {
    ctx.save();
    ctx.strokeStyle = palette.getPropertyValue("--soft");
    ctx.setLineDash([3 * ratio, 3 * ratio]);
    for (const part of state.selected.parts) {
      if (part.start <= windowStart || part.start >= windowStart + windowDuration) continue;
      const x = width * (part.start - windowStart) / windowDuration;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, height);
      ctx.stroke();
    }
    ctx.restore();
  }
  if (overview) {
    ctx.fillStyle = palette.getPropertyValue("--wash");
    for (const segment of state.segments) {
      ctx.fillRect((segment.start / state.duration) * width, 0, ((segment.end - segment.start) / state.duration) * width, height);
    }
    ctx.strokeStyle = palette.getPropertyValue("--head");
    ctx.strokeRect((state.detailStart / state.duration) * width, 0, (state.detailDuration / state.duration) * width, height);
  }
}

function renderSegmentLayer() {
  if (!state.duration || !state.detailDuration) {
    $("segmentLayer").innerHTML = "";
    return;
  }
  const visibleEnd = state.detailStart + state.detailDuration;
  $("segmentLayer").innerHTML = sortedSegments().filter((segment) => segment.end > state.detailStart && segment.start < visibleEnd).map((segment, index) => {
    const left = ((Math.max(segment.start, state.detailStart) - state.detailStart) / state.detailDuration) * 100;
    const right = ((Math.min(segment.end, visibleEnd) - state.detailStart) / state.detailDuration) * 100;
    const sequence = segment.sequence || defaultSequence(index);
    const label = segment.name || segment.sourceName || segment.label || "";
    return `
      <div class="segment-block ${pendingReview(segment) ? "pending" : ""} ${state.selectedSegmentId === segment.id ? "active" : ""}" data-id="${escapeHtml(segment.id)}" style="left:${left}%;width:${Math.max(0.25, right - left)}%">
        <button class="segment-handle left" data-drag="start" type="button" aria-label="拖动开始时间" ${segment.start < state.detailStart ? "hidden" : ""}></button>
        <span class="segment-block-label" data-drag="move" title="${label ? escapeHtml(label) + " · " : ""}拖动标题移动选段">${escapeHtml(sequence)}${label ? `<span> · ${escapeHtml(label)}</span>` : ""}</span>
        <button class="segment-handle right" data-drag="end" type="button" aria-label="拖动结束时间" ${segment.end > visibleEnd ? "hidden" : ""}></button>
      </div>
    `;
  }).join("");
}

function beginDrag(event) {
  if (event.button !== 0 || !event.isPrimary || state.scrub || state.drag || editLocked()) return;
  const grip = event.target.closest("[data-drag]");
  if (!grip) return;
  const id = grip.closest(".segment-block").dataset.id;
  const mode = grip.dataset.drag;
  const segment = state.segments.find((item) => item.id === id);
  if (!segment) return;
  selectSegment(id);
  state.drag = {
    id,
    mode,
    pointerId: event.pointerId,
    moved: false,
    x: event.clientX,
    start: segment.start,
    end: segment.end,
    before: captureDraftSnapshot(),
  };
  document.documentElement.dataset.segmentDrag = mode;
  window.addEventListener("pointermove", dragSegment);
  for (const type of ["pointerup","pointercancel","blur"]) window.addEventListener(type,endDrag);
}

function dragSegment(event) {
  if (state.drag?.pointerId !== event.pointerId) return;
  const dx = event.clientX - state.drag.x;
  if (!state.drag.moved && Math.abs(dx) < (state.drag.mode === "move" ? 4 : 1)) return;
  state.drag.moved = true;
  const segment = state.segments.find((item) => item.id === state.drag.id);
  if (!segment) return;
  const rect = $("detailWrap").getBoundingClientRect();
  const delta = (dx / rect.width) * state.detailDuration;
  const sorted = sortedSegments();
  const index = sorted.findIndex((item) => item.id === segment.id);
  const previousEnd = index > 0 ? sorted[index - 1].end : 0;
  const nextStart = index < sorted.length - 1 ? sorted[index + 1].start : state.duration;
  if (state.drag.mode === "move") {
    const length = state.drag.end - state.drag.start;
    segment.start = clamp(state.drag.start + delta, previousEnd, nextStart - length);
    segment.end = segment.start + length;
  } else if (state.drag.mode === "start") {
    segment.start = clamp(state.drag.start + delta, previousEnd, segment.end - 0.1);
  } else {
    segment.end = clamp(state.drag.end + delta, segment.start + 0.1, nextStart);
  }
  renderInspector();
  renderSegmentLayer();
  drawWaveform($("overviewCanvas"), 0, state.duration, true);
}

function endDrag(event) {
  if (!state.drag || (event.type !== "blur" && event.pointerId !== state.drag.pointerId)) return;
  const { before, moved } = state.drag;
  state.drag = null;
  delete document.documentElement.dataset.segmentDrag;
  window.removeEventListener("pointermove", dragSegment);
  for (const type of ["pointerup","pointercancel","blur"]) window.removeEventListener(type,endDrag);
  if (!moved) return;
  normalizeSegments();
  const changed = recordDraftChange(before);
  renderSegments();
  renderTimelines();
  if (changed) queueSaveDraft();
}

function clamp(value, minimum, maximum) {
  if (maximum < minimum) return minimum;
  return Math.max(minimum, Math.min(maximum, value));
}

function centerDetailAt(time) {
  if (!state.detailDuration) return;
  state.detailStart = clamp(time - state.detailDuration / 2, 0, Math.max(0, state.duration - state.detailDuration));
  $("panRange").value = state.detailStart;
  updateZoomControls();
  renderTimelines();
}

function playbackSegments() {
  return sortedSegments().filter((segment) => (
    Number.isFinite(Number(segment.start))
    && Number.isFinite(Number(segment.end))
    && Number(segment.end) - Number(segment.start) >= 0.1
  ));
}

function playbackSegmentAt(time, tolerance = 0.02) {
  return playbackSegments().find((segment) => time >= segment.start - tolerance && time <= segment.end + tolerance) || null;
}

function playbackSegmentIndex(id, segments = playbackSegments()) {
  return segments.findIndex((segment) => segment.id === id);
}

function hasPlayableSegments() {
  const player = $("mediaPlayer");
  return Boolean(state.selected && state.duration && player.src && playbackSegments().length);
}

function updateMediaSession() {
  if (isGuideSample || !("mediaSession" in navigator)) return;
  try {
    navigator.mediaSession.metadata = state.selected
      ? new MediaMetadata({title:state.selected.name || appName, artist:appName,
          artwork:[{src:"/assets/chunchong.png",type:"image/png"}]})
      : null;
    const enabled = hasPlayableSegments();
    navigator.mediaSession.setActionHandler("previoustrack", enabled ? goToPreviousSegment : null);
    navigator.mediaSession.setActionHandler("nexttrack", enabled ? goToNextSegment : null);
  } catch {
    // Some browsers expose Media Session partially; page controls still work.
  }
}

function updatePlaybackControls() {
  const enabled = hasPlayableSegments();
  $("previousSegmentButton").disabled = !enabled;
  $("nextSegmentButton").disabled = !enabled;
  $("skipTalkToggle").disabled = !enabled;
  if (!enabled) {
    state.skipTalk = false;
    state.playbackSegmentId = null;
    $("skipTalkToggle").checked = false;
  } else {
    $("skipTalkToggle").checked = state.skipTalk;
  }
  updateMediaSession();
}

function jumpToPlaybackSegment(segment) {
  if (!segment || !state.duration) return false;
  const player = $("mediaPlayer");
  const wasPlaying = !player.paused && !player.ended;
  const target = clamp(segment.start, 0, state.duration);
  seekMedia(target, false);
  state.playbackSegmentId = segment.id;
  selectSegment(segment.id);
  centerDetailAt(target);
  updatePlayhead();
  if (wasPlaying) player.play().catch((error) => showResult(`无法播放预览：${error.message}`, true));
  return true;
}

function nextPlaybackSegmentFrom(time) {
  const segments = playbackSegments();
  const current = playbackSegmentAt(time);
  if (current) return segments[playbackSegmentIndex(current.id, segments) + 1] || null;
  return segments.find((segment) => segment.start > time + 0.05) || null;
}

function previousPlaybackSegmentFrom(time) {
  const segments = playbackSegments();
  const current = playbackSegmentAt(time);
  if (current) {
    if (time - current.start > 2) return current;
    return segments[playbackSegmentIndex(current.id, segments) - 1] || current;
  }
  const previous = [...segments].reverse().find((segment) => segment.start < time - 0.05);
  return previous || segments[0] || null;
}

function goToNextSegment() {
  if (!hasPlayableSegments()) return;
  const target = nextPlaybackSegmentFrom(playbackTime());
  if (!jumpToPlaybackSegment(target)) showResult("已经是最后一个选段。");
}

function goToPreviousSegment() {
  if (!hasPlayableSegments()) return;
  const target = previousPlaybackSegmentFrom(playbackTime());
  if (!jumpToPlaybackSegment(target)) showResult("已经是第一个选段。");
}

function handleSkipTalk(current) {
  if (!state.skipTalk || !hasPlayableSegments()) return false;
  const currentSegment = playbackSegmentAt(current);
  if (currentSegment) {
    state.playbackSegmentId = currentSegment.id;
    return false;
  }
  if (!state.playbackSegmentId) return false;
  const segments = playbackSegments();
  const index = playbackSegmentIndex(state.playbackSegmentId, segments);
  const previous = segments[index];
  if (!previous || current < previous.end - 0.05) return false;
  const next = segments[index + 1];
  if (!next) {
    state.playbackSegmentId = null;
    return false;
  }
  return jumpToPlaybackSegment(next);
}

function updatePlayhead() {
  const player = $("mediaPlayer");
  const current = state.scrub?.time ?? playbackTime();
  // Playback follows the recording across pages; only the timeline needs a visible editor.
  if (!state.scrub && !(state.selected?.parts && player.ended) && handleSkipTalk(current)) return;
  if (studio.page !== "review") return;
  if (state.selected?.parts) $("sessionSeek").value = current;
  $("timeReadout").textContent = `${formatTime(current)} / ${formatTime(state.duration || player.duration)}`;
  if (!state.detailDuration) return;
  const percent = ((current - state.detailStart) / state.detailDuration) * 100;
  $("detailPlayhead").style.left = `${percent}%`;
  $("detailPlayhead").hidden = percent < 0 || percent > 100;
  if ($("mediaPlayer").closest(".audio")) {
    const audio = $("audioWave");
    drawWaveform(audio, 0, state.duration, false);
    const audioContext = audio.getContext("2d");
    audioContext.fillStyle = getComputedStyle(audio).getPropertyValue("--head");
    audioContext.fillRect(current / state.duration * audio.width, 0, 2, audio.height);
  }
  drawWaveform($("overviewCanvas"), 0, state.duration, true);
  const canvas = $("overviewCanvas");
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = getComputedStyle(canvas).getPropertyValue("--head");
  ctx.fillRect((current / state.duration) * canvas.width, 0, 2, canvas.height);
}

function seekOverview(event) {
  if (!state.duration) return;
  const rect = event.currentTarget.getBoundingClientRect();
  const ratio = clamp((event.clientX - rect.left) / rect.width, 0, 1);
  const time = ratio * state.duration;
  state.playbackSegmentId = null;
  seekMedia(time);
  centerDetailAt(time);
  updatePlayhead();
}

function scrubTime(scrub, x) {
  return scrub.start + clamp((x - scrub.left) / scrub.width, 0, 1) * scrub.duration;
}

function beginScrub(event) {
  if (!event.isPrimary || event.button !== 0 || state.drag || state.scrub ||
      !state.selected || !state.detailDuration || !$("mediaPlayer").hasAttribute("src")) return;
  const canvas = event.currentTarget;
  const { left, width } = canvas.getBoundingClientRect();
  // Keep the original time scale and gesture even when crossing a handle or the overview.
  canvas.setPointerCapture(event.pointerId);
  const scrub = state.scrub = {
    pointerId: event.pointerId, fileId: state.selected.id, left, width,
    start: state.detailStart, duration: state.detailDuration, lastSeek: performance.now(),
  };
  scrub.time = scrubTime(scrub, event.clientX);
  const clip = playbackSegmentAt(scrub.time, 0);
  if (clip && clip.id !== state.selectedSegmentId && !editLocked()) selectSegment(clip.id);
  state.playbackSegmentId = null;
  seekMedia(scrub.time);
  scrub.sent = scrub.time;
  updatePlayhead();
}

function moveScrub(event) {
  const scrub = state.scrub;
  if (!scrub || event.pointerId !== scrub.pointerId || scrub.fileId !== state.selected?.id) return;
  scrub.time = scrubTime(scrub, event.clientX);
  if (scrub.frame) return;
  scrub.frame = requestAnimationFrame(() => {
    scrub.frame = null;
    if (scrub !== state.scrub || scrub.fileId !== state.selected?.id) return;
    // Draw every frame, but let the decoder finish a seek before asking for another.
    const now = performance.now();
    if (now - scrub.lastSeek >= 80 && !$("mediaPlayer").seeking && scrub.time !== scrub.sent) {
      seekMedia(scrub.time);
      scrub.sent = scrub.time;
      scrub.lastSeek = now;
    }
    updatePlayhead();
  });
}

function endScrub(event) {
  const scrub = state.scrub;
  if (!scrub || (event.type !== "blur" && event.pointerId !== scrub.pointerId)) return;
  state.scrub = null;
  if (scrub.frame) cancelAnimationFrame(scrub.frame);
  if (scrub.fileId !== state.selected?.id || studio.page !== "review") return;
  state.playbackSegmentId = null;
  if (event.type === "pointerup") {
    const time = scrubTime(scrub, event.clientX);
    if (time !== scrub.sent) seekMedia(time);
  }
  updatePlayhead();
}

function isEditableTarget(target) {
  return [target, document.activeElement].some((element) => (
    element instanceof HTMLElement
    && (element.matches("input, textarea, select") || element.isContentEditable)
  ));
}

function handlePreviewKeydown(event) {
  if (studio.page !== "review" || document.querySelector("dialog[open]") || event.defaultPrevented || event.altKey || event.metaKey) return;
  const editable = isEditableTarget(event.target);
  if (!editable && event.ctrlKey) {
    const key = event.key.toLowerCase();
    if (key === "z" && event.shiftKey) {
      event.preventDefault();
      redoDraft();
      return;
    }
    if (key === "z") {
      event.preventDefault();
      undoDraft();
      return;
    }
    if (key === "y") {
      event.preventDefault();
      redoDraft();
      return;
    }
  }
  if (event.ctrlKey || editable) return;
  const player = $("mediaPlayer");
  if (!state.selected || !state.duration || !player.src) return;
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    const direction = event.key === "ArrowLeft" ? -1 : 1;
    const step = Number(state.settings["webui-seek-step"]) || 0.2;
    state.playbackSegmentId = null;
    seekMedia(playbackTime() + direction * step);
    updatePlayhead();
  } else if (event.code === "Space") {
    event.preventDefault();
    if (player.paused) player.play().catch((error) => showResult(`无法播放预览：${error.message}`, true));
    else player.pause();
  }
}

function bindEvents() {
  $("refreshFiles").addEventListener("click", guarded(async () => {
    await refreshFiles();
    await loadJobs();
  }));
  $("selectAllFiles").addEventListener("change", () => {
    const ids = visibleFiles().map((file) => file.id);
    if ($("selectAllFiles").checked) {
      ids.forEach((id) => state.checkedFileIds.add(id));
    } else {
      ids.forEach((id) => state.checkedFileIds.delete(id));
    }
    renderFiles();
  });
  $("analyzeButton").addEventListener("click", () => startAnalyze());
  $("reviewNext").addEventListener("click", nextPendingReview);
  $("batchAnalyzeButton").addEventListener("click", startBatchAnalyze);
  $("previewButton").addEventListener("click", startPreviewCurrent);
  $("exportDraftButton").addEventListener("click", exportPortableDraft);
  $("importDraftButton").addEventListener("click", () => $("draftFileInput").click());
  $("draftFileInput").addEventListener("change", async () => {
    const [file] = $("draftFileInput").files || [];
    try {
      await importPortableDraftFile(file);
    } finally {
      $("draftFileInput").value = "";
    }
  });
  $("previousSegmentButton").addEventListener("click", goToPreviousSegment);
  $("nextSegmentButton").addEventListener("click", goToNextSegment);
  $("skipTalkToggle").addEventListener("change", () => {
    state.skipTalk = $("skipTalkToggle").checked;
    state.playbackSegmentId = playbackSegmentAt(playbackTime())?.id || null;
  });
  $("cutButton").addEventListener("click", startCut);
  document.querySelectorAll(".export-format").forEach((input) => {
    input.addEventListener("change", updateExportButtons);
  });
  document.querySelectorAll(".filename-field").forEach((input) => {
    input.addEventListener("change", () => {
      saveFilenameFieldSelection();
      updateExportButtons();
    });
  });
  $("renumberSegmentsButton").addEventListener("click", renumberSegments);
  $("addSegmentButton").addEventListener("click", addSegment);
  $("undoButton").addEventListener("click", undoDraft);
  $("redoButton").addEventListener("click", redoDraft);
  $("setInPointButton").addEventListener("click", () => setSelectedBoundary("start"));
  $("setOutPointButton").addEventListener("click", () => setSelectedBoundary("end"));
  $("zoomRange").addEventListener("input", () => setZoomValue($("zoomRange").value));
  $("zoomOutButton").addEventListener("click", () => setZoomValue((Number($("zoomRange").value) || 1) - 1));
  $("zoomInButton").addEventListener("click", () => setZoomValue((Number($("zoomRange").value) || 1) + 1));
  document.querySelectorAll(".zoom-preset").forEach((button) => {
    button.addEventListener("click", () => {
      if (button.dataset.duration === "full") setDetailWindowDuration(state.duration);
      else setDetailWindowDuration(Number(button.dataset.duration));
    });
  });
  $("panRange").addEventListener("input", () => {
    state.detailStart = Number($("panRange").value);
    updateZoomControls();
    renderTimelines();
  });
  $("audioWave").addEventListener("click", seekOverview);
  $("overviewCanvas").addEventListener("click", seekOverview);
  $("segmentLayer").addEventListener("pointerdown", beginDrag);
  $("detailCanvas").addEventListener("pointerdown", beginScrub);
  $("detailCanvas").addEventListener("pointermove", moveScrub);
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    $("detailCanvas").addEventListener(type, endScrub);
  }
  window.addEventListener("blur", endScrub);
  $("mediaPlayer").addEventListener("timeupdate", updatePlayhead);
  $("mediaPlayer").addEventListener("seeking", () => {
    state.playbackSegmentId = null;
  });
  $("mediaPlayer").addEventListener("loadedmetadata", () => {
    if (state.selected?.parts && !state.detailDuration) {
      resetDetailWindow();
      renderTimelines();
    }
    if (!state.duration && Number.isFinite($("mediaPlayer").duration)) {
      state.duration = $("mediaPlayer").duration;
      resetDetailWindow();
      renderTimelines();
      setBusy(state.busy);
    }
    $("emptyPlayer").hidden = true;
    updatePlaybackControls();
  });
  document.addEventListener("keydown", handlePreviewKeydown);
  window.addEventListener("resize", renderTimelines);
}

async function init() {
  bindStudio();
  bindEvents();
  loadFilenameFieldSelection();
  updateExportButtons();
  updateZoomControls();
  try {
    await loadConfig();
    await Promise.all([refreshFiles(), loadJobs()]);
  } catch (error) {
    showResult(error.message, true);
  }
}

const isGuideSample = window !== window.top && location.hash === "#guide-example";
if (!isGuideSample) {
  init();
  bindGuide();
}
