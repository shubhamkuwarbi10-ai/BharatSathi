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

const INTRO = "जो शिकायत आपने पहले दर्ज की थी, उसका पूरा पाठ नीचे डालें।";
const WHERE = "पोर्टल पर अपनी शिकायत का पेज, या शिकायत की पर्ची या SMS। जन सेवा केंद्र (CSC) वाले मदद कर सकते हैं।";
const PRIVACY = "पाठ में फोन नंबर, आधार नंबर या पूरा पता हो तो हटा दें। जाँच के लिए उनकी ज़रूरत नहीं।";
const EMPTY = "पहले शिकायत का पाठ डालें।";
// After a check failed, the case already exists for the old text (store.getNewCase). The backend
// cannot change a case's complaint, so changed text makes a second case: say so before it happens.
const NEW_CASE_NOTE = "इस शिकायत का मामला पिछली बार बन गया था। पाठ बदलने पर नया मामला बनेगा, और पुराना मामला होम पर रहेगा।";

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
  const msg = sayable(msgBox(), "संदेश");
  msg.id = "complaint-msg"; // the box points at it, so focus on the box reads the error too
  const changed = sayable(notice(NEW_CASE_NOTE, "info"), "नया मामला");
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
    sayable(screenHead("आपकी शिकायत", {}, el("p", {}, INTRO)), "परिचय", (node) => [shownText(node), "फिर नीचे 'आगे' दबाएं।"]),
    sayFold("पाठ कहाँ मिलेगा", "पाठ कहाँ मिलेगा?", el("p", {}, WHERE)),
    el("div", { class: "field" },
      sayField(el("div", {}, el("label", { for: "complaint" }, "शिकायत का पाठ"), box), "शिकायत का पाठ"),
      sayable(el("p", { class: "help", id: "complaint-help" }, PASTE_HELP), "चिपकाने का तरीका"),
      pasteButton(box, ctx)),
    changed,
    sayable(el("p", { class: "privacy", id: "complaint-privacy" }, icon("shield"), el("span", {}, PRIVACY)), "निजी जानकारी"),
    fold("मामले का छोटा नाम (चाहें तो)",
      sayField(el("div", {}, el("label", { for: "title" }, "छोटा नाम"), title), "छोटा नाम"),
      el("p", { class: "help", id: "title-help" }, "जैसे: हैंडपंप वाली शिकायत। अपना नाम या फोन न लिखें।")),
    msg,
    mainButton({ label: "आगे", iconEnd: "next", onClick: next }),
  );
}

// A "चिपकाएँ" button only where the browser lets a page read the clipboard (https or localhost).
// A phone opening the laptop's http://192.168.x.x address has no such API: the help line covers it.
// After the paste, an "input" event runs the box's own listener: it keeps the text, clears the
// "empty" error and updates the new-case note, exactly as typing would.
function pasteButton(box, ctx) {
  if (!(navigator.clipboard && navigator.clipboard.readText && window.isSecureContext)) return null;
  return outlineButton({
    label: "चिपकाएँ", icon: "copy", small: true,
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
