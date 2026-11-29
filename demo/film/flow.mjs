// Renders a diagram from diagrams.mjs to static markup for the composition: React Flow,
// server-rendered (each node declares its size and handles, so edges need no browser), with
// the film's own node and edge components. GSAP animates the markup; no React runs in the page.
// The sequence diagram is drawn here directly in the same style, since React Flow has no such
// layout. Every animated part carries data-id (what beats name) and data-order (build order).

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ReactFlow, ReactFlowProvider, Background, Position, getSmoothStepPath, getBezierPath, getStraightPath } from "@xyflow/react";

export const VIEW = { w: 1376, h: 860 };
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const SIDE = { left: Position.Left, right: Position.Right, top: Position.Top, bottom: Position.Bottom };

// Small line icons, 20x20, drawn with currentColor.
const ICONS = {
  people: '<circle cx="7" cy="7" r="3"/><circle cx="14" cy="8" r="2.4"/><path d="M1.5 17c.6-3.4 2.8-5 5.5-5s4.9 1.6 5.5 5M12 12.6c2.9-.4 5.6 1 6.4 4.4"/>',
  chat: '<path d="M3 4.5h14v9H8.5L5 16.5v-3H3z"/>',
  core: '<rect x="4" y="4" width="12" height="12" rx="2.5"/><rect x="7.5" y="7.5" width="5" height="5" rx="1"/><path d="M8 1.5v2.5M12 1.5v2.5M8 16v2.5M12 16v2.5M1.5 8H4M1.5 12H4M16 8h2.5M16 12h2.5"/>',
  git: '<circle cx="5" cy="4.5" r="2"/><circle cx="5" cy="15.5" r="2"/><circle cx="15" cy="7.5" r="2"/><path d="M5 6.5v7M15 9.5c0 3-4 3-8.5 5"/>',
  ticket: '<path d="M3 5h14v3a2 2 0 0 0 0 4v3H3v-3a2 2 0 0 0 0-4z"/><path d="M8 8h4M8 12h4"/>',
  book: '<path d="M4 3.5h9.5a2 2 0 0 1 2 2v11H6a2 2 0 0 1-2-2z"/><path d="M4 14.5a2 2 0 0 1 2-2h9.5"/>',
  spark: '<path d="M10 2.5l1.8 5.7 5.7 1.8-5.7 1.8L10 17.5l-1.8-5.7L2.5 10l5.7-1.8z"/>',
  trace: '<path d="M2 10h3.5l2-5 3 10 2-5H18"/>',
  gate: '<path d="M10 2.5l6.5 2.5v5c0 4-3 6.5-6.5 7.5-3.5-1-6.5-3.5-6.5-7.5v-5z"/><path d="M7 10h6M10 7v6"/>',
  shield: '<path d="M10 2.5l6.5 2.5v5c0 4-3 6.5-6.5 7.5-3.5-1-6.5-3.5-6.5-7.5v-5z"/><path d="M7.2 10l2 2 3.8-4"/>',
  box: '<path d="M3 6.5L10 3l7 3.5v7L10 17l-7-3.5z"/><path d="M3 6.5L10 10l7-3.5M10 10v7"/>',
  globe: '<circle cx="10" cy="10" r="7.5"/><path d="M2.5 10h15M10 2.5c2.5 2.5 2.5 12.5 0 15M10 2.5c-2.5 2.5-2.5 12.5 0 15"/>',
  queue: '<rect x="3" y="4" width="14" height="3" rx="1"/><rect x="3" y="8.5" width="14" height="3" rx="1"/><rect x="3" y="13" width="14" height="3" rx="1"/>',
  file: '<path d="M5 2.5h7l3.5 3.5v11.5H5z"/><path d="M12 2.5V6h3.5M7.5 10h5M7.5 13h5"/>',
  db: '<ellipse cx="10" cy="5" rx="6.5" ry="2.5"/><path d="M3.5 5v10c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5V5M3.5 10c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5"/>',
};
const icon = (name) => (name ? `<svg class="ic" viewBox="0 0 20 20">${ICONS[name]}</svg>` : "");

// The film's node: icon, label and an optional second line; a glow layer for focus.
function Box({ data }) {
  const { label, sub, tone, icon: ic, mono, order, id } = data;
  const inner = tone === "dot" ? "" : tone === "group" ? `<span class="gl">${esc(label)}</span>`
    : `${icon(ic)}<span class="tx"><b${mono ? ' class="mono"' : ""}>${esc(label)}</b>${sub ? `<small class="mono">${esc(sub)}</small>` : ""}</span>${tone === "planned" ? '<span class="tag">planned</span>' : ""}`;
  return h("div", {
    className: `dn t-${tone}${data.end ? " end" : ""}`, "data-id": id, "data-order": order,
    dangerouslySetInnerHTML: { __html: `<span class="glow"></span>${inner}` },
  });
}

// The film's edge: a base path, a lit copy for focus and a travelling dot. The label goes to
// an HTML layer (collected here), since React Flow's SVG labels need a browser to measure.
function makeEdge(labels, marker) {
  return function FlowEdge({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data }) {
    const p = { sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition };
    let path, lx, ly;
    if (data.shape === "straight") [path, lx, ly] = getStraightPath(p);
    else if (data.shape === "bezier") [path, lx, ly] = getBezierPath({ ...p, curvature: 0.35 });
    else if (data.shape === "loop") {
      const d = sourcePosition === Position.Bottom ? 1 : -1;
      path = `M${sourceX},${sourceY} C${sourceX},${sourceY + d * 110} ${targetX + 40},${targetY + d * 110} ${targetX},${targetY}`;
      [lx, ly] = [(sourceX + targetX) / 2, sourceY + d * 95];
    } else [path, lx, ly] = getSmoothStepPath({ ...p, borderRadius: 16, centerX: data.centerX, centerY: data.centerY, offset: data.offset ?? 24 });
    if (data.label) labels.push({ id, text: data.label, plannedPart: data.planned_part, x: data.lx ?? lx, y: data.ly ?? ly, align: data.align || "center", planned: data.planned, order: data.order });
    const cls = `de${data.planned ? " planned" : ""}${data.dotted ? " dotted" : ""}`;
    const mEnd = `url(#${marker})`, mLit = `url(#${marker}-lit)`;
    return h("g", { className: cls, "data-id": id, "data-order": data.order }, [
      h("path", { key: "b", className: "de-base", d: path, markerEnd: mEnd, markerStart: data.both ? mEnd : undefined }),
      h("path", { key: "l", className: "de-lit", d: path, markerEnd: mLit, markerStart: data.both ? mLit : undefined }),
      h("path", { key: "d", className: "de-dot", d: path }),
    ]);
  };
}

function markers(id) {
  const m = (name, color) => `<marker id="${name}" viewBox="0 0 12 12" refX="10" refY="6" markerWidth="12" markerHeight="12" markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M1.5 1.5 L10.5 6 L1.5 10.5 Z" fill="${color}"/></marker>`;
  return `<svg class="dmarkers" width="0" height="0"><defs>${m(`arr-${id}`, "#7f879e")}${m(`arr-${id}-lit`, "#8ea6ff")}</defs></svg>`;
}

function labelHtml(l) {
  let text = esc(l.text).replace(/\n/g, "<br/>");
  if (l.plannedPart) text = text.replace(esc(l.plannedPart), `<span class="pl">${esc(l.plannedPart)}</span>`);
  return `<div class="dl a-${l.align}${l.planned ? " planned" : ""}" data-id="${l.id}" data-order="${l.order}" style="left:${l.x}px;top:${l.y}px"><span>${text}</span></div>`;
}

// A React Flow graph. Build order: nodes left to right and top to bottom, each edge after
// both its ends; a label with its edge.
function renderFlow(id, d) {
  const handles = {};
  const add = (node, type, [, side, frac], hid, n) => {
    const x = side === "left" ? 0 : side === "right" ? n[4] : n[4] * frac;
    const y = side === "top" ? 0 : side === "bottom" ? n[5] : n[5] * frac;
    (handles[node] ||= []).push({ id: hid, type, position: SIDE[side], x: x - 0.5, y: y - 0.5, width: 1, height: 1 });
  };
  const byId = Object.fromEntries(d.nodes.map((n) => [n[0], n]));
  const order = {};
  [...d.nodes].filter((n) => n[6]?.tone !== "group").sort((a, b) => a[2] + a[3] * 0.6 - (b[2] + b[3] * 0.6)).forEach((n, i) => (order[n[0]] = i));
  const edges = d.edges.map(([eid, from, to, o = {}]) => {
    add(from[0], "source", from, `${eid}-s`, byId[from[0]]);
    add(to[0], "target", to, `${eid}-t`, byId[to[0]]);
    const ord = Math.max(order[from[0]] ?? 0, order[to[0]] ?? 0) + 0.5;
    return { id: eid, source: from[0], target: to[0], sourceHandle: `${eid}-s`, targetHandle: `${eid}-t`, type: "film", data: { ...o, order: ord } };
  });
  const nodes = d.nodes.map(([nid, label, x, y, w, hgt, o = {}]) => ({
    id: nid, type: "box", position: { x, y }, width: w, height: hgt, handles: handles[nid] || [],
    zIndex: o.tone === "group" ? -1 : 0,
    data: { id: nid, label, sub: o.sub, tone: o.tone || "normal", icon: o.icon, mono: o.mono, end: o.end, order: o.tone === "group" ? -1 : order[nid] },
  }));
  const labels = [];
  const marker = `arr-${id}`;
  const flow = renderToStaticMarkup(h(ReactFlowProvider, { initialNodes: nodes, initialEdges: edges, initialWidth: VIEW.w, initialHeight: VIEW.h },
    h(ReactFlow, {
      nodes, edges, width: VIEW.w, height: VIEW.h, nodeTypes: { box: Box }, edgeTypes: { film: makeEdge(labels, marker) },
      proOptions: { hideAttribution: true }, nodesDraggable: false, elementsSelectable: false,
    }, h(Background, { gap: 28, size: 1.6, color: "rgba(255,255,255,0.075)" }))));
  // Labels sit over the edges, in the viewport's coordinates.
  return `${markers(id)}${flow}<div class="dlabels">${labels.map(labelHtml).join("")}</div>`;
}

// The sequence diagram: participants on top, lifelines, messages row by row, loop and opt frames.
function renderSequence(id, d) {
  const X = Object.fromEntries(d.participants.map((p) => [p[0], p[2]]));
  const TOP = 92, ROW = 33;
  const out = [];
  d.participants.forEach(([pid, label, x], i) => {
    out.push(`<div class="dn t-normal seqp" data-id="${pid}" data-order="${i * 0.1}" style="left:${x - 88}px;top:12px;width:176px;height:58px"><span class="glow"></span>${pid === "U" ? icon("people") : ""}<span class="tx"><b>${esc(label)}</b></span></div>`);
  });
  let y = TOP;
  const svg = [];
  const html = [];
  const open = [];
  let order = 1;
  const minX = Math.min(...Object.values(X)) - 70, maxX = Math.max(...Object.values(X)) + 70;
  for (const s of d.steps) {
    if (s[0] === "loop" || s[0] === "opt") {
      y += 8;
      open.push({ kind: s[0], label: s[1], y, order: order });
      y += 26;
      continue;
    }
    if (s[0] === "end") {
      const b = open.pop();
      const inset = open.length * 14;
      const bid = `${b.kind}-${b.y}`;
      svg.push(`<rect class="seqframe" data-id="${bid}" data-order="${b.order}" x="${minX + inset}" y="${b.y}" width="${maxX - minX - 2 * inset}" height="${y - b.y + 4}" rx="10"/>`);
      html.push(`<div class="seqtag" data-id="${bid}" data-order="${b.order}" style="left:${minX + inset + 10}px;top:${b.y + 4}px"><b>${b.kind}</b> ${esc(b.label)}</div>`);
      y += 12;
      continue;
    }
    const [mid, from, to, label, o = {}] = s;
    y += ROW;
    const x1 = X[from], x2 = X[to];
    let path;
    if (from === to) {
      path = `M${x1},${y - 10} C${x1 + 70},${y - 10} ${x1 + 70},${y + 16} ${x1 + 4},${y + 16}`;
      html.push(`<div class="dl seql a-right" data-id="${mid}" data-order="${order}" style="left:${x1 - 14}px;top:${y + 3}px"><span>${esc(label)}</span></div>`);
      y += 18;
    } else {
      const dir = Math.sign(x2 - x1);
      path = `M${x1 + dir * 4},${y} L${x2 - dir * 6},${y}`;
      html.push(`<div class="dl seql" data-id="${mid}" data-order="${order}" style="left:${(x1 + x2) / 2}px;top:${y - 13}px"><span>${esc(label)}</span></div>`);
    }
    svg.push(`<g class="de${o.reply ? " dotted" : ""}" data-id="${mid}" data-order="${order}"><path class="de-base" d="${path}" marker-end="url(#arr-${id})"/><path class="de-lit" d="${path}" marker-end="url(#arr-${id}-lit)"/><path class="de-dot" d="${path}"/></g>`);
    order += 1;
  }
  const lifelines = d.participants.map(([pid, , x]) => `<line class="life" x1="${x}" y1="70" x2="${x}" y2="${y + 22}"/>`).join("");
  return `${markers(id)}<div class="seq"><svg class="seqsvg" width="${VIEW.w}" height="${VIEW.h}">${lifelines}${svg.join("")}</svg>${out.join("")}${html.join("")}</div>`;
}

export function renderDiagram(id, d) {
  return d.sequence ? renderSequence(id, d) : renderFlow(id, d);
}
