/*
 * Home's two side panels (the user's sketch of 2027-01-01; website first, the phone layout is
 * discussed later). UI only for now: nothing here talks to the server yet.
 *   left   "सूचना पट": notices and new reports, each a listening block with its date and source.
 *   right  sign-in (ONE form for everyone: an admin signs in here like any user, and there is no
 *          admin sign-up on this page), a second सुनें key, and "बोलकर लिखें" (speech to text,
 *          which comes with the voice model).
 * On a screen of 1200px or more the panels stand beside the page and stay in view while it
 * scrolls; on a narrower one they come after it (css/panels.css).
 */
import { el, formatDate, toast } from "../dom.js";
import { icon } from "../icons.js";
import { listenDock, sayable, shownText } from "../listen.js";
import { demoBadge } from "../frame.js";

// Made-up notices that show the layout (marked काल्पनिक on screen). Real ones will be added by an
// admin, each with the official page it comes from; nothing is ever copied from a portal by a
// program (the team's ground rules, docs/DECISIONS.md).
const SAMPLE_NOTICES = [
  { kind: "new", date: "2027-01-01", title: "हैंडपंप मरम्मत अभियान", text: "गाँवों के खराब हैंडपंपों की मरम्मत 15 जनवरी तक।", source: "जल विभाग (काल्पनिक)" },
  { kind: "report", date: "2026-12-30", title: "दिसंबर की निस्तारण रिपोर्ट", text: "ट्रांसफार्मर की शिकायतों पर विभाग के जवाब छपे।", source: "बिजली विभाग (काल्पनिक)" },
  { kind: "notice", date: "2026-12-28", title: "पेंशन सत्यापन की आख़िरी तारीख", text: "वृद्धावस्था पेंशन का सत्यापन 31 जनवरी तक कराएं।", source: "समाज कल्याण विभाग (काल्पनिक)" },
];
const KINDS = {
  new: { label: "नई सूचना", cls: "is-new" },
  report: { label: "नई रिपोर्ट", cls: "is-report" },
  notice: { label: "सूचना", cls: "is-notice" },
};
const NOT_YET = "साइन इन अभी बन रहा है। कुछ भेजा या सहेजा नहीं गया।";
const SPEAK_SOON = "बोलकर लिखना जल्द आएगा। अभी नीचे के बॉक्स में लिखें।";

// ------------------------------------------------------------ left: notices

export function noticesPanel() {
  return el("aside", { class: "side side--left", "aria-labelledby": "side-notices-head" },
    el("div", { class: "side-band" },
      el("p", { class: "side-kicker" }, icon("bell"), el("span", {}, "सूचना पट")),
      el("h3", { class: "side-title", id: "side-notices-head" }, "सूचनाएँ और नई रिपोर्ट")),
    el("div", { class: "side-body" },
      demoBadge(),
      el("ol", { class: "notice-list" }, SAMPLE_NOTICES.map(noticeCard)),
      el("p", { class: "side-note" }, "हर सूचना के साथ उसका स्रोत लिखा है। यह सरकारी ऐप नहीं है।")));
}

function noticeCard(n) {
  const kind = KINDS[n.kind] || KINDS.notice;
  const card = el("li", { class: `notice-card ${kind.cls}` },
    el("p", { class: "notice-meta" }, el("span", { class: "notice-tag" }, kind.label), el("span", {}, formatDate(n.date))),
    el("p", { class: "notice-title" }, n.title),
    el("p", { class: "notice-text" }, n.text),
    el("p", { class: "notice-source" }, `स्रोत: ${n.source}`));
  return sayable(card, n.title, (node) => [shownText(node)], { group: "सूचनाएँ" });
}

// ------------------------------------------------------------ right: sign-in, सुनें, speak to type

export function accessPanel() {
  return el("aside", { class: "side side--right", "aria-label": "खाता और सुनना" },
    signInCard(), listenCard(), speakCard());
}

function field(label, type, name, autocomplete) {
  const id = `signin-${name}`;
  return el("div", { class: "signin-field" },
    el("label", { for: id }, label),
    el("input", { id, name, type, autocomplete, required: true, spellcheck: "false", autocapitalize: "off" }));
}

// Sign in / new account. A new account is always an ordinary user; admins are made on the server.
// The check that a person (not a program) is signing up goes in the box above the button.
function signInCard() {
  const again = field("पासवर्ड दोबारा", "password", "password2", "new-password");
  const password = field("पासवर्ड", "password", "password", "current-password");
  const submit = el("button", { type: "submit", class: "btn-outline signin-submit" }, icon("lock"), el("span", {}, "साइन इन"));
  const msg = el("p", { class: "signin-msg", role: "status" });
  const tabIn = el("button", { type: "button", class: "signin-tab", "aria-pressed": "true" }, "साइन इन");
  const tabUp = el("button", { type: "button", class: "signin-tab", "aria-pressed": "false" }, "नया खाता");
  const setMode = (up) => {
    tabIn.setAttribute("aria-pressed", String(!up));
    tabUp.setAttribute("aria-pressed", String(up));
    again.hidden = !up;
    again.querySelector("input").required = up;
    password.querySelector("input").autocomplete = up ? "new-password" : "current-password";
    submit.lastChild.textContent = up ? "खाता बनाएं" : "साइन इन";
    msg.textContent = "";
  };
  tabIn.addEventListener("click", () => setMode(false));
  tabUp.addEventListener("click", () => setMode(true));
  setMode(false);
  const form = el("form", { class: "signin-form", novalidate: true },
    field("यूज़रनेम", "text", "username", "username"), password, again,
    el("div", { class: "captcha", role: "group", "aria-label": "इंसान होने की जाँच" },
      icon("shield"), el("span", {}, "इंसान होने की जाँच (कैप्चा) यहाँ आएगी")),
    submit, msg);
  // Nothing is sent: the form only says so. The typed password is cleared at once.
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    form.querySelectorAll('input[type="password"]').forEach((input) => { input.value = ""; });
    msg.textContent = NOT_YET;
  });
  return el("section", { class: "side-card", "aria-labelledby": "side-signin-head" },
    sayable(el("div", {},
      el("h3", { class: "side-card-title", id: "side-signin-head" }, icon("lock"), el("span", {}, "खाता")),
      el("p", { class: "side-card-lead" }, "अपने मामले अपने खाते में रखें।")), "खाता"),
    el("div", { class: "signin-tabs" }, tabIn, tabUp),
    form);
}

// A second सुनें key, near the hand on a wide screen. It presses the dock's own key, so the two
// never disagree; its words follow the dock (सुनें / रोकें).
function listenCard() {
  const dock = listenDock(); // the one dock (made here if this is the first screen)
  const label = el("span", {}, "सुनें");
  const button = el("button", { type: "button", class: "side-listen" }, icon("speaker"), label);
  button.addEventListener("click", () => {
    const key = dock && dock.querySelector(".dock-btn");
    if (key) key.click();
  });
  if (dock && typeof MutationObserver === "function") {
    const watch = new MutationObserver(() => {
      if (!button.isConnected) { watch.disconnect(); return; } // the screen changed
      label.textContent = dock.classList.contains("is-speaking") ? "रोकें" : "सुनें";
    });
    watch.observe(dock, { attributes: true, attributeFilter: ["class"] });
  }
  return el("section", { class: "side-card side-card--listen", "aria-label": "सुनें" },
    button, el("p", { class: "side-card-lead" }, "पेज का कोई हिस्सा छुएं, फिर सुनें दबाएं।"));
}

// Speaking instead of typing, for people who cannot type. The button is here so the layout can be
// judged; the speech-to-text model comes later (it will run on the app's own server).
function speakCard() {
  const button = el("button", { type: "button", class: "side-speak", "aria-describedby": "side-speak-note" },
    icon("mic"), el("span", {}, "बोलकर लिखें"));
  button.addEventListener("click", () => toast(SPEAK_SOON));
  return el("section", { class: "side-card", "aria-labelledby": "side-speak-head" },
    sayable(el("div", {},
      el("h3", { class: "side-card-title", id: "side-speak-head" }, icon("mic"), el("span", {}, "लिख नहीं सकते?")),
      el("p", { class: "side-card-lead", id: "side-speak-note" }, "बोलिए, ऐप आपकी बात लिख देगा। यह सुविधा जल्द आएगी।")), "बोलकर लिखें"),
    button);
}
