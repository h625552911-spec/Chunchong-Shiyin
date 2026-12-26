// SPDX-License-Identifier: MPL-2.0
function bindGuide() {
  const dialog = $("guide"), stage = $("guideStage"), menu = $("guideMenu");
  const example = $("guideExample"), focus = $("guideFocus"), tip = $("guideTip");
  const search = $("guideSearch"), topics = $("guideTopics");
  const seenKey = "chunchong-shiyin.guide.seen";
  const full = guideChapters.flatMap(([chapter,,steps]) =>
    steps.map(([scene,target,title,body,quick]) => ({chapter,scene,target,title,body,quick})));
  const quick = full.filter(step => step.quick);
  let route = full, index = 0, frame, lastLink, layoutFrame, ready = false;

  function directory() {
    const query = search.value.trim().toLowerCase();
    let offset = 0;
    topics.replaceChildren();
    for (const [chapter, glyph, steps] of guideChapters) {
      const group = document.createElement("details");
      const links = document.createElement("div");
      links.className = "guide-links";
      for (const [,,title,body] of steps) {
        const position = offset++;
        if (query && ![chapter,title,body].join(" ").toLowerCase().includes(query)) continue;
        const link = document.createElement("button");
        link.className = "flat";
        link.innerHTML = `${escapeHtml(title)}${icon("ChevronRight")}`;
        link.onclick = () => start(full, position, link);
        links.append(link);
      }
      if (!links.childElementCount) continue;
      group.innerHTML = `<summary>${icon(glyph)}<strong>${chapter}</strong>
        <small>${links.childElementCount} 项</small>${icon("ChevronRight")}</summary>`;
      group.open = !!query;
      group.append(links);
      topics.append(group);
    }
    if (!topics.childElementCount) topics.innerHTML = "<p>没有找到相关功能。试试“编号”“波形”或“导出”。</p>";
    topics.scrollTop = 0;
  }

  function position() {
    if (!dialog.open || stage.hidden || !ready) return;
    const step = route[index];
    const rect = frame.contentWindow.showGuideScene(step.scene, step.target, {
      mode: document.documentElement.dataset.mode || "light",
      color: document.documentElement.style.getPropertyValue("--tint") || "teal"
    });
    if (!rect?.width || !rect.height) {
      focus.hidden = true;
      delete tip.dataset.side;
      tip.removeAttribute("style");
      return;
    }
    const w = example.clientWidth, h = example.clientHeight;
    const x = clamp(rect.left - 4, 4, w - 12), y = clamp(rect.top - 4, 4, h - 12);
    const right = clamp(rect.right + 4, x + 8, w - 4), bottom = clamp(rect.bottom + 4, y + 8, h - 4);
    Object.assign(focus.style, {left:x+"px", top:y+"px", width:right-x+"px", height:bottom-y+"px"});
    focus.hidden = false;
    if (getComputedStyle(tip).position !== "absolute") {
      tip.removeAttribute("style");
      delete tip.dataset.side;
      return;
    }
    const cx = (x + right) / 2;
    const left = clamp(cx - tip.offsetWidth / 2, 12, w - tip.offsetWidth - 12);
    const below = h - bottom >= tip.offsetHeight + 32 || h - bottom >= y;
    const top = below ? bottom + 18 : y - tip.offsetHeight - 18;
    tip.style.left = left+"px";
    tip.style.top = clamp(top, 12, h - tip.offsetHeight - 12)+"px";
    tip.dataset.side = below ? "below" : "above";
    tip.style.setProperty("--arrow",clamp(cx-left, 20, tip.offsetWidth-20)+"px");
  }

  function scheduleLayout() {
    cancelAnimationFrame(layoutFrame);
    layoutFrame = requestAnimationFrame(position);
  }
  const observer = new ResizeObserver(scheduleLayout);

  function stepTo(n) {
    index = n;
    const step = route[n];
    $("guideCount").textContent = `示例 · ${step.chapter} · ${n+1} / ${route.length}`;
    $("guideStep").textContent = step.title;
    $("guideBody").textContent = step.body;
    $("guideProgress").firstElementChild.style.width = (n+1)/route.length*100 + "%";
    $("guidePrev").disabled = n === 0;
    $("guideNext").firstElementChild.textContent = n === route.length-1 ? "完成" : "下一步";
    tip.scrollTop = 0;
    scheduleLayout();
  }

  function start(list, n, trigger) {
    lastLink = trigger;
    route = list;
    menu.hidden = true;
    stage.hidden = false;
    focus.hidden = true;
    frame = document.createElement("iframe");
    frame.title = "只读示例工作台";
    frame.tabIndex = -1;
    frame.onload = event => {
      if (event.target !== frame || stage.hidden) return;
      if (!frame.contentWindow.showGuideScene) {
        showMenu();
        $("guideTitle").textContent = "示例加载失败，请刷新重试";
        return;
      }
      ready = true;
      observer.observe(example);
      scheduleLayout();
    };
    frame.src = "/assets/index.html#guide-example";
    example.replaceChildren(frame);
    stepTo(n);
    $("guideNext").focus({preventScroll:true});
  }

  function showMenu() {
    ready = false;
    observer.disconnect();
    cancelAnimationFrame(layoutFrame);
    example.replaceChildren();
    frame = null;
    stage.hidden = true;
    menu.hidden = false;
    tip.removeAttribute("style");
    delete tip.dataset.side;
    if (dialog.open) lastLink?.focus({preventScroll:true});
  }

  function open() {
    if (dialog.open) return;
    $("guideTitle").textContent = "欢迎使用春虫拾音";
    search.value = "";
    directory();
    dialog.showModal();
  }

  $("guideQuick").querySelector("span").textContent = quick.length + " 步";
  $("guideFull").querySelector("span").textContent = guideChapters.length + " 章";
  $("guideQuick").onclick = e => start(quick, 0, e.currentTarget);
  $("guideFull").onclick = e => start(full, 0, e.currentTarget);
  $("guideIndex").onclick = showMenu;
  $("guidePrev").onclick = () => stepTo(index-1);
  $("guideNext").onclick = () => index === route.length-1 ? dialog.close() : stepTo(index+1);
  for (const id of ["guideSkip","guideExit","guideClose"]) $(id).onclick = () => dialog.close();
  dialog.onclose = showMenu;
  dialog.onkeydown = e => {
    if (stage.hidden || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    if (!e.repeat) $(e.key === "ArrowRight" ? "guideNext" : "guidePrev").click();
  };
  search.oninput = directory;
  $("openGuide").onclick = open;
  try {
    if (localStorage.getItem(seenKey)) return;
    localStorage.setItem(seenKey,"1");
  } catch { return; }
  open();
}
