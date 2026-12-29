/*
 * Scroll-linked motion on Home (the user's request of 2026-12-29: "use its scroll animations", with
 * MetalForge's scroll-story website template "Orra" as the reference. Its mechanics were studied
 * in the browser; no code, image or text was taken). Four effects, each written for this app:
 *   1. data-scrub="exit": as the hero leaves the screen its words drift up and the 3D sheet lags
 *      behind (CSS reads --exit, 0 to 1). The start button never fades.
 *   2. data-scrub="ink": a short statement inks in word by word as it scrolls up. It is fully
 *      inked by the time its middle reaches 55% of the screen, so nobody has to read pale words.
 *   3. .story: on a wide screen the feature samples stand still in a pinned stage beside the
 *      steps' words, and swap (fade, slide, blur: css/motion.css) when the next step's words cross
 *      the middle of the screen. A rail of ticks shows which step is on.
 *   4. [data-tint]: one wash behind the page takes the pale tint of the section in the middle of
 *      the screen and cross-fades to the next (the user's request: "a different and a subtle
 *      approach" to the background); a faint glow in it drifts with the scroll.
 * reveal.js starts these only when motion is on (no reduce motion). Without them every section
 * keeps its own sample in the page flow, every word is fully inked, and each section lies still
 * on its own tint.
 *
 * One more thing follows the scroll on EVERY screen, with or without motion: the page progress
 * line (#page-progress in index.html), full when the reader has reached the end of the page. It
 * moves only when the reader scrolls, with no easing of its own, so it is not animation.
 */

const WIDE = "(min-width: 900px) and (min-height: 640px)"; // the same query as css/motion.css
const INK_FROM = 0.9; // a statement starts to ink when its top is 90% down the screen ...
const INK_TO = 0.55; // ... and is done when its middle is 55% down

let scrubs = [];
let stepObserver = null;
let tintObserver = null;
let wideQuery = null;
let onWide = null;
let frame = 0;

const clamp01 = (n) => Math.min(1, Math.max(0, n));
const MIN_ROOM = 48; // a page that scrolls less than this has no progress line

// The share of the page already scrolled past: 0 at the top, 1 at the very end.
export function pageProgress(scrollTop, scrollHeight, viewHeight) {
  const room = scrollHeight - viewHeight;
  return room > 0 ? clamp01(scrollTop / room) : 0;
}

function updateProgress() {
  const bar = document.getElementById("page-progress");
  if (!bar) return;
  const page = document.documentElement;
  bar.hidden = page.scrollHeight - window.innerHeight < MIN_ROOM;
  if (bar.hidden) return;
  const share = pageProgress(window.scrollY, page.scrollHeight, window.innerHeight).toFixed(4);
  bar.style.setProperty("--page", share);
  // The wash's glow drifts with the same number. Set on the two elements only, not on <html>:
  // a property there would make the browser restyle the whole page at every scroll frame.
  if (tintObserver) document.getElementById("page-wash")?.style.setProperty("--page", share);
}

// How far a block has left the top of the screen: 0 while its top is on screen, 1 once it is gone.
export function exitAmount(top, height) {
  return height > 0 ? clamp01(-top / height) : 0;
}

// How many of a statement's `count` words are inked, from where it stands on a screen `vh` tall.
export function inkedWords(top, height, vh, count) {
  const start = vh * INK_FROM;
  const end = vh * INK_TO - height / 2; // the top's position when the middle is at INK_TO (always < start)
  return Math.round(clamp01((start - top) / (start - end)) * count);
}

function update() {
  frame = 0;
  updateProgress();
  const vh = window.innerHeight;
  for (const node of scrubs) {
    const box = node.getBoundingClientRect();
    if (box.bottom < -vh || box.top > vh * 2) continue; // far off screen: leave it as it is
    if (node.dataset.scrub === "exit") {
      node.style.setProperty("--exit", exitAmount(box.top, box.height).toFixed(3));
    } else if (node.dataset.scrub === "ink") {
      const words = node.querySelectorAll(".w");
      const lit = inkedWords(box.top, box.height, vh, words.length);
      words.forEach((word, i) => word.classList.toggle("is-lit", i < lit));
    }
  }
}

// One redraw per frame at most, however many scroll events arrive.
function schedule() {
  if (!frame) frame = requestAnimationFrame(update);
}

// The pinned stage: the step whose words cross the middle band of the screen is "on".
function startStage(story) {
  const steps = [...story.querySelectorAll(".tour")];
  const figures = [...story.querySelectorAll(".story-frame > .tour-figure")];
  const ticks = [...story.querySelectorAll(".story-rail > i")];
  let current = -1;
  const show = (index) => {
    if (index < 0 || index === current) return;
    // Earlier samples leave upwards, later ones wait below: the stage moves the way the page does.
    figures.forEach((fig, i) => {
      fig.classList.toggle("is-on", i === index);
      fig.classList.toggle("is-past", i < index);
    });
    ticks.forEach((tick, i) => tick.classList.toggle("is-on", i === index));
    current = index;
  };
  show(0);
  // A thin band across the middle of the screen (45% from the top, 54% from the bottom).
  stepObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) if (entry.isIntersecting) show(steps.indexOf(entry.target));
  }, { rootMargin: "-45% 0px -54% 0px" });
  steps.forEach((step) => stepObserver.observe(step));
  // The stage layout only on a wide, tall screen; a phone keeps each sample under its words.
  wideQuery = window.matchMedia(WIDE);
  onWide = () => story.classList.toggle("story--on", wideQuery.matches);
  onWide();
  if (typeof wideQuery.addEventListener === "function") wideQuery.addEventListener("change", onWide);
}

// The wash behind the page (#page-wash): the section in the middle band of the screen gives the
// page its tint, and the colour cross-fades to it (css/motion.css). While it runs, html.has-wash
// switches off the sections' own bands, so one colour fills the screen at a time.
function startWash(sections) {
  const wash = document.getElementById("page-wash");
  if (!wash) return;
  wash.dataset.tint = sections[0].dataset.tint;
  document.documentElement.classList.add("has-wash");
  tintObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) if (entry.isIntersecting) wash.dataset.tint = entry.target.dataset.tint;
  }, { rootMargin: "-45% 0px -54% 0px" });
  sections.forEach((section) => tintObserver.observe(section));
}

// Called by reveal.js for each new screen (when motion is on).
export function startStory(root) {
  stopStory();
  scrubs = [...root.querySelectorAll("[data-scrub]")];
  const story = root.querySelector(".story");
  if (story) startStage(story);
  const tinted = [...root.querySelectorAll("[data-tint]")];
  if (tinted.length) startWash(tinted);
  update();
}

// The old screen is gone, or reduce motion was turned on: everything back to its still state.
export function stopStory() {
  if (frame) cancelAnimationFrame(frame);
  frame = 0;
  for (const node of scrubs) {
    node.style.removeProperty("--exit");
    node.querySelectorAll(".w").forEach((word) => word.classList.remove("is-lit"));
  }
  scrubs = [];
  schedule(); // the new screen's progress line, with or without motion
  if (stepObserver) stepObserver.disconnect();
  stepObserver = null;
  if (tintObserver) tintObserver.disconnect();
  tintObserver = null;
  document.documentElement.classList.remove("has-wash"); // each section back on its own band
  if (wideQuery && onWide && typeof wideQuery.removeEventListener === "function") {
    wideQuery.removeEventListener("change", onWide);
  }
  wideQuery = null;
  onWide = null;
  document.querySelectorAll(".story--on").forEach((story) => story.classList.remove("story--on"));
}

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule);
  // The page also grows without a scroll (a case list arriving, a fold opening).
  if (typeof ResizeObserver === "function") new ResizeObserver(schedule).observe(document.documentElement);
}
