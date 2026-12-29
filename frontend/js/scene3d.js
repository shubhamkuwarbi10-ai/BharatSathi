/*
 * The 3D report sheet on Home and on the checking screen: sceneBox(mode), mode "home" | "checking".
 *
 * It returns at once a decorative figure holding the still picture (js/scene-still.js). Only when it
 * is allowed (WebGL 2, no reduced motion, no data saver or 2G, enough memory) and only once the
 * figure has been on screen for START_MS does it load three.js (frontend/vendor/three-0.188.0; never
 * at app start) and swap in a live canvas. Any failure keeps the still. One WebGL context at a time.
 */
import { BAND, COLOR, EDGE, SHADOW, SHEET, TICK, VIEW, bandEdge, layout, passAt, stillSvg, sheetCanvas, tickCanvas, shadowCanvas } from "./scene-still.js";

// Versioned folder: npm dates these files 1985 (cached for years), so a new release needs a new path.
const THREE_URL = "../vendor/three-0.188.0/three.module.js"; // relative to this file (js/)
const CORE_URL = "../vendor/three-0.188.0/three.core.js"; // what THREE_URL imports: fetched beside it, not after it
const FRAME_MS = 1000 / 30; // 30 fps is plenty for a slow scan and halves the work of 60
const PIXELS = 640; // sheet texture pixels per sheet unit: crisp up to devicePixelRatio 2
const MAX_DPR = 2; // at 1.5 a DPR 3 phone showed the live sheet softer and paler than the still
// Loading starts only after the figure has been in view this long: the offline check is over in
// about 0.15 s, and a screen left at once should never start WebGL or download three.js.
const START_MS = 500;
const IDLE_MS = 1000; // while paused, how often to check that the figure is still on the page
// Seconds: one pass of the band, a pause with every line ticked, the fade at each end; sway in rad.
const TIMING = {
  home: { pass: 5.2, hold: 1.3, fade: 0.25, sway: 0.035 },
  checking: { pass: 1.6, hold: 0.3, fade: 0.12, sway: 0 },
};
const GL_OPTIONS = { alpha: true, antialias: true, depth: true, stencil: false, premultipliedAlpha: true,
  preserveDrawingBuffer: false, powerPreference: "low-power" };

let live = null; // the scene holding the one WebGL context

export function sceneBox(mode) {
  const kind = mode === "checking" ? "checking" : "home";
  const figure = document.createElement("figure");
  figure.className = `scene scene--${kind}`;
  figure.setAttribute("aria-hidden", "true");
  const still = stillSvg();
  figure.append(still);
  try { if (allowed()) watch(figure, still, TIMING[kind]); } catch { /* any failure keeps the still */ }
  return figure;
}

// The cheap checks, before anything is loaded. A real context is tried later, on screen.
function allowed() {
  if (typeof WebGL2RenderingContext === "undefined" || typeof IntersectionObserver === "undefined") return false;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
  // Data saver or a 2G line (about a minute for three.js): the still is enough.
  const connection = navigator.connection;
  if (connection && (connection.saveData || /2g$/.test(connection.effectiveType || ""))) return false;
  return navigator.deviceMemory === undefined || navigator.deviceMemory >= 2;
}

// One figure's life: wait until it is on screen, load, run while visible, free everything after.
function watch(figure, still, timing) {
  const me = { stop };
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let dead = false, inView = false, placed = false, raf = 0, timer = 0, wait = 0, prev = 0, clock = 0;
  let canvas = null, gl = null, view = null;

  // The observer also reports the figure leaving the page (it stops intersecting): free at once.
  // A figure not yet placed (built a moment before showScreen puts it in) is simply waited for.
  const io = new IntersectionObserver((entries) => {
    inView = entries[entries.length - 1].isIntersecting;
    clearTimeout(wait);
    if (figure.isConnected) placed = true;
    else if (placed) return stop();
    if (inView && !canvas) wait = setTimeout(begin, START_MS);
    else wake();
  });
  io.observe(figure);

  function begin() {
    try {
      if (!allowed() || !figure.isConnected) return stop();
      if (live) live.stop(); // one context at a time: the newest scene wins
      live = me;
      canvas = document.createElement("canvas");
      canvas.className = "scene-canvas";
      // Try the context before downloading three.js: no download when WebGL 2 cannot start.
      gl = canvas.getContext("webgl2", GL_OPTIONS);
      if (!gl) return stop();
      canvas.addEventListener("webglcontextlost", stop);
      document.addEventListener("visibilitychange", wake);
      wake(); // the idle check also covers the time the download takes
      import(CORE_URL).catch(() => {}); // the same module THREE_URL imports: one round trip less
      import(THREE_URL).then(show).catch(stop);
    } catch {
      stop();
    }
  }

  // three.js is here: build, put the canvas over the still, draw the first frame, then drop the
  // still in the same task, so the page never paints an empty figure.
  function show(THREE) {
    if (dead || !figure.isConnected) return stop(); // gone while three.js loaded: build nothing
    try {
      view = build(THREE, canvas, gl, figure, timing);
      figure.append(canvas);
      view.draw(0);
      still.remove();
      prev = performance.now();
      wake();
    } catch {
      stop();
    }
  }

  // Re-plan after any change. A pending frame is dropped too: a hidden tab never runs it, and then
  // only the idle check would notice the figure leaving.
  function wake() {
    cancelAnimationFrame(raf);
    clearTimeout(timer);
    raf = timer = 0;
    schedule();
  }

  // Frames only while the figure is on screen and the tab is visible; otherwise a slow check.
  // Nothing runs before the first sight (a figure may be built a moment before it is placed).
  function schedule() {
    if (dead || raf || timer || !canvas) return;
    if (view && inView && !document.hidden) raf = requestAnimationFrame(frame);
    else timer = setTimeout(idle, IDLE_MS);
  }

  // Gone from the page, or reduce-motion switched on meanwhile: stop and free everything.
  function healthy() {
    if (figure.isConnected && !motion.matches) return true;
    stop();
    return false;
  }

  const idle = () => { timer = 0; if (healthy()) schedule(); };

  function frame(now) {
    raf = 0;
    if (!healthy()) return;
    if (!inView || document.hidden) return schedule();
    if (now - prev < FRAME_MS - 4) { raf = requestAnimationFrame(frame); return; } // the 30 fps cap
    clock += Math.min(now - prev, 100) / 1000; // no leap after a pause
    prev = now;
    try { view.draw(clock); } catch { return stop(); }
    schedule();
  }

  function stop() {
    if (dead) return;
    dead = true;
    io.disconnect();
    cancelAnimationFrame(raf);
    clearTimeout(timer);
    clearTimeout(wait);
    document.removeEventListener("visibilitychange", wake);
    if (canvas) canvas.removeEventListener("webglcontextlost", stop);
    try {
      if (view) view.dispose();
      const lose = gl && gl.getExtension("WEBGL_lose_context");
      if (lose) lose.loseContext(); // give the context back now, not at garbage collection
    } catch { /* freeing must never throw */ }
    if (live === me) live = null;
    figure.replaceChildren(still);
    view = gl = canvas = null;
  }
}

// The scene: the same composition as the still, as meshes on a tilted group. No lights:
// MeshBasicMaterial shows the palette colours exactly.
function build(THREE, canvas, gl, figure, timing) {
  const owned = []; // geometries, materials and textures to free
  const keep = (thing) => (owned.push(thing), thing);
  const renderer = new THREE.WebGLRenderer({ canvas, context: gl, alpha: true, antialias: true, powerPreference: "low-power" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, MAX_DPR));
  renderer.setClearColor(0x000000, 0); // transparent: the page's ground shows through
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(VIEW.fov, 1, 0.1, 20);
  camera.position.z = VIEW.dist;
  const sheet = new THREE.Group();
  sheet.position.set(VIEW.shift, VIEW.lift, 0);
  sheet.rotation.set(VIEW.tiltX, VIEW.tiltY, 0);
  scene.add(sheet);

  const basic = (options) => keep(new THREE.MeshBasicMaterial(options));
  const overlay = (options) => basic({ transparent: true, depthWrite: false, ...options });
  const plane = (w, h, material, x, y, z, order) => {
    const mesh = new THREE.Mesh(keep(new THREE.PlaneGeometry(w, h)), material);
    mesh.position.set(x, y, z);
    mesh.renderOrder = order;
    sheet.add(mesh);
    return mesh;
  };
  const shadow = shadowCanvas();
  const [s0, s1, s2, s3] = SHADOW.rect;
  plane(shadow.w, shadow.h, overlay({ map: keep(texture(THREE, shadow.canvas)), opacity: SHADOW.alpha }),
    (s0 + s2) / 2, (s1 + s3) / 2, SHADOW.depth, 0);
  const aniso = Math.min(4, renderer.capabilities.getMaxAnisotropy());
  plane(SHEET.w, SHEET.h, basic({ map: keep(texture(THREE, sheetCanvas(PIXELS), aniso)) }), 0, 0, 0, 1);
  const bandMat = overlay({ color: COLOR.saffron, opacity: BAND.alpha });
  const band = plane(SHEET.w, BAND.h, bandMat, 0, 0, 0.002, 2);
  const edgeMat = overlay({ color: COLOR.ink });
  const edge = plane(SHEET.w + 2 * EDGE.over, EDGE.h, edgeMat, 0, 0, 0.003, 3);
  const tickMat = overlay({ map: keep(texture(THREE, tickCanvas())) });
  const tickGeo = keep(new THREE.PlaneGeometry(TICK.size, TICK.size));
  const ticks = layout().ticks.map((t) => {
    const mesh = new THREE.Mesh(tickGeo, tickMat);
    mesh.position.set(t.u, t.v, 0.004);
    mesh.renderOrder = 4;
    sheet.add(mesh);
    return { mesh, at: passAt(t.rule) * timing.pass };
  });

  // Same rule as the still's "meet": a figure narrower than the sheet's view zooms out to fit.
  let size = "";
  function fit() {
    const w = figure.clientWidth, h = figure.clientHeight;
    if (!w || !h || `${w}x${h}` === size) return;
    size = `${w}x${h}`;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.zoom = Math.min(1, camera.aspect / VIEW.halfAspect);
    camera.updateProjectionMatrix();
  }

  // The loop starts where the still stands, so the first frame matches it.
  const cycle = timing.pass + timing.hold;
  const start = BAND.still * timing.pass;
  function draw(clock) {
    fit();
    const p = (start + clock) % cycle;
    const e = bandEdge(Math.min(p / timing.pass, 1));
    band.position.y = e + BAND.h / 2;
    edge.position.y = e;
    // Band and ticks fade out at the end of the pause; the band fades in at the top.
    const fadeOut = Math.min(1, (cycle - p) / timing.fade);
    edgeMat.opacity = Math.min(fadeOut, p / timing.fade);
    bandMat.opacity = BAND.alpha * edgeMat.opacity;
    tickMat.opacity = fadeOut;
    for (const t of ticks) {
      const age = p - t.at;
      t.mesh.visible = age >= 0;
      // A stamp: each tick lands from a little larger, with an exponential ease-out (0.2 s).
      t.mesh.scale.setScalar(1 + 0.5 * Math.pow(2, -10 * Math.min(Math.max(age, 0) / 0.2, 1)));
    }
    sheet.rotation.y = VIEW.tiltY + timing.sway * Math.sin((clock * Math.PI * 2) / 12);
    renderer.render(scene, camera);
  }

  function dispose() {
    for (const thing of owned) thing.dispose();
    renderer.dispose();
  }
  return { draw, dispose };
}

// A drawing from scene-still.js as a texture. The canvases hold sRGB palette colours; the sheet is
// seen at an angle, so anisotropic filtering keeps its rules sharp.
function texture(THREE, c, aniso = 1) {
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = aniso;
  return t;
}
