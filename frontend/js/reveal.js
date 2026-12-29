/*
 * Soft motion (the user's request of 2026-12-29: "smooth animation", with the MetalForge website
 * as the example; only its feel and mechanics were taken, no code). Done by CSS (css/motion.css):
 *   - each new screen fades up a little as it appears (.is-entering);
 *   - Home's sections rise into place as they scroll into view (.reveal -> .is-in);
 *   - the scroll-linked effects of js/scroll-story.js (the hero leaving, the statement inking in,
 *     the pinned stage of samples).
 * This file only says WHEN. Nothing ever stays hidden: with reduce motion, without
 * IntersectionObserver, when printing, or when the keyboard moves into a section, it is shown at once.
 */
import { startStory, stopStory } from "./scroll-story.js";

// What rises or draws in when it comes into view: Home's sections, and the section-end and
// page-end marks of every screen (frame.js endRule, pageEnd).
const REVEAL = ".reveal, .end-rule, .page-end";

const reduce = typeof window !== "undefined" && typeof window.matchMedia === "function"
  ? window.matchMedia("(prefers-reduced-motion: reduce)")
  : { matches: true };
let observer = null;

// Motion is on when the reader has not asked to reduce it and the browser can watch scrolling.
function motionOn() {
  return !reduce.matches && typeof IntersectionObserver === "function";
}

// html.motion switches the hidden start state of .reveal on (css/motion.css). Without it every
// section is simply there, so a browser without this script, or a failure here, shows everything.
function setMotionClass() {
  document.documentElement.classList.toggle("motion", motionOn());
}

function show(node) {
  node.classList.add("is-in");
}

// Called by frame.showScreen for every new screen: the screen's own fade-up, then its sections.
export function animateScreen(root) {
  setMotionClass();
  if (observer) observer.disconnect(); // the old screen's sections are gone
  const items = [...root.querySelectorAll(REVEAL)];
  if (!motionOn()) {
    stopStory();
    items.forEach(show);
    return;
  }
  startStory(root); // scroll-linked effects; a screen without any costs nothing
  // Restart the fade-up: drop the class, let the browser see it gone, add it again.
  root.classList.remove("is-entering");
  void root.offsetWidth;
  root.classList.add("is-entering");
  if (!items.length) return;
  // A section counts as "in view" once 12% of it is above the bottom 10% of the screen, so it
  // rises while the reader is still scrolling towards it, not after they have arrived.
  observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      show(entry.target);
      observer.unobserve(entry.target);
    }
  }, { rootMargin: "0px 0px -10% 0px", threshold: 0.12 });
  items.forEach((item) => observer.observe(item));
}

if (typeof document !== "undefined") {
  setMotionClass();
  // Reduce motion turned on while the page is open: everything is shown and stays still.
  const onChange = () => {
    setMotionClass();
    if (motionOn()) return; // turned off again: the next screen starts the effects
    stopStory();
    document.querySelectorAll(REVEAL).forEach(show);
  };
  if (typeof reduce.addEventListener === "function") reduce.addEventListener("change", onChange);
  // A keyboard user who tabs into a section that has not risen yet sees it at once.
  document.addEventListener("focusin", (event) => {
    const section = event.target instanceof Element ? event.target.closest(".reveal") : null;
    if (section) show(section);
  });
  // Printing: everything shown (a section never scrolled to would print empty).
  window.addEventListener("beforeprint", () => document.querySelectorAll(REVEAL).forEach(show));
}
