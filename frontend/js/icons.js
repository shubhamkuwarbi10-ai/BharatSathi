/*
 * Small line icons as inline SVG (24 x 24, drawn with the text colour). No emoji: old Android
 * phones draw emoji badly and TalkBack reads them out in English. Every icon is aria-hidden and
 * always sits next to words, so it is never the only signal.
 * Redrawn for the 2026-12-28 theme (square corners everywhere): square line ends and sharp joins,
 * and the round frames of info, clock, the "बाकी" mark and the sun are now square. A shape keeps a
 * curve only where the curve IS the picture (question mark, sound waves, heads, camera lens).
 */

const PATHS = {
  home: ["M3 11l9-8 9 8M5 9.5V21h5v-6h4v6h5V9.5"],
  next: ["M5 12h14M13 6l6 6-6 6"],
  chevron: ["M9 6l6 6-6 6"],
  info: [{ rect: [3.5, 3.5, 17, 17] }, "M12 11v6M12 7.5v.5"],
  check: ["M4 12.5l5 5L20 6.5"],
  cross: ["M6 6l12 12M18 6L6 18"],
  question: ["M9 9a3 3 0 1 1 4.2 2.75c-.75.35-1.2 1.05-1.2 1.85V14.5M12 18v.5"],
  clock: [{ rect: [3.5, 3.5, 17, 17] }, "M12 7v5l3 2"],
  deflect: ["M4 19V8h15M15 4l4 4-4 4"],
  alert: ["M12 3.5L2.5 20h19L12 3.5zM12 10v4M12 17v.5"],
  page: ["M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"],
  speaker: ["M3 9v6h4l5 4V5L7 9H3zM16 8.5a5 5 0 0 1 0 7M19 5.5a9 9 0 0 1 0 13"],
  stop: ["M7 7h10v10H7z"],
  camera: ["M3 8h4l2-3h6l2 3h4v12H3z", { circle: [12, 13.5, 3.5] }],
  pencil: ["M4 20l1-4L16 5l3 3L8 19l-4 1zM14 7l3 3"],
  copy: [{ rect: [9, 9, 11, 11] }, "M5 15V4h11"],
  shield: ["M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6z"],
  people: [{ circle: [9, 8, 3.5] }, "M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M18 14a5.5 5.5 0 0 1 3.5 6"],
  sun: ["M12 8l4 4-4 4-4-4zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"],
  frame: ["M3 7V3h4M17 3h4v4M21 17v4h-4M7 21H3v-4M8 7h8v10H8z"],
  paper: ["M7 3h10v18H7zM10 8h4M10 12h4M10 16h4"],
  // Home's side panels (js/screens/home-panels.js): notices, sign-in, speaking instead of typing.
  bell: ["M6 17v-6a6 6 0 0 1 12 0v6l2 2H4zM10 21h4"],
  lock: [{ rect: [4.5, 10.5, 15, 10] }, "M8 10.5V7a4 4 0 0 1 8 0v3.5"],
  mic: [{ rect: [9, 3, 6, 11] }, "M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8"],
  // The "बाकी" (still to do) mark: an empty square box. The name stays "circle" for the screens.
  circle: [{ rect: [5, 5, 14, 14] }],
};

const SVG_NS = "http://www.w3.org/2000/svg";

function part(spec) {
  if (typeof spec === "string") return svgNode("path", { d: spec });
  if (spec.circle) {
    const [cx, cy, r] = spec.circle;
    return svgNode("circle", { cx, cy, r });
  }
  const [x, y, width, height] = spec.rect;
  return svgNode("rect", { x, y, width, height });
}

function svgNode(tag, attrs) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}

// icon("check") -> <svg class="icon" aria-hidden="true">...</svg>. Size comes from CSS (.icon = 1.2em),
// so the icon grows with the user's own text size.
export function icon(name) {
  const svg = svgNode("svg", {
    class: "icon", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor",
    "stroke-width": "2.2", "stroke-linecap": "square", "stroke-linejoin": "miter",
    "aria-hidden": "true", focusable: "false",
  });
  for (const spec of PATHS[name] || PATHS.info) svg.append(part(spec));
  return svg;
}
