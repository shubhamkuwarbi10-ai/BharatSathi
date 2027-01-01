/*
 * BharatSathi frontend: plain JavaScript modules, no framework, no build step.
 * This file is the router: it reads the part of the URL after "#" and draws one screen.
 *
 *   #/                          Home: start, your cases, examples
 *   #/new                       Step 1  शिकायत   (complaint text; nothing is sent yet)
 *   #/new/report                Step 2  रिपोर्ट  (new case: report text or photo, then the check)
 *   #/case/{id}/report          Step 2  रिपोर्ट  (add a report to a saved case, or replace an unclear one)
 *   #/case/{id}                 Step 3  माँगें   (the list of demands)
 *   #/case/{id}/demand/{n}      Step 3  one demand: the report's words + the citizen's answer
 *   #/case/{id}/demand/{n}/edit Step 3  the same, opened from Step 4's "बदलें"
 *   #/case/{id}/result          Step 4  नतीजा
 *   #/case/{id}/feedback        Step 5  फ़ीडबैक
 *
 * Every screen is a URL, so the phone's back key works. Screens live in js/screens/. Each exports
 * render(ctx); ctx.isCurrent() is false once the citizen has left that screen, so a slow server
 * reply can never draw over a newer screen. The API contract is in docs/ARCHITECTURE.md.
 */
import { applyStatic, tr } from "./lang.js";
import { getHealth } from "./api.js";
import { stop as stopSpeaking } from "./speech.js";
import { errorScreen } from "./frame.js";
import { wasCreated } from "./store.js";
import * as home from "./screens/home.js";
import * as complaint from "./screens/complaint.js";
import * as report from "./screens/report.js";
import * as demands from "./screens/demands.js";
import * as demand from "./screens/demand.js";
import * as result from "./screens/result.js";
import * as feedback from "./screens/feedback.js";

// [pattern, screen, names of the captured parts]. The first match wins.
const ROUTES = [
  [/^#\/?$/, home, []],
  [/^#\/new$/, complaint, []],
  [/^#\/new\/report$/, report, []],
  [/^#\/case\/(\d+)\/report$/, report, ["id"]],
  [/^#\/case\/(\d+)$/, demands, ["id"]],
  [/^#\/case\/(\d+)\/demand\/(\d+)(\/edit)?$/, demand, ["id", "n", "edit"]],
  [/^#\/case\/(\d+)\/result$/, result, ["id"]],
  [/^#\/case\/(\d+)\/feedback$/, feedback, ["id"]],
];

let screenId = 0; // goes up on every screen change

function route() {
  stopSpeaking(); // never keep talking about a screen the citizen has left
  const myScreen = ++screenId;
  const hash = location.hash || "#/";

  // The old confirm screen is now the first demand screen.
  const old = hash.match(/^#\/case\/(\d+)\/confirm$/);
  if (old) return location.replace(`#/case/${old[1]}/demand/1`);
  // After a case was made, the new-case form is closed: the back key lands Home, never on a form
  // that would make a second case or run the check again (see store.markCreated). Home opened this
  // #/new entry itself (history.state.fromHome), so one more step back IS Home: going back keeps a
  // single Home entry, where replace() would leave two and the next back press would seem dead.
  if ((hash === "#/new" || hash === "#/new/report") && wasCreated()) {
    if (hash === "#/new" && history.state && history.state.fromHome) return history.back();
    return location.replace("#/");
  }
  showAiLine(); // asks /api/health again only if the last try failed

  for (const [pattern, screen, names] of ROUTES) {
    const match = hash.match(pattern);
    if (!match) continue;
    const ctx = { isCurrent: () => myScreen === screenId };
    names.forEach((name, i) => { ctx[name] = match[i + 1]; });
    if (ctx.id !== undefined) ctx.id = Number(ctx.id);
    if (ctx.n !== undefined) ctx.n = Number(ctx.n);
    ctx.edit = Boolean(ctx.edit);
    return screen.render(ctx);
  }
  errorScreen(tr("यह पेज नहीं मिला।", "This page was not found."));
}

// The trust fold says plainly when the text goes to an AI service (Claude mode only).
async function showAiLine() {
  const health = await getHealth();
  document.getElementById("trust-ai").hidden = !(health && health.provider === "anthropic");
}

// The oldest browser this runs on is set by Element.replaceChildren (Chrome 86, Safari 14). An older
// one would stay on "लोड हो रहा है…" for ever, so it gets a plain message instead.
if (!("replaceChildren" in Element.prototype)) {
  document.getElementById("app").textContent = tr("यह ब्राउज़र बहुत पुराना है। फोन का ब्राउज़र (जैसे Chrome) अपडेट करें, फिर यह पेज दोबारा खोलें।",
    "This browser is too old. Update the phone's browser (such as Chrome), then open this page again.");
} else {
  applyStatic();
  document.getElementById("status").addEventListener("click", (event) => { event.currentTarget.textContent = ""; });
  window.addEventListener("hashchange", route);
  window.addEventListener("pagehide", stopSpeaking);
  route();
}
