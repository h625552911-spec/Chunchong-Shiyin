// SPDX-License-Identifier: MPL-2.0
// Workspace views, source filtering and job history. Editor state lives in app.js.
const studio = {
  page: "library", source: "", pending: false, table: false, notes: [],
  revision: "", dirty: false, change: 0, positions: new Map(),
  scope: null, planned: "", planToken: 0, failedSave: false,
};
const all = (query) => [...document.querySelectorAll(query)];
const post = (path, body = {}) => api(path, { method: "POST", body: JSON.stringify(body) });
const report = (error) => showResult(error.message, true);
const guarded = (fn) => async (...args) => {
  try { return await fn(...args); } catch (error) { report(error); }
};

function showResult(message, error = false) {
  clearTimeout(studio.toastTimer);
  const toast = $("resultPanel");
  toast.hidden = !message;
  toast.textContent = message || "";
  toast.classList.toggle("error", error);
  if (!error) studio.toastTimer = setTimeout(() => { toast.hidden = true; }, 4800);
}

function pageView(name) {
  if (studio.page === "export" && name !== "export") resetRisk();
  studio.page = name;
  profileTheme();
  for (const el of all(".page")) el.hidden = el.id !== name;
  for (const tab of all("[data-page]")) {
    if (tab.dataset.page === name) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  if (name === "review") requestAnimationFrame(() => {
    if (studio.page !== "review") return;
    const time = playbackTime();
    if (!$("mediaPlayer").paused && state.detailDuration &&
        (time < state.detailStart || time > state.detailStart + state.detailDuration)) {
      centerDetailAt(time);
    } else {
      renderTimelines();
    }
  });
  if (name === "library") renderFiles();
  if (name === "settings") renderSettings();
}

async function navigate(name) {
  if (state.busy || studio.loading || studio.page === name) return;
  if (studio.settingsDirty && !confirm("放弃尚未应用的设置？")) return;
  await saveDraftNow();
  studio.settingsDirty = false;
  showResult("");
  if (name === "export") return openExport();
  pageView(name);
  if (name === "library") { await refreshFiles(); await loadJobs(); }
  if (name === "review") {
    await refreshNotes();
    if (state.selected?.hasDraft && !$("mediaPlayer").hasAttribute("src") && !editLocked()) await ensurePreparedMedia();
  }
}

function sourceName(source) {
  if (!source) return "全部素材";
  return source.sourceType === "input" ? "默认 input" : source.path.split(/[\\/]/).at(-1);
}

function renderSources() {
  if (!state.sources.some(s => s.id === studio.source)) studio.source = "";
  $("folderTitle").textContent = sourceName(state.sources.find(s => s.id === studio.source));
  renderProfiles();
  const sources = state.sources;
  $("sourceTree").hidden = !sources.length;
  $("sourceList").innerHTML = sources.map(s => {
    const title = escapeHtml(s.id ? sourceName(s) : "全部素材");
    const path = escapeHtml(s.path || "");
    return `<div class="source-item ${studio.source === s.id ? 'active' : ''}">
      <button class="flat source" data-source="${s.id}" title="${path || title}">
        ${icon(!s.id ? "Library" : s.type === "file" ? "Files" : "Folder")}
        <span>${title}</span>${s.status === "ok" ? `<small>${s.mediaCount}</small>` : '<small class="warn">离线</small>'}
      </button>
      ${s.removable === false ? "" : `<button title="移除来源" class="flat remove-source" data-remove="${s.id}">${icon("X")}</button>`}
    </div>`;
  }).join("");
}

function fileJobStatus(id) {
  const jobs = Object.values(state.jobs).filter(job => jobFileIds(job).includes(id))
    .sort((a,b) => (b.updated || Infinity) - (a.updated || Infinity));
  for (const job of jobs) {
    const item = job.items?.find(row => row.fileId === id);
    if (item) return item.status === "failed" ? "失败" : "";
    if (jobIsActive(job)) return job.kind === "finish" ? "处理中" : job.kind === "preview" ? "预览中" : job.kind.startsWith("analyze") ?
      (job.currentFileId && job.currentFileId !== id ? "排队中" : "分段中") : "导出中";
    if (["failed","interrupted"].includes(job.status)) return "失败";
    if (job.kind.startsWith("analyze")) return "";
  }
  return "";
}

function visibleFiles() {
  const q = $("search").value.trim().toLocaleLowerCase();
  const status = $("statusFilter").value;
  const sort = $("sortOrder").value;
  return state.files.filter(f => (!profiles.filter || f.profileId === profiles.filter) &&
    (!studio.source || (f.sourceIds || [f.sourceId]).includes(studio.source)) &&
    (!q || (f.name + " " + f.displayPath + " " + (profileOf(f)?.name || "")).toLocaleLowerCase().includes(q)) &&
    (!status || ({unreviewed: !f.reviewed, reviewed: f.reviewed, new: !f.hasDraft, draft: f.hasDraft,
      virtual: !!f.parts, pending: !f.reviewed && f.pending, failed: f.draftError || fileJobStatus(f.id) === "失败"})[status]))
    .sort((a,b) => sort === "name" ? a.name.localeCompare(b.name, "zh-CN", {numeric: true}) :
      sort === "latest" ? b.modified - a.modified : a.modified - b.modified);
}

function updateSelectAllControl() {
  const files = (studio.visible || []).filter(f => !fileHasActiveJob(f.id, ["finish"]));
  const selected = files.filter(f => state.checkedFileIds.has(f.id));
  const total = selected.length;
  $("selectAllFiles").disabled = !files.length || state.busy;
  $("selectAllFiles").checked = total > 0 && total === files.length;
  $("selectAllFiles").indeterminate = total > 0 && total < files.length;
  $("batch").hidden = total === 0;
  $("joinFiles").hidden = total < 2 || selected.some(f => f.parts);
  $("joinFiles").disabled = $("manageJoins").disabled = state.busy;
  $("manageJoins").querySelector("span").textContent = studio.joins?.length ? `虚拟整场 · ${studio.joins.length}` : "虚拟合并";
  if (!total) $("overwriteDrafts").checked = false;
  const old = selected.filter(f => f.hasDraft).length;
  $("batchSummary").textContent = `已选 ${total} 份` + (old ? ` · ${$("overwriteDrafts").checked ? "将替换" : "将跳过"} ${old} 份草稿` : "");
}

function renderFiles() {
  const files = studio.visible = visibleFiles();
  const firstRun = !state.files.length && !state.sources.length && !profiles.rows.length && !studio.joins?.length;
  $("library").classList.toggle("first-run",firstRun);
  $("firstRecording").hidden = !firstRun;
  const allowed = new Set(files.filter(f => !fileHasActiveJob(f.id, ["finish"])).map(file => file.id));
  for (const key of state.checkedFileIds) if (!allowed.has(key)) state.checkedFileIds.delete(key);
  $("libraryCount").textContent = files.length;
  $("resumeLast").hidden = !files.some(f => f.id === studio.last);
  updateActionButtons();
  if (firstRun) {
    $("fileList").replaceChildren();
    return;
  }
  $("fileList").innerHTML = files.map(f => {
    const status = f.draftError ? "草稿异常" : fileJobStatus(f.id);
    const label = status || (f.pending ? `${f.pending} 待核对` : f.hasDraft ? `草稿 · ${f.segmentCount} 段` : f.hasPreview ? "有预览" : "未分段");
    const selected = state.checkedFileIds.has(f.id);
    const audio = /\.(mp3|wav|flac|ogg|m4a|aac|opus)$/i.test(f.name);
    return `<div class="file-grid file-row ${selected ? 'checked' : ''}" data-id="${f.id}" ${fileHasActiveJob(f.id, ["finish"]) ? "inert" : ""}>
      <input type="checkbox" class="batch-check" aria-label="选择 ${escapeHtml(f.name)}" ${selected ? "checked" : ""}>
      <button class="flat file-open" title="${escapeHtml(f.displayPath)}">
        <span class="media-icon ${f.parts ? "virtual" : audio ? "sound" : ""}">${icon(f.parts ? "Files" : audio ? "Music2" : "Film")}</span>
        <span class="file-title"><b>${escapeHtml(f.name)}</b><span>${profileOf(f) ? `<strong style="color:${profileInk(profileOf(f))}">${escapeHtml(profileOf(f).name)} · </strong>` : ""}${escapeHtml(f.parts ? f.displayPath + " · " + formatTime(f.duration) : f.displayPath.replace(/[^\\/]+$/, "") || "input")}</span></span>
      </button>
      <span class="file-size">${formatBytes(f.size)}</span>
      <span class="file-date">${new Date(f.modified*1000).toLocaleDateString("zh-CN")}</span>
      <span class="status ${status ? status === "失败" || f.draftError ? "bad" : "live" : f.pending ? "warn" : f.hasDraft ? "good" : ""}">${label}</span>
      <button class="flat finish-row ${f.reviewed ? "done" : ""}" aria-haspopup="dialog"
        title="${f.reviewed ? "已审阅 · 管理原片或恢复待审阅" : "完成审阅"}" ${fileHasActiveJob(f.id, ["finish"]) ? "disabled" : ""}>
        ${icon("Check")}<span>${f.reviewed ? "已审阅" : "完成审阅"}</span></button></div>`;
  }).join("") || `<div class="empty">${icon(state.files.length ? "Search" : "Inbox")}<strong>${state.files.length ? "没有符合条件的录播" : "素材库为空"}</strong>
    <button id="emptyAction">${state.files.length ? "显示全部素材" : "选择录播文件"}</button></div>`;
}

async function addSources(method) {
  if (state.busy) return;
  if (method === "paste") $("paste").close();
  setBusy(true);
  try {
    const result = method === "paste" ? await post("/api/sources", {paths: $("externalPaths").value}) :
      await post("/api/sources/browse-" + method);
    if (result.cancelled) return;
    const known = new Set(state.files.map(f => f.id));
    const count = result.files.filter(f => !known.has(f.id)).length;
    if (!result.errors?.length) $("externalPaths").value = "";
    resetFilters();
    applyFilesPayload(result);
    const errors = result.errors || [];
    const missing = result.sources.filter(s => s.status !== "ok" && result.added?.includes(s.path)).length;
    showResult(`新增 ${result.added?.length || 0} 个来源 · ${count} 份素材 · 重复 ${result.skipped?.length || 0} · 离线 ${missing}` +
      (errors.length ? " · " + errors.join("；") : ""), !!(errors.length || missing));
  } finally { setBusy(false); }
}

function resetFilters(status = "unreviewed") {
  profiles.filter = "";
  studio.source = $("search").value = "";
  $("statusFilter").value = status;
  state.checkedFileIds.clear();
}

async function sourceAction(event) {
  const button = event.target.closest("button");
  if (!button || state.busy) return;
  if (button.dataset.remove) {
    const source = state.sources.find(s => s.id === button.dataset.remove);
    if (!source || !confirm(`从素材库移除此来源？\n${source.path}\n\n原片和草稿留在磁盘上。`)) return;
    await saveDraftNow();
    await api("/api/sources/" + encodeURIComponent(source.id), {method:"DELETE"});
    await refreshFiles();
    showResult("已移除来源，磁盘文件保留。");
  } else {
    resetFilters();
    studio.source = button.dataset.source;
    renderSources();
    renderFiles();
  }
}

function renderJobPanel() {
  const jobs = Object.values(state.jobs).sort((a,b) => (b.updated || Infinity) - (a.updated || Infinity));
  const current = jobs.find(jobIsActive);
  $("openJobs").classList.toggle("working",!!current);
  const failures = job => (job?.items || []).filter(i => i.status === "failed").length;
  const failed = failures(jobs[0]);
  const lastStatus = {failed:"任务失败", interrupted:"任务中断"};
  $("jobTitle").textContent = current ? `${current.kind === "finish" ? "原片" : current.kind.startsWith("cut") ? "导出" : current.kind === "preview" ? "预览" : "分段"} ${current.progress}%` :
    failed ? `${failed} 项失败` : lastStatus[jobs[0]?.status] || "任务";
  $("jobProgress").style.width = current ? current.progress + "%" : "0";
  $("openJobs").title = current?.message || "任务记录";
  if (!$("jobPanel").open) return;
  $("jobMessage").innerHTML = jobs.map(job => {
    const items = job.items || [];
    const retry = job.kind.startsWith("analyze") && !jobIsActive(job) && (job.status !== "completed" || failures(job));
    const tags = {completed:"完成", skipped:"跳过", failed:"失败", interrupted:"中断"};
    return `<article><b>${escapeHtml(job.title || job.kind)}</b>
      <p>${escapeHtml(job.message)} · ${Math.round(job.progress)}%</p>
      ${items.map(i => `<p class="${i.error ? 'bad' : ''}">${tags[i.status]} · ${escapeHtml(i.name)} ${escapeHtml(i.error || "")}</p>`).join("")}
      ${retry ? `<button data-resume="${job.id}" ${analysisJobRunning()?"disabled":""}>继续未完成项</button>` : ""}
      ${job.kind.startsWith("cut") && job.status === "completed" ? `<button data-open="${job.id}">打开导出目录</button>` : ""}
      ${job.kind === "finish" && job.status === "completed" && job.recycled ? `<button data-open="${job.id}">打开回收目录</button>` : ""}
      </article>`;
  }).join("") || '<p>暂无任务</p>';
}

function editLocked() {
  return state.busy || studio.loading || !state.selected || Object.values(state.jobs).some(job =>
    jobIsActive(job) && job.kind.startsWith("analyze") && jobFileIds(job).includes(state.selected.id) &&
    !job.items?.some(i => i.fileId === state.selected.id) && (!state.selected.hasDraft || job.overwriteDrafts || job.kind === "analyze"));
}

function updateStudioControls() {
  const locked = editLocked();
  const selected = !!selectedSegment();
  for (const button of all("[data-page]")) {
    button.disabled = state.busy || !!studio.loading ||
      (button.dataset.page === "review" && !state.selected) ||
      (button.dataset.page === "export" && (locked || !state.segments.length));
  }
  for (const key of ["browseFiles","pasteButton","refreshFiles","saveSettings","applySettings","resetSettings"]) $(key).disabled = state.busy;
  $("openExport").disabled = locked || !state.segments.length;
  $("finishReview").disabled = locked || fileHasActiveJob(state.selected?.id, ["finish"]);
  $("finishReview").querySelector("span").textContent = state.selected?.reviewed ? "已审阅" : "完成审阅";
  $("analysisPreset").hidden = !state.draftSettings;
  $("analysisPreset").disabled = !!locked;
  $("analyzeButton").disabled ||= !!studio.loading;
  $("analyzeText").textContent = state.selected?.hasDraft ? "重新分段" : "智能分段";
  $("addSegmentButton").disabled = locked || !state.duration;
  $("fitSegment").disabled = !selected;
  $("segmentLayer").inert = locked;
  $("inspector").inert = locked || !selected;
  $("tableMode").disabled = locked || !state.segments.length;
  $("localReview").disabled = locked || !studio.revision;
  $("insightRows").inert = !!locked;
  $("renumberSegmentsButton").disabled = locked || !state.segments.length;
  for (const input of all(".segment-row input, .export-one")) input.disabled = locked;
  const preparing = state.selected && fileHasActiveJob(state.selected.id, ["preview"]);
  $("previewButton").hidden = !!$("mediaPlayer").getAttribute("src") && !$("mediaPlayer").error && $("mediaStatus").hidden;
  if (!$("emptyPlayer").hidden) $("emptyPlayer").textContent = preparing ? "正在准备预览…" : "尚未准备预览";
  $("saveState").disabled = !studio.failedSave || locked;
  $("saveState").classList.toggle("bad", studio.failedSave);
  $("saveState").textContent = studio.failedSave ? (studio.conflict ? "冲突 · 重新加载" : "未保存 · 重试") : studio.dirty ? "保存中…" :
    locked && state.selected && !state.busy ? "分段中" : state.selected?.hasDraft ? "已保存" : "无草稿";
}

function updateReviewControls() {
  const count = state.segments.filter(pendingReview).length;
  $("segmentCount").textContent = `全部 ${state.segments.length}`;
  $("pendingOnly").textContent = `待核对 ${count}`;
  $("segmentCount").setAttribute("aria-pressed", String(!studio.pending && !insights.open));
  $("pendingOnly").setAttribute("aria-pressed", String(studio.pending));
  $("tableMode").setAttribute("aria-pressed", String(studio.table));
  $("tableMode").lastElementChild.textContent = studio.table ? "完成改名" : "批量改名";
  $("tableMode").title = studio.table ? "返回选段列表" : "批量修改序号、歌名和源文件名";
  $("reviewNext").disabled = state.busy || !count || insights.open;
}

async function refreshNotes() {
  const key = state.selected?.id;
  if (!key || studio.dirty || editLocked()) return;
  const result = await api("/api/drafts/" + encodeURIComponent(key));
  if (state.selected?.id !== key || studio.dirty || editLocked() || state.drag || document.activeElement.dataset.field) return;
  studio.notes = result.notes || [];
  if (result.draft && result.draft.revision !== studio.revision) {
    applyDraft(result.draft, {historyMode:"replace"});
    showResult("已加载其他窗口或任务保存的新草稿。");
  } else if (!document.activeElement.closest("#inspector")) renderInspector();
}

function renderSegments() {
  const sorted = sortedSegments();
  if (!selectedSegment()) state.selectedSegmentId = sorted[0]?.id || null;
  const list = studio.pending ? sorted.filter(pendingReview) : sorted;
  renderInsights();
  const total = sorted.reduce((sum,s) => sum + s.end - s.start, 0);
  $("queueInfo").textContent = `${sorted.length} 段 · 合计 ${formatTime(total)} · 已核对 ${sorted.filter(s => s.review?.confirmed).length}`;
  $("segmentRows").innerHTML = list.map(s => {
    const flag = s.review?.flags?.[0];
    const tag = currentTag(s);
    const status = s.review?.confirmed ? "已核对" : flag === "conflict" ? "歌名冲突" : flag ? reviewLabels[flag] : tag ? localTags[tag.tag] : "";
    const id = escapeHtml(s.id);
    const field = (key,max,label) => `<input data-id="${id}" data-field="${key}" aria-label="${label}" placeholder="${label}" maxlength="${max}" value="${escapeHtml(s[key])}">`;
    return `<div class="segment-row ${s.id === state.selectedSegmentId ? 'active' : ''}" data-id="${id}">
      ${studio.table ? `<div class="quick-edit">${field("sequence",32,"序号")}${field("name",120,"歌名")}${field("sourceName",160,"源文件名")}</div>` :
        `<button class="flat jump"><span class="sequence">${escapeHtml(s.sequence)}</span>
          <span class="file-title"><b>${escapeHtml(s.name || "未命名")}</b>
          <span class="time">${formatTime(s.start)} · ${formatTime(s.end - s.start)}</span></span>
          <small class="${pendingReview(s)?"warn":"good"}">${escapeHtml(status || "")}</small></button>`}
      <button class="flat export-one" title="导出本段">${icon("FolderOutput")}</button>
    </div>`;
  }).join("") || `<div class="empty">${icon("ListMusic")}${studio.pending ? "没有待核对选段" : "暂无选段"}</div>`;
  renderInspector();
  updateActionButtons();
}

function renderInspector() {
  const s = selectedSegment();
  for (const input of all("#inspector input")) {
    const field = input.dataset.field;
    input.disabled = !s;
    input.dataset.id = s?.id || "";
    input.defaultValue = input.value = !s ? "" : ["start","end"].includes(field) ? formatTime(s[field], true) : s[field];
  }
  $("audioTitle").textContent = s?.name || state.selected?.name || "";
  $("confirmClip").lastElementChild.textContent = s?.review?.confirmed ? "取消确认" : "确认本段";
  $("fitSegment").disabled = !s;
  $("inspector").inert = editLocked() || !s;
  if (!s) { $("evidence").replaceChildren(); return; }
  const sorted = sortedSegments(), next = sorted[sorted.indexOf(s)+1];
  const note = studio.notes.find(n => n.segmentId === s.id && n.start === s.start && n.end === s.end &&
    (!n.next || (n.next.id === next?.id && n.next.start === next.start && n.next.end === next.end)));
  const labels = {singing:"演唱", instrumental:"伴奏", speech:"杂谈", uncertain:"不确定",mixed:"混合",mergeNext:"建议合并下一段",keepSeparate:"建议分开"};
  const flags = pendingReview(s) ? s.review.flags.map(k => reviewLabels[k]).join(" · ") : "";
  const evidence = (s.review?.matches || []).map(m => {
    const name = escapeHtml([m.title,m.artist].filter(Boolean).join(" - "));
    return `<button class="flat" data-listen="${m.start}" title="试听 ${formatTime(m.start)}">${icon("Headphones")}${formatTime(m.start)}</button><button class="flat" data-adopt="${name}" title="采用此歌名">${name}</button>`;
  });
  const t = currentTag(s);
  const enabled = state.settings["music-recognition-enabled"] && profileOf()?.allowRecognition !== false;
  const hint = s.end - s.start < 6 ? "选段至少需要 6 秒" : "用网易云识别本段，已有歌名不会被替换";
  const lookup = enabled ? `<button class="flat" data-recognize title="${hint}" ${studio.lookup || s.end - s.start < 6 ? "disabled" : ""}>
    ${icon("Music2")}${studio.lookup ? "识歌中…" : "本段识歌"}</button>` : "";
  $("evidence").innerHTML = lookup + (t ? `<strong class="good" title="${tagSummary(t)}">本机 · ${localTags[t.tag]}</strong>` : "") +
    `<span class="warn">${escapeHtml(flags)}</span>` +
    (note ? `<span>Agent · ${escapeHtml(labels[note.verdict])}：${escapeHtml(note.note)}</span>` +
      (note.name ? `<button class="flat" data-adopt="${escapeHtml(note.name)}">采用 ${escapeHtml(note.name)}</button>` : "") : "") + evidence.join("");
}

async function recognizeSelected() {
  const clip = selectedSegment(), file = state.selected;
  if (!clip || !file || studio.lookup || editLocked() || !state.settings["music-recognition-enabled"]
      || profileOf()?.allowRecognition === false) return;
  if (!studio.consent && !allowRecognition("已有歌名不会被覆盖。")) return;
  studio.consent = studio.lookup = true;
  renderInspector();
  try {
    await saveDraftNow();
    const revision = studio.revision;
    if (selectedSegment() !== clip || state.selected?.id !== file.id) return;
    const result = await post("/api/recognize-one", {fileId:file.id, segmentId:clip.id, revision, allowNetwork:true});
    if (selectedSegment() !== clip || state.selected?.id !== file.id || studio.revision !== revision || studio.dirty ||
        editLocked() || state.drag || document.activeElement.dataset.field || studio.page !== "review") {
      showResult("审阅内容已切换，未应用本次识歌结果。");
      return;
    }
    const evidence = result.review;
    if (!evidence.matches.length) {
      showResult(evidence.flags.includes("unavailable") ? "网易云识歌暂不可用，已保留原结果。" : "未匹配到歌名，已保留原结果。");
      return;
    }
    const before = captureDraftSnapshot();
    const retained = (clip.review?.flags || []).filter(f => !["conflict","unmatched","unavailable"].includes(f));
    clip.review = {...clip.review, ...evidence, flags:[...evidence.flags,...retained]};
    const empty = !clip.name.trim();
    if (empty && result.name) clip.name = result.name;
    if (recordDraftChange(before)) {
      renderSegments();
      renderTimelines();
      queueSaveDraft();
    }
    showResult(!result.name ? "候选歌名不一致，请试听后选择。" : empty ? "已填写歌名：" + result.name : "已更新候选，保留原歌名。");
  } finally {
    studio.lookup = false;
    const button = $("evidence").querySelector("[data-recognize]");
    if (button) {
      button.disabled = !selectedSegment() || selectedSegment().end - selectedSegment().start < 6;
      button.innerHTML = icon("Music2") + "本段识歌";
    }
  }
}

function confirmClip() {
  const s = selectedSegment();
  if (!s || editLocked()) return;
  const before = captureDraftSnapshot();
  s.review ||= {flags:[], matches:[]};
  s.review.confirmed = !s.review.confirmed;
  recordDraftChange(before);
  renderSegments();
  renderTimelines();
  queueSaveDraft();
}

function editField(event) {
  const el = event.target;
  if (!el.dataset.field || editLocked()) return;
  updateSegmentFromInput(el.dataset.id, el.dataset.field, el.value);
  const row = state.segments.find(s => s.id === el.dataset.id);
  if (row && ["name","sourceName","sequence"].includes(el.dataset.field)) {
    for (const input of all("[data-field]")) {
      if (input.dataset.id === row.id && input.dataset.field === el.dataset.field) input.defaultValue = input.value = row[el.dataset.field];
    }
    const active = $("segmentRows").querySelector(".active");
    if (active && !studio.table && row === selectedSegment()) {
      active.querySelector(".sequence").textContent = row.sequence;
      active.querySelector("b").textContent = row.name || "未命名";
    }
  }
}

function resetRisk() {
  $("moveSource").checked = $("overwriteOutputs").checked = false;
}

function openExport(id = null) {
  if (editLocked() || !state.segments.length) return;
  studio.scope = id;
  updateProfileContext();
  $("exportDir").value = studio.destination || profileDirectory();
  $("defaultOutput").hidden = !profileDirectory();
  $("defaultOutput").textContent = "使用当前预设：" + profileDirectory();
  resetRisk();
  $("openFolder").hidden = true;
  $("moveSource").closest("label").hidden = !!id || state.selected.sourceType !== "input" ||
    studio.joins?.some(join => join.fileIds?.includes(state.selected.id));
  const clips = exportRows();
  $("exportTitle").textContent = id ? `导出第 ${clips[0].sequence} 段` : `整体导出 · ${clips.length} 段`;
  const pending = clips.filter(pendingReview).length;
  $("exportSummary").textContent = state.selected.name + (pending ? ` · 仍有 ${pending} 段待核对` : "");
  pageView("export");
  schedulePlan();
}

function exportRows() {
  return sortedSegments().filter(s => !studio.scope || studio.scope === s.id);
}

function exportRequest() {
  return {
    fileId: state.selected.id, single: !!studio.scope, segments: exportRows(),
    overwrite: $("overwriteOutputs").checked, moveSource: !$("moveSource").closest("label").hidden && $("moveSource").checked,
    exportFormats: selectedExportFormats(), filenameFields: selectedFilenameFields(),
    webuiSettings: { ...webuiSettings(), outdir: $("exportDir").value.trim() },
  };
}

function updateExportButtons() {
  const valid = selectedExportFormats().length && selectedFilenameFields().length;
  $("exportFormatHint").hidden = !!selectedExportFormats().length;
  $("filenameFieldHint").hidden = !!selectedFilenameFields().length;
  $("cutButton").disabled = editLocked() || studio.page !== "export" || !valid || !studio.planned;
  $("exportForm").inert = state.busy;
  $("exportDraftButton").disabled = editLocked() || !state.segments.length;
}

function schedulePlan() {
  const token = ++studio.planToken;
  clearTimeout(studio.planTimer);
  studio.planned = "";
  updateExportButtons();
  $("planFiles").replaceChildren();
  $("manifestTitle").textContent = "预计写入";
  $("outputDirDisplay").textContent = "";
  $("cutButton").textContent = studio.scope ? "导出本段" : "整体导出";
  const request = exportRequest();
  if (!request.webuiSettings.outdir) {
    $("outputDirDisplay").textContent = "尚未选择导出目录";
    return;
  }
  if (!request.filenameFields.length || !request.exportFormats.length) return;
  $("outputDirDisplay").textContent = "正在检查文件…";
  studio.planTimer = setTimeout(async () => {
    try {
      const result = await post("/api/export/plan", request);
      if (token !== studio.planToken || studio.page !== "export") return;
      studio.planned = JSON.stringify(request);
      studio.plannedDir = result.directory;
      $("manifestTitle").textContent = `${result.files.length} 个媒体文件 · ${result.reused} 个复用`;
      $("outputDirDisplay").textContent = result.directory;
      const list = result.files.map(f => `<div>${icon("Files")}${escapeHtml(f)}</div>`);
      if (result.draftFile) list.push(`<div class="good">${icon("FileDown")}${result.draftExists ? "更新" : "随附"}草稿 · ${escapeHtml(result.draftFile.split(/[\\/]/).at(-1))}</div>`);
      $("planFiles").innerHTML = list.join("");
      updateExportButtons();
    } catch (e) {
      if (token !== studio.planToken) return;
      $("outputDirDisplay").textContent = "";
      $("planFiles").innerHTML = `<p class="bad">${escapeHtml(e.message)}</p>`;
    }
  }, 180);
}

async function startCut() {
  if (editLocked() || !state.selected) return;
  const body = exportRequest();
  if (JSON.stringify(body) !== studio.planned) return schedulePlan();
  if ((body.overwrite || body.moveSource) && !confirm(
    `${body.overwrite ? "允许覆盖同名文件：" + studio.plannedDir + "\n" : ""}${body.moveSource ? "原录播将从 input 移到项目 recycle（不是系统回收站）：\n" + state.selected.name + " · " + formatBytes(state.selected.size) : ""}\n确认执行？`)) return;
  setBusy(true);
  try {
    await saveDraftNow();
    body.revision = studio.revision;
    body.plannedDirectory = studio.plannedDir;
    if (studio.scope) {
      body.segmentIndex = sortedSegments().findIndex(s => s.id === studio.scope);
      body.segment = body.segments[0];
    }
    const result = await post(body.single ? "/api/cut-one" : "/api/cut", body);
    const job = await pollJob(result.jobId, body.single ? "导出本段" : "整体导出");
    studio.lastExport = job.id;
    $("openFolder").hidden = false;
  } catch (error) { report(error); }
  finally {
    resetRisk();
    setBusy(false);
    if (studio.page === "export" && state.selected) schedulePlan();
  }
}

async function browseOutput(input) {
  setBusy(true);
  try {
    const result = await post("/api/config/browse-output-dir", {outdir: input.value});
    if (!result.cancelled) {
      input.value = result.outdir;
      input.dispatchEvent(new Event("input", {bubbles:true}));
    }
  } finally { setBusy(false); }
}

function renderSettings(values = state.settings) {
  const fields = activeSettingSpecs();
  const groups = [
    ["存储与审阅", fields.filter(f => f.key === "outdir" || f.key.startsWith("webui-") || f.key.startsWith("low-spec-"))],
    ["联网识歌", fields.filter(f => f.key.startsWith("music-"))],
    ["本机分段 · INA + CED-Tiny", modelSettingSpecs.filter(f => !f.key.startsWith("webui-"))],
  ];
  $("settingsGrid").innerHTML = groups.map(([title, specs]) => {
    const inputs = specs.map(spec => {
      const val = values[spec.key];
      const attr = ["min","max","step"].filter(k => spec[k] != null).map(k => k + '="' + spec[k] + '"').join(" ");
      const field = `<input id="setting-${spec.key}" type="${spec.type}" ${attr} ${spec.type === "checkbox" ?
        (val ? "checked" : "") : `${spec.key==="outdir" ? 'placeholder="未设置"' : "required"} value="${escapeHtml(val)}"`}>`;
      return spec.key === "outdir" ?
        `<div class="wide"><label for="setting-outdir">默认导出目录</label><div class="bar">${field}<button id="settingBrowse" type="button" title="选择目录">${icon("FolderOpen")}</button></div></div>` :
        `<label>${spec.label}${field}</label>`;
    }).join("");
    return `<fieldset><legend>${title}</legend><div class="setting-fields">${inputs}</div></fieldset>`;
  }).join("");
  $("settingBrowse").onclick = guarded(() => browseOutput($("setting-outdir")));
}

async function commitSettings(persist) {
  if (!$("settingsGrid").reportValidity()) return;
  const candidate = readSettingsForm();
  const pick = specs => Object.fromEntries(specs.map(s => [s.key,candidate[s.key]]));
  const body = {settings:pick(modelSettingSpecs), webuiSettings:pick(webuiSettingSpecs)};
  if (state.lowSpecPreviewMode) body.lowSpecSettings = pick(lowSpecSettingSpecs);
  setBusy(true);
  try {
    const previousRate = state.settings["low-spec-preview-video-maxrate-kbps"];
    if (!persist && state.lowSpecPreviewMode && previousRate !== candidate["low-spec-preview-video-maxrate-kbps"]) throw new Error("流畅预览码率属于本机服务，请使用保存为默认。");
    const payload = await api(persist ? "/api/config" : "/api/config/validate", {method:"PUT", body:JSON.stringify(body)});
    state.settings = {...payload.settings,...payload.lowSpecSettings,...payload.webuiSettings};
    if (!state.settings["music-recognition-enabled"]) studio.consent = false;
    if (state.selected) renderInspector();
    studio.settingsDirty = false;
    studio.destination = null;
    renderSettings();
    trimAllHistories();
    if (state.lowSpecPreviewMode && previousRate !== state.settings["low-spec-preview-video-maxrate-kbps"]) {
      $("mediaPlayer").removeAttribute("src");
      $("mediaPlayer").load();
      $("emptyPlayer").hidden = false;
      await refreshFiles();
    }
    showResult(persist ? "已保存默认设置。" : "已应用于当前标签页。");
  } finally { setBusy(false); }
}

function activeAnalysisSettings() {
  const settings = {...modelSettings(), ...profileOf()?.settings};
  if (state.draftSettings && $("draftPreset").checked) {
    for (const {key} of modelSettingSpecs) {
      if (key !== "webui-seek-step") settings[key] = state.draftSettings[key] ?? settings[key];
    }
  }
  return settings;
}

function allowRecognition(note) {
  const install = state.recognitionInstalled ? "" :
    "首次使用会从 npm 官方下载并校验第三方指纹组件 ncm-audio-recognize 1.3.0（约 110 KB）。\n";
  return confirm("允许此标签页在刷新或关闭前使用网易云联网识歌？\n\n" + install +
    "本机生成短音频指纹，发给网易云查询，不上传录播文件。\n" + note);
}

function checkRecognition(files = state.files) {
  if (!state.settings["music-recognition-enabled"] || studio.consent ||
      !files.some(f => profileOf(f)?.allowRecognition !== false)) return;
  studio.consent = allowRecognition("取消则本次仅在本机分段。");
  if (!studio.consent) showResult("本次仅本机分段。");
}

function bindStudio() {
  bindProfiles();
  bindSkins();
  bindInsights();
  try { studio.last = localStorage.getItem(lastRecordingKey); } catch {}
  for (const tab of all("[data-page]")) tab.onclick = guarded(() => navigate(tab.dataset.page));
  for (const button of all("[data-close]")) button.onclick = () => button.closest("dialog").close();
  $("resultPanel").onclick = () => showResult("");
  $("backLibrary").onclick = guarded(() => navigate("library"));
  $("backReview").onclick = guarded(() => navigate("review"));
  $("openExport").onclick = guarded(() => navigate("export"));
  $("exportClip").onclick = guarded(async () => { await saveDraftNow(); openExport(state.selectedSegmentId); });
  $("deleteClip").onclick = () => { if (!editLocked() && selectedSegment()) deleteSegment(state.selectedSegmentId); };
  $("saveState").onclick = guarded(async () => {
    if (!studio.conflict) return saveDraftNow();
    if (!confirm("本次编辑已保留为冲突副本，重新载入最新草稿？可撤回这次替换。")) return;
    const fileId = state.selected.id;
    const changed = studio.change;
    const data = await api("/api/drafts/" + encodeURIComponent(fileId));
    if (changed !== studio.change || !data.draft || state.selected?.id !== fileId) return;
    studio.dirty = studio.failedSave = studio.conflict = false;
    studio.notes = data.notes || [];
    applyDraft(data.draft, {historyMode:"replace"});
    showResult("已载入最新草稿。");
  });
  $("analysisPreset").onclick = () => {
    $("presetValues").textContent = modelSettingSpecs.filter(f => f.key !== "webui-seek-step").map(f =>
      f.label + "：" + state.draftSettings[f.key] + "   /   当前 " + (profileOf()?.settings[f.key] ?? state.settings[f.key])).join("\n");
    $("presetDialog").showModal();
  };
  $("openJobs").onclick = guarded(async () => {
    $("jobPanel").showModal();
    renderJobPanel();
    await loadJobs();
  });
  $("jobMessage").onclick = guarded(async event => {
    const button = event.target.closest("button");
    if (!button || state.busy) return;
    $("jobPanel").close();
    if (button.dataset.open) return post("/api/jobs/open-folder", {jobId:button.dataset.open});
    const job = state.jobs[button.dataset.resume];
    if (job.overwriteDrafts && !confirm("继续未完成的分析？将按原任务设置覆盖未更改的草稿。")) return;
    if (job.recognition) checkRecognition();
    await saveDraftNow();
    const result = await post("/api/jobs/resume", {jobId:job.id, allowNetwork:!!studio.consent && !!state.settings["music-recognition-enabled"]});
    beginJobPolling(result.jobId, "恢复分析", {kind:"analyze-batch",fileIds:jobFileIds(job),overwriteDrafts:job.overwriteDrafts});
  });
  $("sourceList").onclick = guarded(sourceAction);
  $("browseSourceFolderButton").onclick = guarded(() => addSources("folder"));
  $("browseFiles").onclick = guarded(() => addSources("files"));
  $("pasteButton").onclick = () => $("paste").showModal();
  $("addSourcesButton").onclick = guarded(() => addSources("paste"));
  $("resumeLast").onclick = () => selectFile(studio.last);
  for (const id of ["search","statusFilter","sortOrder"]) $(id).oninput = renderFiles;
  $("overwriteDrafts").onchange = updateSelectAllControl;
  bindJoins();
  bindFinishReview();
  $("fileList").onclick = guarded(async event => {
    if (event.target.id === "emptyAction") {
      if (!state.files.length) return addSources("files");
      resetFilters(""); renderSources(); renderFiles();
      return;
    }
    const row = event.target.closest(".file-row");
    if (!row || state.busy) return;
    if (event.target.closest(".finish-row")) return openFinishReview(row.dataset.id);
    if (event.target.matches("input")) {
      if (event.target.checked) state.checkedFileIds.add(row.dataset.id);
      else state.checkedFileIds.delete(row.dataset.id);
      row.classList.toggle("checked",event.target.checked);
      updateActionButtons();
    } else await selectFile(row.dataset.id);
  });
  $("segmentRows").onclick = guarded(async event => {
    const id = event.target.closest(".segment-row")?.dataset.id;
    const clip = state.segments.find(s => s.id === id);
    if (!clip || state.busy) return;
    if (event.target.closest(".export-one")) {
      await saveDraftNow();
      openExport(id);
    } else if (!event.target.matches("input")) jumpToPlaybackSegment(clip);
  });
  $("segmentCount").onclick = () => { showInsights(false); studio.pending = false; renderSegments(); };
  $("pendingOnly").onclick = () => { showInsights(false); studio.pending = true; renderSegments(); };
  $("tableMode").onclick = () => { showInsights(false); studio.table = !studio.table; renderSegments(); };
  $("confirmClip").onclick = confirmClip;
  $("inspector").onchange = $("segmentRows").onchange = editField;
  $("evidence").onclick = event => {
    const data = event.target.closest("button")?.dataset;
    if (!data || editLocked()) return;
    if ("recognize" in data) return guarded(recognizeSelected)();
    if (data.listen) listenAt(Number(data.listen));
    if (data.adopt) {
      updateSegmentFromInput(state.selectedSegmentId, "name", data.adopt);
      renderSegments();
    }
  };
  $("fitSegment").onclick = () => {
    const s = selectedSegment();
    if (!s) return;
    setDetailWindowDuration((s.end-s.start)*1.25);
    centerDetailAt((s.start+s.end)/2);
  };
  $("exportForm").oninput = event => {
    if (event.target === $("exportDir")) studio.destination = event.target.value.trim();
    schedulePlan();
  };
  $("browseOutputDirButton").onclick = guarded(() => browseOutput($("exportDir")));
  $("defaultOutput").onclick = () => {
    studio.destination = null;
    $("exportDir").value = profileDirectory();
    schedulePlan();
  };
  $("openFolder").onclick = guarded(() => post("/api/jobs/open-folder", {jobId:studio.lastExport}));
  $("settingsGrid").oninput = () => { studio.settingsDirty = true; };
  $("resetSettings").onclick = () => { renderSettings(state.defaults); studio.settingsDirty = true; };
  $("applySettings").onclick = guarded(() => commitSettings(false));
  $("saveSettings").onclick = guarded(() => commitSettings(true));
  $("clearCache").onclick = guarded(async () => {
    if (!confirm("清除所有素材的预览、波形和模型分析缓存？下次需要重新准备。不会删除原片或草稿。")) return;
    setBusy(true);
    try {
      await post("/api/cache/clear");
      await refreshFiles();
      $("mediaPlayer").removeAttribute("src");
      $("mediaPlayer").load();
      $("emptyPlayer").hidden = false;
      if (studio.revision) refreshInsights();
      showResult("已清理可用缓存。");
    } finally { setBusy(false); }
  });
  $("mediaPlayer").addEventListener("error", () => {
    if (!$("mediaPlayer").hasAttribute("src")) return;
    $("mediaStatus").hidden = false;
    $("mediaStatus").textContent = "预览无法播放，请重试或使用流畅预览入口。";
    updateActionButtons();
  });
  window.addEventListener("beforeunload", event => {
    const input = document.activeElement;
    if (!studio.dirty && !studio.settingsDirty && !(input.dataset.field && input.value !== input.defaultValue)) return;
    event.preventDefault();
    event.returnValue = true;
  });
  window.addEventListener("focus", guarded(async () => {
    if (studio.page === "review" && !state.busy && !studio.loading && !document.activeElement.dataset.field && !state.drag) await refreshNotes();
  }));
}
