/*
 * Step 2 · रिपोर्ट: the department's report, from a photo or typed / pasted into ONE box, then the check.
 *   #/new/report        a NEW case: the complaint waits in this tab (Step 1); the case is made only now.
 *   #/case/{id}/report  a SAVED case: add the first report (pending case) or replace one (e.g. unclear).
 * While the check runs, the same route shows a wait state (not a new page), so a failure can put the
 * form back with every word still in it. The photo part is in report-photo.js, the new-case
 * bookkeeping (which case to check, when to forget the unsent texts) in report-case.js.
 */
import { clearBusy, el, fullText, msgBox, notice, setBusy, setMsg, setMsgSoon } from "../dom.js";
import { icon } from "../icons.js";
import { api, getHealth, TIMEOUT } from "../api.js";
import { stop } from "../speech.js";
import { sayable, sayField, sayFold, shownText } from "../listen.js";
import {
  errorScreen, loadingScreen, mainButton, retryUnless404, screenHead, setFrame, showScreen, stepBar, textLink, waitPanel,
} from "../frame.js";
import {
  clearAnswers, clearDraftStale, clearNewCase, clearReport, getAnswers, getComplaint, getNewCase, getReport,
  setReport, setSavedNotice, wasCreated,
} from "../store.js";
import { PASTE_HELP } from "../text.js";
import { endNewFlow, forgetNewFlow, leaveStale, newCaseId } from "./report-case.js";
import { photoArea } from "./report-photo.js";

const INTRO = "विभाग ने आपकी शिकायत पर जो लिखा जवाब दिया (निस्तारण रिपोर्ट), उसे यहाँ डालें।";
const REPLACE_WARNING = "नई रिपोर्ट डालने पर आपके पहले के जवाब हट जाएंगे।";
const TO_AI = "जाँच के लिए शिकायत और रिपोर्ट का पाठ AI सेवा को जाएगा, सरकार को नहीं।";
// The server did not say which checker it uses: say it MAY go to an AI service rather than nothing.
const TO_AI_MAYBE = "जाँच के लिए शिकायत और रिपोर्ट का पाठ AI सेवा को जा सकता है, सरकार को नहीं।";
const EMPTY = "पहले रिपोर्ट का पाठ डालें: फोटो से या लिखकर।";
const START = "जाँच शुरू करें";
const START_AFTER_PHOTO = "पाठ सही है, जाँच शुरू करें"; // the citizen confirms photo text before it is used
const RETRY = "फिर कोशिश करें";

export async function render(ctx) {
  if (ctx.id === undefined) return renderNew(ctx);
  setFrame({ back: "#/" });
  loadingScreen();
  let c;
  let health;
  try {
    [c, health] = await Promise.all([api(`/api/cases/${ctx.id}`), getHealth()]); // getHealth never throws
  } catch (err) {
    if (ctx.isCurrent()) errorScreen(err.message, retryUnless404(err, () => render(ctx)));
    return;
  }
  if (!ctx.isCurrent()) return;
  const replace = c.report !== null; // a pending case gets its first report; otherwise it is replaced
  // A pending case made by a failed new-case check: its report text is still under "new". Show it
  // here too, so resuming from Home's "रिपोर्ट जोड़ें" never means reading the photo again.
  const prev = getNewCase();
  if (!replace && !getReport(c.id) && prev && prev.id === c.id) setReport(c.id, getReport("new"));
  // Answers chosen in this tab count too (the list shows them as "बताया"), but only for the
  // current demands: entries for an older report are not answers any more.
  const local = getAnswers(c.id);
  const localAnswered = (c.demands || []).some((d) => Boolean(local[d.id] && local[d.id].answer));
  setFrame({ back: replace ? `#/case/${c.id}` : "#/" });
  form(ctx, {
    scope: c.id, caseId: c.id, complaint: c.complaint, title: "", demo: c.synthetic,
    warn: replace && Boolean(c.answered || localAnswered), health,
  });
}

async function renderNew(ctx) {
  const draft = getComplaint();
  const complaint = (draft.text || "").trim();
  if (!complaint) {
    location.replace("#/new"); // nothing from Step 1 (e.g. a new tab): start there
    return;
  }
  setFrame({ back: "#/new" });
  loadingScreen();
  const health = await getHealth(); // asked once per page load: usually ready already
  if (!ctx.isCurrent()) return;
  form(ctx, {
    scope: "new", caseId: null, complaint, title: (draft.title || "").trim(), demo: false, warn: false, health,
  });
}

// o: { scope (report draft key), caseId (null = new case), complaint, title, demo, warn, health }
function form(ctx, o) {
  const isNew = o.caseId === null;
  let label = START;
  let photoBusy = false;
  let saving = false;

  // No placeholder: it can look like text that is already filled in.
  const box = el("textarea", { id: "report", rows: 8, value: getReport(o.scope), "aria-describedby": "report-msg report-help" });
  const msg = sayable(msgBox(), "संदेश");
  msg.id = "report-msg";
  const go = mainButton({ label: START, icon: "check", onClick: check });
  go.setAttribute("aria-describedby", "report-msg"); // after a failure, focus on the button reads the reason
  const lock = () => { go.disabled = photoBusy || saving; };
  const setLabel = (text) => {
    label = text;
    go.replaceChildren(...(text === RETRY ? [] : [icon("check")]), el("span", {}, text));
  };
  const clearError = () => { box.removeAttribute("aria-invalid"); setMsg(msg, ""); };
  // Every key press is kept, so the back key, a reload or a failed check never loses the text.
  const keep = () => setReport(o.scope, box.value);
  box.addEventListener("input", () => { keep(); clearError(); });

  const photo = photoArea({
    box, health: o.health, ctx,
    onFilled: () => { keep(); clearError(); setLabel(START_AFTER_PHOTO); },
    onBusy: (busy) => { photoBusy = busy; lock(); }, // no check on half-read text
  });
  const aiText = !o.health ? TO_AI_MAYBE : o.health.provider === "anthropic" ? TO_AI : null;
  const ai = aiText ? el("p", { class: "privacy report-ai" }, icon("info"), el("span", {}, aiText)) : null;
  const save = isNew ? textLink({ label: "रिपोर्ट अभी नहीं मिली? मामला सहेजें", onClick: saveOnly }) : null;
  // The heading block ends with the main button's words as they are NOW ("फिर कोशिश करें" after a failure).
  const intro = sayable(screenHead("विभाग की रिपोर्ट", { demo: o.demo }, el("p", {}, INTRO)), "परिचय",
    (node) => [shownText(node), label === RETRY ? `'${RETRY}' दबाएं।` : `फिर '${label}' दबाएं।`]);

  // Kept in one list, so the wait state can swap them out and a failure can put them back unchanged.
  const view = [
    stepBar(2),
    intro,
    o.warn ? sayable(notice(REPLACE_WARNING, "warn"), "चेतावनी") : null,
    sayFold("आपकी शिकायत", "आपकी शिकायत", fullText(o.complaint)),
    photo.node,
    el("div", { class: "field" },
      // After a photo, this box holds the text the machine read: hearing it helps compare with the paper.
      sayField(el("div", {}, el("label", { for: "report" }, "रिपोर्ट का पूरा पाठ (बदल सकते हैं)"), box), "रिपोर्ट का पाठ"),
      sayable(el("p", { class: "help", id: "report-help" }, PASTE_HELP), "चिपकाने का तरीका")),
    ai ? sayable(ai, "जाँच की बात") : null,
    msg,
    go, // in the page flow, right under the box: the phone keyboard never covers it
    save ? el("div", { class: "text-link-center" }, save) : null,
  ].filter(Boolean);
  showScreen(view);

  async function check() {
    if (isNew && wasCreated()) return leaveStale();
    const report = box.value.trim();
    if (!report) {
      setMsg(msg, EMPTY, "error");
      box.setAttribute("aria-invalid", "true");
      box.focus();
      return;
    }
    keep();
    stop(); // the words being read out are no longer on screen
    const wait = waitPanel("आपकी हर माँग को रिपोर्ट से मिलाया जा रहा है।", "कुछ सेकंड लगेंगे। यह पेज बंद न करें।");
    showScreen(waitView(o.demo, wait.node));
    let id = o.caseId;
    let reused = false;
    try {
      // No isCurrent() stop between the calls: the citizen asked for the check, so it runs on
      // even if they leave; only the screen is left alone then.
      if (isNew) {
        const made = await newCaseId(o);
        if (made.done) {
          wait.done();
          return finishedElsewhere(made.done);
        }
        ({ id, reused } = made);
      }
      await api(`/api/cases/${id}/report`, { method: "POST", body: { report }, timeout: TIMEOUT.check });
    } catch (err) {
      wait.done();
      if (reused && err.status === 404) clearNewCase(); // that case is gone: the next try makes a new one
      if (!ctx.isCurrent()) return;
      // "फिर कोशिश करें" only where pressing again can work; e.g. a too-long report must change first.
      if (err.timeout || err.status === 0 || err.status >= 500 || (reused && err.status === 404)) setLabel(RETRY);
      showScreen(view);
      setMsgSoon(msg, err.message, "error");
      msg.scrollIntoView({ block: "center" });
      go.focus({ preventScroll: true });
      return;
    }
    wait.done();
    // The check is saved on the server: forget the unsent work, also when the citizen has left.
    if (isNew) {
      endNewFlow(id);
    } else {
      clearReport(id);
      clearAnswers(id); // answers belonged to the old demands, which are gone
      clearDraftStale(id);
      forgetNewFlow(id); // a new-case form left from this case's failed first check is done as well
    }
    if (ctx.isCurrent()) location.replace(`#/case/${id}`);
  }

  // New case only: save it as "रिपोर्ट का इंतज़ार" and go Home, where its card has "रिपोर्ट जोड़ें".
  async function saveOnly() {
    if (wasCreated()) return leaveStale();
    setMsg(msg, "");
    setBusy(save, "सहेजा जा रहा है…");
    saving = true;
    lock();
    let made;
    try {
      made = await newCaseId(o);
    } catch (err) {
      saving = false;
      if (!ctx.isCurrent()) return;
      clearBusy(save);
      lock();
      setMsgSoon(msg, err.message, "error");
      return;
    }
    if (made.done) return finishedElsewhere(made.done);
    // Text already in the box goes with the case, so its "रिपोर्ट जोड़ें" screen shows it again.
    if (box.value.trim()) setReport(made.id, box.value);
    endNewFlow(made.id);
    if (!ctx.isCurrent()) return;
    setSavedNotice(made.id);
    location.replace("#/");
  }

  // The earlier case for this complaint already has a report (finished from its Home card, or a
  // check that ended after the time limit): never check it again from here. The typed text goes
  // with that case, so its "रिपोर्ट बदलें" screen still has it.
  function finishedElsewhere(id) {
    if (box.value.trim()) setReport(id, box.value);
    endNewFlow(id);
    if (ctx.isCurrent()) location.replace(`#/case/${id}`);
  }
}

// The wait state: the 3D sheet being checked, no fake percentage; waitPanel adds "थोड़ा और समय लग
// रहा है…" after 20 s.
function waitView(demo, panel) {
  const busy = mainButton({ label: "जाँच हो रही है…" });
  busy.disabled = true;
  busy.setAttribute("aria-busy", "true");
  return [stepBar(2), screenHead("जाँच हो रही है", { demo }), panel, busy];
}
