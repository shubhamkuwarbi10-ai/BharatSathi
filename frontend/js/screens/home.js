/*
 * Home (#/): a page of full sections, one idea each (the user's request of 2026-12-29):
 *   1. the hero: what the app is, the 3D sheet being checked, ONE filled button to start;
 *   2. "आपके मामले": the saved cases, each with an outline button that resumes where the citizen
 *      stopped (only when there are some: a first-time visitor sees no empty box);
 *   3. a one-line statement, then one section per feature (js/screens/home-tour.js), then the
 *      made-up examples, then a fold "ऐप के बारे में".
 * The scroll motion (the hero leaving, the statement inking in, the pinned samples) is in
 * js/scroll-story.js; this file only marks the hero with data-scrub="exit".
 * The hero is drawn at once (no waiting for the server), so the main button is on screen
 * immediately; the case lists fill in when GET /api/cases answers.
 * No step bar and no trust band here: the notice at the top says the same thing, bigger.
 * Beside it on a wide screen: notices on the left, sign-in and speaking on the right
 * (js/screens/home-panels.js).
 */
import { api, getHealth, TIMEOUT } from "../api.js";
import { countDemands, el, formatDate, msgBox, notice, setMsgSoon } from "../dom.js";
import { icon } from "../icons.js";
import { resumeFor } from "../labels.js";
import { sayable, sayFold, shownText } from "../listen.js";
import { piperReady, piperVoice } from "../piper.js";
import { sceneBox } from "../scene3d.js";
import {
  demoBadge, endRule, mainButton, outlineButton, screenHead, setFrame, showScreen, statusChip, textLink,
} from "../frame.js";
import { clearCreated, takeSavedNotice } from "../store.js";
import { AI_LINE, CHECKED_BY, STATUS } from "../text.js";
import { statement, tourStory } from "./home-tour.js";
import { accessPanel, noticesPanel } from "./home-panels.js";

const NOTICE = "यह सरकारी ऐप नहीं है। यह सरकारी पोर्टल या विभाग को कुछ नहीं भेजता, और नई शिकायत दर्ज नहीं करता।";
const TITLE = "सरकारी जवाब, आसान भाषा में";
const LEAD = "जो शिकायत आप पहले कर चुके हैं, उस पर विभाग की रिपोर्ट यहाँ समझें।";
const START = "सरकारी जवाब समझें";
const HOW = "देखें, यह कैसे काम करता है";
const SAVED = "मामला सहेज लिया। रिपोर्ट मिलने पर नीचे इसी कार्ड पर 'रिपोर्ट जोड़ें' दबाएं। यह किसी को भेजा नहीं गया।";
const DEMO_LEAD = "बने-बनाए उदाहरण खोलकर देखें कि जाँच कैसी दिखती है। इनमें कोई असली व्यक्ति या शिकायत नहीं है।";
const VOICE = "सुनाने के लिए फोन या कंप्यूटर की अपनी हिंदी आवाज़ इस्तेमाल होती है।";
const VOICE_PIPER = "सुनाने के लिए ऐप के अपने सर्वर पर चलने वाली हिंदी आवाज़ (Piper) इस्तेमाल होती है। वह न चले, तो फोन या कंप्यूटर की अपनी आवाज़।";
// The voice's credit, which its licence asks for (CC BY-NC-SA 4.0: name the maker and the licence).
// Keyed by the name GET /api/tts reports; another voice set with PIPER_VOICE shows only its name.
const VOICE_CREDITS = {
  "hi_IN-priyamvada-medium": "आवाज़: priyamvada (Piper की हिंदी आवाज़, PravalX की बनाई), लाइसेंस CC BY-NC-SA 4.0, बिना बदलाव के इस्तेमाल।",
};
const DEMO_NOTE = "उदाहरण के मामले काल्पनिक हैं।";
const UNKNOWN = "पता नहीं";

// Own keys only, so an odd value from the server can never pick up an object's built-in names.
const known = (map, key) => Object.prototype.hasOwnProperty.call(map, key);

export function render(ctx) {
  setFrame({ back: null, trust: false, wide: true, panels: true });
  // Set by Step 2's "मामला सहेजें" and read ONCE: a reload or a later visit does not show it again.
  const savedId = takeSavedNotice();

  // The AI line stays hidden until /api/health says Claude mode (the text then goes to an AI service).
  const aiLine = el("p", { class: "home-ai", hidden: true }, AI_LINE);
  const card = sayable(notice(NOTICE, "info", aiLine), "सूचना");
  card.classList.add("home-notice");
  // Focus starts HERE, not at the heading below it: a screen-reader user hears first that this is
  // not a government app and sends nothing (frame.showScreen honours data-focus).
  card.setAttribute("data-focus", "");
  const checkLine = el("p");
  const photoLine = el("p");
  const voiceLine = el("p", {}, VOICE);
  const savedBox = savedId !== null ? sayable(msgBox(), "सहेजा गया") : null;
  // Heading and lead are one block; it ends with the start button's words.
  const intro = sayable(screenHead(TITLE, {}, el("p", { class: "lead" }, LEAD)), "परिचय",
    (node) => [shownText(node), `शुरू करने के लिए '${START}' दबाएं।`]);
  const tour = tourStory();
  // The one text link: a smooth jump to the first feature section, whose heading then has focus.
  const how = textLink({ label: HOW, icon: "next", onClick: () => jumpTo(tour.querySelector(".tour")) });
  how.classList.add("hero-how");

  const own = el("div");
  const ownHead = el("h3", { class: "tour-title", id: "home-own-head", tabindex: "-1" }, "आपके मामले");
  // data-tint: each section's own pale ground (css/home.css). The first and last keep the plain one.
  const ownSection = el("section", { class: "home-block reveal", "data-tint": "ground", hidden: true, "aria-labelledby": "home-own-head" },
    ownHead, own, endRule());
  const demoList = el("div");
  const demoSection = el("section", { class: "home-block reveal", "data-tint": "ground", hidden: true, "aria-labelledby": "home-demo-head" },
    sayable(el("div", { class: "tour-text" },
      el("p", { class: "tour-kicker" }, "आज़माकर देखें"),
      el("h3", { class: "tour-title", id: "home-demo-head" }, "काल्पनिक उदाहरण"),
      el("p", { class: "tour-lead" }, DEMO_LEAD)), "उदाहरण"),
    demoList, endRule());

  showScreen(
    card,
    el("section", { class: "hero", "aria-label": "शुरुआत", "data-scrub": "exit", "data-tint": "ground" },
      intro,
      sceneBox("home"), // decoration (aria-hidden): a ruled sheet whose lines get ticked
      // In the flow, not pinned: it must be the first thing a new user can press.
      el("div", { class: "hero-actions" }, mainButton({ label: START, iconEnd: "next", onClick: start }), how),
      savedBox, endRule()),
    ownSection,
    statement(),
    tour,
    demoSection,
    sayFold("ऐप के बारे में", "ऐप के बारे में", checkLine, photoLine, voiceLine, el("p", {}, DEMO_NOTE)),
    // Last in the page's order (read after the page); beside it on a wide screen (css/panels.css).
    noticesPanel(),
    accessPanel(),
  );
  // Filled in a moment after it is on the page, so screen readers announce it (role="status").
  if (savedBox) setMsgSoon(savedBox, SAVED, "ok");

  showHealth();
  loadCases();
  piperReady().then((ok) => {
    if (!ok || !ctx.isCurrent()) return;
    const name = piperVoice();
    const credit = known(VOICE_CREDITS, name) ? VOICE_CREDITS[name] : `आवाज़: ${name}`;
    voiceLine.textContent = name ? `${VOICE_PIPER} ${credit}` : VOICE_PIPER;
  });

  // getHealth() never throws: null means the server did not answer, so the fold says "पता नहीं".
  async function showHealth() {
    const health = await getHealth();
    if (!ctx.isCurrent()) return;
    const provider = health && health.provider;
    aiLine.hidden = provider !== "anthropic";
    checkLine.textContent = `जाँच: ${known(CHECKED_BY, provider) ? CHECKED_BY[provider] : UNKNOWN}`;
    photoLine.textContent = `रिपोर्ट की फोटो से पाठ पढ़ना: ${health ? (health.ocr ? "चालू" : "बंद") : UNKNOWN}`;
  }

  // The "आपके मामले" section appears only with cases in it, or with an error: a first-time visitor
  // gets no empty box between the start button and the feature sections.
  async function loadCases() {
    let cases;
    try {
      cases = await api("/api/cases", { timeout: TIMEOUT.normal });
    } catch (err) {
      if (!ctx.isCurrent()) return;
      // The retry is a text link, never a second filled button. The box goes on the page empty
      // first, so the error is announced.
      const box = sayable(msgBox(), "गड़बड़");
      own.replaceChildren(box, textLink({ label: "फिर कोशिश करें", onClick: retry }));
      ownSection.hidden = false;
      setMsgSoon(box, err.message, "error");
      return;
    }
    if (!ctx.isCurrent()) return;
    const all = Array.isArray(cases) ? cases : [];
    // Server order is newest first. Demo cases get their own section, so nobody mixes them up
    // with their own; anything not marked synthetic counts as the citizen's own.
    const mine = all.filter((item) => item.synthetic !== true);
    const demos = all.filter((item) => item.synthetic === true);
    own.replaceChildren(...(mine.length ? [cardList(mine, savedId)] : []));
    ownSection.hidden = !mine.length;
    if (demos.length) demoList.replaceChildren(cardList(demos, savedId));
    demoSection.hidden = !demos.length; // no examples on this server: no empty section
  }

  // The link disappears while the list reloads: focus moves to the section heading first, so a
  // keyboard or TalkBack user is not dropped at the top of the page.
  function retry() {
    ownHead.focus();
    own.replaceChildren(el("p", { class: "loading", role: "status" },
      el("span", { class: "spinner", "aria-hidden": "true" }), "मामले लोड हो रहे हैं…"));
    loadCases();
  }
}

// Scrolls to a section (smoothly, unless reduce motion: base.css) and gives its heading focus, so a
// keyboard or screen-reader user goes on reading there.
function jumpTo(section) {
  if (!section) return;
  section.scrollIntoView({ block: "start" });
  const heading = section.querySelector("h3");
  if (heading) heading.focus({ preventScroll: true });
}

// A new check starts: the "case was made" marker goes, so #/new opens again. Any complaint draft
// in this tab stays (work is never lost). The #/new entry is marked as opened from Home, so the
// router can later step back over it instead of adding a second Home entry (app.js).
function start() {
  clearCreated();
  history.pushState({ fromHome: true }, "", "#/new");
  window.dispatchEvent(new Event("hashchange")); // pushState itself does not fire it
}

function cardList(items, savedId) {
  return el("ul", { class: "home-cards" },
    items.map((item) => caseCard(item, savedId !== null && String(item.id) === String(savedId))));
}

// One case: name, server status, where it stopped, and ONE outline button that resumes there.
// The title is plain bold text, not a link: only the button can be tapped. The words above the
// button are one listening block (named by the case; the hint names the whole list once).
function caseCard(item, isNew) {
  const resume = resumeFor(item);
  const titleId = `home-case-${item.id}`;
  const title = item.title || `शिकायत ${item.id}`;
  const demo = item.synthetic === true;
  const facts = [
    `कदम ${resume.step} पर रुके`,
    item.demand_count ? countDemands(item.demand_count) : "",
    formatDate(item.created_at),
  ];
  const button = outlineButton({ label: resume.label, href: resume.href });
  button.append(icon("next")); // the arrow after the words, as on the main button
  // Several cards can share a label ("माँगों पर बताएं"): TalkBack also reads the case name.
  button.setAttribute("aria-describedby", titleId);
  const text = el("div", { class: "home-card-text" },
    demo ? demoBadge() : null,
    el("p", { class: "home-card-title", id: titleId }, title),
    // The status comes from the server (the हाँ gate lives there). An unknown value shows no chip
    // rather than an English word.
    known(STATUS, item.status) ? statusChip(item.status) : null,
    el("p", { class: "home-card-line" }, facts.filter(Boolean).join(" · ")));
  return el("li", { class: isNew ? "card home-card home-card-new" : "card home-card" },
    sayable(text, title, (node) => [shownText(node), `इसे खोलने के लिए '${resume.label}' दबाएं।`],
      { group: demo ? "उदाहरण के मामले" : "आपके मामले" }),
    button);
}

