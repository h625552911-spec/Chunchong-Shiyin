// SPDX-License-Identifier: MPL-2.0
// A profile groups registered sources. Selection in the library never overrides file ownership.
const profiles = {rows: [], revision: "", filter: "", edit: "", exportKey: null};
const profileById = id => profiles.rows.find(p => p.id === id);
const profileOf = (file = state.selected) => profileById(file?.profileId);
const profileDirectory = () => profileOf()?.outdir || state.settings.outdir;
const profileColorNames = {teal:"青绿", blue:"海蓝", berry:"莓红", amber:"琥珀", green:"松绿"};

function currentFolderProfile() {
  return profileById(profiles.filter || state.sources.find(s => s.id === studio.source)?.profileId);
}

function receiveProfiles(payload) {
  profiles.rows = payload.profiles || [];
  profiles.revision = payload.profileRevision || "";
  if (!profiles.loaded) {
    profiles.loaded = true;
    const linked = new URLSearchParams(location.hash.slice(1)).get("profile");
    if (profileById(linked)) profiles.filter = linked;
    if (profiles.rows.length && matchMedia("(max-width:760px)").matches) $("sourceTree").open = false;
  }
  if (!profileById(profiles.filter)) profiles.filter = "";
  const prev = $("settingsProfile").value;
  $("settingsProfile").replaceChildren(new Option("新建工作区", ""), ...profiles.rows.map(p => new Option(p.name,p.id)));
  $("settingsProfile").value = profileById(prev) ? prev : currentFolderProfile()?.id || profiles.rows[0]?.id || "";
}

function renderProfiles() {
  const active = currentFolderProfile();
  const onSource = state.sources.find(s => s.id === studio.source);
  if (profiles.loaded && (!location.hash || location.hash.startsWith("#profile="))) {
    const hash = profiles.filter ? "#profile=" + profiles.filter : "";
    if (location.hash !== hash) history.replaceState(history.state, "", location.pathname + location.search + hash);
  }
  const shortcut = $("profileShortcut");
  shortcut.hidden = !active && !onSource;
  shortcut.lastElementChild.textContent = active ? `合并间隔 ${active.settings["connect-gap"] ?? state.settings["connect-gap"]} 秒` : "建立工作区";
  shortcut.title = active ? "编辑工作区：" + active.name : "绑定当前来源";
  if (profiles.filter) $("folderTitle").textContent = active.name;
  $("profileList").innerHTML = [{id:"", name:"全部素材"}, ...profiles.rows].map(p => {
    const count = p.id ? state.files.filter(f => f.profileId === p.id).length : state.files.length;
    const title = escapeHtml(p.name);
    return `<div class="source-item ${!studio.source && p.id === profiles.filter ? "active" : ""}">
      <button class="flat source" data-profile="${p.id}" title="${title}">
      ${p.id ? profileAvatar(p) : icon("Library")}
      <span>${title}</span><small>${count}</small></button>
      ${p.id ? `<button class="flat profile-edit" data-edit="${p.id}" title="编辑工作区：${title}">${icon("SlidersHorizontal")}</button>` : ""}
    </div>`;
  }).join("");
  profileTheme();
}

function profileSources(ids) {
  $("profileSources").innerHTML = state.sources.map(s => {
    const owner = profileById(s.profileId);
    const other = owner && owner.id !== profiles.edit;
    const title = escapeHtml(s.path);
    return `<label title="${title}"><input type="checkbox" value="${s.id}" ${ids.includes(s.id)?"checked":""} ${other?"disabled":""}>
      ${icon(s.type === "file" ? "Files" : "Folder")}<span>${title}</span>
      <small>${other ? escapeHtml(owner.name) : s.status === "ok" ? s.mediaCount + " 份" : "离线"}</small></label>`;
  }).join("");
}

function openProfile(key, source) {
  if (state.busy) return;
  const p = profileById(key);
  profiles.edit = p?.id || "";
  profiles.editRevision = profiles.revision;
  $("profileTitle").textContent = p ? "编辑主播工作区" : "新建主播工作区";
  $("profileError").textContent = "";
  $("removeProfile").hidden = !p;
  $("profileName").value = p?.name || (source ? sourceName(source).slice(0,40) : "");
  $("profileColors").hidden = !!p;
  $("profileSkin").hidden = !p;
  $("profileColors").innerHTML = Object.entries(profileColorNames).map(([color,label]) =>
    `<input type="radio" name="color" value="${color}" data-theme="${color}" aria-label="${label}" title="${label}" ${color === (p?.color || "teal") ? "checked" : ""}>`).join("");
  profileSources(p?.sourceIds || (source ? [source.id] : []));
  $("profileFocus").value = p?.focus || "balanced";
  $("profileNetwork").value = p?.allowRecognition === false ? "off" : "inherit";
  $("profileConcurrency").value = p?.concurrency ?? "";
  $("profileConcurrency").placeholder = "默认 " + state.settings["music-recognition-concurrency"];
  $("profileOut").value = p?.outdir || "";
  $("profileOut").placeholder = state.settings.outdir ? "默认目录：" + state.settings.outdir : "未设置";
  $("profileModel").replaceChildren();
  for (const spec of modelSettingSpecs.filter(s => !s.key.startsWith("webui-"))) {
    const html = `<label>${spec.label}<input type="number" data-param="${spec.key}" step="${spec.key === "energy-ratio" ? "0.0001" : "1"}"
      min="${spec.key === "energy-ratio" ? 0.0001 : spec.min || 0}" value="${escapeHtml(p?.settings[spec.key] ?? "")}" placeholder="全局 ${state.settings[spec.key]}"></label>`;
    if (spec.key === "connect-gap") $("gapField").innerHTML = html;
    else $("profileModel").insertAdjacentHTML("beforeend", html);
  }
  for (const [el,cls,chosen] of [["profileFormats",".export-format",p?.exportFormats],["profileFields",".filename-field",p?.filenameFields]]) {
    $(el).replaceChildren(...all(cls).map(input => {
      const label = input.closest("label").cloneNode(true);
      const box = label.querySelector("input");
      box.className = "";
      box.disabled = false;
      box.checked = !!chosen?.includes(input.value);
      return label;
    }));
  }
  $("profileDialog").querySelector("details").open = false;
  $("profileDialog").showModal();
  $("profileDialog").querySelector(".profile-body").scrollTop = 0;
  $("profileName").focus();
}

const profileChecked = id => all("#"+id+" input:checked").map(el => el.value);
function profileValues() {
  const p = {name:$("profileName").value.trim(), sourceIds:profileChecked("profileSources"),
    color:$("profileForm").elements.color.value, focus:$("profileFocus").value, settings:{}};
  for (const input of all("#profileForm [data-param]")) if (input.value !== "") p.settings[input.dataset.param] = input.valueAsNumber;
  if ($("profileNetwork").value === "off") p.allowRecognition = false;
  if ($("profileConcurrency").value) p.concurrency = $("profileConcurrency").valueAsNumber;
  if ($("profileOut").value.trim()) p.outdir = $("profileOut").value.trim();
  const formats = profileChecked("profileFormats"), fields = profileChecked("profileFields");
  if (formats.length) p.exportFormats = formats;
  if (fields.length) p.filenameFields = fields;
  return p;
}

async function changeProfile(remove) {
  if (state.busy || (remove && !confirm("删除此工作区和专属设置？素材来源、录播和草稿都将保留。"))) return;
  const profile = profileValues();
  setBusy(true);
  $("profileForm").inert = true;
  try {
    const result = await api("/api/profiles", {method:remove ? "DELETE" : "PUT",
      body:JSON.stringify({revision:profiles.editRevision, id:profiles.edit, profile})});
    $("profileDialog").close();
    resetFilters();
    profiles.filter = remove ? "" : result.profiles.find(p => p.name === profile.name).id;
    applyFilesPayload(result);
    $("settingsProfile").value = profiles.filter;
    showResult(remove ? "已删除工作区，保留来源和草稿。" : "工作区已保存。已提交任务和已有草稿保持不变。");
  } catch (err) { $("profileError").textContent = err.message; }
  finally { $("profileForm").inert = false; setBusy(false); }
}

function updateProfileContext() {
  const f = state.selected;
  if (!f) return;
  const p = profileOf();
  const id = p?.id || "";
  const key = JSON.stringify([id,p?.exportFormats,p?.filenameFields,p?.outdir]);
  $("selectedMeta").textContent = (p ? p.name + " · " : "") + (f.displayPath || f.relativePath) + " · " + formatBytes(f.size);
  if (profiles.exportKey !== key) {
    studio.destination = null;
    profiles.exportKey = key;
    for (const el of all(".export-format")) el.checked = !!p?.exportFormats?.includes(el.value);
    if (!p?.filenameFields) loadFilenameFieldSelection();
    else for (const el of all(".filename-field")) el.checked = p.filenameFields.includes(el.value);
  }
  profileTheme();
}

function bindProfiles() {
  $("profileList").onclick = event => {
    const b = event.target.closest("button");
    if (!b || state.busy) return;
    if (b.dataset.edit) return openProfile(b.dataset.edit);
    resetFilters();
    profiles.filter = b.dataset.profile;
    renderSources(); renderFiles();
  };
  $("newProfile").onclick = () => openProfile("");
  $("manageProfile").onclick = () => openProfile($("settingsProfile").value);
  $("profileShortcut").onclick = () => openProfile(currentFolderProfile()?.id, state.sources.find(s => s.id === studio.source));
  $("profileForm").onsubmit = event => { event.preventDefault(); changeProfile(false); };
  $("removeProfile").onclick = () => changeProfile(true);
  $("profileOutBrowse").onclick = async () => {
    try { await browseOutput($("profileOut")); } catch (e) { $("profileError").textContent = e.message; }
  };
  $("profileFolder").onclick = async () => {
    if (state.busy) return;
    setBusy(true);
    try {
      const data = await post("/api/sources/browse-folder");
      if (data.cancelled) return;
      const ids = profileChecked("profileSources");
      const added = data.sources.filter(s => data.added?.includes(s.path));
      applyFilesPayload(data);
      profileSources([...ids, ...added.map(s => s.id)]);
      if (!$("profileName").value && added.length) $("profileName").value = sourceName(added[0]).slice(0,40);
      $("profileError").textContent = data.errors?.join("；") || (added.length ? "" : "来源已登记，请从列表选择。");
    } catch (e) { $("profileError").textContent = e.message; }
    finally { setBusy(false); }
  };
}
