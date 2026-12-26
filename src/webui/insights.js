// SPDX-License-Identifier: MPL-2.0
// Local evidence is advisory. Never make it part of the editable segment list before acceptance.
const localTags = {vocal:"歌声明显", commentary:"讲话为主", mixed:"讲话与音乐混合", instrumental:"歌声较少", uncertain:"待辨别"};
const insights = {data:null, token:0, open:false, busy:false, error:""};

function currentInsights() {
  const d = insights.data;
  return d && !studio.dirty && d.fileId === state.selected?.id && d.revision === studio.revision ? d : null;
}

function currentTag(s) {
  const tag = currentInsights()?.tags.find(t => t.segmentId === s.id) || s.review?.local;
  return tag && tag.start === s.start && tag.end === s.end ? tag : null;
}

function tagSummary(t) {
  return `音乐 ${t.music}% · 歌声 ${t.vocal}% · 讲话 ${t.speech}%`;
}

function showInsights(open) {
  insights.open = open;
  $("insightRows").hidden = !open;
  $("segmentRows").hidden = open;
  $("localReview").setAttribute("aria-pressed",String(open));
  if (open) renderInsights();
}

async function refreshInsights() {
  const token = ++insights.token;
  const key = state.selected?.id;
  insights.data = null;
  insights.error = "";
  if (!key || !studio.revision || studio.dirty) return;
  insights.busy = true;
  renderInsights();
  try {
    const data = await api("/api/insights/" + encodeURIComponent(key));
    if (token !== insights.token || state.selected?.id !== key || studio.dirty) return;
    if (studio.revision === data.revision) insights.data = data;
    else insights.error = "草稿已更新，请重新载入。";
  } catch (error) {
    if (token === insights.token) insights.error = error.message;
  } finally {
    if (token === insights.token) {
      insights.busy = false;
      renderInsights();
      if (!state.drag && !document.activeElement.closest("#inspector") && !studio.table && !studio.dirty) {
        const scroll = $("segmentRows").scrollTop;
        renderSegments();
        $("segmentRows").scrollTop = scroll;
      }
    }
  }
}

function renderInsights() {
  const d = currentInsights();
  const checks = (d?.tags || []).filter(t => t.check && !state.segments.find(s => s.id === t.segmentId)?.review?.confirmed);
  const total = d ? d.gaps.length + d.missed.length + d.leadIns.length + checks.length : 0;
  $("localReview").textContent = "本地复核" + (total ? " "+total : "");
  if (!insights.open) return;
  const area = $("insightRows");
  if (!d) {
    area.textContent = insights.error || (studio.dirty ? "等待草稿保存…" : insights.busy ? "正在读取本地分析…" : "暂无已保存的草稿");
    return;
  }
  const clip = id => state.segments.find(s => s.id === id);
  const play = (start, label) => `<button class="flat" title="${label}" data-hear="${start}">${icon("Headphones")}${label}</button>`;
  const rows = [];
  if (!d.available) rows.push('<p class="warn">无可用分析缓存，间隔和漏段检测需重新分段。</p>');
  d.missed.forEach((s,i) => {
    const next = s.nextId && clip(s.nextId);
    const attach = next ? `<button class="subtle" data-attach="${i}">并入后段 ${escapeHtml(next.sequence)}</button>` : "";
    rows.push(`<article><b>疑似漏段</b> <span class="time">${formatTime(s.start)} - ${formatTime(s.end)}</span>
      <p>${tagSummary(s)}</p><div class="bar">${play(s.start,"开头")}${play((s.start+s.end)/2,"中间")}
      ${next ? play(Math.max(s.start,s.end-5),"衔接") : ""}<span class="fill"></span>${attach}
      <button class="subtle" data-include="${i}">${icon("Plus")}补入选段</button></div></article>`);
  });
  d.leadIns.forEach((t,i) => {
    const s = clip(t.segmentId);
    if (!s) return;
    rows.push(`<article><b>${escapeHtml(s.sequence)} · 疑似漏开头</b>
      <p>${formatTime(t.start)} · 入点前 ${(t.end-t.start).toFixed(1)} 秒 · 歌声 ${t.vocal}%</p>
      <div class="bar">${play(t.start,"开头")}${play(t.end,"现入点")}
      <span class="fill"></span><button class="subtle" data-extend="${i}">前移入点</button></div></article>`);
  });
  d.gaps.forEach((g,i) => {
    const a = clip(g.leftId), b = clip(g.rightId);
    if (!a || !b) return;
    rows.push(`<article><b>${escapeHtml(a.sequence)} → ${escapeHtml(b.sequence)} · ${g.reason === "shortPause" ? "歌声间短暂停顿" : "间隔音乐持续"}</b>
      <p>${g.sameTitle ? "同名 · " : ""}${formatTime(g.start)} · 间隔 ${(g.end-g.start).toFixed(1)} 秒 · 音乐 ${g.music}%</p>
      <div class="bar">${play(Math.max(a.start,g.start-5),"衔接")}${play((g.start+g.end)/2,"中间")}
      <span class="fill"></span><button class="subtle" data-join="${i}">合并两段</button></div></article>`);
  });
  for (const t of checks) {
    const s = clip(t.segmentId);
    if (s) rows.push(`<article><button class="flat" data-locate="${escapeHtml(s.id)}">${icon("ChevronRight")}${escapeHtml(s.sequence)} · ${localTags[t.tag]} · ${formatTime(s.start)}</button><p>${tagSummary(t)}</p></article>`);
  }
  area.innerHTML = rows.join("") || '<div class="empty">暂未发现需要复核的间隔或漏段</div>';
  for (const el of area.querySelectorAll("[data-hear]")) el.disabled = !$("mediaPlayer").hasAttribute("src");
}

function acceptInsight(d, data) {
  const before = captureDraftSnapshot();
  const sorted = sortedSegments();
  let target;
  if (data.extend !== undefined || data.attach !== undefined) {
    const attach = data.attach !== undefined;
    const t = attach ? d.missed[Number(data.attach)] : d.leadIns[Number(data.extend)];
    const i = sorted.findIndex(s => s.id === (attach ? t.nextId : t.segmentId));
    target = sorted[i];
    if (!target || t.end > target.start || target.start - t.end > (attach ? 1 : 0) || t.start < (sorted[i-1]?.end ?? 0)) return;
    if (!confirm(`将 ${target.sequence} 的入点从 ${formatTime(target.start,true)} 前移至 ${formatTime(t.start,true)}？`)) return;
    target.start = t.start;
    target.source = "manual";
    if (target.review) {
      target.review.confirmed = false;
      delete target.review.local;
    }
  } else if (data.join !== undefined) {
    const g = d.gaps[Number(data.join)];
    const i = sorted.findIndex(s => s.id === g.leftId);
    const a = sorted[i], b = sorted[i+1];
    if (!a || !b || b.id !== g.rightId || a.end !== g.start || b.start !== g.end) return;
    if (!confirm(`将 ${a.sequence}「${a.name || "未命名"}」与 ${b.sequence}「${b.name || "未命名"}」合并？\n包含中间 ${(g.end-g.start).toFixed(2)} 秒，沿用前段序号和源文件名，优先保留前段歌名。`)) return;
    target = a;
    a.end = b.end;
    a.name ||= b.name;
    const matches = [...(a.review?.matches || []), ...(b.review?.matches || [])];
    a.review = {flags:[], matches:matches.length > 3 ? [matches[0],matches[1],matches.at(-1)] : matches};
    a.source = "manual";
    state.segments = sorted.filter(s => s !== b);
  } else {
    const m = d.missed[Number(data.include)];
    if (!m || m.start < 0 || m.end > state.duration || sorted.some(s => s.start < m.end && s.end > m.start)) return;
    if (!confirm(`将 ${formatTime(m.start)} 至 ${formatTime(m.end)} 作为新选段加入草稿？`)) return;
    let n = sorted.length;
    while (sorted.some(s => s.sequence === defaultSequence(n))) n++;
    target = {id:crypto.randomUUID().slice(0,12), start:m.start, end:m.end, sequence:defaultSequence(n),
      sourceName:defaultSourceName(), label:defaultLabel(n,m.start,m.end), name:"", source:"manual"};
    state.segments.push(target);
    normalizeSegments();
  }
  state.selectedSegmentId = target.id;
  state.playbackSegmentId = null;
  studio.pending = studio.table = false;
  showInsights(false);
  recordDraftChange(before);
  queueSaveDraft();
  renderSegments();
  renderTimelines();
  jumpToPlaybackSegment(target);
}

function bindInsights() {
  $("localReview").onclick = guarded(async () => {
    if (editLocked()) return;
    await saveDraftNow();
    studio.pending = studio.table = false;
    showInsights(!insights.open);
    renderSegments();
    if (insights.open && !currentInsights()) await refreshInsights();
  });
  $("insightRows").onclick = event => {
    const data = event.target.closest("button")?.dataset;
    const d = currentInsights();
    if (!data || !d || editLocked()) return;
    if (data.hear !== undefined) return listenAt(Number(data.hear));
    if (data.locate) {
      showInsights(false);
      renderSegments();
      return jumpToPlaybackSegment(state.segments.find(s => s.id === data.locate));
    }
    if (["join","include","extend","attach"].some(k => data[k] !== undefined)) acceptInsight(d, data);
  };
}
