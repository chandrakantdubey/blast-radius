// Records one video clip per scene with Playwright (Chromium), against the live deployment.
// Usage (repo root): NODE_PATH=frontend/node_modules node docs/video/record.cjs
// Needs build/video/audio/durations.json from make_audio.py. Writes build/video/clips/*.webm and offsets.json.
const fs = require("fs");
const path = require("path");
const { chromium } = require("@playwright/test");

const ROOT = path.resolve(__dirname, "../..");
const spec = JSON.parse(fs.readFileSync(path.join(__dirname, "scenes.json"), "utf8"));
const durations = JSON.parse(fs.readFileSync(path.join(ROOT, "build/video/audio/durations.json"), "utf8"));
const CLIPS = path.join(ROOT, "build/video/clips");
const W = 1920, H = 1080;
const LEAD = 0.35, TAIL = 0.65; // seconds of picture before and after the narration
const only = process.argv[2];

const CURSOR = `
(() => {
  if (document.getElementById("__cursor")) return;
  const c = document.createElement("div");
  c.id = "__cursor";
  c.style.cssText = "position:fixed;z-index:2147483647;left:-40px;top:-40px;width:22px;height:22px;border-radius:50%;" +
    "background:rgba(255,107,91,.35);border:2px solid #ff6b5b;pointer-events:none;transform:translate(-50%,-50%);transition:transform .12s";
  document.documentElement.appendChild(c);
  addEventListener("mousemove", (e) => { c.style.left = e.clientX + "px"; c.style.top = e.clientY + "px"; }, true);
  addEventListener("mousedown", () => { c.style.transform = "translate(-50%,-50%) scale(.7)"; }, true);
  addEventListener("mouseup", () => { c.style.transform = "translate(-50%,-50%)"; }, true);
})();`;

function callout(page, text) {
  return page.evaluate((t) => {
    let el = document.getElementById("__callout");
    if (!el) {
      el = document.createElement("div");
      el.id = "__callout";
      el.style.cssText = "position:fixed;z-index:2147483646;top:250px;left:calc(50% - 90px);transform:translateX(-50%);max-width:900px;" +
        "background:#0f1b31;color:#eef2f9;border:1px solid rgba(255,255,255,.2);border-left:5px solid #ff6b5b;" +
        "border-radius:10px;padding:10px 18px;font:500 19px/1.35 Inter,'Noto Sans',system-ui,sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.25);" +
        "transition:opacity .3s;opacity:0";
      document.documentElement.appendChild(el);
    }
    el.textContent = t;
    requestAnimationFrame(() => (el.style.opacity = "1"));
  }, text);
}

function hideCallout(page) {
  return page.evaluate(() => {
    const el = document.getElementById("__callout");
    if (el) el.style.opacity = "0";
  });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function glide(page, locator) {
  await locator.scrollIntoViewIfNeeded();
  const box = await locator.boundingBox();
  if (!box) throw new Error("no box for locator");
  await page.mouse.move(box.x + Math.min(box.width / 2, 120), box.y + box.height / 2, { steps: 28 });
  await sleep(180);
}

async function click(page, locator) {
  await glide(page, locator);
  await locator.click();
}

// Each action receives (page, t) where t() is seconds since the scene start; it must not exceed the scene length.
const ACTIONS = {
  async landing(page, t) {
    await sleep(400);
    await glide(page, page.locator(".kpis > div").nth(1));
    await sleep(1300);
    await glide(page, page.locator(".start").first());
  },
  setupTrace: null,
  async trace(page, t) {
    await sleep(300);
    await click(page, page.locator(".start").first());
    await page.getByTestId("graph").waitFor();
    await sleep(900);
    await callout(page, "Cypher on Relate: shortestPath from each Service to each affected version, following only that service's lockfile edges");
    await glide(page, page.locator(".centre-head"));
    while (t() < 8.4) await sleep(100);
    await hideCallout(page);
    while (t() < 9.6) await sleep(100);
    await click(page, page.locator(".path").first());
  },
  async setupInspect(page) {
    await page.locator(".start").nth(3).waitFor();
    await page.locator(".start").first().click();
    await page.getByTestId("graph").waitFor();
    await page.locator(".path").first().click();
    await sleep(700);
  },
  async inspect(page, t) {
    await sleep(200);
    await click(page, page.getByRole("tab", { name: "Inspect" }));
    await sleep(300);
    await click(page, page.getByRole("list", { name: "Nodes in the graph" }).getByRole("button", { name: /^couchdb-fauxton/ }));
    await sleep(400);
    await glide(page, page.locator(".kv").filter({ hasText: "sha256" }));
  },
  async shared(page, t) {
    await sleep(200);
    await click(page, page.getByRole("navigation", { name: "Views" }).getByRole("button", { name: /Shared exposure/ }));
    await page.locator("table tbody tr").first().waitFor();
    await callout(page, "Q-R3 rows grouped by advisory: how many services each one reaches, and through which version");
    while (t() < 3.5) await sleep(100);
    await hideCallout(page);
    while (t() < 3.9) await sleep(100);
    const group = page.getByRole("group", { name: "Filters" });
    await click(page, group.locator("label", { hasText: "CRITICAL" }));
    await sleep(500);
    await click(page, group.locator("label", { hasText: /^npm$/ }));
  },
  async fix(page, t) {
    await sleep(200);
    await click(page, page.locator(".start").nth(1));
    await page.getByTestId("graph").waitFor();
    await page.locator(".step.active").waitFor();
    await sleep(300);
    await page.locator(".step.active").evaluate((el) => el.scrollIntoView({ block: "center", behavior: "smooth" }));
    await sleep(600);
    await callout(page, "Greedy plan: each step is the upgrade that fully clears the most service–advisory pairs");
    await glide(page, page.locator(".step.active"));
    while (t() < 5.5) await sleep(100);
    await glide(page, page.locator(".graph-wrap"));
    while (t() < 9.3) await sleep(100);
    await glide(page, page.locator(".fixplan .note"));
  },
};

async function recordScene(browser, scene) {
  const dur = durations[scene.id] + LEAD + TAIL;
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, recordVideo: { dir: CLIPS, size: { width: W, height: H } } });
  const created = Date.now();
  const page = await ctx.newPage();
  await page.addInitScript(CURSOR);
  if (scene.kind === "slide") {
    await page.goto("file://" + path.join(__dirname, "slides.html") + "?s=" + scene.slide);
    await sleep(500);
  } else {
    await page.goto(spec.base_url + "/");
    await page.locator(".start").nth(3).waitFor();
    await page.waitForLoadState("networkidle");
    const setup = ACTIONS["setup" + scene.action[0].toUpperCase() + scene.action.slice(1)];
    if (setup) await setup(page);
    await page.mouse.move(W / 2, H / 2);
    await sleep(300);
  }
  const start = Date.now();
  const t = () => (Date.now() - start) / 1000;
  if (scene.kind === "slide") await page.evaluate(() => window.go());
  else await ACTIONS[scene.action](page, t);
  const left = dur - t();
  if (left < 0) console.warn(`${scene.id}: actions overran by ${(-left).toFixed(2)}s`);
  await sleep(Math.max(0, left) * 1000 + 300);
  const video = page.video();
  await ctx.close();
  const file = path.join(CLIPS, `${scene.id}.webm`);
  fs.renameSync(await video.path(), file);
  return { file, offset: (start - created) / 1000, duration: dur };
}

(async () => {
  fs.mkdirSync(CLIPS, { recursive: true });
  const browser = await chromium.launch({ executablePath: process.env.PW_CHROMIUM || undefined });
  const offsetsFile = path.join(CLIPS, "offsets.json");
  const offsets = fs.existsSync(offsetsFile) ? JSON.parse(fs.readFileSync(offsetsFile, "utf8")) : {};
  for (const scene of spec.scenes) {
    if (only && scene.id !== only) continue;
    const r = await recordScene(browser, scene);
    offsets[scene.id] = { offset: r.offset, duration: r.duration };
    console.log(`${scene.id}: offset ${r.offset.toFixed(2)}s, length ${r.duration.toFixed(2)}s`);
  }
  fs.writeFileSync(offsetsFile, JSON.stringify(offsets, null, 2));
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
