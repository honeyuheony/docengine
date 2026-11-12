// viewer-js와 기본 뷰어 화면의 적합성 시험(REQ-VIEW-040~042, REQ-UI-001~011, REQ-SRV-003·005, TH-18).
// 이 기계의 chromium(DOCENGINE_CHROMIUM 또는 playwright 캐시)으로 로컬 HTTP 서버에 띄운 패키지를 연다.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, existsSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir, homedir } from "node:os";
import { extname, join, normalize } from "node:path";
import { gzipSync } from "node:zlib";
import { chromium, firefox } from "playwright-core";

const ROOT = new URL("..", import.meta.url).pathname;
const CHROMIUM =
  process.env.DOCENGINE_CHROMIUM ??
  join(homedir(), ".cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell");
// REQ-VIEW-042의 Firefox. 이 기계에는 ESR 판이 없어 playwright-core 1.64.1이 고정한 Firefox 157을 쓴다.
const FIREFOX = process.env.DOCENGINE_FIREFOX ?? join(homedir(), ".cache/ms-playwright/firefox-1555/firefox/firefox");
// 기본 뷰어 화면이 지켜야 하는 엄격한 콘텐츠 보안 정책(REQ-UI-008): 인라인 스크립트·바깥 요청 금지.
const CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; frame-src 'self'; frame-ancestors 'self'";
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png" };
let server;
let origin;
let browser;
let fixture;

function serve(folders) {
  return createServer((request, response) => {
    const url = new URL(request.url, "http://x");
    for (const [prefix, folder] of Object.entries(folders)) {
      if (!url.pathname.startsWith(prefix)) continue;
      const path = normalize(join(folder, decodeURIComponent(url.pathname.slice(prefix.length))));
      if (!path.startsWith(folder) || !existsSync(path)) break;
      response.writeHead(200, { "content-type": TYPES[extname(path)] ?? "application/octet-stream", "content-security-policy": CSP });
      response.end(readFileSync(path));
      return;
    }
    response.writeHead(404);
    response.end();
  });
}

before(async () => {
  const out = mkdtempSync(join(tmpdir(), "docengine-viewer-"));
  fixture = JSON.parse(execFileSync("uv", ["run", "--project", join(ROOT, ".."), "python", join(ROOT, "tests/make_fixture.py"), out], { encoding: "utf-8" }));
  server = serve({ "/app/": join(ROOT, "dist/app"), "/pkg/": join(out, "plain"), "/enc/": join(out, "enc"), "/bad/": join(out, "bad"), "/flow/": join(out, "flow"), "/t/": join(ROOT, "tests/pages") });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  origin = `http://127.0.0.1:${server.address().port}`;
  browser = await chromium.launch({ executablePath: CHROMIUM });
});

after(async () => {
  await browser?.close();
  server?.close();
});

async function open(query, options = {}, target = browser) {
  const page = await target.newPage(options);
  const requests = [];
  const errors = [];
  page.on("request", (request) => requests.push(request.url()));
  page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
  await page.goto(`${origin}/app/index.html?${query}`);
  return { page, requests, errors };
}

async function ready(page) {
  await page.waitForSelector("body[data-ready=true]", { timeout: 20000 });
  await page.waitForFunction(() => document.querySelector('.page[data-page="1"] img.art')?.complete, null, { timeout: 20000 });
}

test("REQ-VIEW-041 viewer-js has no runtime dependency", () => {
  const manifest = JSON.parse(readFileSync(join(ROOT, "package.json"), "utf-8"));
  assert.equal(manifest.dependencies, undefined);
  const bundle = readFileSync(join(ROOT, "dist/viewer.js"), "utf-8");
  assert.doesNotMatch(bundle, /\brequire\(|\bimport\(|from\s*"/);
});

test("TH-18 gzip sizes of viewer-js and the default viewer", () => {
  const viewer = gzipSync(readFileSync(join(ROOT, "dist/viewer.js"))).length;
  const app = ["app.js", "app.css", "index.html"].map((name) => readFileSync(join(ROOT, "dist/app", name)));
  const total = gzipSync(Buffer.concat(app)).length;
  assert.ok(viewer <= 30 * 1024, `viewer.js gzip ${viewer}`);
  assert.ok(total <= 300 * 1024, `app gzip ${total}`);
});

test("REQ-UI-001 REQ-UI-003 app shows pages, moves and zooms", async () => {
  const { page } = await open("package=/pkg/");
  await ready(page);
  assert.equal(await page.locator(".page").count(), fixture.pages);
  assert.ok(await page.evaluate(() => document.querySelector('.page[data-page="1"] img.art').naturalWidth > 0));
  await page.click("#next");
  assert.equal(await page.inputValue("#page"), "2");
  await page.click("#zoom-in");
  assert.equal(await page.textContent("#zoom"), "125%");
  await page.close();
});

test("REQ-UI-005 only pages near the view are fetched", async () => {
  const { page, requests } = await open("package=/pkg/", { viewport: { width: 1000, height: 800 } });
  await ready(page);
  const fetched = () => new Set(requests.filter((url) => url.includes("/pkg/pages/")).map((url) => url.match(/(\d{4})\.svg$/)[1]));
  const first = fetched();
  assert.ok(first.has("0001"));
  assert.ok(first.size <= 4, [...first].join(","));
  await page.evaluate((last) => document.querySelector(`.page[data-page="${last}"]`).scrollIntoView(), fixture.pages);
  await page.waitForFunction((last) => document.querySelector(`.page[data-page="${last}"] img.art`)?.complete, fixture.pages, { timeout: 20000 });
  const after = fetched();
  assert.ok(after.has(String(fixture.pages).padStart(4, "0")));
  assert.ok(after.size < fixture.pages, [...after].join(","));
  await page.close();
});

test("REQ-VIEW-042 app shows, moves, searches and stays inside the package in Firefox", async () => {
  const gecko = await firefox.launch({ executablePath: FIREFOX });
  try {
    const { page, requests, errors } = await open("package=/pkg/", {}, gecko);
    await ready(page);
    assert.equal(await page.locator(".page").count(), fixture.pages);
    await page.click("#next");
    assert.equal(await page.inputValue("#page"), "2");
    await page.fill("#query", [...fixture.term].join(" "));
    await page.click("#search button");
    await page.waitForSelector(".de-found");
    assert.match(await page.textContent("#count"), /^[1-9]\d*건$/);
    assert.deepEqual(requests.filter((url) => !url.startsWith(origin) && !url.startsWith("blob:") && !url.startsWith("data:")), []);
    assert.deepEqual(errors, []);
  } finally {
    await gecko.close();
  }
});

test("REQ-UI-008 REQ-SRV-003 works under strict CSP with no request outside the package", async () => {
  const { page, requests, errors } = await open("package=/pkg/");
  await ready(page);
  assert.deepEqual(requests.filter((url) => !url.startsWith(origin) && !url.startsWith("blob:") && !url.startsWith("data:")), []);
  assert.deepEqual(errors, []);
  await page.close();
});

test("REQ-SRV-005 tampered page file is rejected", async () => {
  const { page } = await open("package=/bad/");
  await page.waitForFunction(() => !document.getElementById("status").hidden, null, { timeout: 20000 });
  assert.match(await page.textContent("#status"), /PACKAGE_CORRUPT/);
  await page.close();
});

test("REQ-ENG-047 document without pages shows its flow view in a sandboxed frame", async () => {
  const { page, errors } = await open("package=/flow/");
  await page.waitForSelector("body[data-ready=true]", { timeout: 20000 });
  const frame = page.locator("iframe.flow");
  assert.equal(await frame.getAttribute("sandbox"), "");
  assert.match(await frame.getAttribute("srcdoc"), /흐름 본문 글/);
  const inner = page.frames().find((candidate) => candidate !== page.mainFrame());
  assert.match(await inner.locator("body").innerText(), /흐름 본문 글/);
  assert.equal(await inner.locator("script").count(), 0);
  assert.deepEqual(errors, []);
  await page.context().close();
});

test("REQ-UI-003 search finds a phrase and marks it", async () => {
  const { page } = await open("package=/pkg/");
  await ready(page);
  await page.fill("#query", [...fixture.term].join(" "));
  await page.click("#search button");
  await page.waitForSelector(".de-found");
  assert.match(await page.textContent("#count"), /^[1-9]\d*건$/);
  await page.close();
});

test("REQ-VIEW-040 REQ-UI-004 highlight from URL parameter", async () => {
  const { page } = await open(`package=/pkg/&highlight=${encodeURIComponent(`${fixture.eid}:${fixture.off}-${fixture.off + 2}`)}`);
  await ready(page);
  await page.waitForSelector(".de-hl");
  assert.ok((await page.locator(".de-hl").count()) >= 1);
  await page.close();
});

test("REQ-UI-004 selected range is posted to the parent", async () => {
  const page = await browser.newPage();
  await page.goto(`${origin}/t/parent.html?src=${encodeURIComponent(`/app/index.html?package=/pkg/&parent_origin=${origin}`)}`);
  await page.waitForFunction(() => document.getElementById("viewer").src.includes("/app/"));
  let frame;
  for (let tries = 0; !frame && tries < 100; tries += 1) {
    frame = page.frames().find((f) => f.url().includes("/app/"));
    if (!frame) await page.waitForTimeout(100);
  }
  await frame.waitForSelector("body[data-ready=true]", { timeout: 20000 });
  await frame.waitForSelector(".tl span");
  await frame.evaluate(() => {
    const span = document.querySelector(".tl span");
    const range = document.createRange();
    range.selectNodeContents(span);
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    document.dispatchEvent(new MouseEvent("mouseup"));
  });
  await page.waitForFunction(() => window.received.length > 0);
  const [message] = await page.evaluate(() => window.received);
  assert.equal(message.type, "selection");
  assert.ok(message.items[0].eid && message.items[0].end > message.items[0].start);
  await page.close();
});

test("REQ-UI-006 watermark is drawn over every loaded page", async () => {
  const { page } = await open("package=/pkg/&watermark=" + encodeURIComponent("열람자 kim 2026-11-02"));
  await ready(page);
  await page.waitForSelector('.page[data-page="1"] .wm');
  assert.equal(await page.textContent('.page[data-page="1"] .wm'), "열람자 kim 2026-11-02");
  await page.close();
});

test("REQ-UI-007 copy and print can be turned off", async () => {
  const { page } = await open("package=/pkg/&nocopy=1&noprint=1");
  await ready(page);
  await page.waitForSelector(".tl span");
  assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector(".tl span")).userSelect), "none");
  assert.equal(await page.isVisible("#print"), false);
  await page.close();
});

test("REQ-UI-009 keyboard moves pages and text layer is readable", async () => {
  const { page } = await open("package=/pkg/");
  await ready(page);
  await page.focus("#pages");
  await page.keyboard.press("ArrowRight");
  assert.equal(await page.inputValue("#page"), "2");
  await page.waitForSelector(".tl span");
  const exposed = await page.evaluate(() => [...document.querySelectorAll(".tl span")].filter((s) => s.textContent.trim() && !s.closest("[aria-hidden=true]")).length);
  assert.ok(exposed > 10);
  await page.close();
});

test("REQ-UI-010 works at 360px width without horizontal scroll", async () => {
  const { page } = await open("package=/pkg/", { viewport: { width: 360, height: 640 } });
  await ready(page);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= 360));
  await page.close();
});

test("REQ-UI-002 encrypted package opens with key given by postMessage", async () => {
  const { page } = await open("package=/enc/&wait=1");
  await page.evaluate((key) => window.postMessage({ type: "config", key }, "*"), fixture.key);
  await ready(page);
  assert.ok(await page.evaluate(() => document.querySelector('.page[data-page="1"] img.art').naturalWidth > 0));
  await page.close();
});
