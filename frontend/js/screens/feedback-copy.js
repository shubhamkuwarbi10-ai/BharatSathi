/*
 * Step 5's copy part (feedback.js uses it): copying the draft to the clipboard, and the
 * "आखिरी काम" guide shown after a copy try. Kept apart only so each file stays short.
 */
import { el } from "../dom.js";
import { icon } from "../icons.js";
import { sayable, shownText } from "../listen.js";
import { pressLine } from "../say.js";
import { tr } from "../lang.js";

const JOB_TITLE = tr("आखिरी काम: पोर्टल पर खुद डालें", "Last step: put it on the portal yourself");
// Generic on purpose: the portal's address and menu names are not verified yet.
const PORTAL_STEPS = [
  tr("जिस सरकारी पोर्टल पर शिकायत की थी, उसे खोलें।", "Open the government portal where you made the complaint."),
  tr("वहाँ अपनी शिकायत खोलें।", "Open your complaint there."),
  tr("फ़ीडबैक लिखने की जगह को उँगली से दबाकर रखें, फिर 'चिपकाएँ' दबाएं।", "Press and hold the feedback box with your finger, then tap 'Paste'."),
];
// No phone number (such as 1076): it is not verified as the right channel for feedback.
const HELP = tr("मदद चाहिए? घर के किसी सदस्य या जन सेवा केंद्र (CSC) को यह स्क्रीन दिखाएं।", "Need help? Show this screen to someone at home or at a Common Service Centre (CSC).");
const NOTHING_SENT = tr("भारतसाथी ने पोर्टल या विभाग को कुछ नहीं भेजा। भेजना आपके हाथ में है।", "BharatSathi has sent nothing to the portal or the department. Sending it is up to you.");

// From v1: the clipboard API works only on https or localhost. A phone opening the laptop's
// http://192.168.x.x address has none, so the text is selected and execCommand("copy") is tried.
// Returns true (copied), false (not copied; the text is left selected) or null (the citizen left).
export async function copyText(ctx, box) {
  if (navigator.clipboard && navigator.clipboard.writeText && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(box.value);
      return ctx.isCurrent() ? true : null;
    } catch (err) { /* permission refused: try the fallback below */ }
    if (!ctx.isCurrent()) return null;
  }
  box.focus();
  box.select();
  box.setSelectionRange(0, box.value.length); // needed on iPhone
  try {
    return document.execCommand("copy") === true;
  } catch (err) {
    return false;
  }
}

// The "आखिरी काम" guide. copied = the app itself copied the text; when it could not, the citizen
// copies by hand, so "फ़ीडबैक कॉपी किया" is not ticked (the app ticks only what it knows happened).
// Each part is a listening block; the last one ends with the words of the main button below the
// guide (label; null when the button is not below it).
export function lastJob(copied, label) {
  const heading = el("h3", { tabindex: "-1" }, JOB_TITLE);
  const nodes = [
    sayable(el("section", { class: "feedback-job" },
      heading,
      el("ol", { class: "feedback-steps", role: "list" }, PORTAL_STEPS.map((step) => el("li", {}, step)))),
    tr("आखिरी काम", "Last step"), () => [tr(`${JOB_TITLE}।`, `${JOB_TITLE}.`), ...PORTAL_STEPS]),
    sayable(el("p", { class: "feedback-help" }, icon("people"), el("span", {}, HELP)), tr("मदद", "Help")),
    sayable(el("ul", { class: "feedback-checklist", role: "list" },
      checkItem(tr("रिपोर्ट मिलाई", "Report checked"), true),
      checkItem(tr("माँगों पर बताया", "Demands answered"), true),
      checkItem(tr("फ़ीडबैक कॉपी किया", "Feedback copied"), copied),
      // Never ticked: the app cannot know whether the citizen did it.
      checkItem(tr("पोर्टल पर डालना (यह आप खुद करेंगे)", "Put it on the portal (you will do this yourself)"), false)), tr("क्या हो गया", "What is done")),
    sayable(el("p", { class: "feedback-final" }, NOTHING_SENT), tr("भेजना आपके हाथ में", "Sending is up to you"),
      (node) => [shownText(node), pressLine(label)]),
  ];
  return { heading, nodes };
}

// One display-only checklist line (not an input). The tick is decoration; the hidden words give
// screen readers the same done / not-done signal.
function checkItem(text, done) {
  return el("li", { class: done ? "feedback-done" : "feedback-todo" },
    el("span", { class: "feedback-box" }, done ? icon("check") : null),
    el("span", { class: "visually-hidden" }, done ? tr("हो गया: ", "Done: ") : tr("बाकी: ", "Not done yet: ")),
    el("span", {}, text));
}
