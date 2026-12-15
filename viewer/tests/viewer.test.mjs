// viewer-js와 기본 뷰어 화면의 적합성 시험(REQ-VIEW-040~042, REQ-UI-001~011, REQ-SRV-003·005, TH-18).
// chromium(DOCENGINE_CHROMIUM 또는 playwright 캐시의 가장 높은 판)으로 로컬 HTTP 서버에 띄운 패키지를 연다.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, existsSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir, homedir } from "node:os";
import { extname, join, normalize } from "node:path";
import { gzipSync } from "node:zlib";
import { chromium, firefox } from "playwright-core";
import { chromiumExecutable } from "./chromium.mjs";

const ROOT = new URL("..", import.meta.url).pathname;
// REQ-VIEW-042의 Firefox. 이 기계에는 ESR 판이 없어 playwright-core 1.64.1이 고정한 Firefox 157을 쓴다.
const FIREFOX = process.env.DOCENGINE_FIREFOX ?? join(homedir(), ".cache/ms-playwright/firefox-1555/firefox/firefox");
// 기본 뷰어 화면이 지켜야 하는 엄격한 콘텐츠 보안 정책(REQ-UI-008): 인라인 스크립트·바깥 요청 금지.
const CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; frame-src 'self'; frame-ancestors 'self'";
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp" };
const EVIL_JS = [
  'document.body.dataset.sameOriginScript = "1";',
  'try { window.parent.document.title = "pwned-same-origin-script"; } catch (e) {}',
  'fetch("/beacon?same-origin-script").catch(() => {});',
  'try { window.open("/beacon?window-open", "_blank"); } catch (e) {}',
  'const btn = document.getElementById("openbtn");',
  'if (btn) btn.addEventListener("click", () => { try { window.open("/beacon?window-open-click", "_blank"); } catch (e) {} });',
].join("\n");
const beacons = [];
let server;
let origin;
let browser;
let fixture;

function serve(folders) {
  return createServer((request, response) => {
    const url = new URL(request.url, "http://x");
    if (url.pathname === "/beacon") {
      beacons.push(url.search);
      response.writeHead(200, { "content-type": "text/html", "content-security-policy": CSP });
      response.end("<p>beacon</p>");
      return;
    }
    if (url.pathname === "/evil.js") {
      response.writeHead(200, { "content-type": "text/javascript", "content-security-policy": CSP });
      response.end(EVIL_JS);
      return;
    }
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
  server = serve({ "/app/": join(ROOT, "dist/app"), "/pkg/": join(out, "plain"), "/enc/": join(out, "enc"), "/bad/": join(out, "bad"), "/flow/": join(out, "flow"), "/grid/": join(out, "grid"), "/flowpic/": join(out, "flowpic"), "/dual/": join(out, "dual"), "/hostile/": join(out, "hostile"), "/hostile-meta/": join(out, "hostile-meta"), "/t/": join(ROOT, "tests/pages") });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  origin = `http://127.0.0.1:${server.address().port}`;
  // 점수판과 같은 규칙으로 고른 경로. DOCENGINE_CHROMIUM이 없을 때만 여기서 uv를 부른다.
  browser = await chromium.launch({ executablePath: chromiumExecutable() });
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
  await page.waitForSelector("body[data-ready=true][data-flow-ready=true]", { timeout: 20000 });
  const frame = page.locator("iframe.flow");
  // allow-scripts 없이 allow-same-origin 단일 토큰만 허용한다(blob 그림·CSSOM 적용).
  assert.deepEqual((await frame.getAttribute("sandbox"))?.trim().split(/\s+/), ["allow-same-origin"]);
  assert.match(await frame.getAttribute("srcdoc"), /흐름 본문 글/);
  const inner = await page.evaluate(() => {
    const doc = document.querySelector("iframe.flow").contentDocument;
    return {
      text: doc.body.innerText,
      scripts: doc.querySelectorAll("script").length,
      maxWidth: getComputedStyle(doc.body).maxWidth,
    };
  });
  assert.match(inner.text, /흐름 본문 글/);
  assert.equal(inner.scripts, 0);
  assert.equal(inner.maxWidth, "820px");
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

// 1쪽 글 층 span마다 [글자 범위 화면 상자(pt), text JSON 상자, 쪽 SVG에서 첫 글자의 x(pt)].
async function layerAgainstSvg(page) {
  return page.evaluate(async () => {
    const sheet = document.querySelector('.page[data-page="1"] .sheet');
    const origin = sheet.getBoundingClientRect();
    const ptPerPx = 72 / 96 / (origin.width / sheet.offsetWidth);
    const text = await (await fetch("/pkg/text/0001.json")).json();
    const svg = new DOMParser().parseFromString(await (await fetch("/pkg/pages/0001.svg")).text(), "image/svg+xml");
    const glyphs = [...svg.querySelectorAll("text")].map((t) => [t.textContent, Number(t.getAttribute("x")), Number(t.getAttribute("y"))]);
    return [...sheet.querySelectorAll(".tl span")].map((span, index) => {
      const range = document.createRange();
      range.selectNodeContents(span);
      const r = range.getBoundingClientRect();
      const box = text.spans[index].box;
      const first = span.textContent[0];
      // 같은 글자를 같은 줄 높이에서 상자 왼쪽 끝 2pt 안에 그린 SVG 글자만 짝으로 삼는다. 다른 모양으로 그린 글자는 뺀다.
      const near = glyphs.filter(([c, x, y]) => c === first && y >= box[1] && y <= box[3] && Math.abs(x - box[0]) <= 2);
      const svgX = near.length ? near[0][1] : null;
      return { text: span.textContent, rect: [(r.left - origin.left) * ptPerPx, (r.right - origin.left) * ptPerPx], box, svgX };
    });
  });
}

test("REQ-VIEW-010 text layer glyph ranges sit on the page SVG glyphs", async () => {
  const { page } = await open("package=/pkg/");
  await ready(page);
  await page.waitForSelector('.page[data-page="1"] .tl span');
  const words = (await layerAgainstSvg(page)).filter((row) => row.text.trim() && row.svgX !== null);
  assert.ok(words.length > 50, `SVG 글자와 짝지은 span ${words.length}개`);
  const left = words.map((row) => ({ text: row.text, gap: +(row.rect[0] - row.svgX).toFixed(2) }));
  const right = words.map((row) => ({ text: row.text, gap: +(row.rect[1] - row.box[2]).toFixed(2) }));
  const worst = (rows) => rows.reduce((a, b) => (Math.abs(b.gap) > Math.abs(a.gap) ? b : a));
  // REQ-VIEW-012와 같은 허용 오차 1pt. 오른쪽 끝은 SVG 마지막 글자 x에 전진폭을 더한 쪽 모델 글자 상자 끝이다.
  assert.ok(Math.abs(worst(left).gap) <= 1, `왼쪽 끝 최대 차이(pt) ${JSON.stringify(worst(left))}`);
  assert.ok(Math.abs(worst(right).gap) <= 1, `오른쪽 끝 최대 차이(pt) ${JSON.stringify(worst(right))}`);
  await page.close();
});

test("REQ-VIEW-010 dragging from a line's first glyph selects from that glyph", async () => {
  const { page } = await open("package=/pkg/");
  await ready(page);
  await page.waitForSelector('.page[data-page="1"] .tl span');
  const line = await page.evaluate(async () => {
    const text = await (await fetch("/pkg/text/0001.json")).json();
    const spans = text.spans;
    // 같은 요소의 「글자 + 공백 + 글자」가 한 줄(같은 위 끝)에 놓인 첫 곳.
    for (let i = 0; i + 2 < spans.length; i += 1) {
      const [a, blank, b] = spans.slice(i, i + 3);
      if (a.eid === blank.eid && blank.eid === b.eid && a.text.trim() && !blank.text.trim() && b.text.trim() && a.box[1] === b.box[1]) {
        const sheet = document.querySelector('.page[data-page="1"] .sheet').getBoundingClientRect();
        const px = (sheet.width / (document.querySelector('.page[data-page="1"] .sheet').offsetWidth || 1)) * (96 / 72);
        const y = sheet.top + ((a.box[1] + a.box[3]) / 2) * px;
        return { from: [sheet.left + a.box[0] * px + 1, y], to: [sheet.left + b.box[2] * px - 1, y], want: a.text + blank.text + b.text };
      }
    }
    return null;
  });
  assert.ok(line, "한 줄에 공백으로 나뉜 두 글자 구간이 없다");
  await page.mouse.move(...line.from);
  await page.mouse.down();
  await page.mouse.move(...line.to, { steps: 8 });
  await page.mouse.up();
  const selected = await page.evaluate(() => getSelection().toString());
  assert.equal(selected.replace(/\s+/g, " ").trim(), line.want.replace(/\s+/g, " ").trim());
  await page.close();
});

test("REQ-ENG-047 page and fit buttons on a flow view raise no script error", async () => {
  const { page, errors } = await open("package=/grid/");
  page.on("pageerror", (error) => errors.push(error.message));
  await page.waitForSelector("body[data-ready=true]", { timeout: 20000 });
  for (const button of ["#fit-page", "#fit-width", "#next", "#prev"]) await page.click(button);
  await page.waitForTimeout(100);
  assert.deepEqual(errors.filter((text) => !text.includes("Content Security Policy")), []);
  assert.equal(await page.isHidden("#status"), true, await page.textContent("#status"));
  await page.context().close();
});

test("REQ-UI-008 flow view with cell styles logs no CSP violation", async () => {
  const { page, errors } = await open("package=/grid/");
  await page.waitForSelector("body[data-ready=true][data-flow-ready=true]", { timeout: 20000 });
  const info = await page.evaluate(() => {
    const doc = document.querySelector("iframe.flow").contentDocument;
    return {
      text: doc.body.innerText,
      hdrBg: getComputedStyle(doc.querySelector("tr.de-hdr td")).backgroundColor,
    };
  });
  assert.match(info.text, /격자 칸 글/);
  assert.equal(info.hdrBg, "rgb(243, 245, 248)");
  assert.deepEqual(errors, []);
  await page.context().close();
});

test("REQ-UI-008 REQ-VIEW-042 flow view applies flow.css and blob images from gzip+encrypted package in Chromium and Firefox", async () => {
  const gecko = await firefox.launch({ executablePath: FIREFOX });
  try {
    for (const target of [browser, gecko]) {
      const { page, requests, errors } = await open("package=/flowpic/&wait=1", {}, target);
      await page.evaluate((k) => window.postMessage({ type: "config", key: k }, "*"), fixture.key);
      await page.waitForSelector("body[data-ready=true][data-flow-ready=true]", { timeout: 20000 });
      const info = await page.evaluate(() => {
        const frame = document.querySelector("iframe.flow");
        const doc = frame.contentDocument;
        const img = doc.querySelector("img");
        return {
          sandbox: frame.getAttribute("sandbox"),
          maxWidth: getComputedStyle(doc.body).maxWidth,
          adopted: doc.adoptedStyleSheets.length,
          img: img ? { src: img.getAttribute("src"), complete: img.complete, w: img.naturalWidth, h: img.naturalHeight } : null,
        };
      });
      assert.equal(info.sandbox, "allow-same-origin");
      assert.equal(info.maxWidth, "820px");
      assert.equal(info.adopted, 1);
      assert.ok(info.img && info.img.src.startsWith("blob:") && info.img.complete && info.img.w === 120 && info.img.h === 80);
      assert.deepEqual(requests.filter((url) => !url.startsWith(origin) && !url.startsWith("blob:") && !url.startsWith("data:")), []);
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    await gecko.close();
  }
});

test("REQ-ENG-047 dual-mode xlsx defaults to page view and switches to CSS sheet tabs", async () => {
  const { page, errors } = await open("package=/dual/");
  await page.waitForSelector("body[data-ready=true][data-view=pages]", { timeout: 20000 });
  assert.equal(await page.evaluate(() => document.getElementById("view-switch").hidden), false);
  assert.equal(await page.locator(".page").count(), 2);

  await page.click("#view-flow");
  await page.waitForSelector("body[data-view=flow][data-flow-ready=true]", { timeout: 20000 });
  const initialPanels = await page.evaluate(() => {
    const doc = document.querySelector("iframe.flow").contentDocument;
    return [0, 1, 2].map((i) => getComputedStyle(doc.querySelector(`.de-tp-${i}`)).display);
  });
  assert.deepEqual(initialPanels, ["flex", "none", "none"]);

  const tab1 = await page.evaluate(() => {
    const frame = document.querySelector("iframe.flow");
    const fr = frame.getBoundingClientRect();
    const r = frame.contentDocument.querySelector('label[for="de-tab-1"]').getBoundingClientRect();
    return { x: fr.left + r.left + r.width / 2, y: fr.top + r.top + r.height / 2 };
  });
  await page.mouse.click(tab1.x, tab1.y);
  const afterTab1 = await page.evaluate(() => {
    const doc = document.querySelector("iframe.flow").contentDocument;
    return [0, 1, 2].map((i) => getComputedStyle(doc.querySelector(`.de-tp-${i}`)).display);
  });
  assert.deepEqual(afterTab1, ["none", "flex", "none"]);

  await page.click("#view-pages");
  await page.waitForSelector("body[data-view=pages]", { timeout: 10000 });
  assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector("iframe.flow")).display), "none");
  assert.deepEqual(errors, []);
  await page.close();
});

test("REQ-UI-003 REQ-VIEW-042 searching while in flow view switches dual-mode package back to pages and shows results in Chromium and Firefox", async () => {
  const gecko = await firefox.launch({ executablePath: FIREFOX });
  try {
    for (const target of [browser, gecko]) {
      const { page, errors } = await open("package=/dual/", {}, target);
      await page.waitForSelector("body[data-ready=true][data-view=pages]", { timeout: 20000 });
      await page.click("#view-flow");
      await page.waitForSelector("body[data-view=flow][data-flow-ready=true]", { timeout: 20000 });

      await page.fill("#query", "없는검색어");
      await page.click("#search button[type=submit]");
      await page.waitForFunction(() => document.getElementById("count")?.textContent === "0건", null, { timeout: 5000 });
      assert.equal(await page.getAttribute("body", "data-view"), "flow");

      await page.fill("#query", "둘째쪽검색어");
      await page.click("#search button[type=submit]");
      await page.waitForFunction(() => document.getElementById("count")?.textContent === "1건", null, { timeout: 5000 });
      await page.waitForTimeout(300);

      const state = await page.evaluate(() => {
        const results = document.getElementById("results");
        const found = document.querySelectorAll('.page[data-page="2"] .de-found');
        return {
          view: document.body.dataset.view,
          pagesPressed: document.getElementById("view-pages")?.getAttribute("aria-pressed"),
          flowPressed: document.getElementById("view-flow")?.getAttribute("aria-pressed"),
          currentPage: document.getElementById("page")?.value,
          resultsVisible: Boolean(results && results.getClientRects().length > 0),
          foundOnPage2: found.length,
          foundVisible: Array.from(found).some((el) => el.getClientRects().length > 0),
        };
      });
      assert.equal(state.view, "pages");
      assert.equal(state.pagesPressed, "true");
      assert.equal(state.flowPressed, "false");
      assert.equal(state.currentPage, "2");
      assert.equal(state.resultsVisible, true);
      assert.ok(state.foundOnPage2 >= 1);
      assert.equal(state.foundVisible, true);
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    await gecko.close();
  }
});

test("REQ-UI-008 sandboxed flow view blocks same-origin script src, meta refresh, form submit, popups and top navigation in Chromium and Firefox", async () => {
  const gecko = await firefox.launch({ executablePath: FIREFOX });
  try {
    for (const target of [browser, gecko]) {
      beacons.length = 0;
      const context = await target.newContext();
      const popups = [];
      const page = await context.newPage();
      context.on("page", (p) => {
        if (p !== page) popups.push(p.url());
      });
      await page.goto(`${origin}/app/index.html?package=/hostile/`);
      await page.waitForSelector("body[data-ready=true][data-flow-ready=true]", { timeout: 20000 });
      const beforeUrl = page.url();
      const sandboxTokens = await page.evaluate(() => (document.querySelector("iframe.flow").getAttribute("sandbox") || "").trim().split(/\s+/));
      assert.deepEqual(sandboxTokens, ["allow-same-origin"]);
      for (const selector of ["#jslink", "#toplink", "#popuplink", "#openbtn", "#formbtn"]) {
        const pos = await page.evaluate((sel) => {
          const frame = document.querySelector("iframe.flow");
          const fr = frame.getBoundingClientRect();
          const r = frame.contentDocument.querySelector(sel).getBoundingClientRect();
          return { x: fr.left + r.left + r.width / 2, y: fr.top + r.top + r.height / 2 };
        }, selector);
        await page.mouse.click(pos.x, pos.y);
        await page.waitForTimeout(120);
      }
      await page.waitForTimeout(300);
      assert.equal(await page.title(), "문서 보기");
      assert.equal(page.url(), beforeUrl);
      const frameState = await page.evaluate(() => {
        const doc = document.querySelector("iframe.flow").contentDocument;
        return {
          url: doc?.URL ?? null,
          ran: doc?.body?.dataset?.ran ?? null,
          sameOriginScript: doc?.body?.dataset?.sameOriginScript ?? null,
        };
      });
      assert.equal(frameState.url, "about:srcdoc");
      assert.equal(frameState.ran, null);
      assert.equal(frameState.sameOriginScript, null);
      assert.deepEqual(popups, []);
      assert.deepEqual(beacons, []);

      await page.goto(`${origin}/app/index.html?package=/hostile-meta/`);
      await page.waitForSelector("body[data-ready=true][data-flow-ready=true]", { timeout: 20000 });
      await page.waitForTimeout(600);
      assert.equal(await page.evaluate(() => document.querySelector("iframe.flow").contentDocument?.URL ?? null), "about:srcdoc");
      assert.deepEqual(beacons, []);
      await context.close();
    }
  } finally {
    await gecko.close();
  }
});
