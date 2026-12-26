// SPDX-License-Identifier: MPL-2.0
// Optional browser check: run with Node, Playwright and Chrome on a development machine.
// Serve only static files and an empty fixture; never contact a running workstation.
const assert = require("node:assert/strict");
const path = require("node:path");
const {chromium} = require("playwright");

async function check(browser) {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const root = path.resolve(__dirname, "../src/webui");
  const payloads = {config:{}, files:{files:[], sources:[]}, skins:{items:{}}, jobs:{jobs:[]}};
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url());
    const api = url.pathname.split("/api/")[1];
    if (url.origin === "http://guide.test" && req.method() === "GET") {
      if (api && Object.hasOwn(payloads, api) && req.frame() === page.mainFrame()) {
        return route.fulfill({json:payloads[api]});
      }
      if (url.pathname === "/" || url.pathname.startsWith("/assets/")) {
        return route.fulfill({path:path.join(root, path.basename(url.pathname) || "index.html")});
      }
    }
    errors.push(req.method()+" "+url);
    return route.abort();
  });

  await page.goto("http://guide.test/");
  await page.click("#guideSkip");
  await page.reload();
  await page.waitForSelector("#firstRecording");
  assert.equal(await page.isVisible("#guide"), false);
  await page.click("#openGuide");
  await page.fill("#guideSearch","排序");
  await page.getByRole("button",{name:"按时间重新编号"}).click();
  await page.waitForSelector("#guideFocus");
  assert.equal(await page.textContent("#guideStep"),"按时间重新编号");
  await page.keyboard.press("Escape");
  await page.waitForSelector("#guide",{state:"hidden"});
  await page.click("#openGuide");
  await page.click("#guideQuick");
  await page.waitForSelector("#guideFocus");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowLeft");
  assert.equal(await page.textContent("#guideStep"),"添加第一份录播");
  await page.click("#guideIndex");

  for (const [width,height] of [[1366,768],[900,565],[390,844]]) {
    await page.setViewportSize({width,height});
    await page.click("#guideFull");
    await page.waitForSelector("#guideFocus");
    const bad = await page.evaluate(async () => {
      const problems = [];
      const steps = guideChapters.flatMap(group=>group[2]);
      for (const [i,[scene,selector,title]] of steps.entries()) {
        if (i) $("guideNext").click();
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
        const doc = $("guideExample").firstChild.contentDocument;
        let target = doc.querySelector(selector);
        if (selector === "#sessionSeek" && !target.offsetWidth) target = doc.querySelector("#overviewCanvas");
        const r = target.getBoundingClientRect(), f = $("guideFocus").getBoundingClientRect();
        const tip = $("guideTip").getBoundingClientRect();
        const x = r.x + r.width/2, y = r.y + r.height/2;
        if ($("guideStep").textContent !== title || !r.width || !r.height ||
            x < f.left || x > f.right || y < f.top || y > f.bottom ||
            (tip.left < f.right && tip.right > f.left && tip.top < f.bottom && tip.bottom > f.top)) {
          problems.push({scene,selector,title});
        }
      }
      return problems;
    });
    assert.deepEqual(bad,[],width+"px: "+JSON.stringify(bad));
    await page.click("#guideIndex");
  }
  assert.deepEqual(errors,[]);
}

(async () => {
  const browser = await chromium.launch({channel:"chrome",headless:true});
  try { await check(browser); console.log("WebUI guide OK"); }
  finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
