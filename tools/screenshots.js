#!/usr/bin/env node
// Regenerates docs/images/*.png from the example project, using the fake Renode
// (no Renode installation needed).
//
//   npm install playwright && npx playwright install chromium   (once, if you don't have it)
//   node tools/screenshots.js
//
// Environment: PYTHON (default: python), PORT (default: 8799).

const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const OUT = path.join(ROOT, "docs", "images");
const PORT = process.env.PORT || "8799";
const PYTHON = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
const URL = `http://127.0.0.1:${PORT}/`;

async function waitForServer(timeoutMs = 20000) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    try { if ((await fetch(URL + "api/meta")).ok) return; } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error("server did not start");
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "renode-web-ui-shots-"));
  const server = spawn(PYTHON, ["-m", "renode_web_ui", "--no-browser", "--no-token", "--port", PORT,
    "--renode", path.join(ROOT, "tools", "fake_renode.py")], {
    cwd: ROOT, env: { ...process.env, RENODE_WEB_UI_HOME: home }, stdio: "inherit",
  });
  let browser;
  try {
    await waitForServer();
    browser = await chromium.launch();
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
    page.on("pageerror", (e) => console.error("page error:", e.message));
    await page.goto(URL);
    await page.waitForSelector("#tabs li");

    // load the example project through the API, as "Open…" would
    await page.evaluate(async (p) => {
      const res = await fetch("/api/project/open", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: p }),
      });
      const data = await res.json();
      window.renodeWebUi.setProject(data.project, data.path);
    }, path.join(ROOT, "examples", "projects", "stm32f4_demo.renode.json"));
    await page.click("#detect-periphs");
    await page.waitForFunction(() => /peripherals:/.test(document.querySelector("#periph-info").textContent));
    const hideToast = () => page.evaluate(() => document.getElementById("toast").classList.add("hidden"));

    await page.click("#tabs li[data-tab=hooks]");
    await page.waitForTimeout(600);
    await hideToast();
    await page.screenshot({ path: path.join(OUT, "editor.png") });

    await page.click("#tabs li[data-tab=script]");
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(OUT, "script.png") });

    await page.click("#quick-run");
    await page.waitForSelector("#run-pill.running", { timeout: 20000 });
    await page.waitForTimeout(3200);
    await page.fill(".panel:nth-child(2) .term-in input", "peripherals");
    await page.keyboard.press("Enter");
    await page.fill(".panel:nth-child(1) .term-in input", "hello");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(1500);
    await hideToast();
    await page.screenshot({ path: path.join(OUT, "run.png") });
    await page.click("#quick-stop");
    await page.waitForSelector("#run-pill.idle", { timeout: 10000 });
    console.log(`Screenshots written to ${OUT}`);
  } finally {
    if (browser) await browser.close();
    server.kill();
  }
})().catch((e) => { console.error(e); process.exit(1); });
