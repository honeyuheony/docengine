// viewer-js: 쪽 HTML·SVG 위에 얹은 글 층(data-eid·data-off)으로 강조·칸 칠하기·선택 조회를 한다(REQ-VIEW-040).
// 요소 id와 글자 범위만으로 위치를 찾고, 화면 글을 비교해 위치를 어림하지 않는다(REQ-LINK-007). 런타임 의존이 없다.

export interface Range {
  eid: string;
  start: number;
  end: number;
}

/** 쪽 좌표(pt) 상자 [x0, y0, x1, y1]. */
export type Box = [number, number, number, number];

const SPAN = "[data-eid][data-off]";

function spanRange(span: Element): Range {
  const start = Number(span.getAttribute("data-off"));
  return { eid: span.getAttribute("data-eid") ?? "", start, end: start + (span.textContent ?? "").length };
}

function overlay(layer: HTMLElement, left: number, top: number, width: number, height: number, className: string): HTMLElement {
  const mark = document.createElement("div");
  mark.className = className;
  mark.style.cssText = `position:absolute;left:${left}px;top:${top}px;width:${width}px;height:${height}px;pointer-events:none`;
  layer.appendChild(mark);
  return mark;
}

/** 글 층 span 가운데 (요소, 범위)와 겹치는 글자 부분에 강조 상자를 얹는다. 얹은 상자 수를 돌려준다. */
export function highlight(root: ParentNode, eid: string, start = 0, end = Number.MAX_SAFE_INTEGER, className = "de-hl"): number {
  let count = 0;
  for (const span of Array.from(root.querySelectorAll<HTMLElement>(SPAN))) {
    const range = spanRange(span);
    if (range.eid !== eid || range.end <= start || range.start >= end) continue;
    const text = span.firstChild;
    const parent = span.offsetParent as HTMLElement | null;
    if (!text || !parent) continue;
    const dom = document.createRange();
    dom.setStart(text, Math.max(0, start - range.start));
    dom.setEnd(text, Math.min(range.end, end) - range.start);
    const origin = parent.getBoundingClientRect();
    const scaleX = origin.width / (parent.offsetWidth || origin.width || 1);
    const scaleY = origin.height / (parent.offsetHeight || origin.height || 1);
    for (const rect of Array.from(dom.getClientRects())) {
      overlay(parent, (rect.left - origin.left) / scaleX, (rect.top - origin.top) / scaleY, rect.width / scaleX, rect.height / scaleY, className);
      count += 1;
    }
  }
  return count;
}

/** 쪽 좌표 상자들(표 칸 등)을 칠한다. layer는 쪽 크기(pt)를 1pt = ptScale 화소로 그린 요소다. */
export function paintBoxes(layer: HTMLElement, boxes: Box[], ptScale = 96 / 72, className = "de-cell"): number {
  for (const [x0, y0, x1, y1] of boxes) {
    overlay(layer, x0 * ptScale, y0 * ptScale, (x1 - x0) * ptScale, (y1 - y0) * ptScale, className);
  }
  return boxes.length;
}

export function clearMarks(root: ParentNode, className = "de-hl"): void {
  for (const mark of Array.from(root.querySelectorAll(`.${className}`))) mark.remove();
}

/** 지금 선택 영역이 덮는 글 층 글자를 (요소 id, 글자 범위)로 돌려준다. 같은 요소의 이어진 범위는 합친다. */
export function selectionRanges(root: ParentNode, selection: Selection | null = document.getSelection()): Range[] {
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) return [];
  const chosen = selection.getRangeAt(0);
  const found: Range[] = [];
  for (const span of Array.from(root.querySelectorAll<HTMLElement>(SPAN))) {
    if (!chosen.intersectsNode(span)) continue;
    const range = spanRange(span);
    const text = span.firstChild;
    let start = range.start;
    let end = range.end;
    if (text && chosen.startContainer === text) start += chosen.startOffset;
    if (text && chosen.endContainer === text) end = range.start + chosen.endOffset;
    if (end <= start) continue;
    const last = found[found.length - 1];
    if (last && last.eid === range.eid && last.end >= start) last.end = Math.max(last.end, end);
    else found.push({ eid: range.eid, start, end });
  }
  return found;
}
