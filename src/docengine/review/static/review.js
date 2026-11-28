// docengine review 화면: 파일 목록, 쪽 보기(기본 뷰어 화면 iframe), 파싱 결과 탭 넷. 이 서버 밖으로 요청을 보내지 않는다.
"use strict";

const $ = (id) => document.getElementById(id);
const state = { current: null, tab: "markdown", page: 1, parts: new Map(), files: [] };

function cell(text) {
  const td = document.createElement("td");
  td.textContent = text == null ? "" : String(text);
  return td;
}

function renderFiles() {
  const rows = $("file-rows");
  rows.replaceChildren();
  for (const file of state.files) {
    const row = document.createElement("tr");
    row.dataset.id = file.id;
    row.dataset.status = file.status;
    if (file.status === "failed") row.classList.add("failed");
    if (file.status === "busy") row.classList.add("busy");
    if (state.current && state.current.id === file.id) row.classList.add("current");
    const name = document.createElement("td");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = file.id;
    button.addEventListener("click", () => void openFile(file.id));
    name.appendChild(button);
    row.append(name, cell(file.format || file.suffix), cell(file.pages), cell(file.seconds), cell(file.error));
    if (file.message) row.title = file.message;
    rows.appendChild(row);
  }
}

async function loadFiles() {
  const response = await fetch("/api/files");
  const listing = await response.json();
  $("folder").textContent = listing.folder;
  state.files = listing.files;
  renderFiles();
}

function replaceFile(summary) {
  state.files = state.files.map((file) => (file.id === summary.id ? summary : file));
  renderFiles();
}

async function openFile(id) {
  const file = state.files.find((f) => f.id === id);
  state.current = file;
  state.parts = new Map();
  state.page = 1;
  document.body.dataset.state = "converting";
  replaceFile({ ...file, status: "busy" });
  $("view-title").textContent = `${id} 변환 중`;
  $("viewer").hidden = true;
  $("view-error").hidden = true;
  $("tab-body").replaceChildren();
  let summary;
  try {
    summary = await requestConversion(id);
  } catch (error) {
    replaceFile(file);
    showViewError(error.message);
    document.body.dataset.state = "failed";
    return;
  }
  if (state.current.id !== id) return;
  state.current = summary;
  replaceFile(summary);
  if (summary.status === "failed") {
    $("view-title").textContent = `${id} 변환 실패`;
    showViewError(`${summary.error}: ${summary.message}`);
    $("tab-body").textContent = "변환에 실패해 파싱 결과가 없다.";
    document.body.dataset.state = "failed";
    return;
  }
  const kind = summary.pages > 0 ? `쪽 보기 ${summary.pages}쪽` : "흐름 보기(쪽 모델 없음)";
  $("view-title").textContent = `${id} · ${summary.format} · ${kind} · ${summary.seconds}초`;
  $("page-only").disabled = summary.pages === 0;
  const frame = $("viewer");
  frame.hidden = false;
  frame.src = `/app/index.html?package=${encodeURIComponent(`/pkg/${summary.token}/`)}`;
  await showTab(state.tab);
  document.body.dataset.state = "ready";
}

/** 서버가 JSON 아닌 오류(처리 안 된 500, 프록시 응답)를 돌려줘도 화면이 「변환 중」에 멈추지 않게 본문을 그대로 오류로 올린다. */
async function requestConversion(id) {
  const response = await fetch(`/api/convert?id=${encodeURIComponent(id)}`, { method: "POST" });
  const text = await response.text();
  let answer = null;
  try {
    answer = JSON.parse(text);
  } catch {
    throw new Error(`HTTP ${response.status}: ${text.slice(0, 300)}`);
  }
  if (!response.ok) throw new Error(`${answer.error}: ${answer.message}`);
  return answer;
}

function showViewError(message) {
  const box = $("view-error");
  box.textContent = message;
  box.hidden = false;
}

async function part(name) {
  if (!state.parts.has(name)) {
    const response = await fetch(`/api/part/${name}?id=${encodeURIComponent(state.current.id)}`);
    if (!response.ok) throw new Error(`${name}: HTTP ${response.status}`);
    state.parts.set(name, name === "markdown" ? await response.text() : await response.json());
  }
  return state.parts.get(name);
}

function filtering() {
  return state.current && state.current.pages > 0 && $("page-only").checked;
}

function pre(text) {
  const block = document.createElement("pre");
  block.textContent = text;
  return block;
}

function note(text) {
  const box = document.createElement("p");
  box.className = "note";
  box.textContent = text;
  return box;
}

function item(fields, body, page) {
  const box = document.createElement("article");
  box.className = "item";
  if (page != null) box.dataset.page = String(page);
  const header = document.createElement("header");
  for (const [className, text] of fields) {
    const span = document.createElement("span");
    if (className) span.className = className;
    span.textContent = text;
    header.appendChild(span);
  }
  box.append(header, pre(body));
  return box;
}

function pages(start, end) {
  if (start == null) return "쪽 모름";
  return start === end ? `${start}쪽` : `${start}–${end}쪽`;
}

function chunkView(chunks) {
  const body = [];
  if (chunks.error) return [note(`청크를 만들지 못했다: ${chunks.error}`)];
  const shown = filtering() ? chunks.filter((c) => c.page_start != null && c.page_start <= state.page && state.page <= c.page_end) : chunks;
  body.push(note(`docparse chunk_document 청크 ${chunks.length}개${filtering() ? ` 가운데 ${state.page}쪽에 걸친 ${shown.length}개` : ""}`));
  chunks.forEach((chunk, index) => {
    if (!shown.includes(chunk)) return;
    const path = chunk.section_path.length ? chunk.section_path.join(" › ") : "(절 경로 없음)";
    body.push(item([["", `#${index + 1}`], ["path", path], ["", `${chunk.char_count}자`], ["", pages(chunk.page_start, chunk.page_end)]], chunk.text, chunk.page_start));
  });
  return body;
}

function okfView(document_) {
  if (document_.error) return [note(`OKF 요소를 만들지 못했다: ${document_.error}`)];
  const body = [];
  if (state.current.okf_note) body.push(note(state.current.okf_note));
  const elements = document_.elements;
  const shown = filtering() ? elements.filter((e) => e.page === state.page) : elements;
  const metadata = Object.entries(document_.metadata).map(([k, v]) => `${k}: ${v}`).join(" · ");
  body.push(note(`build_document 요소 ${elements.length}개${filtering() ? ` 가운데 ${state.page}쪽 ${shown.length}개` : ""} · source_kind ${document_.source_kind}${metadata ? ` · ${metadata}` : ""}`));
  for (const element of shown) {
    const fields = [["", `#${element.reading_order}`], ["", element.kind]];
    if (element.level != null) fields.push(["", `level ${element.level}`]);
    fields.push(["path", element.section_path.length ? element.section_path.join(" › ") : "(절 경로 없음)"]);
    fields.push(["", element.page == null ? "쪽 모름" : `${element.page}쪽`]);
    if (element.table) fields.push(["", `표 ${element.table.num_rows}×${element.table.num_cols}`]);
    let text = element.text;
    if (element.caption) text += `\n[caption] ${element.caption}`;
    if (element.image_error) text += `\n[image_error] ${element.image_error}`;
    body.push(item(fields, text, element.page));
  }
  return body;
}

/** 큰 정본도 열 수 있게 접힌 마디는 처음 펼칠 때 자식을 만든다. */
function tree(value, label) {
  if (value === null || typeof value !== "object") {
    const leaf = document.createElement("div");
    leaf.className = "leaf";
    const key = document.createElement("span");
    key.className = "key";
    key.textContent = label === undefined ? "" : `${label}: `;
    leaf.append(key, JSON.stringify(value));
    return leaf;
  }
  const node = document.createElement("details");
  const summary = document.createElement("summary");
  const size = Array.isArray(value) ? `[${value.length}]` : `{${Object.keys(value).length}}`;
  summary.textContent = `${label === undefined ? "정본" : label} ${size}`;
  node.appendChild(summary);
  node.addEventListener(
    "toggle",
    () => {
      if (node.childElementCount > 1) return;
      for (const [key, child] of Object.entries(value)) node.appendChild(tree(child, key));
    },
  );
  return node;
}

async function showTab(name) {
  state.tab = name;
  for (const button of document.querySelectorAll(".tabs button")) button.setAttribute("aria-selected", String(button.dataset.tab === name));
  const target = $("tab-body");
  if (!state.current || state.current.status !== "done") return;
  const id = state.current.id;
  let content;
  try {
    const value = await part(name);
    if (state.current.id !== id || state.tab !== name) return;
    if (name === "markdown") content = [pre(value)];
    else if (name === "chunks") content = chunkView(value);
    else if (name === "okf") content = okfView(value);
    else {
      const root = document.createElement("div");
      root.className = "tree";
      const top = tree(value);
      root.appendChild(top);
      top.open = true;
      content = [root];
    }
  } catch (error) {
    content = [note(error.message)];
  }
  target.replaceChildren(...content);
  target.dataset.tab = name;
}

/** 기본 뷰어 화면(같은 출처)의 쪽 영역 스크롤에서 지금 쪽을 읽는다. 뷰어의 currentPage와 같은 규칙이다. */
function viewerPage(frameDocument) {
  const area = frameDocument.getElementById("pages");
  if (!area) return 1;
  const middle = area.scrollTop + area.clientHeight / 3;
  let found = 1;
  for (const element of frameDocument.querySelectorAll(".page")) if (element.offsetTop <= middle) found = Number(element.dataset.page);
  return found;
}

/** 뷰어가 첫 쪽을 그린 뒤(body data-ready) 뷰어의 폭 맞춤 버튼을 눌러 쪽 전체 폭이 보이게 한다. */
function fitWhenReady(frameDocument) {
  const fit = () => frameDocument.getElementById("fit-width")?.click();
  if (frameDocument.body.dataset.ready === "true") return fit();
  const watcher = new MutationObserver(() => {
    if (frameDocument.body.dataset.ready !== "true") return;
    watcher.disconnect();
    fit();
  });
  watcher.observe(frameDocument.body, { attributes: true, attributeFilter: ["data-ready"] });
}

/** 뷰어의 쪽 번호 입력은 이동 버튼·쪽 번호·목차·썸네일·방향 키로 옮길 때만 바뀌고 스크롤로는 바뀌지 않는다. */
function viewerInputPage(frameDocument) {
  return Number(frameDocument.getElementById("page")?.value) || 1;
}

function showPage(page) {
  if (page === state.page) return;
  state.page = page;
  updatePageLabel();
  if (filtering() && (state.tab === "chunks" || state.tab === "okf")) void showTab(state.tab);
}

/** 뷰어에서 쪽을 옮기면 그 쪽을, 그 뒤 사용자가 스크롤하면 위 1/3 규칙의 쪽을 지금 쪽으로 삼는다. */
function followViewer() {
  const frameDocument = $("viewer").contentDocument;
  const area = frameDocument && frameDocument.getElementById("pages");
  if (!area) return;
  if (state.current && state.current.pages > 0) fitWhenReady(frameDocument);
  // 쪽 영역에 다 들어가는 문서는 스크롤이 없어 이동을 쪽 번호 입력으로만 알 수 있다.
  const moved = { page: viewerInputPage(frameDocument), scrollTop: area.scrollTop };
  showPage(moved.page);
  const noticeMove = () => {
    const page = viewerInputPage(frameDocument);
    if (page === moved.page) return;
    moved.page = page;
    moved.scrollTop = area.scrollTop;
    showPage(page);
  };
  // 뷰어의 처리기가 쪽 번호를 바꾼 뒤에 읽도록 문서 단계(bubble)에서 듣는다.
  for (const type of ["click", "change", "keydown"]) frameDocument.addEventListener(type, noticeMove);
  let pending = false;
  area.addEventListener("scroll", () => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      noticeMove();
      // 이동이 일으킨 스크롤은 옮긴 쪽을 지키고, 사용자가 스크롤한 뒤에만 위치로 쪽을 정한다.
      if (moved.scrollTop !== null && Math.abs(area.scrollTop - moved.scrollTop) < 1) return;
      moved.scrollTop = null;
      showPage(viewerPage(frameDocument));
    });
  });
}

function updatePageLabel() {
  const pagesKnown = state.current && state.current.pages > 0;
  $("page-label").textContent = pagesKnown ? `쪽 보기의 현재 쪽(${state.page}쪽)만` : "쪽 보기의 현재 쪽만(쪽 모델 없음)";
  document.body.dataset.page = String(state.page);
}

for (const button of document.querySelectorAll(".tabs button")) button.addEventListener("click", () => void showTab(button.dataset.tab));
$("page-only").addEventListener("change", () => void showTab(state.tab));
$("viewer").addEventListener("load", () => {
  updatePageLabel();
  followViewer();
});
void loadFiles();
