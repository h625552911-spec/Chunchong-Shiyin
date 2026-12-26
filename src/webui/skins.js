// SPDX-License-Identifier: MPL-2.0
// Appearance is independent of the analysis profile revision and of draft history.
const skinColors = {teal:"#087a73", blue:"#2859ae", berry:"#ae3c62", amber:"#98560a", green:"#407237"};
const osDark = matchMedia("(prefers-color-scheme: dark)");
const appearance = {items:{}, revision:"", editor:null, request:0};
const defaultArt = {strength:80, reviewOpacity:55, zoom:105, blur:0, x:50, y:50};
const colorHex = token => skinColors[token] || token;
const artUrl = name => name ? "/api/skins/" + encodeURIComponent(name) : "";
const activeProfile = () => studio.page === "library" ? currentFolderProfile() :
  studio.page === "settings" ? null : profileOf();

function skinDefaults(scope) {
  return scope === "global" ? {mode:"light",color:"teal",background:"solid"} :
    {mode:"inherit",color:profileById(scope)?.color || "teal",background:"inherit"};
}

function resolveSkin(scope, draft) {
  const base = appearance.items.global || skinDefaults("global");
  const s = draft ?? appearance.items[scope] ?? skinDefaults(scope);
  const mode = s.mode === "inherit" ? base.mode : s.mode;
  const art = s.background === "inherit" ? base : s;
  return {...defaultArt,...art, dark:mode === "dark" || (mode === "system" && osDark.matches),
    cursors:resolveCursors(scope,s,base),
    hex:colorHex(s.color === "inherit" ? base.color : s.color),
    url:art.background === "image" ? artUrl(art.image) : ""};
}

// Keep the user's exact tint, while ensuring readable accent text on either surface.
function accentInk(hex, dark) {
  const rgb = hex.slice(1).match(/../g).map(c=>parseInt(c,16));
  const linear = c => c <= 10 ? c / 3294.6 : ((c / 255 + .055) / 1.055) ** 2.4;
  for (let n=0; n<20; n++) {
    const l = .2126*linear(rgb[0]) + .7152*linear(rgb[1]) + .0722*linear(rgb[2]);
    if (dark ? l >= .51 : l <= .14) break;
    rgb.forEach((v,i)=>{rgb[i]=Math.round(v*.9 + (dark?25.5:0));});
  }
  return "#" + rgb.map(c=>c.toString(16).padStart(2,"0")).join("");
}

function profileInk(p) {
  return accentInk(resolveSkin(p.id).hex, document.documentElement.dataset.mode === "dark");
}

function profileAvatar(p) {
  const s = resolveSkin(p.id);
  const ownImage = appearance.items[p.id]?.background === "image";
  const photo = ownImage ? `<img src="${s.url}" alt="" style="object-position:${s.x}% ${s.y}%">` : "";
  return `<b class="profile-avatar" style="background-color:${accentInk(s.hex,false)}">${escapeHtml(Array.from(p.name)[0])}${photo}</b>`;
}

function setArt(el, s) {
  if (el.dataset.src !== s.url) {
    el.dataset.src = s.url;
    el.style.backgroundImage = s.url ? `url("${s.url}")` : "none";
  }
  el.style.backgroundPosition = `${s.x}% ${s.y}%`;
  el.style.transformOrigin = el.style.backgroundPosition;
  el.style.transform = `scale(${s.zoom/100})`;
  el.style.filter = s.blur ? `blur(${s.blur}px)` : "none";
  el.style.inset = `-${s.blur*2}px`;
  el.style.opacity = s.strength/100;
}

function paintSkin(s) {
  const root = document.documentElement;
  const accent = accentInk(s.hex,s.dark);
  const hasArt = !!s.url && s.strength>0;
  const redraw = root.style.getPropertyValue("--accent") !== accent || root.dataset.mode !== (s.dark?"dark":"light")
    || root.classList.contains("has-art") !== hasArt;
  root.dataset.mode = s.dark ? "dark" : "light";
  root.style.setProperty("--accent",accent);
  root.style.setProperty("--tint",s.hex);
  root.style.setProperty("--wash",accent+"36");
  root.style.setProperty("--review-opacity",s.reviewOpacity+"%");
  root.classList.toggle("has-art",hasArt);
  setArt($("workspaceArt"),s);
  paintCursors(s.cursors);
  if (redraw && studio.page === "review") requestAnimationFrame(renderTimelines);
}

function profileTheme() {
  if (appearance.editor) return;
  const p = activeProfile();
  paintSkin(resolveSkin(p?.id || "global"));
  $("openSkin").title = "界面皮肤 · " + (p?.name || "全局");
}

async function loadSkins() {
  if (appearance.editor) return;
  const id = ++appearance.request;
  try {
    const data = await api("/api/skins");
    if (id !== appearance.request || appearance.editor) return;
    appearance.items = data.items;
    appearance.revision = data.revision;
  } catch (err) {
    if (id === appearance.request) showResult(err.message,true);
  }
}

function previewSkin() {
  const e = appearance.editor;
  if (!e) return;
  const s = resolveSkin(e.scope,e.skin);
  if (e.skin.background === "image" && e.blob) s.url = e.blob;
  paintSkin(s);
  setArt($("previewArt"),s);
  $("skinName").textContent = profileById(e.scope)?.name || appName;
  for (const b of all("#skinColors button")) b.setAttribute("aria-pressed",String(b.dataset.col === e.skin.color));
  $("customPicker").classList.toggle("picked", e.skin.color.startsWith("#"));
  $("skinColor").value = s.hex;
  if (document.activeElement !== $("skinHex")) $("skinHex").value = s.hex.toUpperCase();
  $("wallpaperControls").hidden = e.skin.background !== "image";
  $("artParameters").hidden = $("removeArt").hidden = !s.url;
  $("chooseArt").lastElementChild.textContent = s.url ? "更换图片" : "选择图片";
  $("saveSkin").disabled = e.loading || (e.skin.background === "image" && !s.url);
  previewCursorControls(e,s.cursors);
  for (const input of all("#artParameters input")) {
    input.value = e.skin[input.name] ?? defaultArt[input.name];
    input.nextElementSibling.value = input.value + (input.name==="blur"?" px":"%");
  }
}

function discardUpload(e) {
  if (e.blob) URL.revokeObjectURL(e.blob);
  e.blob = e.upload = null;
  $("skinFile").value = "";
}

function editSkin(scope, reset=false) {
  if (appearance.editor) discardUpload(appearance.editor);
  const original = appearance.items[scope];
  const skin = {...(!reset && original || skinDefaults(scope))};
  appearance.editor = {scope, skin, reset, dirty:reset};
  $("skinScope").value = scope;
  $("skinError").textContent = "";
  const form = $("skinForm").elements;
  form.mode.value = skin.mode;
  form.cursor.value = skin.cursor || (scope === "global" ? "system" : "inherit");
  form.background.value = skin.background;
  for (const input of all('#skinForm input[value="inherit"]')) input.parentElement.hidden = scope === "global";
  const colors = {...profileColorNames};
  if (scope !== "global") colors.inherit = "跟随全局";
  $("skinColors").innerHTML = Object.entries(colors).map(([token,name]) => {
    const swatch = token==="inherit" ? resolveSkin("global").hex : skinColors[token];
    return `<button type="button" data-col="${token}" style="--swatch:${swatch}" title="${name}" aria-label="${name}">${icon(token==="inherit"?"Palette":"Check")}</button>`;
  }).join("");
  previewSkin();
}

async function openSkin(scope) {
  if (appearance.editor || state.busy) return;
  await loadSkins();
  if (appearance.editor) return;
  const dropdown = $("skinScope");
  dropdown.replaceChildren(new Option("全局默认","global"), ...profiles.rows.map(p=>new Option(p.name,p.id)));
  dropdown.disabled = $("profileDialog").open;
  editSkin(profileById(scope) ? scope : "global");
  $("skinPanel").showModal();
  $("skinPanel").querySelector(".skin-body").scrollTop = 0;
}

function changeSkin(key, value) {
  const e = appearance.editor;
  e.skin[key] = value;
  e.reset = false;
  e.dirty = true;
  $("skinError").textContent = "";
  previewSkin();
}

async function chooseArtwork(file) {
  const e = appearance.editor;
  if (!file || !e || e.loading) return;
  $("skinFile").value = "";
  e.loading = true;
  $("chooseArt").disabled = $("saveSkin").disabled = true;
  let url;
  try {
    if (!["image/jpeg","image/png","image/webp"].includes(file.type) || file.size>12*1024*1024) {
      throw new Error("请选择 12 MB 以内的 PNG、JPG 或 WebP 图片。");
    }
    const image = new Image();
    url = URL.createObjectURL(file);
    image.src = url;
    await image.decode().catch(()=>{throw new Error("无法打开这张图片。");});
    if (image.naturalWidth * image.naturalHeight > 32000000) throw new Error("图片尺寸超过 3200 万像素。");
    if (appearance.editor !== e) return;
    discardUpload(e);
    e.blob = url;
    e.upload = file;
    url = null;
    changeSkin("background","image");
  } catch (err) {
    if (appearance.editor === e) $("skinError").textContent = err.message;
  } finally {
    if (url) URL.revokeObjectURL(url);
    e.loading = false;
    $("chooseArt").disabled = false;
    if (appearance.editor === e) previewSkin();
  }
}

async function saveSkin(event) {
  event.preventDefault();
  const e = appearance.editor;
  if (!e || e.saving || e.loading) return;
  e.saving = true;
  $("skinForm").inert = true;
  try {
    const body = {scope:e.scope, revision:appearance.revision, skin:e.reset ? null : e.skin};
    if (e.cursorUpload && e.skin.cursor === "custom") body.cursorUpload = e.cursorUpload;
    if (e.upload && e.skin.background === "image") {
      body.upload = await new Promise((resolve,reject)=>{
        const reader = new FileReader();
        reader.onload = ()=>resolve(reader.result.split(",")[1]);
        reader.onerror = ()=>reject(new Error("无法读取图片。"));
        reader.readAsDataURL(e.upload);
      });
    }
    const data = await api("/api/skins",{method:"PUT",body:JSON.stringify(body)});
    appearance.items = data.items;
    appearance.revision = data.revision;
    $("skinPanel").close();
  } catch (err) {
    $("skinError").textContent = err.message;
  } finally {
    $("skinForm").inert = false;
    e.saving = false;
  }
}

function bindSkins() {
  bindCursors();
  $("profileList").addEventListener("error",event=>{
    if (event.target.matches(".profile-avatar img")) event.target.remove();
  },true);
  $("openSkin").onclick = ()=>openSkin(activeProfile()?.id);
  $("globalSkin").onclick = ()=>openSkin("global");
  $("profileSkin").onclick = ()=>openSkin(profiles.edit);
  $("skinScope").onchange = event=>{
    const e = appearance.editor;
    if (e.dirty && !confirm("放弃未保存的皮肤更改并切换范围？")) event.target.value = e.scope;
    else editSkin(event.target.value);
  };
  $("skinColors").onclick = event=>{
    const b = event.target.closest("[data-col]");
    if (b) changeSkin("color",b.dataset.col);
  };
  $("skinColor").oninput = event=>changeSkin("color",event.target.value);
  $("skinHex").oninput = event=>{
    if (event.target.validity.valid) changeSkin("color",event.target.value.toLowerCase());
  };
  $("skinForm").oninput = event=>{
    const el = event.target;
    if (el.type === "range") changeSkin(el.name,el.valueAsNumber);
    if (el.type === "radio") changeSkin(el.name,el.value);
  };
  $("chooseArt").onclick = ()=>$("skinFile").click();
  $("skinFile").onchange = event=>chooseArtwork(event.target.files[0]);
  $("removeArt").onclick = ()=>{
    const e = appearance.editor;
    discardUpload(e);
    delete e.skin.image;
    $("skinForm").elements.background.value = "solid";
    changeSkin("background","solid");
  };
  $("resetSkin").onclick = ()=>editSkin(appearance.editor.scope,true);
  $("skinForm").onsubmit = saveSkin;
  $("cancelSkin").onclick = $("closeSkin").onclick = ()=>$("skinPanel").close();
  $("skinPanel").oncancel = event=>{if (appearance.editor?.saving) event.preventDefault();};
  $("skinPanel").onclose = ()=>{
    discardUpload(appearance.editor);
    appearance.editor = null;
    setArt($("previewArt"),{...defaultArt,url:""});
    renderSources();
    renderFiles();
  };
  osDark.addEventListener("change",()=>{
    if (appearance.editor) return previewSkin();
    profileTheme();
    if (studio.page === "library") renderFiles();
  });
}
