// SPDX-License-Identifier: MPL-2.0
// One logical recording in the editor, one native media source at a time.
function bindJoins() {
  const dialog = $("joinDialog");
  const error = $("joinError");
  const list = $("existingJoins");
  let order = [];
  const fail = message => {
    error.hidden = !message;
    error.textContent = message;
  };
  const display = editing => {
    fail("");
    $("joinProblem").hidden = true;
    $("joinEditor").hidden = !editing;
    list.hidden = editing;
    if (!dialog.open) dialog.showModal();
  };
  const draw = () => {
    $("volumeCount").textContent = `${order.length} 卷`;
    $("volumes").innerHTML = order.map((f, i) => `<div class="join-row">
      <span class="join-order">${String(i+1).padStart(2,"0")}</span>
      <span class="fill">${escapeHtml(f.name)}<small>${escapeHtml(formatBytes(f.size))}</small></span>
      ${[-1,1].map(step => `<button class="flat" data-step="${step}" data-index="${i}"
        title="${step < 0 ? '上移' : '下移'}" aria-label="第 ${i+1} 卷${step < 0 ? '上移' : '下移'}"
        ${!order[i+step] ? 'disabled' : ''}>${icon("ChevronRight")}</button>`).join("")}
      </div>`).join("");
  };
  const edit = rows => {
    order = rows.slice().sort((a,b) => a.name.localeCompare(b.name, "zh-CN", {numeric:true}));
    display(true);
    $("joinTitle").textContent = "虚拟合并";
    $("joinName").value = order[0].name.replace(/\.[^.]+$/, "").slice(0,80) + "_整场";
    draw();
    $("joinName").select();
    if (new Set(order.map(f => f.profileId)).size > 1) fail("只能合并同一工作区的分卷。");
    if (order.length > 100) fail("每个整场最多 100 卷。");
    $("createJoin").disabled = !error.hidden;
  };
  $("joinFiles").onclick = () => edit(studio.visible.filter(f => state.checkedFileIds.has(f.id)));
  $("volumes").onclick = event => {
    const button = event.target.closest("[data-step]");
    if (!button) return;
    const i = Number(button.dataset.index), j = i + Number(button.dataset.step);
    [order[i], order[j]] = [order[j], order[i]];
    draw();
    $("volumes").children[j].scrollIntoView({block:"nearest"});
  };
  const manage = () => {
    list.onchange = null;
    display(false);
    $("joinTitle").textContent = "虚拟整场";
    list.innerHTML = (studio.joins || []).map(item => {
      const members = item.fileIds.map(k => state.files.find(f => f.id === k)?.name || "分卷缺失");
      return `<div class="join-row" data-id="${item.id}">
        <details class="fill"><summary>${escapeHtml(item.name)} · ${members.length} 卷</summary>
        ${members.map((name, i) => `<small>${i+1}. ${escapeHtml(name)}</small>`).join("")}</details>
        ${item.offline ? '<small class="warn">分卷缺失、已变更或工作区不一致</small>' :
        `<button data-open class="flat" title="打开整场" aria-label="打开整场">${icon("Play")}</button>`}
        <button data-remove class="flat bad" title="解除合并" aria-label="解除合并">${icon("Trash2")}</button>
      </div>`;
    }).join("") + `<button id="chooseParts"><i>${icon("Plus")}</i>选择分卷</button>`;
  };
  const choose = (checked = state.checkedFileIds) => {
    display(false);
    $("joinTitle").textContent = "选择分卷";
    const rows = studio.visible.filter(f => !f.parts);
    list.innerHTML = rows.map(f => `<label class="join-row">
      <input type="checkbox" value="${f.id}" ${checked.has(f.id) ? "checked" : ""}>
      <span class="fill">${escapeHtml(f.name)}<small>${escapeHtml(f.displayPath)}</small></span>
      </label>`).join("") + '<button class="primary" id="orderParts">排列分卷</button>';
    if (rows.length < 2) fail("当前列表至少需要两份原始录播。");
    const selected = () => Array.from(list.querySelectorAll("input:checked"), el => el.value);
    list.onchange = () => { $("orderParts").disabled = selected().length < 2; };
    list.onchange();
    $("orderParts").onclick = () => {
      const ids = new Set(selected());
      edit(rows.filter(f => ids.has(f.id)));
    };
  };
  const volumeSelection = () => new Set(order.map(f => f.id));
  $("reselectVolumes").onclick = () => choose(volumeSelection());
  $("keepVolumes").onclick = () => {
    state.checkedFileIds = volumeSelection();
    dialog.close();
    renderFiles();
  };
  $("manageJoins").onclick = () => {
    if (studio.joins?.length) manage();
    else if (!$("joinFiles").hidden) $("joinFiles").click();
    else choose();
  };
  const submit = async action => {
    fail("");
    setBusy(true);
    $("joinEditor").inert = list.inert = true;
    dialog.querySelector("[data-close]").disabled = true;
    try {
      await saveDraftNow();
      await action();
    } catch (e) {
      if (e.code === "incompatible_volumes") {
        $("joinEditor").hidden = list.hidden = true;
        $("joinTitle").textContent = "分卷未合并";
        $("joinReason").textContent = e.message;
        $("joinProblem").hidden = false;
        $("keepVolumes").focus();
      } else fail(e.message);
    }
    finally {
      $("joinEditor").inert = list.inert = false;
      dialog.querySelector("[data-close]").disabled = false;
      setBusy(false);
    }
  };
  dialog.oncancel = e => { if (state.busy) e.preventDefault(); };
  list.onclick = async event => {
    const button = event.target.closest("button");
    if (!button || state.busy) return;
    if (button.id === "chooseParts") return choose();
    const key = button.closest("[data-id]")?.dataset.id;
    if (!key) return;
    if (button.hasAttribute("data-open")) {
      dialog.close();
      await selectFile(key);
    } else if (confirm("解除这份虚拟合并？原分卷和整场草稿都会保留。")) {
      await submit(async () => {
        applyFilesPayload(await api("/api/joins/" + encodeURIComponent(key), {method:"DELETE"}));
        dialog.close();
        showResult("已解除合并，原分卷和草稿已保留。");
      });
    }
  };
  $("createJoin").onclick = async () => {
    $("createJoin").querySelector("span").textContent = "正在检查分卷…";
    await submit(async () => {
      const data = await post("/api/joins", {name:$("joinName").value.trim(), fileIds:order.map(f => f.id)});
      dialog.close();
      $("search").value = $("statusFilter").value = "";
      $("sortOrder").value = "latest";
      state.checkedFileIds.clear();
      state.checkedFileIds.add(data.joinedId);
      applyFilesPayload(data);
      $("fileList").querySelector(`[data-id="${data.joinedId}"]`)?.scrollIntoView({block:"nearest"});
      showResult("已选中虚拟整场。原分卷与草稿保持不变。");
    });
    $("createJoin").querySelector("span").textContent = "创建整场";
  };
  $("sessionSeek").oninput = () => {
    const target = Number($("sessionSeek").value);
    state.playbackSegmentId = null;
    seekMedia(target);
    centerDetailAt(target);
    updatePlayhead();
  };
  $("sessionSeek").onpointerup = () => $("sessionSeek").blur();
  $("mediaPlayer").addEventListener("ended", () => {
    const parts = state.selected?.parts;
    const player = $("mediaPlayer");
    if (!player.ended || !parts?.[state.partIndex + 1]) return;
    seekMedia(parts[state.partIndex + 1].start, true);
    updatePlayhead();
  });
}

function playbackTime() {
  const time = $("mediaPlayer").currentTime || 0;
  const part = state.selected?.parts?.[state.partIndex];
  return part ? part.start + Math.min(time, part.duration) : time;
}

function loadVolume(index) {
  state.partIndex = index;
  const player = $("mediaPlayer");
  const parts = state.selected.parts;
  $("sessionSeek").hidden = $("volumeIndex").hidden = !parts;
  if (parts) {
    state.duration = state.selected.duration;
    $("sessionSeek").max = state.duration;
    $("volumeIndex").textContent = `${index+1}/${parts.length} 卷`;
    $("volumeIndex").title = parts[index].name;
  }
  const rate = player.playbackRate;
  player.src = `/api/media/${encodeURIComponent(state.selected.id)}?part=${index}&v=${Date.now()}`;
  player.load();
  player.playbackRate = rate;
}

function seekMedia(time, play = !$("mediaPlayer").paused) {
  const player = $("mediaPlayer");
  if (!player.hasAttribute("src")) return;
  const target = clamp(time, 0, state.duration);
  const parts = state.selected?.parts;
  const index = parts ? Math.max(0, parts.findLastIndex(p => p.start <= target)) : 0;
  const changed = index !== state.partIndex;
  if (changed) loadVolume(index);
  player.currentTime = Math.max(0, target - (parts?.[index].start || 0));
  if (changed && play) player.play().catch(e => {
    if (e.name !== "AbortError") showResult("分卷播放失败：" + e.message, true);
  });
}
