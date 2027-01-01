/*
 * Step 3 · माँगें (#/case/{id}): the list of demands the app found in the complaint.
 * It shows WHAT the app understood, never a verdict: each verdict appears next to its quote on the
 * demand screens. A row only says whether the citizen has answered it ("बताया") or not ("बाकी").
 * An unclear report comes first: the warning sits at the top and its fix is the main button.
 * The route stays #/case/{id}, so old links still open the case.
 */
import { api } from "../api.js";
import { countDemands, el, fullText, notice } from "../dom.js";
import { icon } from "../icons.js";
import { sayable, sayFold, shownText } from "../listen.js";
import { pressLine } from "../say.js";
import { listRowSpeech } from "../spoken.js";
import { firstUnsaved, someUnanswered } from "../labels.js";
import { getAnswers } from "../store.js";
import { ANSWER_NEEDED_TEXT, CHECKED_BY, RETRIED_TEXT, UNCLEAR_WARNING, unsavedChangeText } from "../text.js";
import {
  errorScreen, loadingScreen, mainButton, pinned, retryUnless404, screenHead, setFrame, showScreen, stepBar, textLink,
} from "../frame.js";
import { tr } from "../lang.js";

const NO_DEMANDS = tr("इस शिकायत में कोई माँग नहीं मिली।", "No demand was found in this complaint.");

export async function render(ctx) {
  setFrame({ back: "#/" });
  loadingScreen();
  let c;
  try {
    c = await api(`/api/cases/${ctx.id}`);
  } catch (err) {
    // A case that does not exist (404) does not come back on a retry: then the error offers Home.
    if (ctx.isCurrent()) errorScreen(err.message, retryUnless404(err, () => render(ctx)));
    return;
  }
  if (!ctx.isCurrent()) return;
  // A pending case has nothing to list yet: Step 2 adds its report. replace(), so the back key
  // does not bounce between the two screens.
  if (!c.report) {
    location.replace(`#/case/${ctx.id}/report`);
    return;
  }
  showList(c);
}

function showList(c) {
  const demands = c.demands || [];
  const local = getAnswers(c.id);
  // ONE meaning of "answered" for the marks, the main button and the speech: saved on the server,
  // or chosen in this tab and not saved yet (store.js), so a citizen who comes back sees progress.
  const answered = (d) => Boolean(d.answer || (local[d.id] && local[d.id].answer));
  const main = nextStep(c, demands, local, answered);

  // Listening blocks in screen order. The heading ends with the main button's words; each row says
  // its demand and whether it is answered (spoken.js); notices and folds say what they show.
  showScreen(
    stepBar(3),
    sayable(screenHead(tr(`आपकी शिकायत में ${countDemands(demands.length)}`, `${countDemands(demands.length)} in your complaint`), { demo: c.synthetic }), tr("परिचय", "Intro"),
      (node) => [shownText(node), pressLine(main.label)]),
    c.report_unclear ? sayable(notice(UNCLEAR_WARNING, "warn"), tr("चेतावनी", "Warning")) : null,
    demands.length ? demandList(demands, answered) : sayable(notice(NO_DEMANDS, "info"), tr("संदेश", "Message")),
    // The हाँ-gate sentence, word for word, while any demand has no SAVED answer: an answer that is
    // only in this tab does not count yet, the server has not seen it.
    someUnanswered(demands) ? sayable(notice(ANSWER_NEEDED_TEXT, "info"), tr("ज़रूरी बात", "Important")) : null,
    // Every row can say "बताया" while the server has not seen some answers: say how to save them.
    main.info ? sayable(notice(main.info, "info"), tr("सहेजना बाकी", "Not saved yet")) : null,
    sayFold(tr("आपकी शिकायत", "Your complaint"), tr("आपकी शिकायत", "Your complaint"), fullText(c.complaint)),
    sayFold(tr("पूरी रिपोर्ट", "Full report"), tr("विभाग की पूरी रिपोर्ट", "The department's full report"), fullText(c.report)),
    sayFold(tr("जाँच कैसे हुई", "How the check was done"), tr("जाँच कैसे हुई?", "How was the check done?"),
      el("p", {}, tr(`जाँच: ${CHECKED_BY[c.provider] || "पता नहीं"}।`, `Checked: ${CHECKED_BY[c.provider] || "not known"}.`)),
      c.retried ? el("p", {}, RETRIED_TEXT) : null),
    pinned(
      mainButton({ label: main.label, icon: main.icon, iconEnd: main.iconEnd, href: main.href }),
      main.link ? el("div", { class: "text-link-center" }, textLink(main.link)) : null),
  );
}

// Rows are plain text, not buttons: the only things to press here are the main button, the link
// and the folds. The mark always has an icon AND a word, so colour is never the only signal.
// It is not a chip and says nothing about the verdict: "बताया" also follows a नहीं or पता नहीं.
// Each row is a listening block ("माँग 2"); the hint names them together as "हर माँग".
function demandList(demands, answered) {
  return el("ol", { class: "list-rows" }, demands.map((d, i) => {
    const done = answered(d);
    const row = el("li", { class: "list-row" },
      el("span", { class: "list-num" }, String(i + 1)),
      el("span", { class: "list-text" }, d.demand_hi),
      el("span", { class: `list-mark list-mark--${done ? "done" : "todo"}` },
        icon(done ? "check" : "circle"),
        el("span", {}, done ? tr("बताया", "Answered") : tr("बाकी", "Pending"))));
    return sayable(row, tr(`माँग ${i + 1}`, `Demand ${i + 1}`), () => listRowSpeech(d, i + 1, done), { group: tr("हर माँग", "Each demand") });
  }));
}

// The ONE main button (plus the unclear report's one text link), checked in this order:
// unclear report -> no demands -> everything saved -> first demand with no answer -> last demand.
function nextStep(c, demands, local, answered) {
  const base = `#/case/${c.id}`;
  // "page" = the report (as in the "रिपोर्ट के अनुसार" chip). Not the canvas's camera: Step 2 may
  // have no photo button (photo reading off), and typing or pasting works too.
  const again = { label: tr("रिपोर्ट दोबारा डालें", "Put in the report again"), icon: "page", href: `${base}/report` };

  if (c.report_unclear) {
    // The link keeps every demand: each one then says "ऐप पक्का नहीं कर पाया" and asks the
    // citizen. With no demand at all there is nothing to open, so the link is left out.
    const link = demands.length ? { label: tr("फिर भी माँगें देखें", "See the demands anyway"), href: `${base}/demand/1` } : null;
    return { ...again, link };
  }
  if (!demands.length) return again;

  // An answer or note changed in this tab is not saved yet (labels.firstUnsaved, the same test as
  // Steps 4 and 5): the result would show the old one, so the citizen is sent where it is saved.
  const allSaved = demands.every((d) => d.answer);
  const u = firstUnsaved(demands, local);
  if (allSaved && u < 0) {
    return { label: tr("नतीजा देखें", "See result"), iconEnd: "next", href: `${base}/result` };
  }

  const k = demands.findIndex((d) => !answered(d)) + 1;
  if (k > 0) {
    return { label: k === 1 ? tr("पहली माँग देखें", "See the first demand") : tr(`माँग ${k} देखें`, `See demand ${k}`), iconEnd: "next", href: `${base}/demand/${k}` };
  }
  if (allSaved) {
    // A saved answer was changed here: that demand's edit screen ("बदलाव सहेजें") saves it. The
    // same button words as Steps 4 and 5 for the same action.
    const m = u + 1;
    return {
      label: tr(`माँग ${m} खोलें`, `Open demand ${m}`), iconEnd: "next", href: `${base}/demand/${m}/edit`,
      info: unsavedChangeText(m),
    };
  }
  // Every demand is answered, some only in this tab: the last demand's button saves them all.
  const n = demands.length;
  return {
    label: tr(`माँग ${n} देखें`, `See demand ${n}`), iconEnd: "next", href: `${base}/demand/${n}`,
    info: tr(`आपके जवाब अभी सहेजे नहीं गए। माँग ${n} खोलकर 'नतीजा देखें' दबाएं।`, `Your answers are not saved yet. Open demand ${n} and press 'See result'.`),
  };
}
