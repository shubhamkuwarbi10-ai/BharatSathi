/*
 * The frame every screen shares, learned once (see the "Frame" board on the design canvas):
 *   top bar (← पीछे | भारतसाथी | ⌂ होम) -> trust line -> listen dock (pinned) -> step bar -> heading
 *   -> the screen's one job -> ONE filled main button (+ at most one text link).
 * The top bar and the trust line are in index.html; this file fills in the rest.
 */
import { el, setMsg, msgBox } from "./dom.js";
import { icon } from "./icons.js";
import { SLOW_MS } from "./api.js";
import { DEMO_BADGE, SLOW_TEXT, STEPS } from "./text.js";
import { statusInfo } from "./labels.js";
import { listenDock, resetListening, sayable } from "./listen.js";
import { pressLine } from "./say.js";
import { sceneBox } from "./scene3d.js";
import { animateScreen } from "./reveal.js";
import { tr } from "./lang.js";

const app = () => document.getElementById("app");
const APP_NAME = tr("भारतसाथी", "BharatSathi");

// back: the href of "← पीछे" (null hides it, as on Home). trust: false hides the trust band, which
// Home shows as a bigger notice card instead. wide: Home's wider page (text and picture side by
// side on a desktop); every step screen keeps the narrow reading column.
// panels: Home's side panels beside the page on a wide screen (css/panels.css).
export function setFrame({ back = null, trust = true, wide = false, panels = false } = {}) {
  const backLink = document.getElementById("nav-back");
  backLink.hidden = !back;
  if (back) backLink.setAttribute("href", back);
  document.getElementById("trust").hidden = !trust;
  app().classList.toggle("app--wide", wide);
  app().classList.toggle("app--panels", panels);
}

// On a wide screen (1200px or more: the website layout, the user's sketch of 2027-01-01) the listen
// dock sits in the top bar, left of the name; on a narrower one it stays pinned above each screen.
const WIDE = typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(min-width: 1200px)") : null;
function placeDock(dock) {
  const slot = document.getElementById("nav-dock");
  if (!dock || !slot || !WIDE || !WIDE.matches) return dock;
  slot.replaceChildren(dock);
  return null;
}
if (WIDE) {
  WIDE.addEventListener("change", () => {
    const dock = listenDock();
    if (!dock) return;
    if (WIDE.matches) document.getElementById("nav-dock").replaceChildren(dock);
    else app().prepend(dock);
  });
}

// Replace the screen, scroll to the top and move focus to the heading (or to an element marked
// data-focus that must be heard first, like Home's notice), so screen-reader users hear that the
// screen changed. The heading also names the browser tab, and it points at the step bar's text,
// so "कदम 2 / 5" is read with it although it sits above.
// The listen dock goes first on every screen; a new screen starts with nothing chosen and no voice.
export function showScreen(...nodes) {
  resetListening();
  app().replaceChildren(...[placeDock(listenDock()), ...nodes.flat(Infinity)].filter(Boolean));
  // Every real screen ends with the page-end mark; a loading screen (no heading) does not.
  if (app().querySelector("h2")) app().append(pageEnd());
  // A new screen starts at the top at once: smooth scrolling (base.css) is for jumps inside a page.
  document.documentElement.style.scrollBehavior = "auto";
  window.scrollTo(0, 0);
  document.documentElement.style.scrollBehavior = "";
  animateScreen(app()); // the soft fade-up, and Home's sections rising into view (reveal.js)
  const heading = app().querySelector("h2");
  // A screen without a heading (loading) gets the app's name, never the previous screen's title.
  const name = heading && heading.firstChild ? heading.firstChild.textContent.trim() : "";
  document.title = name ? `${name} · ${APP_NAME}` : APP_NAME;
  if (heading && app().querySelector("#step-text")) heading.setAttribute("aria-describedby", "step-text");
  const target = app().querySelector("[data-focus]") || heading;
  if (target) {
    // Focused by code: tabindex -1 shows no ring (base.css). A listening block that Tab reaches
    // (Home's notice) gets its Tab stop back once focus really leaves it. Switching to another app
    // also fires blur, but the notice stays focused: then wait for the next blur.
    if (target.getAttribute("tabindex") === "0") {
      const restore = () => {
        if (document.activeElement === target) target.addEventListener("blur", restore, { once: true });
        else target.setAttribute("tabindex", "0");
      };
      target.addEventListener("blur", restore, { once: true });
    }
    target.setAttribute("tabindex", "-1");
    target.focus({ preventScroll: true });
  }
}

export function loadingScreen() {
  showScreen(el("p", { class: "loading" }, el("span", { class: "spinner", "aria-hidden": "true" }), tr("लोड हो रहा है…", "Loading…")));
}

// Something went wrong inside a screen: the server's Hindi message and ONE way forward.
// retry: a function -> "फिर कोशिश करें" (nothing typed is lost); without it -> "होम पर जाएं".
// Pass no retry when trying again cannot help (e.g. the case does not exist: 404).
export function errorScreen(message, retry) {
  setFrame({ back: "#/" });
  const label = retry ? tr("फिर कोशिश करें", "Try again") : tr("होम पर जाएं", "Go to Home");
  const box = el("div", { class: "msg msg-error" }, icon("alert"), el("span", {}, message));
  showScreen(
    screenHead(tr("कुछ गड़बड़ हुई", "Something went wrong")),
    sayable(box, tr("गड़बड़", "Error"), () => [tr("कुछ गड़बड़ हुई।", "Something went wrong."), message, pressLine(label)]),
    retry ? mainButton({ label, onClick: retry }) : mainButton({ label, icon: "home", href: "#/" }),
  );
}

// The retry for a failed case load: none when the case does not exist (a retry gets the same 404).
export function retryUnless404(err, again) {
  return err.status === 404 ? null : again;
}

// ------------------------------------------------------------ step bars

// The full step bar: "कदम 2 / 5 · रिपोर्ट" and 5 squares (done = ✓, current = framed).
// Display only: nothing here can be tapped.
export function stepBar(current) {
  return el("nav", { class: "steps", "aria-label": tr("कदम", "Steps") },
    el("p", { class: "steps-text", id: "step-text" }, tr(`कदम ${current} / ${STEPS.length} · ${STEPS[current - 1]}`, `Step ${current} / ${STEPS.length} · ${STEPS[current - 1]}`)),
    el("ol", { class: "steps-list", "aria-hidden": "true" }, STEPS.map((word, i) => {
      const n = i + 1;
      const state = n < current ? "done" : n === current ? "current" : "todo";
      return el("li", { class: `step step-${state}` },
        el("span", { class: "step-dot" }, state === "done" ? icon("check") : String(n)),
        el("span", { class: "step-word" }, word));
    })));
}

// The one-line bar of the demand screens: "कदम 3 / 5 · माँग 2 / 3" and one dot per demand, so all
// three answer buttons fit on the first phone screen. done[i] = demand i+1 has an answer.
export function demandStepBar(n, total, done) {
  return el("nav", { class: "steps steps-compact", "aria-label": tr("कदम", "Steps") },
    el("p", { class: "steps-text", id: "step-text" }, tr(`कदम 3 / ${STEPS.length} · माँग ${n} / ${total}`, `Step 3 / ${STEPS.length} · Demand ${n} / ${total}`)),
    el("ol", { class: "dots", "aria-hidden": "true" }, done.map((isDone, i) => {
      const state = i + 1 === n ? "current" : isDone ? "done" : "todo";
      return el("li", { class: `dot dot-${state}` }, state === "done" ? icon("check") : String(i + 1));
    })));
}

// ------------------------------------------------------------ heading and badges

// The heading (h2) with the "काल्पनिक उदाहरण" badge beside it for demo cases. more: lines that
// belong with it (a screen's lead sentence), so heading and lead can be one listening block.
export function screenHead(title, { demo = false } = {}, ...more) {
  return el("div", { class: "head" },
    el("h2", {}, title, demo ? [" ", demoBadge()] : null),
    more);
}

export function demoBadge() {
  return el("span", { class: "badge-demo" }, DEMO_BADGE);
}

// A chip from labels.js chipFor() / checkChip() / finalChip(): { text, tone, icon, filled, dashed }.
export function chip(info, extraClass) {
  const cls = ["chip", `chip--${info.tone}`, info.filled ? "chip--filled" : "", info.dashed ? "chip--dashed" : "", extraClass || ""];
  return el("span", { class: cls.filter(Boolean).join(" ") }, icon(info.icon), el("span", {}, info.text));
}

export function statusChip(status, extraClass) {
  const info = statusInfo(status);
  return chip({ ...info, text: info.hi, dashed: false }, extraClass);
}

// ------------------------------------------------------------ buttons

// The ONE filled main button of a screen: full width, 56 px. A link (href) or a button (onClick).
// iconEnd: an arrow after the words ("आगे →"); icon: a symbol before them ("✓ नतीजा देखें").
export function mainButton({ label, icon: before, iconEnd, href, onClick, type = "button", id }) {
  const content = [before ? icon(before) : null, el("span", {}, label), iconEnd ? icon(iconEnd) : null];
  if (href) return el("a", { class: "btn-main", href, id }, content);
  return el("button", { type, class: "btn-main", onclick: onClick, id }, content);
}

// Where things end (the user's request of 2026-12-29: "use some line and other indicators that a
// section or a page has ended"). Both are decoration, hidden from screen readers, and draw in
// calmly when they come into view (js/reveal.js, css/motion.css); with reduce motion they are
// simply there. A section's end: a hairline with a small saffron square at its start, at the
// foot of the section. The page's end: a short line, a saffron square, a short line, centred.
export function endRule() {
  return el("div", { class: "end-rule", "aria-hidden": "true" });
}

function pageEnd() {
  return el("div", { class: "page-end", "aria-hidden": "true" }, el("i"));
}

// Puts the main button in a bar pinned to the bottom of the phone screen (reading screens only:
// on typing screens the button stays right under the box, so the keyboard never covers it).
export function pinned(...children) {
  return el("div", { class: "pinbar" }, children);
}

// The at-most-one secondary action: underlined text, never styled like the main button.
export function textLink({ label, href, onClick, icon: before }) {
  const content = [before ? icon(before) : null, el("span", {}, label)];
  if (href) return el("a", { class: "text-link", href }, content);
  return el("button", { type: "button", class: "text-link", onclick: onClick }, content);
}

// A big outline button (e.g. the photo button, "✎ बदलें"). Not the main action.
export function outlineButton({ label, icon: before, href, onClick, small = false }) {
  const cls = small ? "btn-outline btn-small" : "btn-outline";
  const content = [before ? icon(before) : null, el("span", {}, label)];
  if (href) return el("a", { class: cls, href }, content);
  return el("button", { type: "button", class: cls, onclick: onClick }, content);
}

// ------------------------------------------------------------ waiting

// A wait panel: the 3D sheet being checked (a still picture under "reduce motion" or without
// WebGL; js/scene3d.js), no fake percentage. After SLOW_MS it adds "थोड़ा और समय लग रहा है…".
// Call .done() when the wait is over (stops the timer). The words under the sheet are one
// listening block. The title is written a moment AFTER the panel is on the page: a live region
// that arrives already filled is often not read out, one whose text changes is.
// scene: false -> the square-bar spinner instead of the sheet. three.js was approved for Home and
// the checking screen only; the photo wait on Step 2 must not download it beside a 5 MB upload.
export function waitPanel(title, text, { scene = true } = {}) {
  const slow = msgBox();
  const heading = el("p", { class: "wait-title" });
  const node = el("div", { class: "wait", role: "status" },
    scene ? sceneBox("checking") : el("span", { class: "spinner wait-spinner", "aria-hidden": "true" }),
    sayable(el("div", { class: "wait-text" }, heading, text ? el("p", {}, text) : null, slow), tr("इंतज़ार", "Waiting")));
  const first = setTimeout(() => { heading.textContent = title; }, 50);
  const timer = setTimeout(() => setMsg(slow, SLOW_TEXT, "info"), SLOW_MS);
  return { node, done: () => { clearTimeout(first); clearTimeout(timer); heading.textContent = title; } };
}
