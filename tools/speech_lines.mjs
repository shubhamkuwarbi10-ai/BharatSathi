// Makes data/speech/fixed-lines.txt: the lines the app says aloud that are the same on every case,
// so `python -m backend.tts_premake` can make their audio at build time (backend/tts_premake.py).
//
//   1. Run the app locally with the Piper voice and at least two demo cases:
//        python -m backend.seed --reset
//        uvicorn backend.main:app --port 8010
//   2. node tools/speech_lines.mjs http://127.0.0.1:8010
//
// It opens every screen of two different cases in headless Chrome (no npm packages: Node's own
// fetch and WebSocket drive Chrome's DevTools protocol) and records what each screen sends to
// /api/tts/prepare (js/listen.js). A line both walks sent is a fixed line; a line only one sent
// belongs to that case and is left out. Chrome: CHROME env var, else the usual Windows/Linux/macOS path.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const BASE = (process.argv[2] || "http://127.0.0.1:8010").replace(/\/$/, "");
const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "data", "speech", "fixed-lines.txt");
const CHROMES = [
  process.env.CHROME, "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "/usr/bin/google-chrome", "/usr/bin/chromium", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
].filter(Boolean);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Records the parts each /api/tts/prepare call sends, before the app's own code runs.
const RECORDER = `(() => {
  window.__lines = [];
  const real = window.fetch.bind(window);
  window.fetch = (url, init) => {
    if (String(url).endsWith("/api/tts/prepare") && init && init.body) {
      try { window.__lines.push(...JSON.parse(init.body).texts); } catch {}
    }
    return real(url, init);
  };
})();`;

async function chrome() {
  const path = CHROMES.find((p) => existsSync(p));
  if (!path) throw new Error("Chrome not found: set the CHROME environment variable");
  const profile = mkdtempSync(join(tmpdir(), "speech-lines-"));
  const port = 9800 + Math.floor(Math.random() * 150);
  const proc = spawn(path, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
    "--no-first-run", "--mute-audio", "--window-size=390,844", "about:blank"], { stdio: "ignore" });
  let tab;
  for (let i = 0; i < 100 && !tab; i += 1) {
    try { tab = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === "page"); } catch {}
    if (!tab) await sleep(100);
  }
  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  let id = 0;
  const waiting = new Map();
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.id && waiting.has(msg.id)) { waiting.get(msg.id)(msg); waiting.delete(msg.id); }
  };
  const send = (method, params = {}) => new Promise((resolve) => {
    id += 1; waiting.set(id, resolve); ws.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result.result.value;
  const close = async () => { await send("Browser.close"); proc.kill(); await sleep(300); rmSync(profile, { recursive: true, force: true }); };
  await send("Page.enable");
  await send("Page.addScriptToEvaluateOnNewDocument", { source: RECORDER });
  return { send, evaluate, close };
}

// Every screen of one case, plus Home and the new-case steps; returns the lines in the order sent.
async function walk(browser, c) {
  const hashes = ["#/", "#/new", `#/case/${c.id}`];
  for (let n = 1; n <= c.demands; n += 1) hashes.push(`#/case/${c.id}/demand/${n}`);
  hashes.push(`#/case/${c.id}/result`, `#/case/${c.id}/feedback`, `#/case/${c.id}/report`);
  await browser.send("Page.navigate", { url: `${BASE}/?walk=${c.id}#/` });
  await sleep(2500);
  for (const hash of hashes) {
    await browser.evaluate(`location.hash = ${JSON.stringify(hash)}`);
    await sleep(2000); // the screen settles, then listen.js sends its parts (after 0.7 s)
  }
  return browser.evaluate("window.__lines");
}

const cases = await (await fetch(`${BASE}/api/cases`)).json();
const list = (Array.isArray(cases) ? cases : cases.cases || []).filter((c) => c.id);
if (list.length < 2) throw new Error("need at least two cases: python -m backend.seed --reset");
const picked = [];
for (const c of list.slice(0, 2)) {
  const full = await (await fetch(`${BASE}/api/cases/${c.id}`)).json();
  picked.push({ id: c.id, demands: (full.demands || []).length });
}
const browser = await chrome();
try {
  const [first, second] = [await walk(browser, picked[0]), await walk(browser, picked[1])];
  const inSecond = new Set(second);
  const fixed = [...new Set(first.filter((line) => inSecond.has(line)))];
  mkdirSync(dirname(OUT), { recursive: true });
  writeFileSync(OUT, fixed.join("\n") + "\n", "utf8");
  console.log(`cases ${picked.map((c) => c.id).join(" and ")}: ${first.length} and ${second.length} parts sent, ${fixed.length} fixed lines -> ${OUT}`);
} finally {
  await browser.close();
}
