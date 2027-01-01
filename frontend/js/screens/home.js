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
 * No step bar and no AI line band here: Home shows the AI line in its own card (Claude mode only).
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
import { isEn, tr } from "../lang.js";

const TITLE = tr("सरकारी जवाब, आसान भाषा में", "Government replies, in simple words");
const LEAD = tr("जो शिकायत आप पहले कर चुके हैं, उस पर विभाग की रिपोर्ट यहाँ समझें।", "Understand the department's report on a complaint you have already made.");
const START = tr("सरकारी जवाब समझें", "Understand the government reply");
const HOW = tr("देखें, यह कैसे काम करता है", "See how it works");
const SAVED = tr("मामला सहेज लिया। रिपोर्ट मिलने पर नीचे इसी कार्ड पर 'रिपोर्ट जोड़ें' दबाएं। यह किसी को भेजा नहीं गया।",
  "Case saved. When the report comes, press 'Add report' on this card below. Nothing was sent to anyone.");
const DEMO_LEAD = tr("बने-बनाए उदाहरण खोलकर देखें कि जाँच कैसी दिखती है। इनमें कोई असली व्यक्ति या शिकायत नहीं है।",
  "Open the ready-made examples to see what a check looks like. They have no real person or complaint.");
const VOICE = tr("सुनाने के लिए फोन या कंप्यूटर की अपनी हिंदी आवाज़ इस्तेमाल होती है।", "Reading aloud uses your phone or computer's own voice.");
const VOICE_PIPER = tr("सुनाने के लिए ऐप के अपने सर्वर पर चलने वाली हिंदी आवाज़ (Piper) इस्तेमाल होती है। वह न चले, तो फोन या कंप्यूटर की अपनी आवाज़।",
  "Reading aloud uses a Hindi voice (Piper) that runs on the app's own server. If it does not work, your phone or computer's own voice.");
// The voice's credit, which its licence asks for (CC BY-NC-SA 4.0: name the maker and the licence).
// Keyed by the name GET /api/tts reports; another voice set with PIPER_VOICE shows only its name.
const VOICE_CREDITS = {
  "hi_IN-priyamvada-medium": tr("आवाज़: priyamvada (Piper की हिंदी आवाज़, PravalX की बनाई), लाइसेंस CC BY-NC-SA 4.0, बिना बदलाव के इस्तेमाल।",
    "Voice: priyamvada (a Hindi Piper voice made by PravalX), licence CC BY-NC-SA 4.0, used unchanged."),
};
const DEMO_NOTE = tr("उदाहरण के मामले काल्पनिक हैं।", "The example cases are made-up.");
const UNKNOWN = tr("पता नहीं", "Not known");

// Own keys only, so an odd value from the server can never pick up an object's built-in names.
const known = (map, key) => Object.prototype.hasOwnProperty.call(map, key);

export function render(ctx) {
  setFrame({ back: null, trust: false, wide: true, panels: true });
  // Set by Step 2's "मामला सहेजें" and read ONCE: a reload or a later visit does not show it again.
  const savedId = takeSavedNotice();

  // The "not a government app" card above the hero was removed (the user's ask of 2027-01-01). What
  // is left of it is the AI line, shown only in Claude mode, when the text does go to an AI service.
  const card = sayable(notice(AI_LINE, "info"), tr("सूचना", "Notice"));
  card.classList.add("home-notice");
  card.hidden = true;
  const checkLine = el("p");
  const photoLine = el("p");
  const voiceLine = el("p", {}, VOICE);
  const savedBox = savedId !== null ? sayable(msgBox(), tr("सहेजा गया", "Saved")) : null;
  // Heading and lead are one block; it ends with the start button's words.
  const intro = sayable(screenHead(TITLE, {}, el("p", { class: "lead" }, LEAD)), tr("परिचय", "Introduction"),
    (node) => [shownText(node), tr(`शुरू करने के लिए '${START}' दबाएं।`, `To start, press '${START}'.`)]);
  const tour = tourStory();
  // The one text link: a smooth jump to the first feature section, whose heading then has focus.
  const how = textLink({ label: HOW, icon: "next", onClick: () => jumpTo(tour.querySelector(".tour")) });
  how.classList.add("hero-how");

  const own = el("div");
  const ownHead = el("h3", { class: "tour-title", id: "home-own-head", tabindex: "-1" }, tr("आपके मामले", "Your cases"));
  // data-tint: each section's own pale ground (css/home.css). The first and last keep the plain one.
  const ownSection = el("section", { class: "home-block reveal", "data-tint": "ground", hidden: true, "aria-labelledby": "home-own-head" },
    ownHead, own, endRule());
  const demoList = el("div");
  const demoSection = el("section", { class: "home-block reveal", "data-tint": "ground", hidden: true, "aria-labelledby": "home-demo-head" },
    sayable(el("div", { class: "tour-text" },
      el("p", { class: "tour-kicker" }, tr("आज़माकर देखें", "Try it out")),
      el("h3", { class: "tour-title", id: "home-demo-head" }, tr("काल्पनिक उदाहरण", "Made-up examples")),
      el("p", { class: "tour-lead" }, DEMO_LEAD)), tr("उदाहरण", "Examples")),
    demoList, endRule());

  showScreen(
    card,
    el("section", { class: "hero", "aria-label": tr("शुरुआत", "Start"), "data-scrub": "exit", "data-tint": "ground" },
      intro,
      sceneBox("home"), // decoration (aria-hidden): a ruled sheet whose lines get ticked
      // In the flow, not pinned: it must be the first thing a new user can press.
      el("div", { class: "hero-actions" }, mainButton({ label: START, iconEnd: "next", onClick: start }), how),
      savedBox, endRule()),
    ownSection,
    statement(),
    tour,
    demoSection,
    sayFold(tr("ऐप के बारे में", "About the app"), tr("ऐप के बारे में", "About the app"), checkLine, photoLine, voiceLine, el("p", {}, DEMO_NOTE)),
    // Last in the page's order (read after the page); beside it on a wide screen (css/panels.css).
    noticesPanel(),
    accessPanel(),
  );
  // Filled in a moment after it is on the page, so screen readers announce it (role="status").
  if (savedBox) setMsgSoon(savedBox, SAVED, "ok");

  showHealth();
  loadCases();
  piperReady().then((ok) => {
    if (!ok || isEn || !ctx.isCurrent()) return; // English is never read by Piper (js/speech.js)
    const name = piperVoice();
    const credit = known(VOICE_CREDITS, name) ? VOICE_CREDITS[name] : tr(`आवाज़: ${name}`, `Voice: ${name}`);
    voiceLine.textContent = name ? `${VOICE_PIPER} ${credit}` : VOICE_PIPER;
  });

  // getHealth() never throws: null means the server did not answer, so the fold says "पता नहीं".
  async function showHealth() {
    const health = await getHealth();
    if (!ctx.isCurrent()) return;
    const provider = health && health.provider;
    card.hidden = provider !== "anthropic";
    const by = known(CHECKED_BY, provider) ? CHECKED_BY[provider] : UNKNOWN;
    const ocr = health ? (health.ocr ? tr("चालू", "On") : tr("बंद", "Off")) : UNKNOWN;
    checkLine.textContent = tr(`जाँच: ${by}`, `Check: ${by}`);
    photoLine.textContent = tr(`रिपोर्ट की फोटो से पाठ पढ़ना: ${ocr}`, `Reading text from a photo of the report: ${ocr}`);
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
      const box = sayable(msgBox(), tr("गड़बड़", "Problem"));
      own.replaceChildren(box, textLink({ label: tr("फिर कोशिश करें", "Try again"), onClick: retry }));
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
      el("span", { class: "spinner", "aria-hidden": "true" }), tr("मामले लोड हो रहे हैं…", "Loading cases…")));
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
  const title = item.title || tr(`शिकायत ${item.id}`, `Complaint ${item.id}`);
  const demo = item.synthetic === true;
  const facts = [
    tr(`कदम ${resume.step} पर रुके`, `Stopped at Step ${resume.step}`),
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
    sayable(text, title, (node) => [shownText(node), tr(`इसे खोलने के लिए '${resume.label}' दबाएं।`, `To open it, press '${resume.label}'.`)],
      { group: demo ? tr("उदाहरण के मामले", "Example cases") : tr("आपके मामले", "Your cases") }),
    button);
}

