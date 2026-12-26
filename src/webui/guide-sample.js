// SPDX-License-Identifier: MPL-2.0
// Render the real controls in an inert, separate document. No live jobs, media or API calls.
function showGuideScene(scene, selector, theme) {
  if (!isGuideSample) return;
  if (!state.files.length) {
    appearance.items.global = {...skinDefaults("global"), ...theme};
    state.settings = {
      "batch-size":128, "energy-ratio":0.02, "max-segment-length":600,
      "min-music-length":40, "final-min-length":60, "connect-gap":10,
      "start-padding":1, "end-padding":4, "webui-seek-step":0.2,
      "webui-undo-history-limit":20, "music-recognition-enabled":true,
      "music-recognition-concurrency":2, "low-spec-preview-video-maxrate-kbps":700, outdir:""
    };
    const folder = "D:\\录播\\春日歌回";
    state.sources = [{id:"folder",path:folder,type:"folder",status:"ok",mediaCount:3,profileId:"spring"}];
    state.files = ["春日歌回_上半场.flv","春日歌回_下半场.flv","周末点唱.wav"].map((name,i) => ({
      id:"file"+i, name, displayPath:folder+"\\"+name, sourceId:"folder", sourceType:"external",
      profileId:"spring", size:(3-i)*810000000, modified:1774401000-86400*i
    }));
    profiles.rows = [{id:"spring",name:"春日歌回",sourceIds:["folder"],color:"inherit",settings:{}}];
    $("settingsProfile").add(new Option("春日歌回","spring",true,true));
    studio.last = state.files[0].id;
    studio.revision = "example";
    state.waveform = Array.from({length:2400}, (_,i) =>
      (.4+.3*Math.sin(i*.033)+.2*Math.cos(i*.076)) * (.6+.4*Math.cos(i*4.7)) * (i%640<90 ? .05 : 1));
    bindJoins();
    renderSources();
  }
  if (document.body.dataset.scene !== scene) {
    document.body.dataset.scene = scene;
    for (const dialog of all("dialog[open]")) dialog.close();
    appearance.editor = null;
    delete appearance.items.spring;
    const review = ["review","new","volumes","insights","table","number","agent"].includes(scene);
    const settings = scene === "settings" || scene === "smooth";
    const exporting = scene === "export" || scene === "whole";
    const fresh = scene === "new";
    state.lowSpecPreviewMode = scene === "smooth";
    state.selected = state.files[0];
    state.selected.hasDraft = !fresh && scene !== "library";
    state.files[2].hasDraft = true;
    state.files[2].segmentCount = 2;
    state.selected.segmentCount = 3;
    state.selected.parts = scene === "volumes" ? [{start:0,duration:450},{start:450,duration:450}] : null;
    state.duration = fresh ? 0 : 900;
    state.scrub = {time:95};
    state.draftSettings = fresh ? null : state.settings;
    state.segments = fresh ? [] : ["风吹过山谷","雨后车站","未寄出的信"].map((name,i) => ({
      id:"s"+i, name, sourceName:"春日歌回_上半场",sequence:defaultSequence(scene==="number" ? [0,2,1][i] : i),
      start:[48,310,584][i], end:[278,523,862][i], source:"auto",
      review:{flags:i===1?["speech"]:[],matches:[{title:name,start:100,artist:"小春"}]}
    }));
    state.selectedSegmentId = fresh ? null : "s0";
    studio.table = scene === "table";
    studio.notes = scene === "agent" ? [{segmentId:"s0",start:48,end:278,verdict:"singing",note:"前奏完整，尾音后是说话。"}] : [];
    state.histories.set(state.selected.id, {past:[{}],future:[]});
    insights.data = {
      fileId:state.selected.id, revision:studio.revision, available:true, tags:[], leadIns:[],
      missed:[{start:523,end:582,nextId:"s2",music:98,vocal:69,speech:4}],
      gaps:[{leftId:"s0",rightId:"s1",start:278,end:310,reason:"shortPause"}]
    };
    studio.joins = scene === "joined" ? [{}] : [];
    state.checkedFileIds = new Set(["batch","join"].includes(scene) ? ["file0","file1"] : []);
    $("selectedName").textContent = state.selected.name;
    $("selectedMeta").textContent = "春日歌回 · 示例录播";
    $("sourceTree").open = true;
    $("serverBadge").textContent = "示例录播";
    renderJobPanel();
    pageView(review ? "review" : settings ? "settings" : exporting ? "export" : "library");
    $("library").classList.toggle("first-run",scene==="empty");
    $("firstRecording").hidden = scene!=="empty";
    if (scene === "empty") {
      $("profileList").replaceChildren();
      $("sourceTree").hidden = true;
    } else if (studio.page === "library") renderSources();
    if (review) {
      $("emptyPlayer").hidden = !fresh;
      $("mediaPlayer").poster = "/assets/chunchong.png";
      $("mediaPlayer").classList.add("guide-poster");
      $("sessionSeek").hidden = $("volumeIndex").hidden = !state.selected.parts;
      $("volumeIndex").textContent = "1/2 卷";
      $("sessionSeek").max = state.duration;
      setDetailWindow(0, 300);
      showInsights(scene === "insights");
      renderSegments();
      if (!fresh) {
        $("previewButton").hidden = true;
        for (const b of all(".transport button, .transport input, #setInPointButton, #setOutPointButton, [data-hear]")) b.disabled = false;
      }
    } else if (exporting) {
      const whole = scene === "whole";
      $("exportTitle").textContent = whole ? "整体导出 · 3 段" : "导出第 01 段";
      $("exportSummary").textContent = state.selected.name;
      $("exportDir").value = "D:\\切片";
      $("defaultOutput").hidden = true;
      $("moveSource").closest("label").hidden = !whole;
      for (const input of all(".export-format,.filename-field")) input.checked = ["mp3","sequence","name"].includes(input.value);
      $("manifestTitle").textContent = "预计写入";
      $("outputDirDisplay").textContent = "D:\\切片\\春日歌回_上半场";
      $("planFiles").innerHTML = state.segments.slice(0,whole ? 3 : 1).map(s =>
        `<div>${icon("Files")}${s.sequence}_${s.name}.mp3</div>`).join("") +
        (whole ? `<div class="good">${icon("FileDown")}附带便携草稿</div>` : "");
      $("cutButton").textContent = whole ? "整体导出" : "导出本段";
      studio.planned = "example";
      updateActionButtons();
    } else if (scene === "jobs") {
      state.jobs.demo = {kind:"analyze-batch",title:"批量分段",status:"interrupted",message:"任务中断",progress:50,
        items:[{status:"completed",name:state.files[0].name},{status:"interrupted",name:state.files[1].name}]};
      $("jobPanel").showModal();
      renderJobPanel();
      delete state.jobs.demo;
    } else if (scene === "profile") {
      openProfile("spring");
    } else if (scene === "join") {
      $("joinFiles").click();
    } else if (scene === "skin") {
      $("skinScope").replaceChildren(new Option("全局默认","global"),new Option("春日歌回","spring"));
      appearance.items.spring = {...skinDefaults("spring"),background:"image",cursor:"custom"};
      editSkin("spring");
      $("artParameters").hidden = false;
      $("skinPanel").showModal();
    } else if (scene === "package") {
      if (!$("samplePackage")) {
        const list = document.createElement("dialog");
        list.id = "samplePackage";
        list.innerHTML = `<h2>一键包目录 · 示例</h2>` + Object.entries({
          Start:"start-webui.bat", Smooth:"start-webui-low-spec.bat", Auto:"run-bilisegment-once.bat",
          Flatten:"flatten-output.bat", Cli:"ocs.bat", Mcp:"start-mcp.bat", Docs:"AGENT-API.md"
        }).map(([id,name])=>`<div class="bar" id="sample${id}">${icon("Files")}${name}</div>`).join("");
        document.body.append(list);
      }
      $("samplePackage").showModal();
    }
  }
  if (studio.page === "review") renderTimelines();
  let el = document.querySelector(selector);
  if (selector === "#sessionSeek" && !el?.offsetWidth) el = $("overviewCanvas");
  if (!el) return null;
  if (el.matches("input")) el = el.closest("label") || el;
  el.scrollIntoView({block:"center",inline:"nearest",behavior:"instant"});
  return el.getBoundingClientRect();
}
