// SPDX-License-Identifier: MPL-2.0
// The order is the on-disk layout of the 5 x 3 PNG atlas. Keep existing slots fixed.
const cursorRoles = [
  ["default","正常选择","arrow","normal","aero_arrow"],
  ["pointer","链接选择","link","hand","aero_link"],
  ["text","文本选择","ibeam","beam","aero_text"],
  ["crosshair","精准选择","精确选择","precision","cross","aero_cross"],
  ["move","移动","sizeall","aero_move"],
  ["ew-resize","水平调整大小","水平调整","sizewe","horizontal","aero_ew"],
  ["ns-resize","垂直调整大小","垂直调整","sizens","vertical","aero_ns"],
  ["nwse-resize","沿对角线调整1","对角线调整1","sizenwse","aero_nwse"],
  ["nesw-resize","沿对角线调整2","对角线调整2","sizenesw","aero_nesw"],
  ["not-allowed","不可用","no","unavailable","aero_unavail"],
  ["progress","后台运行","working","appstarting","aero_working"],
  ["wait","忙","busy","aero_busy"],
  ["help","帮助选择","aero_helpsel"],
  ["pen","手写","handwriting","aero_pen"],
  ["alternate","候选","候选选择","uparrow","aero_up"]
];
const cursorTile = 128;
const cursorDefaults = {size:40};
const cursorView = {ticket:0};

function cursorCanvas(width, height) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

function firstCursorFrame(bytes) {
  const view = new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  const tag = i => view.getUint32(i);
  if (tag(0) !== 0x52494646 || tag(8) !== 0x41434f4e) throw new Error("无效的 ANI 文件。");
  // Some cursor editors include the RIFF header in the length. Still bound each inner chunk.
  const declared = view.getUint32(4,true);
  const end = declared===bytes.length ? declared : 8+declared;
  if (end > bytes.length) throw new Error("ANI 文件不完整。");
  function* chunks(start, limit) {
    for (let i=start; i+8<=limit;) {
      const n = view.getUint32(i+4,true);
      if (i+8+n > limit) throw new Error("指针帧不完整。");
      yield [tag(i),i+8,i+8+n];
      i += 8+n+(n%2);
    }
  }
  for (const [type,at,to] of chunks(12,end)) {
    if (type !== 0x4c495354 || at+4 > to || tag(at) !== 0x6672616d) continue; // LIST fram
    for (const [frame,a,b] of chunks(at+4,to)) {
      if (frame === 0x69636f6e) return bytes.subarray(a,b); // icon
    }
  }
  throw new Error("未找到可读取的指针帧。");
}

function cursorImage(bytes, png) {
  const view = new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  const u16 = offset => view.getUint16(offset,true);
  const u32 = offset => view.getUint32(offset,true);
  const isPng = at => view.getUint32(at) === 0x89504e47 && view.getUint32(at+4) === 0x0d0a1a0a;
  if (png) {
    if (!isPng(0) || view.getUint32(16)>512 || view.getUint32(20)>512) {
      throw new Error("PNG 指针最大为 512 × 512。");
    }
    return {image:new Blob([bytes],{type:"image/png"}), x:0, y:0};
  }
  const count = u16(4), format = u16(2);
  if (u16(0)!==0 || ![1,2].includes(format) || !count || count>64 || bytes.length<6+16*count) {
    throw new Error("无效的 CUR 图像。");
  }
  let entry = 6;
  const area = i => (bytes[i]||256)*(bytes[i+1]||256);
  for (let i=1; i<count; i++) if (area(6+i*16)>area(entry)) entry=6+i*16;
  const w=bytes[entry]||256, h=bytes[entry+1]||256;
  const x=format===2 ? u16(entry+4) : 0, y=format===2 ? u16(entry+6) : 0;
  const length=u32(entry+8), at=u32(entry+12);
  if (x>=w || y>=h || at<6+count*16 || length<24 || at+length>bytes.length) throw new Error("指针尺寸或点击位置无效。");
  const embedded = isPng(at);
  if (embedded ? view.getUint32(at+16)!==w || view.getUint32(at+20)!==h :
      length<40 || u32(at)<40 || u32(at+4)!==w || u32(at+8)!==h*2) {
    throw new Error("不支持此指针图像格式。");
  }
  // CUR and ICO share the pixel payload, but CUR stores its hotspot instead of planes/bpp.
  // Let the browser decode the image and transparency mask, never load an installer.
  const header = new Uint8Array(22);
  header.set(bytes.subarray(entry,entry+16),6);
  const out = new DataView(header.buffer);
  out.setUint16(2,1,true);
  out.setUint16(4,1,true);
  out.setUint16(10,1,true);
  out.setUint16(12,embedded ? 32 : u16(at+14),true);
  out.setUint32(18,22,true);
  return {image:new Blob([header,bytes.subarray(at,at+length)],{type:"image/x-icon"}), x,y};
}

async function importCursorPack(files) {
  const candidates = Array.from(files).filter(f => /\.(ani|cur|png)$/i.test(f.name));
  const chosen = new Map();
  for (const f of candidates) {
    const stem = f.name.replace(/\.[^.]+$/,"").trim().toLowerCase();
    const role = candidates.length===1 ? "default" : cursorRoles.find(names => names.includes(stem))?.[0];
    if (!role) continue;
    if (chosen.has(role)) throw new Error(`有多份同类指针，请只选一套：${f.name}`);
    if (f.size>2*1024*1024) throw new Error(`指针文件超过 2 MB：${f.name}`);
    chosen.set(role,f);
  }
  if (!chosen.has("default")) throw new Error("未找到“正常选择”或 arrow 指针，请选一套指针或单个文件。");
  const tile = cursorTile;
  const atlas = cursorCanvas(5*tile,3*tile);
  const ctx = atlas.getContext("2d");
  const hotspots = {};
  for (const [index,[role]] of cursorRoles.entries()) {
    const f = chosen.get(role);
    if (!f) continue;
    let url;
    try {
      let bytes = new Uint8Array(await f.arrayBuffer());
      if (/\.ani$/i.test(f.name)) bytes = firstCursorFrame(bytes);
      const {image,x,y} = cursorImage(bytes,/\.png$/i.test(f.name));
      const img = new Image();
      url = URL.createObjectURL(image);
      img.src = url;
      await img.decode();
      const scale = tile / Math.max(img.width,img.height);
      const left = index%5 * tile, top = Math.floor(index/5) * tile;
      ctx.drawImage(img,left,top,img.width*scale,img.height*scale);
      const pixels = ctx.getImageData(left,top,tile,tile).data;
      if (!pixels.some((v,i)=>i%4===3 && v>=32)) throw new Error("图像完全透明。");
      hotspots[role] = [x,y].map(n => Math.min(tile-1,Math.round(n*scale)));
    } catch (err) {
      throw new Error(`无法读取 ${f.name}：${err instanceof RangeError ? "文件不完整。" : err.message}`);
    } finally {
      if (url) URL.revokeObjectURL(url);
    }
  }
  const main = chosen.get("default");
  const folder = main.webkitRelativePath?.split("/").at(-2);
  return {name:(folder || (chosen.size===1 ? main.name : "自定义指针")).slice(0,80),
    hotspots,data:atlas.toDataURL("image/png").split(",")[1]};
}

function resolveCursors(scope, draft, base) {
  const inherited = scope!=="global" && (!draft.cursor || draft.cursor==="inherit");
  const skin = inherited ? base : draft;
  if (skin.cursor!=="custom") return null;
  const pending = appearance.editor;
  const upload = !inherited && pending?.scope===scope && pending.cursorUpload;
  const pack = upload || skin.cursorPack;
  if (!pack) return null;
  return {size:skin.cursorSize ?? cursorDefaults.size, pack,
    src:upload ? "data:image/png;base64,"+upload.data : artUrl(pack.image)};
}

function clearCursors() {
  const root = document.documentElement;
  root.classList.remove("custom-cursors");
  for (const [role] of cursorRoles) root.style.removeProperty("--cursor-"+role);
  $("cursorSamples").replaceChildren();
}

async function paintCursors(config) {
  if (cursorView.pack===config?.pack && cursorView.size===config?.size && cursorView.panel===!!appearance.editor) return;
  const ticket = ++cursorView.ticket;
  cursorView.pack = config?.pack;
  cursorView.size = config?.size;
  cursorView.panel = !!appearance.editor;
  if (!config) { clearCursors(); return; }
  const {src,size,pack} = config;
  const img = new Image();
  img.src = src;
  try {
    await img.decode();
    if (ticket!==cursorView.ticket) return;
    if (img.width!==5*cursorTile || img.height!==3*cursorTile) throw new Error("图集尺寸无效。");
    clearCursors();
    const root = document.documentElement;
    const canvas = cursorCanvas(size,size);
    const ctx = canvas.getContext("2d");
    ctx.imageSmoothingQuality="high";
    for (const [i,[role,label]] of cursorRoles.entries()) {
      if (!pack.hotspots[role]) continue;
      ctx.clearRect(0,0,size,size);
      ctx.drawImage(img,i%5*cursorTile,Math.floor(i/5)*cursorTile,cursorTile,cursorTile,0,0,size,size);
      const url = canvas.toDataURL();
      const point = pack.hotspots[role].map(n=>Math.min(size-1,Math.round(n*size/cursorTile)));
      const cursor = `url("${url}") ${point.join(" ")}, ${i<13 ? role : "default"}`;
      root.style.setProperty("--cursor-"+role,cursor);
      if (appearance.editor) {
        const sample = new Image();
        sample.src = url;
        sample.alt = sample.title = label;
        sample.style.cursor = `var(--cursor-${role})`;
        $("cursorSamples").append(sample);
      }
    }
    root.classList.add("custom-cursors");
  } catch {
    if (ticket!==cursorView.ticket) return;
    clearCursors();
    cursorView.pack = null;
    if (appearance.editor) $("skinError").textContent = "指针加载失败，已使用系统指针。";
  }
}

function previewCursorControls(e, resolved) {
  const own = e.skin.cursor==="custom";
  $("cursorControls").hidden = !own;
  $("cursorSamples").hidden = !resolved;
  $("cursorSizing").hidden = $("removeCursors").hidden = !own || !resolved;
  $("cursorName").textContent = resolved ? `${resolved.pack.name} · ${Object.keys(resolved.pack.hotspots).length} 款` : "";
  const slider = $("cursorSize");
  slider.value = e.skin.cursorSize ?? cursorDefaults.size;
  slider.nextElementSibling.value = slider.value+" px";
  $("saveSkin").disabled ||= own && !resolved;
  for (const id of ["chooseArt","chooseCursorFolder","chooseCursorFiles","removeCursors","removeArt"]) {
    $(id).disabled = !!e.loading;
  }
}

function bindCursors() {
  for (const pick of ["CursorFolder","CursorFiles"]) {
    const input = $("skin"+pick);
    $("choose"+pick).onclick = () => input.click();
    input.onchange = async () => {
      const e = appearance.editor;
      const files = Array.from(input.files);
      input.value = "";
      if (!e || e.loading || !files.length) return;
      e.loading = true;
      previewSkin();
      try {
        const pack = await importCursorPack(files);
        if (appearance.editor!==e) return;
        e.cursorUpload = pack;
        $("skinForm").elements.cursor.value = "custom";
        changeSkin("cursor","custom");
      } catch (error) {
        if (appearance.editor===e) $("skinError").textContent = error.message;
      } finally {
        e.loading = false;
        if (appearance.editor===e) previewSkin();
      }
    };
  }
  $("removeCursors").onclick = () => {
    const e = appearance.editor;
    delete e.skin.cursorPack;
    delete e.cursorUpload;
    $("skinForm").elements.cursor.value = "system";
    changeSkin("cursor","system");
  };
}
