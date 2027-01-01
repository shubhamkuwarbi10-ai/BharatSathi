/*
 * Step 5 · फ़ीडबैक (#/case/{id}/feedback): the editable Hindi draft, "कॉपी करें", and then a clear END
 * of the journey: the citizen pastes the text on the portal THEMSELVES. Nothing is sent from here.
 * States: an answer is missing or changed but not saved -> back to that demand · no draft ->
 * "फ़ीडबैक बनाएं" (never made on load) · draft -> box + copy · after a copy try -> the "आखिरी काम"
 * guide (feedback-copy.js) and "हो गया, होम पर जाएं".
 */
import { api, SLOW_MS, TIMEOUT } from "../api.js";
import { clearBusy, el, msgBox, notice, setBusy, setMsg, setMsgSoon } from "../dom.js";
import {
  errorScreen, loadingScreen, mainButton, retryUnless404, screenHead, setFrame, showScreen, stepBar, textLink,
} from "../frame.js";
import { firstUnsaved } from "../labels.js";
import { sayable, sayField, shownText } from "../listen.js";
import { pressLine } from "../say.js";
import {
  clearDraftStale, clearFeedbackEdit, getAnswers, getFeedbackEdit, isDraftStale, markDraftStale, setFeedbackEdit,
} from "../store.js";
import { DRAFT_NOTICE, MAKE_NEW, NEED_ANSWERS, SLOW_TEXT, STALE_DRAFT_TEXT, unsavedChangeText } from "../text.js";
import { copyText, lastJob } from "./feedback-copy.js";
import { tr } from "../lang.js";

const TITLE = tr("विभाग के लिए फ़ीडबैक", "Feedback for the department");
const COPIED = tr("कॉपी हो गया। अब इसे सरकारी पोर्टल पर खुद पेस्ट करें।", "Copied. Now paste it on the government portal yourself.");
const NOT_COPIED = tr("अपने-आप कॉपी नहीं हो सका। पाठ चुना हुआ है: उसे दबाकर रखें और 'कॉपी' चुनें।", "Could not copy by itself. The text is selected: press and hold it, then choose 'Copy'.");
const EMPTY = tr("बॉक्स खाली है। पहले फ़ीडबैक का पाठ लिखें, फिर कॉपी करें।", "The box is empty. First write the feedback text, then copy.");
const NO_DRAFT = tr("फ़ीडबैक अभी नहीं बना है।", "The feedback is not made yet.");
const MAKE = tr("फ़ीडबैक बनाएं", "Make feedback");
const DONE = tr("हो गया, होम पर जाएं", "Done, go to Home");
const COPY = tr("कॉपी करें", "Copy");

export async function render(ctx) {
  const id = ctx.id;
  setFrame({ back: `#/case/${id}/result` });
  loadingScreen();
  let c;
  try {
    c = await api(`/api/cases/${id}`);
  } catch (err) {
    if (ctx.isCurrent()) errorScreen(err.message, retryUnless404(err, () => render(ctx)));
    return;
  }
  if (!ctx.isCurrent()) return;
  if (!c.report) return location.replace(`#/case/${id}/report`);
  // The draft is built from SAVED answers only. A case with no demands has nothing to feed back
  // either, so it goes to the list as well (no model call on an empty case).
  const demands = c.demands || [];
  const unsaved = firstUnsaved(demands, getAnswers(id)); // the same test as Steps 3 and 4
  if (!demands.length || demands.some((d) => !d.answer)) oneWay(c, NEED_ANSWERS, tr("माँगों पर बताएं", "Answer the demands"), `#/case/${id}`);
  else if (unsaved >= 0) oneWay(c, unsavedChangeText(unsaved + 1), tr(`माँग ${unsaved + 1} खोलें`, `Open demand ${unsaved + 1}`), `#/case/${id}/demand/${unsaved + 1}/edit`);
  else if (c.feedback_draft) showDraft(ctx, c, c.feedback_draft);
  else noDraft(ctx, c);
}

// A state with one message and one way on: an answer is missing, or changed and not saved (the
// draft would not match what the citizen last chose).
function oneWay(c, text, label, href) {
  showScreen(
    stepBar(5),
    screenHead(TITLE, { demo: c.synthetic }),
    sayable(notice(text, "info"), tr("ज़रूरी बात", "Important"), () => [text, pressLine(label)]),
    mainButton({ label, iconEnd: "next", href }),
  );
}

// ------------------------------------------------------------ A: no draft yet

// Opened directly (a reload, Home's card) with no draft: the model is called ONLY when the citizen
// presses the button. The stale message (answers changed, so the old draft was deleted) sits in the
// message box, so an error later replaces it instead of stacking a second box.
function noDraft(ctx, c) {
  const stale = isDraftStale(c.id);
  // Both blocks end with the button's words as they are NOW (an error or a 409 changes them).
  const press = (node) => [shownText(node), pressLine(button.textContent.trim())];
  const msg = sayable(msgBox(), tr("संदेश", "Message"), press);
  if (stale) setMsg(msg, STALE_DRAFT_TEXT, "info");
  const button = mainButton({ label: stale ? MAKE_NEW : MAKE, onClick: make });
  async function make() {
    const draft = await makeFeedback(ctx, c.id, button, msg);
    if (draft !== null) showDraft(ctx, c, draft);
  }
  showScreen(
    stepBar(5),
    screenHead(TITLE, { demo: c.synthetic }),
    stale ? null : sayable(el("p", {}, NO_DRAFT), tr("फ़ीडबैक", "Feedback"), press),
    msg,
    button,
  );
}

// The ONE place that asks the server for a draft (Step 4's button and Step 5's). A slow line gets
// "थोड़ा और समय लग रहा है…" after SLOW_MS. Returns the new draft, or null when it failed (the
// message is shown and the button works again) or the citizen has left.
export async function makeFeedback(ctx, id, button, msg) {
  setMsg(msg, "");
  setBusy(button, tr("फ़ीडबैक बन रहा है…", "Making feedback…"));
  const slow = setTimeout(() => { if (ctx.isCurrent()) setMsg(msg, SLOW_TEXT, "info"); }, SLOW_MS);
  try {
    const result = await api(`/api/cases/${id}/feedback`, { method: "POST", timeout: TIMEOUT.feedback });
    clearDraftStale(id); // store cleanup runs even if the citizen has left
    clearFeedbackEdit(id); // changes to an older draft do not fit this one
    return ctx.isCurrent() ? result.draft_hi || "" : null;
  } catch (err) {
    // 409: the saved answers changed while the draft was written. The server kept no draft, so this
    // is the same "answers changed" case as a local change: one message, one "नया फ़ीडबैक बनाएं".
    const changed = err.status === 409;
    if (changed) markDraftStale(id);
    if (!ctx.isCurrent()) return null;
    clearBusy(button);
    if (changed) button.querySelector("span").textContent = MAKE_NEW;
    setMsgSoon(msg, changed ? STALE_DRAFT_TEXT : err.message, changed ? "info" : "error");
    return null;
  } finally {
    clearTimeout(slow);
  }
}

// ------------------------------------------------------------ B + C: the draft, copy, last job

function showDraft(ctx, c, draft) {
  const base = draft || "";
  // The citizen's changes are kept in this tab against the draft they started from (store.js), so
  // a reload, the back key or the phone dropping the tab while they use the portal app loses nothing.
  const kept = getFeedbackEdit(c.id, base);
  const box = el("textarea", {
    id: "feedback-text", rows: 10, value: kept !== null ? kept : base, "aria-describedby": "feedback-msg",
  });
  const msg = sayable(msgBox(), tr("संदेश", "Message"));
  msg.id = "feedback-msg";
  // Everything under the message box. It is redrawn per state so there is always exactly ONE
  // filled button: "कॉपी करें" before copying (and when copying failed), "हो गया" after.
  const after = el("div", { class: "stack" });
  let copying = false;
  let tried = false; // a copy was tried: the message and the last-job guide are on screen

  box.addEventListener("input", () => {
    if (box.value === base) clearFeedbackEdit(c.id);
    else setFeedbackEdit(c.id, base, box.value);
    // After a copy try the clipboard (or the selection) no longer matches the box: back to the
    // state before copying, so the screen never says "कॉपी हो गया" about text that was not copied.
    if (tried) {
      tried = false;
      setMsg(msg, "");
      after.replaceChildren(copyButton);
      return;
    }
    if (!box.hasAttribute("aria-invalid")) return;
    box.removeAttribute("aria-invalid");
    setMsg(msg, "");
  });

  async function copy() {
    if (copying) return;
    if (!box.value.trim()) {
      setMsg(msg, EMPTY, "error");
      box.setAttribute("aria-invalid", "true");
      box.focus();
      return;
    }
    copying = true;
    const copied = await copyText(ctx, box);
    copying = false;
    if (copied === null || !ctx.isCurrent()) return;
    setMsg(msg, copied ? COPIED : NOT_COPIED, copied ? "ok" : "warn");
    // Not copied: the copy button stays ABOVE the guide, so the guide names no button (the draft
    // notice above already says to press "कॉपी करें" below it).
    const shown = lastJob(copied, copied ? DONE : null);
    tried = true;
    if (!copied) {
      // The text stays selected in the box (focus stays there), so the long-press copy works;
      // the copy button stays the main one, in the same place under the finger.
      after.replaceChildren(copyButton, ...shown.nodes);
      return;
    }
    after.replaceChildren(...shown.nodes, doneButton, againLink);
    // Show the success line and the last job together, and move screen readers to the heading.
    msg.scrollIntoView({ block: "start" });
    shown.heading.focus({ preventScroll: true });
  }

  const copyButton = mainButton({ label: COPY, icon: "copy", onClick: copy });
  const doneButton = mainButton({ label: DONE, icon: "check", href: "#/" });
  // "फिर से": the clipboard can be lost while switching apps.
  const againLink = el("div", { class: "text-link-center" },
    textLink({ label: tr("फिर से कॉपी करें", "Copy again"), icon: "copy", onClick: copy }));
  after.replaceChildren(copyButton);

  // Listening blocks: the never-sent notice (ending with "कॉपी करें" while that button is there),
  // the box as it is NOW (with the citizen's changes), the message, and the last-job guide's blocks.
  const draftNote = sayable(notice(DRAFT_NOTICE, "warn"), tr("ज़रूरी बात", "Important"),
    (node) => [shownText(node), copyButton.isConnected ? pressLine(COPY) : ""]);

  showScreen(
    stepBar(5),
    screenHead(TITLE, { demo: c.synthetic }),
    // Above the box, so it is read before copying.
    draftNote,
    el("div", { class: "field" },
      sayField(el("div", {}, el("label", { for: "feedback-text" }, tr("फ़ीडबैक का पाठ (आप इसे बदल सकते हैं)", "Feedback text (you can change it)")), box), tr("फ़ीडबैक का पाठ", "Feedback text"))),
    msg,
    after,
  );
}
