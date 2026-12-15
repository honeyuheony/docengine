// 기본 뷰어 화면: 뷰 패키지만 받아 쪽 표시·검색·목차·강조·복사를 한다(REQ-UI-001~011, REQ-SRV-003).
// 패키지 주소 밖으로 요청을 보내지 않고, 인라인 스크립트 없이 동작한다(REQ-UI-008).
import { Box, Range, clearMarks, highlight, paintBoxes, selectionRanges } from "../viewer";

interface Head {
  mode: "vector" | "raster";
  package_encoding?: "identity" | "gzip";
}
interface Complete {
  page_count: number;
  page_sizes: [number, number][];
  toc: { title: string; page: number; eid?: string }[];
  files: Record<string, string>;
  flow_images?: string[];
}
interface Span {
  eid: string;
  off: number;
  text?: string;
  box: Box;
}
interface Config {
  token?: { name: string; value: string };
  key?: string;
  watermark?: string;
}

const PX_PER_PT = 96 / 72;
const ZOOM_MIN = 0.25;
const ZOOM_MAX = 4;
const UNCOMPRESSED_ENTRIES = new Set(["head.json", "complete.json", "error.json"]);
const IMAGE_MIMES: Record<string, string> = {
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  gif: "image/gif",
  bmp: "image/bmp",
  svg: "image/svg+xml",
  webp: "image/webp",
};
const FLOW_IMAGE_SRC = /\bsrc="(images\/[0-9a-f]{64}\.[a-z0-9]+)"/g;
const params = new URLSearchParams(location.search);
const base = new URL(params.get("package") ?? "./package/", location.href);
const parentOrigin = params.get("parent_origin");
const headers: Record<string, string> = {};
let key: CryptoKey | null = null;
let head: Head | undefined;
let complete: Complete;
let searchPages: { page: number; spans: Span[] }[] = [];
let zoom = 1;
let watermark = params.get("watermark") ?? "";
const loaded = new Map<number, Promise<void>>();
let viewMode: "pages" | "flow" = "pages";
let flowLoaded: Promise<void> | null = null;
const flowObjectUrls: string[] = [];
// SVG 그림 해석은 주 스레드를 오래 잡으므로, 이웃 쪽은 이동한 쪽(focus)이 다 그려진 뒤에 받는다(TH-51·53).
let focus: Promise<void> = Promise.resolve();
const near = new Set<number>();
const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;

function pad(page: number): string {
  return String(page).padStart(4, "0");
}

function showError(message: string): void {
  const box = $("status");
  box.textContent = message;
  box.hidden = false;
}

async function sha256(data: ArrayBuffer): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
  return Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("");
}

function isGzipEntry(path: string): boolean {
  return head?.package_encoding === "gzip" && !UNCOMPRESSED_ENTRIES.has(path) && !path.startsWith("images/");
}

function imageMime(path: string): string {
  const ext = path.split(".").pop()?.toLowerCase() ?? "";
  return IMAGE_MIMES[ext] ?? "application/octet-stream";
}

async function gunzip(data: ArrayBuffer, path: string): Promise<ArrayBuffer> {
  try {
    const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("gzip"));
    return await new Response(stream).arrayBuffer();
  } catch {
    throw new Error(`PACKAGE_CORRUPT: ${path}의 gzip 압축을 풀지 못했다`);
  }
}

async function fetchFile(path: string, verify = true): Promise<ArrayBuffer> {
  const response = await fetch(new URL(path, base), { headers, credentials: "omit" });
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  let data = await response.arrayBuffer();
  if (key) {
    const bytes = new Uint8Array(data);
    if (bytes.length < 12) throw new Error(`PACKAGE_CORRUPT: ${path}을 풀지 못했다`);
    const aad = new TextEncoder().encode(path);
    try {
      data = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes.slice(0, 12), additionalData: aad }, key, bytes.slice(12));
    } catch {
      throw new Error(`PACKAGE_CORRUPT: ${path}을 풀지 못했다`);
    }
  }
  if (isGzipEntry(path)) data = await gunzip(data, path);
  // 완결 목록의 해시로 파일을 검증한다(REQ-SRV-005).
  if (verify && complete && (await sha256(data)) !== complete.files[path]) throw new Error(`PACKAGE_CORRUPT: ${path} 해시가 다르다`);
  return data;
}

async function fetchJson<T>(path: string, verify = true): Promise<T> {
  return JSON.parse(new TextDecoder().decode(await fetchFile(path, verify))) as T;
}

function base64(data: ArrayBuffer): string {
  let text = "";
  const bytes = new Uint8Array(data);
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text);
}

/** SVG를 그림으로 띄우면 바깥 그림을 불러오지 않으므로, 패키지 그림 주소를 data URI로 바꾼다. */
async function inlineImages(svg: string): Promise<string> {
  const refs = Array.from(new Set(svg.match(/\.\.\/images\/[0-9a-f]{64}\.[a-z0-9]+/g) ?? []));
  const uris = await Promise.all(
    refs.map(async (ref) => {
      const path = ref.slice(3);
      return `data:${imageMime(path)};base64,${base64(await fetchFile(path))}`;
    }),
  );
  refs.forEach((ref, index) => {
    svg = svg.split(`href="${ref}"`).join(`href="${uris[index]}"`);
  });
  return svg;
}

function sheet(page: number): HTMLElement {
  return document.querySelector<HTMLElement>(`.page[data-page="${page}"] .sheet`) as HTMLElement;
}

function layout(): void {
  for (const element of Array.from(document.querySelectorAll<HTMLElement>(".page"))) {
    const [width, height] = complete.page_sizes[Number(element.dataset.page) - 1];
    element.style.width = `${width * PX_PER_PT * zoom}px`;
    element.style.height = `${height * PX_PER_PT * zoom}px`;
    const inner = element.querySelector<HTMLElement>(".sheet") as HTMLElement;
    inner.style.transform = `scale(${zoom})`;
  }
  $("zoom").textContent = `${Math.round(zoom * 100)}%`;
}

function setZoom(value: number): void {
  if (viewMode !== "pages" || !complete?.page_count) return;
  zoom = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, value));
  layout();
}

function fit(kind: "width" | "page"): void {
  if (viewMode !== "pages" || !complete?.page_count) return;
  const area = $("pages");
  const [width, height] = complete.page_sizes[currentPage() - 1];
  const byWidth = (area.clientWidth - 24) / (width * PX_PER_PT);
  setZoom(kind === "width" ? byWidth : Math.min(byWidth, (area.clientHeight - 24) / (height * PX_PER_PT)));
}

/** 글 층 span의 글자 폭을 쪽 모델 글자 상자 폭(px)에 맞춘다. 브라우저 글꼴의 폭은 조판 전진폭과 다르다. */
function fitWidths(spans: [HTMLElement, number][]): void {
  // 모두 읽은 뒤에 쓰므로 배치 계산은 한 번만 한다. offsetWidth는 정수로 반올림해 짧은 span의 비율이 어긋난다.
  const natural = spans.map(([element]) => element.getBoundingClientRect().width / zoom);
  spans.forEach(([element, width], index) => {
    if (natural[index] > 0) element.style.transform = `scaleX(${width / natural[index]})`;
  });
}

function drawWatermark(target: HTMLElement): void {
  target.querySelector(".wm")?.remove();
  if (!watermark) return;
  const mark = document.createElement("div");
  mark.className = "wm";
  mark.setAttribute("aria-hidden", "true");
  mark.textContent = watermark;
  target.appendChild(mark);
}

async function loadPage(page: number): Promise<void> {
  if (!loaded.has(page)) {
    loaded.set(
      page,
      (async () => {
        const target = sheet(page);
        const image = document.createElement("img");
        image.alt = "";
        image.className = "art";
        if (head?.mode === "raster") {
          image.src = URL.createObjectURL(new Blob([await fetchFile(`pages/${pad(page)}.png`)], { type: "image/png" }));
        } else {
          const svg = await inlineImages(new TextDecoder().decode(await fetchFile(`pages/${pad(page)}.svg`)));
          image.src = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
        }
        // 해독에 실패한 그림은 지금처럼 오류로 올리지 않고, 기다리는 이웃 쪽만 풀어 준다.
        const shown = new Promise<void>((resolve) => {
          image.addEventListener("load", () => resolve(), { once: true });
          image.addEventListener("error", () => resolve(), { once: true });
        });
        target.appendChild(image);
        if (head?.mode === "vector") {
          const text = await fetchJson<{ spans: Span[] }>(`text/${pad(page)}.json`);
          const layer = document.createElement("div");
          layer.className = "tl";
          const widths: [HTMLElement, number][] = [];
          for (const span of text.spans) {
            const element = document.createElement("span");
            element.dataset.eid = span.eid;
            element.dataset.off = String(span.off);
            const [x0, y0, x1, y1] = span.box;
            element.style.cssText = `left:${x0}pt;top:${y0}pt;font-size:${Math.max((y1 - y0) * 0.8, 1)}pt`;
            element.textContent = span.text ?? "";
            layer.appendChild(element);
            widths.push([element, Math.max(x1 - x0, 0) * PX_PER_PT]);
          }
          target.appendChild(layer);
          fitWidths(widths);
        }
        drawWatermark(target);
        await shown;
      })().catch((error: Error) => showError(error.message)),
    );
  }
  return loaded.get(page);
}

function currentPage(): number {
  const area = $("pages");
  const middle = area.scrollTop + area.clientHeight / 3;
  let found = 1;
  for (const element of Array.from(document.querySelectorAll<HTMLElement>(".page"))) {
    if (element.offsetTop <= middle) found = Number(element.dataset.page);
  }
  return found;
}

async function loadNear(page: number): Promise<void> {
  for (let waited = focus; ; waited = focus) {
    await waited;
    if (waited === focus) break;
  }
  if (near.has(page)) await loadPage(page);
}

async function goTo(page: number): Promise<void> {
  if (viewMode !== "pages" || !complete?.page_count) return;
  const target = Math.min(Math.max(page, 1), complete.page_count);
  const shown = loadPage(target);
  focus = shown;
  document.querySelector<HTMLElement>(`.page[data-page="${target}"]`)?.scrollIntoView({ block: "start" });
  ($("page") as HTMLInputElement).value = String(target);
  await shown;
}

/** (요소 id, 글자 범위) 목록을 받아 첫 항목의 쪽으로 가서 강조한다(REQ-UI-004). */
async function showRanges(items: Range[]): Promise<number> {
  if (viewMode !== "pages" && complete?.page_count) setView("pages");
  clearMarks(document);
  let count = 0;
  let first = true;
  for (const item of items) {
    const pages = searchPages.filter((p) => p.spans.some((s) => s.eid === item.eid)).map((p) => p.page);
    for (const page of pages) {
      if (first) {
        await goTo(page);
        first = false;
      }
      await loadPage(page);
      count += highlight(sheet(page), item.eid, item.start, item.end);
    }
  }
  return count;
}

function normalized(text: string): [string, number[]] {
  const letters: string[] = [];
  const owners: number[] = [];
  Array.from(text).forEach((char, index) => {
    for (const folded of char.normalize("NFKC")) {
      if (!/\s/.test(folded)) {
        letters.push(folded);
        owners.push(index);
      }
    }
  });
  return [letters.join(""), owners];
}

/** 공백·줄바꿈·전각 반각 차이를 무시하고 찾는다(REQ-SRV-004). */
function search(phrase: string): { page: number; box: Box }[] {
  const [wanted] = normalized(phrase);
  if (!wanted) return [];
  const hits: { page: number; box: Box }[] = [];
  for (const page of searchPages) {
    const letters: string[] = [];
    const owners: number[] = [];
    page.spans.forEach((span, number) => {
      const [text] = normalized(span.text ?? "");
      for (const letter of text) {
        letters.push(letter);
        owners.push(number);
      }
    });
    const joined = letters.join("");
    for (let at = joined.indexOf(wanted); at >= 0; at = joined.indexOf(wanted, at + 1)) {
      for (const number of new Set(owners.slice(at, at + wanted.length))) hits.push({ page: page.page, box: page.spans[number].box });
    }
  }
  return hits;
}

async function runSearch(): Promise<void> {
  const list = $("results");
  list.replaceChildren();
  clearMarks(document, "de-found");
  const hits = search(($("query") as HTMLInputElement).value);
  $("count").textContent = `${hits.length}건`;
  for (const hit of hits) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${hit.page}쪽`;
    button.addEventListener("click", async () => {
      if (viewMode !== "pages" && complete?.page_count) setView("pages");
      await goTo(hit.page);
      paintBoxes(sheet(hit.page), [hit.box], PX_PER_PT, "de-found");
    });
    item.appendChild(button);
    list.appendChild(item);
  }
  if (hits.length) {
    if (viewMode !== "pages" && complete?.page_count) setView("pages");
    await goTo(hits[0].page);
    for (const hit of hits) if (loaded.has(hit.page)) paintBoxes(sheet(hit.page), [hit.box], PX_PER_PT, "de-found");
  }
}

function parseRanges(text: string): Range[] {
  return text
    .split(";")
    .filter(Boolean)
    .map((part) => {
      const at = part.lastIndexOf(":");
      const [start, end] = part.slice(at + 1).split("-").map(Number);
      return { eid: part.slice(0, at), start, end };
    });
}

function buildToc(): void {
  const list = $("toc");
  list.replaceChildren();
  if (!complete.toc.length) {
    const empty = document.createElement("li");
    empty.textContent = "목차 없음";
    list.appendChild(empty);
  }
  for (const entry of complete.toc) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = entry.title;
    button.addEventListener("click", () => void goTo(entry.page));
    item.appendChild(button);
    list.appendChild(item);
  }
}

async function buildThumbs(): Promise<void> {
  const list = $("thumbs");
  for (let page = 1; page <= complete.page_count; page += 1) {
    const path = `thumbs/${pad(page)}-160.png`;
    if (!(path in complete.files)) return;
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-label", `${page}쪽`);
    const image = document.createElement("img");
    image.alt = "";
    image.src = URL.createObjectURL(new Blob([await fetchFile(path)], { type: "image/png" }));
    button.appendChild(image);
    button.addEventListener("click", () => void goTo(page));
    list.appendChild(button);
  }
}

function collectFlowImages(rawHtml: string): string[] {
  const paths = new Set<string>();
  for (const path of complete.flow_images ?? []) {
    if (path in complete.files) paths.add(path);
  }
  for (const match of rawHtml.matchAll(FLOW_IMAGE_SRC)) {
    const path = match[1];
    if (path in complete.files) paths.add(path);
  }
  return Array.from(paths);
}

function prepareFlowHtml(rawHtml: string, imageUrls: Map<string, string>): string {
  return rawHtml
    .replace(/<link\b[^>]*\bhref=["']flow\.css["'][^>]*>/gi, "")
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, "")
    .replace(/<[^>]*>/g, (tag) => {
      let cleaned = tag.replace(/\sstyle=("[^"]*"|'[^']*')/gi, "");
      if (/^<img\b/i.test(cleaned)) {
        cleaned = cleaned.replace(/\bsrc="(images\/[0-9a-f]{64}\.[a-z0-9]+)"/, (match, imagePath: string) => {
          const blobUrl = imageUrls.get(imagePath);
          return blobUrl ? `src="${blobUrl}"` : match;
        });
      }
      return cleaned;
    });
}

async function loadFlow(area: HTMLElement): Promise<void> {
  const cssPromise = "flow.css" in complete.files ? fetchFile("flow.css") : Promise.resolve<ArrayBuffer | null>(null);
  cssPromise.catch(() => undefined);
  const rawHtml = new TextDecoder().decode(await fetchFile("flow.html"));
  const cssBytes = await cssPromise;
  const cssText = cssBytes ? new TextDecoder().decode(cssBytes) : "";

  const imageUrls = new Map<string, string>();
  await Promise.all(
    collectFlowImages(rawHtml).map(async (imagePath) => {
      const bytes = await fetchFile(imagePath);
      const blobUrl = URL.createObjectURL(new Blob([bytes], { type: imageMime(imagePath) }));
      flowObjectUrls.push(blobUrl);
      imageUrls.set(imagePath, blobUrl);
    }),
  );

  const frame = document.createElement("iframe");
  frame.className = "flow";
  // sandbox=""에서는 blob 그림·CSS가 막히고 contentDocument도 null이라 CSSOM을 못 쓰므로 allow-scripts 없이 allow-same-origin만 준다.
  frame.setAttribute("sandbox", "allow-same-origin");
  frame.title = "문서 보기";
  const loadedFrame = new Promise<void>((resolve) => {
    frame.addEventListener("load", () => resolve(), { once: true });
  });
  frame.srcdoc = prepareFlowHtml(rawHtml, imageUrls);
  area.appendChild(frame);
  await loadedFrame;

  const doc = frame.contentDocument;
  const win = frame.contentWindow as (Window & { CSSStyleSheet?: typeof CSSStyleSheet }) | null;
  if (cssText && doc && win?.CSSStyleSheet) {
    const styleSheet = new win.CSSStyleSheet();
    styleSheet.replaceSync(cssText);
    doc.adoptedStyleSheets = [styleSheet];
  }
  if (doc) {
    await Promise.all(
      Array.from(doc.images, (img) =>
        img.complete
          ? Promise.resolve()
          : new Promise<void>((resolve) => {
              img.addEventListener("load", () => resolve(), { once: true });
              img.addEventListener("error", () => resolve(), { once: true });
            }),
      ),
    );
  }
  document.body.dataset.flowReady = "true";
}

function ensureFlow(area: HTMLElement): Promise<void> {
  if (!flowLoaded) {
    flowLoaded = loadFlow(area).catch((error: Error) => {
      showError(error.message);
    });
  }
  return flowLoaded;
}

function setView(mode: "pages" | "flow"): void {
  viewMode = mode;
  document.body.dataset.view = mode;
  $("view-pages").setAttribute("aria-pressed", String(mode === "pages"));
  $("view-flow").setAttribute("aria-pressed", String(mode === "flow"));
  if (mode === "flow") {
    void ensureFlow($("pages"));
  } else if (complete?.page_count) {
    layout();
  }
}

/** 쪽 모델이 없는 문서(REQ-ENG-047·VIEW-006)는 흐름 보기를 스크립트 없는 격리 틀에 띄운다. */
async function showFlow(area: HTMLElement): Promise<void> {
  viewMode = "flow";
  document.body.dataset.view = "flow";
  $("total").textContent = "/ 0";
  await ensureFlow(area);
  if ($("status").hidden) document.body.dataset.ready = "true";
}

async function start(): Promise<void> {
  try {
    // head.json은 complete.json과 함께 받고, 완결 목록이 온 뒤에 해시를 검증한다(REQ-SRV-005).
    const headData = fetchFile("head.json", false);
    // 아래 await가 같은 오류를 던지므로, 그 전에 처리되지 않은 rejection으로 보고되는 것만 막는다.
    headData.catch(() => undefined);
    complete = await fetchJson<Complete>("complete.json", false);
    const headBytes = await headData;
    if ((await sha256(headBytes)) !== complete.files["head.json"]) throw new Error("PACKAGE_CORRUPT: head.json 해시가 다르다");
    head = JSON.parse(new TextDecoder().decode(headBytes)) as Head;
    if (head.package_encoding !== undefined && head.package_encoding !== "identity" && head.package_encoding !== "gzip") {
      throw new Error(`PACKAGE_CORRUPT: 알 수 없는 package_encoding: ${String(head.package_encoding)}`);
    }
  } catch (error) {
    showError((error as Error).message);
    return;
  }
  const area = $("pages");
  const hasFlow = "flow.html" in complete.files;
  if (complete.page_count === 0 && hasFlow) {
    $("view-switch").hidden = true;
    await showFlow(area);
    return;
  }
  $("view-switch").hidden = !hasFlow;
  viewMode = "pages";
  document.body.dataset.view = "pages";
  $("view-pages").setAttribute("aria-pressed", "true");
  $("view-flow").setAttribute("aria-pressed", "false");
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        const page = Number((entry.target as HTMLElement).dataset.page);
        if (!entry.isIntersecting) near.delete(page);
        else if (!near.has(page)) {
          near.add(page);
          void loadNear(page);
        }
      }
    },
    { root: area, rootMargin: "100% 0px" },
  );
  complete.page_sizes.forEach(([width, height], index) => {
    const page = document.createElement("div");
    page.className = "page";
    page.dataset.page = String(index + 1);
    page.setAttribute("role", "region");
    page.setAttribute("aria-label", `${index + 1}쪽`);
    const inner = document.createElement("div");
    inner.className = "sheet";
    inner.style.width = `${width}pt`;
    inner.style.height = `${height}pt`;
    page.appendChild(inner);
    area.appendChild(page);
    observer.observe(page);
  });
  $("total").textContent = `/ ${complete.page_count}`;
  layout();
  buildToc();
  // 첫 쪽을 먼저 그리고, 검색 색인과 썸네일은 그 뒤에 받는다(TH-51).
  await goTo(Number(params.get("page") ?? "1"));
  searchPages = (await fetchJson<{ pages: { page: number; spans: Span[] }[] }>("search.json")).pages;
  void buildThumbs();
  const ranges = params.get("highlight");
  if (ranges) await showRanges(parseRanges(ranges));
  document.body.dataset.ready = "true";
}

function bind(): void {
  if (params.get("nocopy") === "1") {
    document.body.classList.add("nocopy");
    document.addEventListener("copy", (event) => event.preventDefault());
  }
  if (params.get("noprint") === "1") document.body.classList.add("noprint");
  $("prev").addEventListener("click", () => void goTo(currentPage() - 1));
  $("next").addEventListener("click", () => void goTo(currentPage() + 1));
  $("page").addEventListener("change", (event) => void goTo(Number((event.target as HTMLInputElement).value)));
  $("zoom-out").addEventListener("click", () => setZoom(zoom / 1.25));
  $("zoom-in").addEventListener("click", () => setZoom(zoom * 1.25));
  $("fit-width").addEventListener("click", () => fit("width"));
  $("fit-page").addEventListener("click", () => fit("page"));
  $("print").addEventListener("click", () => window.print());
  $("view-pages").addEventListener("click", () => {
    if (complete?.page_count) setView("pages");
  });
  $("view-flow").addEventListener("click", () => {
    if (complete && "flow.html" in complete.files) setView("flow");
  });
  $("search").addEventListener("submit", (event) => {
    event.preventDefault();
    void runSearch();
  });
  document.addEventListener("keydown", (event) => {
    if (viewMode !== "pages") return;
    if ((event.target as HTMLElement).tagName === "INPUT") return;
    if (event.key === "ArrowRight" || event.key === "PageDown") void goTo(currentPage() + 1);
    else if (event.key === "ArrowLeft" || event.key === "PageUp") void goTo(currentPage() - 1);
    else if (event.key === "+") setZoom(zoom * 1.25);
    else if (event.key === "-") setZoom(zoom / 1.25);
    else return;
    event.preventDefault();
  });
  document.addEventListener("mouseup", () => {
    const items = selectionRanges(document);
    // 고른 영역의 요소 id는 서비스가 정한 부모 출처에만 알린다(REQ-UI-004).
    if (items.length && parentOrigin && window.parent !== window) window.parent.postMessage({ type: "selection", items }, parentOrigin);
  });
  window.addEventListener("message", (event) => {
    if (parentOrigin && event.origin !== parentOrigin) return;
    const data = event.data as { type?: string; items?: Range[] } & Config;
    if (data.type === "highlight" && data.items) void showRanges(data.items);
    if (data.type === "watermark") {
      watermark = data.watermark ?? "";
      for (const page of Array.from(document.querySelectorAll<HTMLElement>(".sheet"))) drawWatermark(page);
    }
    if (data.type === "config") void configure(data);
  });
  window.addEventListener("pagehide", () => {
    for (const url of flowObjectUrls) URL.revokeObjectURL(url);
    flowObjectUrls.length = 0;
  });
}

async function configure(config: Config): Promise<void> {
  if (config.token) headers[config.token.name] = config.token.value;
  if (config.watermark !== undefined) watermark = config.watermark;
  if (config.key) {
    const bytes = new Uint8Array(config.key.match(/../g)?.map((h) => parseInt(h, 16)) ?? []);
    key = await crypto.subtle.importKey("raw", bytes, "AES-GCM", false, ["decrypt"]);
  }
  await start();
}

bind();
// wait=1이면 서비스가 postMessage로 토큰·키를 넘길 때까지 기다린다(REQ-UI-002).
if (params.get("wait") !== "1") void start();
