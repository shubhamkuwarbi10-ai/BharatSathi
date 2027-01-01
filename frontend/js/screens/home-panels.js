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
import { tr } from "../lang.js";

// Made-up notices that show the layout (marked काल्पनिक on screen). Real ones will be added by an
// admin, each with the official page it comes from; nothing is ever copied from a portal by a
// program (the team's ground rules, docs/DECISIONS.md).
const SAMPLE_NOTICES = [
  { kind: "new", date: "2027-01-01", title: tr("हैंडपंप मरम्मत अभियान", "Hand pump repair drive"),
    text: tr("गाँवों के खराब हैंडपंपों की मरम्मत 15 जनवरी तक।", "Broken hand pumps in villages to be repaired by 15 January."), source: tr("जल विभाग (काल्पनिक)", "Water department (made-up)") },
  { kind: "report", date: "2026-12-30", title: tr("दिसंबर की निस्तारण रिपोर्ट", "December disposal report"),
    text: tr("ट्रांसफार्मर की शिकायतों पर विभाग के जवाब छपे।", "The department's replies on transformer complaints are out."), source: tr("बिजली विभाग (काल्पनिक)", "Electricity department (made-up)") },
  { kind: "notice", date: "2026-12-28", title: tr("पेंशन सत्यापन की आख़िरी तारीख", "Last date for pension verification"),
    text: tr("वृद्धावस्था पेंशन का सत्यापन 31 जनवरी तक कराएं।", "Get your old-age pension verified by 31 January."), source: tr("समाज कल्याण विभाग (काल्पनिक)", "Social welfare department (made-up)") },
];
const KINDS = {
  new: { label: tr("नई सूचना", "New notice"), cls: "is-new", icon: "bell" },
  report: { label: tr("नई रिपोर्ट", "New report"), cls: "is-report", icon: "page" },
  notice: { label: tr("सूचना", "Notice"), cls: "is-notice", icon: "info" },
};
const NOT_YET = tr("साइन इन अभी बन रहा है। कुछ भेजा या सहेजा नहीं गया।", "Sign in is still being built. Nothing was sent or saved.");
const SPEAK_SOON = tr("बोलकर लिखना जल्द आएगा। अभी नीचे के बॉक्स में लिखें।", "Speak to type is coming soon. For now, type in the box below.");

// ------------------------------------------------------------ left: notices

export function noticesPanel() {
  return el("aside", { class: "side side--left", "aria-labelledby": "side-notices-head" },
    el("div", { class: "side-band" },
      el("p", { class: "side-kicker" }, icon("bell"), el("span", {}, tr("सूचना पट", "Notice board"))),
      el("h3", { class: "side-title", id: "side-notices-head" }, tr("सूचनाएँ और नई रिपोर्ट", "Notices and new reports"))),
    el("div", { class: "side-body" },
      demoBadge(),
      el("ol", { class: "notice-list" }, SAMPLE_NOTICES.map(noticeCard)),
      el("p", { class: "side-note" }, tr("हर सूचना के साथ उसका स्रोत लिखा है।", "Each notice shows its source."))));
}

function noticeCard(n) {
  const kind = KINDS[n.kind] || KINDS.notice;
  const card = el("li", { class: `notice-card ${kind.cls}` },
    el("p", { class: "notice-meta" }, el("span", { class: "notice-tag" }, icon(kind.icon), el("span", {}, kind.label)), el("span", {}, formatDate(n.date))),
    el("p", { class: "notice-title" }, n.title),
    el("p", { class: "notice-text" }, n.text),
    el("p", { class: "notice-source" }, tr(`स्रोत: ${n.source}`, `Source: ${n.source}`)));
  return sayable(card, n.title, (node) => [shownText(node)], { group: tr("सूचनाएँ", "Notices") });
}

// ------------------------------------------------------------ right: sign-in, सुनें, speak to type

export function accessPanel() {
  return el("aside", { class: "side side--right", "aria-label": tr("खाता और सुनना", "Account and listening") },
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
  const again = field(tr("पासवर्ड दोबारा", "Password again"), "password", "password2", "new-password");
  const password = field(tr("पासवर्ड", "Password"), "password", "password", "current-password");
  const submit = el("button", { type: "submit", class: "btn-outline signin-submit" }, icon("lock"), el("span", {}, tr("साइन इन", "Sign in")));
  const msg = el("p", { class: "signin-msg", role: "status" });
  const tabIn = el("button", { type: "button", class: "signin-tab", "aria-pressed": "true" }, icon("lock"), el("span", {}, tr("साइन इन", "Sign in")));
  const tabUp = el("button", { type: "button", class: "signin-tab signin-tab--up", "aria-pressed": "false" }, icon("people"), el("span", {}, tr("नया खाता", "New account")));
  // Each mode has its own colour and its own line under the tabs, so the two never look alike.
  const mode = el("p", { class: "signin-mode" });
  let card = null;
  const setMode = (up) => {
    if (card) card.classList.toggle("is-signup", up);
    mode.textContent = up ? tr("नया खाता बनाएं। हर नया खाता आम उपयोगकर्ता का होता है।", "Make a new account. Every new account is an ordinary user account.")
      : tr("पहले से खाता है? अपने खाते में जाएं।", "Already have an account? Sign in to it.");
    tabIn.setAttribute("aria-pressed", String(!up));
    tabUp.setAttribute("aria-pressed", String(up));
    again.hidden = !up;
    again.querySelector("input").required = up;
    password.querySelector("input").autocomplete = up ? "new-password" : "current-password";
    submit.lastChild.textContent = up ? tr("खाता बनाएं", "Create account") : tr("साइन इन", "Sign in");
    msg.textContent = "";
  };
  tabIn.addEventListener("click", () => setMode(false));
  tabUp.addEventListener("click", () => setMode(true));
  const form = el("form", { class: "signin-form", novalidate: true },
    field(tr("यूज़रनेम", "Username"), "text", "username", "username"), password, again,
    el("div", { class: "captcha", role: "group", "aria-label": tr("इंसान होने की जाँच", "Check that you are a person") },
      icon("shield"), el("span", {}, tr("इंसान होने की जाँच (कैप्चा) यहाँ आएगी", "The check that you are a person (captcha) will come here"))),
    submit, msg);
  // Nothing is sent: the form only says so. The typed password is cleared at once.
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    form.querySelectorAll('input[type="password"]').forEach((input) => { input.value = ""; });
    msg.textContent = NOT_YET;
  });
  card = el("section", { class: "side-card side-card--signin", "aria-labelledby": "side-signin-head" },
    sayable(el("div", {},
      el("h3", { class: "side-card-title", id: "side-signin-head" }, icon("lock"), el("span", {}, tr("खाता", "Account"))),
      el("p", { class: "side-card-lead" }, tr("अपने मामले अपने खाते में रखें।", "Keep your cases in your own account."))), tr("खाता", "Account")),
    el("div", { class: "signin-tabs" }, tabIn, tabUp),
    mode, form);
  setMode(false);
  return card;
}

// A second सुनें key, near the hand on a wide screen. It presses the dock's own key, so the two
// never disagree; its words follow the dock (सुनें / रोकें).
function listenCard() {
  const dock = listenDock(); // the one dock (made here if this is the first screen)
  const label = el("span", {}, tr("सुनें", "Listen"));
  const button = el("button", { type: "button", class: "side-listen" }, icon("speaker"), label);
  button.addEventListener("click", () => {
    const key = dock && dock.querySelector(".dock-btn");
    if (key) key.click();
  });
  if (dock && typeof MutationObserver === "function") {
    const watch = new MutationObserver(() => {
      if (!button.isConnected) { watch.disconnect(); return; } // the screen changed
      label.textContent = dock.classList.contains("is-speaking") ? tr("रोकें", "Stop") : tr("सुनें", "Listen");
    });
    watch.observe(dock, { attributes: true, attributeFilter: ["class"] });
  }
  return el("section", { class: "side-card side-card--listen", "aria-label": tr("सुनें", "Listen") },
    button, el("p", { class: "side-card-lead" }, tr("पेज का कोई हिस्सा छुएं, फिर सुनें दबाएं।", "Touch any part of the page, then press Listen.")));
}

// Speaking instead of typing, for people who cannot type. The button is here so the layout can be
// judged; the speech-to-text model comes later (it will run on the app's own server).
function speakCard() {
  const button = el("button", { type: "button", class: "side-speak", "aria-describedby": "side-speak-note" },
    icon("mic"), el("span", {}, tr("बोलकर लिखें", "Speak to type")));
  button.addEventListener("click", () => toast(SPEAK_SOON));
  return el("section", { class: "side-card", "aria-labelledby": "side-speak-head" },
    sayable(el("div", {},
      el("h3", { class: "side-card-title", id: "side-speak-head" }, icon("mic"), el("span", {}, tr("लिख नहीं सकते?", "Can't type?"))),
      el("p", { class: "side-card-lead", id: "side-speak-note" }, tr("बोलिए, ऐप आपकी बात लिख देगा। यह सुविधा जल्द आएगी।", "Speak, and the app will write down what you say. This is coming soon."))),
      tr("बोलकर लिखें", "Speak to type")),
    button);
}
