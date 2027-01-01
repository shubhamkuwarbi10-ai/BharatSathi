/*
 * Step 2's photo part (report.js uses it): "रिपोर्ट की फोटो से भरें".
 * The server reads the photo (AI) and the text lands in the SAME box the citizen types in. An amber
 * panel then shows the photo beside a warning to compare the text with the paper, because a machine
 * reading can be wrong. Reading starts as soon as a photo is picked: one step, not two.
 */
import { el, msgBox, notice, setMsg } from "../dom.js";
import { icon } from "../icons.js";
import { api, TIMEOUT } from "../api.js";
import { sayable, shownText } from "../listen.js";
import { waitPanel } from "../frame.js";
import { tr } from "../lang.js";

const OFF = tr("फोटो से पढ़ना अभी बंद है। रिपोर्ट नीचे लिखें या चिपकाएं।", "Reading from a photo is off right now. Type or paste the report below.");
const PICK = tr("रिपोर्ट की फोटो से भरें", "Fill from a photo of the report");
const WAYS = tr("फोटो से भरने के लिए 'रिपोर्ट की फोटो से भरें' दबाएं, या रिपोर्ट का पाठ नीचे बॉक्स में लिखें या चिपकाएं।", "To fill from a photo, press 'Fill from a photo of the report', or type or paste the report text in the box below.");
const TO_AI = tr("फोटो पढ़ने के लिए AI सेवा को भेजी जाएगी।", "The photo will be sent to an AI service to be read.");
const CHECK = tr("मशीन ने पढ़ा है, गलती हो सकती है। कागज़ से मिलाकर ठीक करें।", "A machine read this, so it may have mistakes. Compare it with the paper and correct it.");
const AGAIN = tr("दूसरी फोटो चुनें", "Choose another photo");
const FAILED = tr("यह फोटो नहीं पढ़ी जा सकी। नीचे बॉक्स में रिपोर्ट लिखें या दूसरी फोटो चुनें।", "This photo could not be read. Type the report in the box below or choose another photo.");
const TOO_BIG = tr("यह फोटो बहुत बड़ी है। कोई दूसरी फोटो चुनें।", "This photo is too big. Choose another photo.");
const NOT_PHOTO = tr("यह फोटो नहीं खुली। गैलरी से कागज़ की फोटो चुनें।", "This photo did not open. Choose a photo of the paper from the gallery.");
const UNREADABLE = "[अपठनीय]"; // the photo prompt writes this for every word it could not read

// The server's limits (config.MAX_PHOTO_BYTES, main.py PHOTO_TYPES), checked here first, so a photo
// the server would refuse is never uploaded on a slow line.
const MAX_BYTES = 5 * 1024 * 1024;
const TYPES = ["image/jpeg", "image/png", "image/webp"];
// These server answers already say in plain Hindi what to do (pick another photo). Everything else
// (501 reading off, 502 model error, timeout, no network) gets one message that points to typing.
const SERVER_SAYS = [400, 411, 413];

// box: the report textarea. onFilled(): photo text is now in the box. onBusy(true|false): a photo is
// being read. Returns { node }. Its listening blocks: the photo tips (or the "reading is off" notice),
// the check panel after a photo, and messages; the box itself is a block in report.js.
export function photoArea({ box, health, ctx, onFilled, onBusy }) {
  // Photo reading off (or the server did not say): one plain notice, no dead grey button.
  if (!(health && health.ocr)) return { node: sayable(notice(OFF, "info"), tr("फोटो", "Photo")) };

  // A <label> styled as a button over a visually hidden input (not display:none), so TalkBack and the
  // keyboard reach it and the English "Choose File" never shows. No capture attribute: the phone then
  // offers camera, gallery and files (WhatsApp photos too). aria-label: one clear name, although two
  // labels point at this input.
  const input = el("input", { type: "file", id: "report-photo", accept: "image/*", class: "visually-hidden", "aria-label": PICK });
  // The words under the photo button are one block; it first says what the button does.
  const tips = el("div", { class: "report-pick-info" },
    el("p", { class: "privacy" }, icon("info"), el("span", {}, TO_AI)), // said BEFORE any upload
    el("ul", { class: "report-tips" }, tip("frame", tr("पूरा पन्ना दिखे", "Whole page in view")), tip("paper", tr("सीधी फोटो", "Straight photo")), tip("sun", tr("अच्छी रोशनी", "Good light"))));
  const pick = el("div", { class: "report-pick-box" },
    el("label", { for: "report-photo", class: "btn-outline report-pick" }, icon("camera"),
      el("span", { class: "report-pick-text" }, el("span", {}, PICK), el("span", { class: "report-pick-sub" }, tr("कागज़ या व्हाट्सऐप की फोटो", "Photo of the paper or from WhatsApp")))),
    input,
    sayable(tips, tr("फोटो की बातें", "Photo tips"), (node) => [WAYS, shownText(node)]));
  const panel = el("div", { class: "report-check", hidden: true });
  const waiting = el("div");
  const msg = sayable(msgBox(), tr("संदेश", "Message"));
  const divider = el("p", { class: "report-or" }, tr("या लिखकर / चिपकाकर", "or type / paste"));
  const area = el("div", { class: "report-photo" }, pick, panel, waiting, msg, divider);
  const described = box.getAttribute("aria-describedby") || ""; // report.js's own help and message
  let photoUrl = null;

  // Keyboard focus on the hidden input shows as a ring on the visible label (older phones lack :has()).
  input.addEventListener("focus", () => area.classList.toggle("report-photo-focus", focusVisible(input)));
  input.addEventListener("blur", () => area.classList.remove("report-photo-focus"));
  input.addEventListener("change", () => read(input.files && input.files[0]));

  async function read(file) {
    if (!file) return; // the picker was closed without a photo
    setMsg(msg, "");
    const problem = file.size > MAX_BYTES ? TOO_BIG : TYPES.includes(file.type) ? null : NOT_PHOTO;
    if (problem) {
      input.value = "";
      setMsg(msg, problem, "error");
      return;
    }
    const body = new FormData();
    body.append("photo", file);
    // No 3D sheet here (scene: false): three.js stays on Home and the checking screen only.
    const wait = waitPanel(tr("फोटो पढ़ी जा रही है…", "Reading the photo…"), tr("कुछ सेकंड लगेंगे।", "This will take a few seconds."), { scene: false });
    wait.node.classList.add("report-reading");
    waiting.replaceChildren(wait.node);
    setBusy(true);
    let result = null;
    let error = null;
    try {
      result = await api("/api/ocr", { method: "POST", body, timeout: TIMEOUT.ocr });
    } catch (err) {
      error = err;
    }
    wait.done();
    if (!ctx.isCurrent()) return;
    waiting.replaceChildren();
    setBusy(false);
    input.value = ""; // the same photo can be picked again
    const text = result && typeof result.text === "string" ? result.text.trim() : "";
    if (text) {
      filled(file, result, text);
      return;
    }
    setMsg(msg, error && SERVER_SAYS.includes(error.status) ? error.message : FAILED, "error");
    box.focus(); // typing is the way forward
  }

  // The box is read-only while a photo is read: the photo text replaces the box, so anything typed
  // meanwhile would be lost.
  function setBusy(busy) {
    input.disabled = busy;
    box.readOnly = busy;
    area.classList.toggle("report-photo-busy", busy);
    onBusy(busy);
  }

  // The text replaces what was in the box: the photo IS the report. The panel takes the photo
  // button's place, so "दूसरी फोटो चुनें" is the only way to pick again.
  function filled(file, result, text) {
    box.value = text;
    onFilled();
    if (photoUrl) URL.revokeObjectURL(photoUrl);
    photoUrl = URL.createObjectURL(file); // the photo on this phone: nothing is uploaded again
    const url = photoUrl;
    // The app never reloads, so the photo is let go when Step 2 is left. A failed check shows the
    // same route again (no hashchange), so the thumbnail keeps working then.
    window.addEventListener("hashchange", () => URL.revokeObjectURL(url), { once: true });
    const missing = text.split(UNREADABLE).length - 1;
    const extra = [
      result.unclear && result.note_hi ? result.note_hi : null,
      missing ? tr(`${missing} शब्द पढ़े नहीं गए (${UNREADABLE}) — कागज़ से भरें।`, `${missing} word(s) could not be read (${UNREADABLE}) — fill them in from the paper.`) : null,
    ].filter(Boolean);
    const extraIds = extra.map((_, i) => `report-check-${i + 1}`);
    const again = el("label", { for: "report-photo", class: "text-link report-again" }, icon("camera"), el("span", {}, AGAIN));
    // The warning and its notes are one block (the thumbnail beside them is a button, so it stays
    // out). The read text itself is heard by choosing the report box below, as it is NOW.
    panel.replaceChildren(
      el("div", { class: "report-check-row" },
        thumb(photoUrl),
        sayable(el("div", { class: "report-check-side" },
          el("p", { class: "report-check-title", id: "report-check-title" }, icon("alert"), el("span", {}, CHECK)),
          extra.map((line, i) => el("p", { id: extraIds[i] }, line))), tr("फोटो का पाठ जाँचें", "Check the photo text"))),
      again,
      el("p", { class: "small" }, TO_AI));
    again.after(input); // the input moves next to the label that is visible now
    input.setAttribute("aria-label", AGAIN);
    pick.hidden = true;
    divider.hidden = true;
    panel.hidden = false;
    // Focus goes to the box, so a screen reader must also read the warning there: the panel sits
    // above the box, outside the reading order from the box onwards.
    box.setAttribute("aria-describedby", ["report-check-title", ...extraIds, described].join(" ").trim());
    box.focus();
  }

  return { node: area };
}

function tip(name, text) {
  return el("li", {}, icon(name), el("span", {}, text));
}

// The thumbnail is a toggle: one tap shows the photo full width to compare with the text.
function thumb(url) {
  const button = el("button", { type: "button", class: "report-thumb", "aria-pressed": "false" },
    el("img", { src: url, alt: tr("रिपोर्ट की फोटो", "Photo of the report") }),
    el("span", { class: "visually-hidden" }, tr("बड़ी करके देखें", "View larger")));
  button.addEventListener("click", () => {
    button.setAttribute("aria-pressed", button.getAttribute("aria-pressed") === "true" ? "false" : "true");
  });
  return button;
}

// :focus-visible tells keyboard focus from a tap; a browser that does not know it gets the ring always.
function focusVisible(node) {
  try {
    return node.matches(":focus-visible");
  } catch (err) {
    return true;
  }
}
