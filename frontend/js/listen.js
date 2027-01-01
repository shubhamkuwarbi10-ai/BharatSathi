/*
 * Tap-to-choose listening (the user's request of 2026-12-28): tap a block of the screen to choose
 * it, then press सुनें in the dock pinned at the top to hear only that block. With nothing chosen,
 * सुनें says how it works and names the blocks on the page (js/say.js holds the words).
 *
 * A block is any element marked with sayable(): it has no button, link, fold or input inside, so
 * a tap on it can only mean "this one". A text box is the one exception (sayField). Without
 * speech in the browser there is no dock and nothing is choosable: sayable() changes nothing.
 */
import { el, fold } from "./dom.js";
import { icon } from "./icons.js";
import { canSpeak, prepare, speak, stop } from "./speech.js";
import { tr } from "./lang.js";
import { blockTip, cleanText, fieldText, hintTexts, nextChoice, statusText, tabArrival } from "./say.js";

const providers = new WeakMap(); // block -> (block) => texts; no entry = the block's shown text
const fields = new WeakMap(); // field block -> its textarea or input
let chosen = null;
let dock = null;
let watching = false;
let undo = null; // { node, prev }: the choice before the last single tap (a double-click undoes it)
let prepareTimer = null;

// ------------------------------------------------------------ blocks

// Marks node as a block called name (a short Hindi name: the dock shows it, the hint says it).
// say(node) returns what to speak, read at press time so it matches the screen NOW; without it
// the block's shown text is spoken. group: one name for the hint when several blocks are alike
// ("आपके मामले" for every case card). Returns node.
export function sayable(node, name, say = null, { group = null } = {}) {
  if (!canSpeak || !node) return node;
  node.classList.add("say");
  node.dataset.sayName = name;
  if (group) node.dataset.sayGroup = group;
  if (say) providers.set(node, say);
  // Reached with Tab, chosen with Enter or Space. An empty message box is no stop (dom.setMsg
  // turns it on when words arrive).
  if (!node.hasAttribute("tabindex")) node.tabIndex = node.classList.contains("msg") && !node.firstChild ? -1 : 0;
  // A screen reader hears that the block can be chosen. No role="button": it would hide the
  // heading, list or live message inside the block from screen readers.
  node.setAttribute("aria-description", blockTip(false));
  node.addEventListener("click", (event) => onTap(event, node));
  node.addEventListener("dblclick", (event) => onDouble(event, node));
  node.addEventListener("keydown", (event) => {
    if (event.target !== node || (event.key !== "Enter" && event.key !== " ")) return;
    event.preventDefault(); // Space would scroll the page
    tap(node);
  });
  watch();
  return node;
}

// A text box as a block: wrapper holds its label and the box. A tap (which also places the cursor)
// or arriving with Tab chooses it; it speaks what is typed now, or that it is empty. The wrapper is
// not a Tab stop itself: the box already is one.
export function sayField(wrapper, name) {
  wrapper.classList.add("field-pair"); // label above box, spaced as in .field (also without speech)
  const input = wrapper.querySelector("textarea, input");
  if (!canSpeak || !input) return wrapper;
  wrapper.classList.add("say", "say--field");
  wrapper.dataset.sayName = name;
  fields.set(wrapper, input);
  providers.set(wrapper, () => [fieldText(input.value)]);
  wrapper.addEventListener("click", () => tap(wrapper));
  // keyup of Tab lands on the box that Tab moved to; a box focused by code is not chosen. Only a
  // forward Tab with nothing chosen picks it (say.js tabArrival): passing it never drops a choice.
  input.addEventListener("keyup", (event) => {
    if (event.key === "Tab" && tabArrival(chosen, wrapper, event.shiftKey) !== chosen) tap(wrapper);
  });
  watch();
  return wrapper;
}

// A fold whose open body is a block (fold() from dom.js otherwise).
export function sayFold(name, title, ...content) {
  const details = fold(title, ...content);
  sayable(details.querySelector(".fold-body"), name);
  return details;
}

// The words of a block as shown: hidden parts and icons are left out; paragraphs, list items,
// headings, stamps and the demo badge each start a new line, so each is its own utterance (a
// heading and its "काल्पनिक उदाहरण" badge are not read as one sentence).
const LINE_TAGS = new Set(["P", "DIV", "LI", "H2", "H3", "BLOCKQUOTE", "LEGEND", "LABEL", "SECTION", "UL", "OL", "BR"]);
const LINE_CLASSES = ["chip", "badge-demo"];
export function shownText(node) {
  let out = "";
  for (const child of node.childNodes) {
    if (child.nodeType === 3) out += child.nodeValue;
    if (child.nodeType !== 1 || child.hidden || child.getAttribute("aria-hidden") === "true") continue;
    const inner = /^(TEXTAREA|INPUT)$/.test(child.tagName) ? "" : shownText(child);
    const line = LINE_TAGS.has(child.tagName) || LINE_CLASSES.some((name) => child.classList.contains(name));
    out += line ? `\n${inner}\n` : inner;
  }
  return out;
}

function textsOf(node) {
  const say = providers.get(node);
  return [].concat(say ? say(node) : shownText(node)).map(cleanText).filter(Boolean);
}

// Is text selected inside the block (a drag or a double-click on a word)?
function selecting(node) {
  const selection = window.getSelection ? window.getSelection() : null;
  return Boolean(selection && !selection.isCollapsed && node.contains(selection.anchorNode));
}

function onTap(event, node) {
  // The innermost block takes the tap; a click that ends a text selection is a selection, not a
  // choice. The second click of a double-click is ignored (the first one already counted).
  if (event.target.closest(".say") !== node || event.detail > 1 || selecting(node)) return;
  undo = { node, prev: chosen };
  tap(node);
}

// A double-click that selected a word was a selection: the choice goes back to what it was
// before its first click. A double tap without a selection (a phone) keeps the block chosen.
function onDouble(event, node) {
  if (event.target.closest(".say") !== node || !undo || undo.node !== node) return;
  const prev = undo.prev;
  undo = null;
  if (selecting(node) && prev !== chosen) setChosen(prev && !gone(prev) ? prev : null);
}

function tap(node) {
  const next = nextChoice(chosen, node, fields.has(node));
  if (next === chosen) return;
  stop(); // choosing (or un-choosing) while speaking stops the speech
  setChosen(next);
}

function setChosen(node) {
  if (chosen) mark(chosen, false);
  chosen = node;
  if (chosen) mark(chosen, true);
  if (!dock) return;
  // Written only when it changes: a live region rewritten with the same words is read out again.
  const text = statusText(chosen ? chosen.dataset.sayName : null);
  if (dock.status.textContent !== text) dock.status.textContent = text;
  if (chosen) schedulePrepare();
}

// Made ahead: a moment after the screen settles (or a block is chosen), the server is asked to make
// the audio of everything सुनें could read here: the chosen block first, then the hint, then the
// blocks top to bottom (js/speech.js prepare). Fixed lines were made at build time already.
function schedulePrepare() {
  if (prepareTimer) clearTimeout(prepareTimer);
  prepareTimer = setTimeout(() => {
    prepareTimer = null;
    const app = document.getElementById("app");
    if (!app) return;
    const blocks = [...app.querySelectorAll(".say")].filter(seen);
    const texts = [
      ...(chosen && seen(chosen) ? textsOf(chosen) : []),
      ...hintTexts(labelsOnPage()),
      ...blocks.filter((node) => node !== chosen).flatMap(textsOf),
    ];
    prepare(texts);
  }, chosen ? 150 : 700);
}

function mark(node, on) {
  node.classList.toggle("is-chosen", on);
  if (node.hasAttribute("aria-description")) node.setAttribute("aria-description", blockTip(on));
}

// Can the citizen see the block now? Not inside a closed fold (newer Chrome lays its content out but
// hides it, so only checkVisibility() tells), and not an empty message box (no height).
function seen(node) {
  if (!node.isConnected || node.offsetHeight === 0) return false;
  return typeof node.checkVisibility === "function" ? node.checkVisibility() : true;
}

// A chosen block that leaves the page (a list reloads, the copy guide replaces the button), is
// emptied (a message box) or hidden (its fold closed) is forgotten, and its speech stops: speech
// says only what the screen shows.
const gone = (node) => !seen(node);
function watch() {
  const app = document.getElementById("app");
  if (watching || !app || typeof MutationObserver !== "function") return;
  watching = true;
  new MutationObserver(() => {
    if (chosen && gone(chosen)) {
      stop();
      setChosen(null);
    }
    schedulePrepare();
  }).observe(app, { childList: true, subtree: true, attributes: true, attributeFilter: ["open", "hidden"] });
}

// The names for the hint: blocks on the page now, top to bottom, that can be seen (not inside a
// closed fold, not an empty message box).
function labelsOnPage() {
  const app = document.getElementById("app");
  return [...app.querySelectorAll(".say")].filter(seen).map((node) => node.dataset.sayGroup || node.dataset.sayName);
}

// ------------------------------------------------------------ the dock

// Every screen change (frame.showScreen): nothing chosen, no voice.
export function resetListening() {
  stop();
  setChosen(null);
}

// The dock, the first thing in every screen: ONE button (सुनें / रोकें) and a one-line status
// that says what a press will read. Null when the browser cannot speak. One element for the app.
export function listenDock() {
  if (!canSpeak) return null;
  if (dock) return dock.node;
  const button = el("button", { type: "button", class: "dock-btn", "aria-describedby": "dock-status" });
  const status = el("p", { class: "dock-status", id: "dock-status", "aria-live": "polite" }, statusText(null));
  const node = el("div", { class: "dock" }, button, status);
  dock = { node, status };
  let speaking = false;
  // The button names what a press does now, so it is a plain button, not a toggle (a toggle keeps one name).
  const show = (on) => {
    speaking = on;
    node.classList.toggle("is-speaking", on);
    button.replaceChildren(...(on
      ? [icon("stop"), el("span", {}, tr("रोकें", "Stop")), el("span", { class: "dock-bars", "aria-hidden": "true" }, el("span"), el("span"), el("span"))]
      : [icon("speaker"), el("span", {}, tr("सुनें", "Listen"))]));
  };
  show(false);
  button.addEventListener("click", () => {
    if (speaking) return stop(); // its onEnd puts the button back
    if (chosen && gone(chosen)) setChosen(null); // e.g. its fold was closed
    const texts = chosen ? textsOf(chosen) : hintTexts(labelsOnPage());
    if (speak(texts, () => show(false))) show(true); // no Hindi voice: the toast says so
  });
  return node;
}
