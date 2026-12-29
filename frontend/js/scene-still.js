/*
 * The 3D scene's still picture, and the flat drawings it shares with js/scene3d.js (the layout and
 * the 2D canvases that become its textures). No three.js here, so the still costs nothing to load.
 *
 * The picture: a ruled report sheet, tilted back a little, with written lines in ink, a saffron
 * scan band across it and an ink tick in the margin of every line the band has passed.
 * The still IS the scene's first frame: the same tilt and camera are projected here by hand, so the
 * swap from the still to the live canvas does not jump. No text and no gradients, only shapes.
 */

// Palette values (css/base.css tokens, light theme). SVG attributes cannot read CSS variables, so
// they are copied. The scan band keeps the saffron accent; the shadow is the navy ink, softly.
export const COLOR = {
  paper: "#FFFFFF", rule: "#C9D6EA", ink: "#13233F", saffron: "#E07B1F",
  margin: "#C9691A", edge: "rgba(19,35,63,0.16)", shadow: "#13233F",
};

// World units, as in three.js (v grows upward). The sheet is 1.6 x 1.0; the camera has a low field
// of view, so the tilt reads as depth without a fisheye look. shift/lift move the tilted sheet so it
// and its shadow sit in the middle of the figure; halfAspect is the half-width the view must keep.
export const SHEET = { w: 1.6, h: 1.0 };
export const VIEW = { fov: 22, dist: 3.4, tiltX: -0.35, tiltY: 0.25, shift: 0.04, lift: 0.04, halfAspect: 1.3 };
// The scan band: its leading (lower) edge moves from `from` to `to`; the still shows it at `still`
// (a fraction of the pass), over the fifth line with four lines ticked.
export const BAND = { h: 0.08, from: 0.29, to: -0.48, still: 0.54, alpha: 0.5 };
// The band's thin ink edge sticks out a little past the sheet, like the bar of a scanner.
export const EDGE = { h: 0.008, over: 0.04 };
// A tick: three points around its centre; a square-ended ink stroke, drawn in a size x size square.
export const TICK = { points: [[-0.045, 0.004], [-0.014, -0.03], [0.05, 0.05]], stroke: 0.018, size: 0.13 };
// The soft shadow of the sheet on the light ground: a blurred rectangle a little behind and below.
export const SHADOW = { rect: [-0.76, -0.56, 0.76, 0.4], depth: -0.04, blur: 0.045, alpha: 0.28 };

const RULE_TOP = 0.27, RULE_GAP = 0.1, TEXT_U = -0.5, TICK_U = -0.68, MARGIN_U = -0.56;
// Word lengths of the eight written lines (authored, so the page reads as a short report).
const WORDS = [
  [0.22, 0.14, 0.3, 0.18, 0.2], [0.3, 0.12, 0.26, 0.24, 0.12], [0.18, 0.28, 0.2],
  [0.26, 0.2, 0.16, 0.26, 0.14], [0.14, 0.32, 0.22, 0.26], [0.24, 0.18, 0.12],
  [0.28, 0.16, 0.22, 0.2, 0.16], [0.2, 0.26],
];

// Progress of the band (0..1) -> its leading edge; a ruled line -> the progress that passes it.
export const bandEdge = (s) => BAND.from + (BAND.to - BAND.from) * s;
export const passAt = (rule) => (BAND.from - rule) / (BAND.from - BAND.to);

let cached = null;

// Everything flat on the sheet as rectangles [u0, v0, u1, v1]; ticks as centres with their line.
// Made once; the still and the WebGL texture both draw from it.
export function layout() {
  if (cached) return cached;
  const random = seeded(7);
  const rules = [], ink = [], ticks = [];
  for (let i = 0; i < WORDS.length; i++) {
    const rule = RULE_TOP - i * RULE_GAP;
    rules.push([-SHEET.w / 2, rule - 0.0025, SHEET.w / 2, rule + 0.0025]);
    ticks.push({ u: TICK_U, v: rule + 0.035, rule });
    writeLine(ink, WORDS[i], TEXT_U, rule, 1, random);
  }
  writeLine(ink, [0.34, 0.22], TEXT_U, 0.355, 1.4, random); // the report's heading, bolder
  writeLine(ink, [0.1, 0.12], 0.46, 0.355, 1, random); // its date, on the right
  const margin = [MARGIN_U - 0.003, -SHEET.h / 2, MARGIN_U + 0.003, SHEET.h / 2];
  cached = { rules, ink, ticks, margin };
  return cached;
}

// One written line in the Devanagari manner: each word is a top bar (the shirorekha) with short
// strokes hanging from it, and now and then a small stroke above it, like a vowel sign.
function writeLine(ink, words, start, rule, weight, random) {
  const top = rule + 0.047 + (weight - 1) * 0.02;
  let u = start;
  for (const length of words) {
    const end = u + length;
    ink.push([u, top - 0.01 * weight, end, top]);
    for (let x = u + 0.006; x < end - 0.008; x += 0.02 + random() * 0.012) {
      const drop = (0.022 + random() * 0.012) * weight;
      ink.push([x, top - drop, x + 0.007 * weight, top]);
      if (random() < 0.12) ink.push([x, top, x + 0.007, top + 0.016]);
    }
    u = end + 0.045;
  }
}

// A small fixed-seed random generator: the same "handwriting" on every load and in both drawings.
function seeded(seed) {
  let state = seed;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

// The scene's camera as plain maths: a point on the sheet (u, v, depth w) -> an SVG point.
// Rotation order X then Y, as three.js applies Euler "XYZ"; SVG units: 100 = half the figure height.
function project(u, v, w = 0) {
  const a = Math.cos(VIEW.tiltX), b = Math.sin(VIEW.tiltX);
  const c = Math.cos(VIEW.tiltY), d = Math.sin(VIEW.tiltY);
  const x = c * u + d * w + VIEW.shift;
  const y = b * d * u + a * v - b * c * w + VIEW.lift;
  const z = -a * d * u + b * v + a * c * w;
  const k = (100 / Math.tan((VIEW.fov * Math.PI) / 360)) / (VIEW.dist - z);
  return [x * k, -y * k];
}

// About how many SVG units one sheet unit is at the centre (for stroke widths and the blur).
const UNIT = 100 / Math.tan((VIEW.fov * Math.PI) / 360) / VIEW.dist;

const NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...children) {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  node.append(...children);
  return node;
}

const num = (n) => n.toFixed(1);
const point = ([x, y]) => `${num(x)} ${num(y)}`;

// Rectangles on the sheet -> one path of projected four-corner shapes.
function quads(rects, w = 0) {
  return rects.map(([u0, v0, u1, v1]) => {
    const corners = [[u0, v0], [u1, v0], [u1, v1], [u0, v1]].map(([u, v]) => point(project(u, v, w)));
    return `M${corners.join("L")}Z`;
  }).join("");
}

// Each tick as an open three-point line.
function tickPaths(ticks) {
  return ticks.map((t) => {
    const points = TICK.points.map(([du, dv]) => point(project(t.u + du, t.v + dv, 0.004)));
    return `M${points.join("L")}`;
  }).join("");
}

let ids = 0;

// The still picture: an <svg> that fills the figure. "meet" keeps the whole sheet in view at any
// width, the same rule the WebGL camera follows (scene3d.js fit()).
export function stillSvg() {
  const L = layout();
  const edge = bandEdge(BAND.still);
  const blur = `scene-soft-${++ids}`; // ids must be unique while two figures are on the page
  const half = VIEW.halfAspect * 100;
  const sheet = [-SHEET.w / 2, -SHEET.h / 2, SHEET.w / 2, SHEET.h / 2];
  const done = L.ticks.filter((t) => passAt(t.rule) <= BAND.still);
  return svg("svg", {
    class: "scene-still", viewBox: `${-half} -100 ${2 * half} 200`,
    preserveAspectRatio: "xMidYMid meet", focusable: "false",
  },
  svg("defs", {}, svg("filter", { id: blur, x: "-20%", y: "-30%", width: "140%", height: "160%" },
    svg("feGaussianBlur", { stdDeviation: num(SHADOW.blur * UNIT) }))),
  svg("path", { d: quads([SHADOW.rect], SHADOW.depth), fill: COLOR.shadow, "fill-opacity": SHADOW.alpha, filter: `url(#${blur})` }),
  svg("path", { d: quads([sheet]), fill: COLOR.paper, stroke: COLOR.edge, "stroke-width": 1, "vector-effect": "non-scaling-stroke" }),
  svg("path", { d: quads(L.rules), fill: COLOR.rule }),
  svg("path", { d: quads([L.margin]), fill: COLOR.margin }),
  svg("path", { d: quads(L.ink), fill: COLOR.ink }),
  svg("path", { d: quads([[sheet[0], edge, sheet[2], edge + BAND.h]], 0.002), fill: COLOR.saffron, "fill-opacity": BAND.alpha }),
  svg("path", { d: quads([[sheet[0] - EDGE.over, edge - EDGE.h / 2, sheet[2] + EDGE.over, edge + EDGE.h / 2]], 0.003), fill: COLOR.ink }),
  svg("path", {
    d: tickPaths(done), fill: "none", stroke: COLOR.ink, "stroke-width": num(TICK.stroke * UNIT),
    "stroke-linecap": "square", "stroke-linejoin": "miter",
  }));
}

// ------------------------------------------------------------ the same drawings on 2D canvases

function canvas2d(w, h) {
  const c = document.createElement("canvas");
  c.width = Math.round(w);
  c.height = Math.round(h);
  return [c, c.getContext("2d")];
}

// The flat sheet, drawn once (pixels per sheet unit): paper, blue rules, the margin line, the
// written ink and a hairline edge.
export function sheetCanvas(pixels) {
  const L = layout();
  const [c, g] = canvas2d(SHEET.w * pixels, SHEET.h * pixels);
  const rect = ([u0, v0, u1, v1]) =>
    g.fillRect((u0 + SHEET.w / 2) * pixels, (SHEET.h / 2 - v1) * pixels, (u1 - u0) * pixels, (v1 - v0) * pixels);
  g.fillStyle = COLOR.paper;
  g.fillRect(0, 0, c.width, c.height);
  g.fillStyle = COLOR.rule;
  L.rules.forEach(rect);
  g.fillStyle = COLOR.margin;
  rect(L.margin);
  g.fillStyle = COLOR.ink;
  L.ink.forEach(rect);
  g.strokeStyle = COLOR.edge;
  g.lineWidth = 4;
  g.strokeRect(2, 2, c.width - 4, c.height - 4);
  return c;
}

// One ink tick on a clear TICK.size square; every tick in the scene shares it.
export function tickCanvas() {
  const [c, g] = canvas2d(128, 128);
  const k = 128 / TICK.size;
  g.strokeStyle = COLOR.ink;
  g.lineWidth = TICK.stroke * k;
  g.lineCap = "square";
  g.lineJoin = "miter";
  g.beginPath();
  TICK.points.forEach(([u, v], i) => (i ? g.lineTo(64 + u * k, 64 - v * k) : g.moveTo(64 + u * k, 64 - v * k)));
  g.stroke();
  return c;
}

// The shadow: a blurred rectangle with room for the blur (3 sigma) on every side; w and h are the
// plane's size in sheet units. The shape is drawn off the canvas and only its shadow is moved in,
// so the edge is soft all round.
export function shadowCanvas() {
  const [u0, v0, u1, v1] = SHADOW.rect;
  const pad = SHADOW.blur * 3, scale = 160; // a soft shape needs few pixels
  const w = u1 - u0 + 2 * pad, h = v1 - v0 + 2 * pad;
  const [c, g] = canvas2d(w * scale, h * scale);
  g.shadowColor = COLOR.shadow;
  g.shadowBlur = SHADOW.blur * scale * 2; // canvas blur is twice the Gaussian sigma
  g.shadowOffsetX = c.width;
  g.fillRect(pad * scale - c.width, pad * scale, (u1 - u0) * scale, (v1 - v0) * scale);
  return { canvas: c, w, h };
}