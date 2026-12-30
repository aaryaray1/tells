// Usage: node docs/showcase/shoot.mjs <browser.exe> <url> <out.png> [width] [css selector to click] [css selector to frame]
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [browser, url, out, width = "1360", click, frame = "body"] = process.argv.slice(2);
const port = 9300 + (process.pid % 600);
const profile = mkdtempSync(join(tmpdir(), "shoot-"));
const app = spawn(browser, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, `--window-size=${width},900`, "about:blank"]);
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

let page;
for (let i = 0; i < 60 && !page; i++) {
  await sleep(250);
  page = await fetch(`http://127.0.0.1:${port}/json`).then((r) => r.json()).then((all) => all.find((t) => t.type === "page")).catch(() => undefined);
}
if (!page) throw new Error("The browser didn't start");
const socket = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((done) => { socket.onopen = done; });
const waiting = new Map();
let last = 0;
socket.onmessage = (message) => { const data = JSON.parse(message.data); waiting.get(data.id)?.(data); };
const send = (method, params = {}) => new Promise((done) => { waiting.set(++last, done); socket.send(JSON.stringify({ id: last, method, params })); });
const run = async (expression) => (await send("Runtime.evaluate", { expression, returnByValue: true })).result.result.value;

async function settled() {
  let before = "";
  for (let i = 0, same = 0; i < 120 && same < 6; i++) {
    await sleep(250);
    const now = await run("document.readyState + document.body.innerText");
    same = now === before && !/Opening the|Drawing the|Reading|Loading|Checking/.test(now) ? same + 1 : 0;
    before = now;
  }
}

try {
  await send("Emulation.setDeviceMetricsOverride", { width: Number(width), height: 900, deviceScaleFactor: 1.5, mobile: false });
  await send("Emulation.setScrollbarsHidden", { hidden: true });
  await send("Page.navigate", { url });
  await settled();
  if (click) {
    if (!(await run(`(() => { const found = document.querySelector(${JSON.stringify(click)}); found?.click(); return Boolean(found); })()`))) throw new Error(`Nothing matches ${click}`);
    await settled();
  }
  const box = await run(`(() => { const r = document.querySelector(${JSON.stringify(frame)}).getBoundingClientRect(); return { x: r.x + scrollX, y: r.y + scrollY, width: r.width, height: r.height, scale: 1 }; })()`);
  const shot = await send("Page.captureScreenshot", { clip: box, captureBeyondViewport: true });
  writeFileSync(out, Buffer.from(shot.result.data, "base64"));
  console.log(out, Math.round(box.width), "x", Math.round(box.height));
} finally {
  await send("Browser.close");
  await new Promise((done) => (app.exitCode === null ? app.once("exit", done) : done()));
  rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
}
