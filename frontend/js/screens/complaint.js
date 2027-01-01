/*
 * Step 1 · शिकायत (#/new): the full text of the complaint the citizen ALREADY filed.
 * Nothing goes to the server here: the text waits in this browser tab (store.js) until Step 2.
 * One big box, and the main button right under it, so the phone keyboard never covers it.
 */
import { el, fold, msgBox, notice, setMsg } from "../dom.js";
import { icon } from "../icons.js";
import { sayable, sayField, sayFold, shownText } from "../listen.js";
import { mainButton, outlineButton, screenHead, setFrame, showScreen, stepBar } from "../frame.js";
import { getComplaint, getNewCase, setComplaint } from "../store.js";
import { PASTE_HELP } from "../text.js";
import { tr } from "../lang.js";

const INTRO = tr("जो शिकायत आपने पहले दर्ज की थी, उसका पूरा पाठ नीचे डालें।", "Put the full text of the complaint you filed earlier below.");
const WHERE = tr("पोर्टल पर अपनी शिकायत का पेज, या शिकायत की पर्ची या SMS। जन सेवा केंद्र (CSC) वाले मदद कर सकते हैं।", "Your complaint's page on the portal, or the complaint slip or SMS. The Common Service Centre (CSC) staff can help.");
const PRIVACY = tr("पाठ में फोन नंबर, आधार नंबर या पूरा पता हो तो हटा दें। जाँच के लिए उनकी ज़रूरत नहीं।", "If the text has a phone number, Aadhaar number or full address, remove it. The check does not need them.");
const EMPTY = tr("पहले शिकायत का पाठ डालें।", "First put in the complaint text.");
// After a check failed, the case already exists for the old text (store.getNewCase). The backend
// cannot change a case's complaint, so changed text makes a second case: say so before it happens.
const NEW_CASE_NOTE = tr("इस शिकायत का मामला पिछली बार बन गया था। पाठ बदलने पर नया मामला बनेगा, और पुराना मामला होम पर रहेगा।", "A case for this complaint was made last time. If you change the text, a new case will be made, and the old case will stay on Home.");

export function render(ctx) {
  setFrame({ back: "#/" });
  const saved = getComplaint();
  const earlier = getNewCase();

  // No placeholder text: it can look like text that is already filled in.
  const box = el("textarea", {
    id: "complaint", rows: 7, value: saved.text,
    "aria-describedby": "complaint-msg complaint-help complaint-privacy",
  });
  const title = el("input", {
    type: "text", id: "title", maxlength: 200, value: saved.title, "aria-describedby": "title-help",
  });
  const msg = sayable(msgBox(), tr("संदेश", "Message"));
  msg.id = "complaint-msg"; // the box points at it, so focus on the box reads the error too
  const changed = sayable(notice(NEW_CASE_NOTE, "info"), tr("नया मामला", "New case"));
  const showChanged = () => { changed.hidden = !(earlier && box.value.trim() !== earlier.complaint); };
  showChanged();
  // Every key press is kept, so the back key or a reload never loses the text.
  const keep = () => setComplaint(box.value, title.value);
  box.addEventListener("input", () => { keep(); box.removeAttribute("aria-invalid"); setMsg(msg, ""); showChanged(); });
  title.addEventListener("input", keep);

  function next() {
    if (!box.value.trim()) {
      setMsg(msg, EMPTY, "error");
      box.setAttribute("aria-invalid", "true");
      box.focus();
      return;
    }
    keep();
    location.hash = "#/new/report";
  }

  // Listening blocks, top to bottom: the heading with its lead (ending with the button's words),
  // where to find the text, the box, how to paste, the new-case note, the privacy line, the name.
  showScreen(
    stepBar(1),
    sayable(screenHead(tr("आपकी शिकायत", "Your complaint"), {}, el("p", {}, INTRO)), tr("परिचय", "Intro"), (node) => [shownText(node), tr("फिर नीचे 'आगे' दबाएं।", "Then press 'Next' below.")]),
    sayFold(tr("पाठ कहाँ मिलेगा", "Where to find the text"), tr("पाठ कहाँ मिलेगा?", "Where to find the text?"), el("p", {}, WHERE)),
    el("div", { class: "field" },
      sayField(el("div", {}, el("label", { for: "complaint" }, tr("शिकायत का पाठ", "Complaint text")), box), tr("शिकायत का पाठ", "Complaint text")),
      sayable(el("p", { class: "help", id: "complaint-help" }, PASTE_HELP), tr("चिपकाने का तरीका", "How to paste")),
      pasteButton(box, ctx)),
    changed,
    sayable(el("p", { class: "privacy", id: "complaint-privacy" }, icon("shield"), el("span", {}, PRIVACY)), tr("निजी जानकारी", "Personal details")),
    fold(tr("मामले का छोटा नाम (चाहें तो)", "Short name for the case (optional)"),
      sayField(el("div", {}, el("label", { for: "title" }, tr("छोटा नाम", "Short name")), title), tr("छोटा नाम", "Short name")),
      el("p", { class: "help", id: "title-help" }, tr("जैसे: हैंडपंप वाली शिकायत। अपना नाम या फोन न लिखें।", "For example: hand pump complaint. Do not write your name or phone number."))),
    msg,
    mainButton({ label: tr("आगे", "Next"), iconEnd: "next", onClick: next }),
  );
}

// A "चिपकाएँ" button only where the browser lets a page read the clipboard (https or localhost).
// A phone opening the laptop's http://192.168.x.x address has no such API: the help line covers it.
// After the paste, an "input" event runs the box's own listener: it keeps the text, clears the
// "empty" error and updates the new-case note, exactly as typing would.
function pasteButton(box, ctx) {
  if (!(navigator.clipboard && navigator.clipboard.readText && window.isSecureContext)) return null;
  return outlineButton({
    label: tr("चिपकाएँ", "Paste"), icon: "copy", small: true,
    onClick: async () => {
      let text = "";
      try {
        text = await navigator.clipboard.readText();
      } catch (err) { /* permission refused: the long-press way still works */ }
      if (!ctx.isCurrent()) return; // the permission prompt may be answered after the citizen left
      if (text) {
        box.value = box.value ? `${box.value}\n${text}` : text;
        box.dispatchEvent(new Event("input"));
      }
      box.focus();
    },
  });
}
