/*
 * Tap-to-choose listening, the pure part (js/listen.js draws it). The citizen taps a block of the
 * screen to choose it, then presses सुनें in the pinned dock to hear only that block. With nothing
 * chosen, सुनें says how it works and names the blocks on the page.
 * No page access here, so tests/frontend/ checks every function with Node.
 */
import { tr } from "./lang.js";

export const HINT = tr("जो हिस्सा सुनना है, उसे छुएं, फिर 'सुनें' दबाएं।", "Touch the part you want to hear, then press 'Listen'.");
export const NOTHING_CHOSEN = tr("कुछ नहीं चुना · जो सुनना है उसे छुएं", "Nothing chosen · touch what you want to hear");
export const EMPTY_BOX = tr("बॉक्स अभी खाली है।", "The box is empty now.");

// The dock's one-line status: what सुनें will read now.
export function statusText(name) {
  return name ? tr(`चुना: ${name}`, `Chosen: ${name}`) : NOTHING_CHOSEN;
}

// What सुनें says when nothing is chosen. labels: the names of the blocks on the page, top to
// bottom; a repeated name (several cards of one kind share a group name) is said once.
export function hintTexts(labels) {
  const unique = [...new Set([].concat(labels || []).map(cleanText).filter(Boolean))];
  return unique.length ? [HINT, tr(`इस पेज पर: ${unique.join(", ")}।`, `On this page: ${unique.join(", ")}.`)] : [HINT];
}

// Screen text -> text for the voice. Line breaks stay (speech.js makes each line its own
// utterance); runs of spaces, tabs and no-break spaces become one space; the middle dot that joins
// facts on screen ("कदम 3 पर रुके · 3 माँगें") becomes a comma, because some voices read it as "dot".
export function cleanText(raw) {
  if (raw === null || raw === undefined) return "";
  return String(raw)
    .split(/\r\n|[\n\r\u2028\u2029]/)
    .map((line) => line.replace(/\s*·\s*/g, ", ").replace(/\s+/g, " ").trim())
    .filter(Boolean)
    .join("\n");
}

// A text box speaks what is in it now, or says that it is empty.
export function fieldText(value) {
  const text = cleanText(value);
  return text || EMPTY_BOX;
}

// The block chosen after a tap. Tapping the chosen block again un-chooses it, except a text box:
// there a tap also places the cursor, so it must not undo the choice while the citizen types.
export function nextChoice(current, tapped, field = false) {
  if (tapped !== current) return tapped;
  return field ? current : null;
}

// The block chosen when Tab lands in a text box. Only a forward Tab with nothing chosen picks the
// box: a keyboard user who chose a block below it must pass it (Shift+Tab) on the way back up to
// the dock, and their choice must survive that.
export function tabArrival(current, field, backwards = false) {
  return !backwards && !current ? field : current;
}

// What a screen reader adds to a block (aria-description): that it can be chosen, or that it is.
// The block keeps its own role (heading, list, live message); only this text is added.
export const CHOOSE_TIP = tr("सुनने के लिए इसे चुनें, फिर ऊपर 'सुनें' दबाएं।", "Choose this to hear it, then press 'Listen' at the top.");
export const CHOSEN_TIP = tr("चुना हुआ। सुनने के लिए ऊपर 'सुनें' दबाएं।", "Chosen. To hear it, press 'Listen' at the top.");
export function blockTip(isChosen) {
  return isChosen ? CHOSEN_TIP : CHOOSE_TIP;
}

// The last line of a screen's first block: the words on the main button, so a citizen who cannot
// read it hears what to press. Only for a button BELOW the block (pass no label otherwise).
export function pressLine(label) {
  return label ? tr(`आगे बढ़ने के लिए नीचे '${label}' दबाएं।`, `To go on, press '${label}' below.`) : "";
}
