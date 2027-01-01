/*
 * Small DOM helpers shared by every screen.
 *
 * Safety: text from the user, the server or the model is always added as TEXT (through el()),
 * never with innerHTML, so it can never run as code.
 */
import { icon } from "./icons.js";
import { isEn, tr } from "./lang.js";

// el("p", { class: "x" }, "text", node) -> <p class="x">text<node></p>
// Strings become text nodes. Attributes: "class", "value", "on<event>" (a listener), anything else
// is set as an attribute (true -> present, false/null/undefined -> left out).
export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "value") node.value = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

// A message box near a form. role="status" + aria-live: screen readers read it when it changes.
// kind: info | ok | warn | error. An empty box takes no space.
export function msgBox() {
  return el("div", { class: "msg", role: "status", "aria-live": "polite" });
}

// The icon each message tone starts with (setMsg and notice).
const TONE_ICON = { ok: "check", warn: "alert", error: "alert", info: "info" };

// Only the tone class changes: a box that is a listening block (js/listen.js) keeps its classes,
// and Tab reaches it only while it has words.
export function setMsg(box, text, kind) {
  [...box.classList].filter((name) => name.startsWith("msg-")).forEach((name) => box.classList.remove(name));
  box.classList.add("msg");
  if (text) box.classList.add(`msg-${kind || "info"}`);
  if (box.classList.contains("say")) box.tabIndex = text ? 0 : -1;
  box.replaceChildren();
  if (!text) return;
  box.append(icon(TONE_ICON[kind || "info"]), el("span", {}, text));
}

// setMsg for a box that was JUST put on the page: the text is written a moment later, because a
// live region that arrives already filled is often not read out.
export function setMsgSoon(box, text, kind) {
  setTimeout(() => setMsg(box, text, kind), 50);
}

// A fixed message (not live), e.g. the amber draft notice. Same look as setMsg.
export function notice(text, kind, ...more) {
  return el("div", { class: `msg msg-${kind || "info"}` }, icon(TONE_ICON[kind || "info"]), el("div", {}, el("span", {}, text), more));
}

// Short message at the bottom of the screen; it goes after 8 seconds or on tap.
let toastTimer = null;
export function toast(text) {
  const bar = document.getElementById("status");
  bar.textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { bar.textContent = ""; }, 8000);
}

// While a request runs: the button is off (no double submit) and says what is happening.
// The label is restored by clearBusy, also with its icon.
export function setBusy(button, text) {
  button.__label = [...button.childNodes];
  button.replaceChildren(el("span", { class: "spinner", "aria-hidden": "true" }), text);
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
}

export function clearBusy(button) {
  if (button.__label) button.replaceChildren(...button.__label);
  button.disabled = false;
  button.removeAttribute("aria-busy");
}

// A fold: long or optional things stay out of the main path (details/summary works without JS
// and screen readers announce it as expandable).
export function fold(title, ...content) {
  return el("details", { class: "fold" },
    el("summary", {}, el("span", {}, title), icon("chevron")),
    el("div", { class: "fold-body" }, content));
}

// Long official text (complaint, report) keeps its line breaks.
export function fullText(text) {
  return el("p", { class: "full-text" }, text || "");
}

export function formatDate(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso || "";
  return date.toLocaleDateString(isEn ? "en-IN" : "hi-IN", { day: "numeric", month: "long", year: "numeric" });
}

export function countDemands(n) {
  return n === 1 ? tr("1 माँग", "1 demand") : tr(`${n} माँगें`, `${n} demands`);
}
