// SPDX-License-Identifier: MPL-2.0
// The preview is a server snapshot; actions never take paths from the browser.
let finishTarget = null;

async function openFinishReview(fileId) {
  if (!fileId || state.busy || studio.loading || state.drag) return;
  setBusy(true);
  try {
    await saveDraftNow();
    const plan = await post("/api/review/plan", {fileId});
    finishTarget = plan;
    $("finishTitle").textContent = plan.marked || plan.covered.length ? "管理已审阅录播" : "完成审阅";
    $("finishName").textContent = plan.name;
    $("finishSize").textContent = `${plan.volumes.length} 份原片 · ${formatBytes(plan.size)}`;
    $("finishVolumes").innerHTML = plan.volumes.map((v,i) => `<div class="bar">
      <span class="sequence">${String(i+1).padStart(2,"0")}</span>
      <span class="fill">${escapeHtml(v.path)}</span><small>${formatBytes(v.size)}</small></div>`).join("");
    const shared = !!plan.shared.length;
    $("finishBlock").hidden = !shared;
    $("finishBlock").textContent = shared ? `仍被「${plan.shared.join("」「")}」引用。请先在「虚拟整场」解除相关合并，才能移动或删除。` : "";
    $("recycleDetail").textContent = `${plan.recycle}（保留原路径清单，不是系统回收站）`;
    const mark = $("finishChoices").querySelector("input");
    mark.checked = true;
    mark.disabled = !plan.marked && plan.covered.length > 0;
    $("markTitle").textContent = plan.marked ? "取消已审阅标记" : mark.disabled ? "已随整场标记" : "仅标记已审阅";
    $("markDetail").textContent = plan.covered.length ? `此卷随「${plan.covered.join("」「")}」显示为已审阅。可在整场中取消标记。` :
      plan.marked ? "恢复到待审阅列表，原片和草稿不变。" :
      (plan.virtual ? "整场与分卷" : "录播") + "从待审阅列表移出，可随时恢复。";
    for (const input of all("#finishChoices input:not([value=mark])")) input.disabled = shared;
    $("finishError").hidden = true;
    updateFinishChoice();
    $("finishDialog").showModal();
  } finally { setBusy(false); }
}

function updateFinishChoice() {
  const plan = finishTarget;
  const choice = $("finishChoices").querySelector(":checked");
  const deleting = choice.value === "delete";
  $("deleteChallenge").hidden = !deleting;
  $("deletePhrase").value = "";
  const apply = $("finishApply");
  apply.disabled = deleting || choice.disabled;
  apply.classList.toggle("permanent", deleting);
  apply.textContent = deleting ? "彻底删除" : choice.value === "recycle" ? "移至回收目录" :
    plan.marked ? "取消标记" : choice.disabled ? "已审阅" : "标记已审阅";
  $("finishNote").textContent = choice.value === "mark" ? "不导出，也不移动或删除原片。" :
    (plan.virtual ? "将处理上方全部分卷并解除本次虚拟合并。" : "将处理上方原片。") +
    "保留已导出的切片和草稿。草稿不含原片，缺少原片无法继续剪切。";
  if (deleting) $("deletePhrase").focus();
}

function bindFinishReview() {
  const dialog = $("finishDialog");
  $("finishReview").onclick = guarded(() => openFinishReview(state.selected?.id));
  $("finishChoices").onchange = updateFinishChoice;
  $("deletePhrase").oninput = () => { $("finishApply").disabled = $("deletePhrase").value !== "永久删除"; };
  dialog.oncancel = event => { if (state.busy) event.preventDefault(); };
  dialog.onclose = () => { if (!dialog.open) { finishTarget = null; $("deletePhrase").value = ""; } };
  $("finishApply").onclick = guarded(async () => {
    const plan = finishTarget;
    const choice = $("finishChoices").querySelector(":checked");
    if (state.busy || !plan || choice.disabled) return;
    const action = choice.value === "mark" && plan.marked ? "reopen" : choice.value;
    const physical = ["delete","recycle"].includes(action);
    const confirmation = action === "delete" ? $("deletePhrase").value : action === "recycle" ? "移至回收目录" : undefined;
    if (action === "delete" && confirmation !== "永久删除") return;
    if (physical && !confirm(`${action === "delete" ? "永久删除，无法恢复" : "移至项目回收目录"}：\n${plan.name}\n共 ${plan.volumes.length} 个原片，${formatBytes(plan.size)}。\n确认继续？`)) return;
    setBusy(true);
    dialog.inert = true;
    try {
      await saveDraftNow();
      const keys = [plan.fileId, ...plan.volumes.map(v => v.id)];
      const selected = keys.includes(state.selected?.id);
      if (physical && selected) {
        const player = $("mediaPlayer");
        player.pause();
        player.removeAttribute("src");
        player.load();
        $("emptyPlayer").hidden = false;
      }
      const result = await post("/api/review/finish", {fileId:plan.fileId, revision:plan.revision, action, confirmation});
      dialog.close();
      for (const key of keys) state.checkedFileIds.delete(key);
      if (physical) {
        if (selected) clearSelectedFile();
        beginJobPolling(result.jobId, "完成审阅", {kind:"finish",fileIds:keys,fileId:plan.fileId});
        showResult("正在处理原片，进度可在任务记录中查看。");
      } else {
        if (selected && action === "mark") {
          $("mediaPlayer").pause();
          pageView("library");
        }
        await refreshFiles();
        showResult(result.reviewed ? "已标记为已审阅，原片保留。" : "已取消审阅标记。");
      }
    } catch (error) {
      if (!dialog.open) throw error;
      $("finishError").textContent = error.message;
      $("finishError").hidden = false;
      updateFinishChoice();
    } finally {
      dialog.inert = false;
      setBusy(false);
    }
  });
}
