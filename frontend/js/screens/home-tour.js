/*
 * Home's feature sections (the user's request of 2026-12-29: "divide the page into more sections,
 * each complete section shows one important feature, no cluttering, big headings").
 *
 * One full section per thing the app does, in the order the citizen meets them (the 5 steps), and
 * one for listening. Each has a small step line, a big heading and two plain sentences (one
 * listening block), and a small drawn sample of that screen marked "नमूना". The sample is hidden
 * from screen readers: the sentences already say what it shows. Nothing in a section can be
 * pressed, so no section adds a second button. The sections rise into view (js/reveal.js).
 *
 * Scroll motion (js/scroll-story.js, css/motion.css): a short statement before the steps inks in
 * word by word, and on a wide screen the samples stand in a pinned stage beside the words and swap
 * from step to step. The stage holds a second, decorative copy of each sample (hidden from screen
 * readers, as the samples are anyway); a phone, reduce motion or print shows the samples in place.
 */
import { el } from "../dom.js";
import { icon } from "../icons.js";
import { chip, endRule } from "../frame.js";
import { sayable } from "../listen.js";
import { piperReady } from "../piper.js";
import { canSpeak } from "../speech.js";
import { ANSWERS, LABELS, QUESTIONS } from "../text.js";

// Before the steps: what they add up to, in three short sentences (one listening block).
const STATEMENT = "पाँच कदम। हर माँग पर देखिए कि रिपोर्ट ने असल में क्या लिखा। और आख़िरी फ़ैसला हमेशा आपका।";

// Synthetic sample words (no real place, person or case), shared by the samples so they tell one story.
const COMPLAINT = "गाँव का हैंडपंप तीन महीने से खराब है, उसकी मरम्मत कराई जाए। गली की नाली भी साफ़ कराई जाए।";
const DEMANDS = ["हैंडपंप की मरम्मत", "नाली की सफ़ाई"];
const REPORT = "स्थलीय निरीक्षण कराया गया। हैंडपंप की मरम्मत करा दी गई है। नाली की सफ़ाई अगले माह कराई जाएगी।";
const QUOTE = "नाली की सफ़ाई अगले माह कराई जाएगी।";
const FEEDBACK = "महोदय, मेरी शिकायत की माँग 2 (नाली की सफ़ाई) पर अभी काम नहीं हुआ है। कृपया इसे जल्द पूरा कराएं।";

// kicker: the step it belongs to (the same words as the step bar), name: the listening block's name,
// tint: the section's own pale ground (css/home.css; neighbours always differ).
const SECTIONS = [
  {
    kicker: "कदम 1 · शिकायत", name: "शिकायत", title: "अपनी शिकायत डालें", sample: complaintSample, tint: "sand",
    text: ["जो शिकायत आप पोर्टल या 1076 पर पहले कर चुके हैं, उसका पाठ चिपकाएं।",
      "ऐप उसे अलग-अलग माँगों में बाँट देता है, ताकि हर माँग की जाँच अलग हो।"],
  },
  {
    kicker: "कदम 2 · रिपोर्ट", name: "रिपोर्ट", title: "विभाग की रिपोर्ट डालें", sample: reportSample, tint: "mist",
    text: ["शिकायत पर विभाग ने जो रिपोर्ट भेजी है, उसका पाठ चिपकाएं।",
      "जहाँ फोटो की सुविधा चालू है, वहाँ रिपोर्ट की फोटो से भी पाठ पढ़ा जा सकता है।"],
  },
  {
    kicker: "कदम 3 · माँगें", name: "रिपोर्ट के शब्द", title: "हर माँग पर रिपोर्ट के अपने शब्द", sample: quoteSample, tint: "sage",
    text: ["हर माँग के साथ ऐप रिपोर्ट का वही वाक्य दिखाता है, जिस पर उसकी बात टिकी है।",
      "ऐप जाँचता है कि वह वाक्य सच में रिपोर्ट में लिखा है। न मिले, तो साफ़ बताता है।"],
  },
  {
    kicker: "कदम 3 और 4 · आपका जवाब, नतीजा", name: "आपका जवाब", title: "आख़िरी फ़ैसला आपका", sample: answerSample, tint: "apricot",
    text: ["हर माँग पर आप बताते हैं: काम हुआ, नहीं हुआ, या पता नहीं।",
      "आपके 'हाँ' के बिना ऐप किसी शिकायत को 'समाधान हुआ' नहीं मानता।"],
  },
  {
    kicker: "कदम 5 · फ़ीडबैक", name: "फ़ीडबैक", title: "हिंदी फ़ीडबैक, कॉपी के लिए तैयार", sample: feedbackSample, tint: "lilac",
    text: ["आपके जवाबों से ऐप हिंदी में फ़ीडबैक लिखता है। आप उसे पढ़ें और चाहें तो बदलें।",
      "फिर उसे कॉपी करके सरकारी पोर्टल पर खुद डालें। ऐप इसे पोर्टल पर नहीं भेजता।"],
  },
  {
    kicker: "हर स्क्रीन पर · सुनना", name: "सुनना", title: "जो चाहें, सुनकर समझें", sample: listenSample, listen: true, tint: "aqua",
    text: ["स्क्रीन का कोई भी हिस्सा छुएं, फिर ऊपर 'सुनें' दबाएं।",
      "ऐप वही हिस्सा हिंदी में पढ़कर सुनाता है। पढ़ना ज़रूरी नहीं।"],
  },
];

// The statement. Each word is its own span so it can ink in; the spaces stay plain text, so
// copying and reading aloud are unchanged. Words are split only at spaces (never inside a word:
// Devanagari letters join).
export function statement() {
  const words = STATEMENT.split(" ").flatMap((word, i) => [i ? " " : null, el("span", { class: "w" }, word)]);
  // The scroll position is measured on the words themselves, not the padded box around them.
  return el("div", { class: "statement", "data-tint": "dawn" },
    sayable(el("p", { class: "statement-text", "data-scrub": "ink" }, words), "पाँच कदम"));
}

// The steps and the stage beside them. Listening is shown only where the browser can speak (no
// dock, no section). Each section lies on its own tint (data-tint). Without the stage, every second
// one puts its sample first on a desktop, so each reads as a page of its own.
export function tourStory() {
  const shown = SECTIONS.filter((s) => !s.listen || canSpeak);
  const stage = el("div", { class: "story-stage", "aria-hidden": "true" },
    el("div", { class: "story-frame" }, shown.map((s) => figure(s.sample))),
    el("div", { class: "story-rail" }, shown.map(() => el("i"))));
  return el("div", { class: "story" },
    el("div", {}, shown.map((s, i) => section(s, i))),
    stage);
}

function figure(sample) {
  return el("figure", { class: "tour-figure", "aria-hidden": "true" },
    el("span", { class: "sample-tag" }, "नमूना"), sample());
}

function section({ kicker, name, title, text, sample, tint }, i) {
  const id = `tour-${i + 1}`;
  const words = sayable(el("div", { class: "tour-text" },
    el("p", { class: "tour-kicker" }, kicker),
    el("h3", { class: "tour-title", id, tabindex: "-1" }, title),
    text.map((line) => el("p", { class: "tour-lead" }, line))), name);
  return el("section", { class: `tour reveal${i % 2 ? " tour--flip" : ""}`, "data-tint": tint, "aria-labelledby": id },
    words, figure(sample), endRule());
}

// ------------------------------------------------------------ the samples (drawn, not pressable)

function sheet(label, ...content) {
  return el("div", { class: "sample-sheet" }, el("p", { class: "sample-label" }, label), content);
}

function note(iconName, text) {
  return el("p", { class: "sample-note" }, icon(iconName), el("span", {}, text));
}

function complaintSample() {
  return sheet("आपकी शिकायत",
    el("p", {}, COMPLAINT),
    note("next", `ऐप ने ${DEMANDS.length} माँगें पहचानीं`),
    el("ol", { class: "sample-list" }, DEMANDS.map((text, i) =>
      el("li", {}, el("span", { class: "list-num" }, String(i + 1)), el("span", {}, text)))));
}

function reportSample() {
  return sheet("विभाग की रिपोर्ट",
    el("p", { class: "quote-text" }, REPORT),
    note("camera", "या रिपोर्ट की फोटो"));
}

function quoteSample() {
  const promised = LABELS["Promised later"];
  return sheet(`माँग 2: ${DEMANDS[1]}`,
    el("p", {}, chip({ text: promised.hi, tone: promised.tone, icon: promised.icon })),
    el("div", { class: "quote" },
      el("p", { class: "quote-label" }, icon("page"), el("span", {}, "रिपोर्ट में लिखा है:")),
      el("p", { class: "quote-text" }, `“${QUOTE}”`)),
    note("check", "ऐप ने जाँचा: यह वाक्य रिपोर्ट में है"));
}

// The three answers as flat rows (not buttons), with "नहीं हुआ" picked: the sample never shows a
// green "समाधान हुआ", which belongs to a real हाँ only.
function answerSample() {
  return sheet(QUESTIONS.action,
    el("ul", { class: "sample-answers" }, ANSWERS.action.map((a) => {
      const picked = a.value === "no";
      return el("li", { class: `sample-answer sample-answer--${a.value}${picked ? " is-picked" : ""}` },
        icon(a.icon), el("span", {}, a.hi), picked ? el("span", { class: "sample-picked" }, "आपका जवाब") : null);
    })));
}

function feedbackSample() {
  return sheet("फ़ीडबैक का पाठ",
    el("p", {}, FEEDBACK),
    note("copy", "कॉपी करें, फिर पोर्टल पर खुद डालें"));
}

// The dock and a chosen block, as on every screen. The last line names the voice the server has.
function listenSample() {
  const voice = note("speaker", "फोन या कंप्यूटर की अपनी हिंदी आवाज़");
  piperReady().then((ok) => {
    if (ok) voice.lastChild.textContent = "साफ़, सहज हिंदी आवाज़ (Piper), ऐप के अपने सर्वर पर";
  });
  return el("div", { class: "sample-sheet" },
    el("div", { class: "sample-dock" },
      el("span", { class: "sample-key" }, icon("speaker"), el("span", {}, "सुनें")),
      el("span", { class: "sample-status" }, "चुना: रिपोर्ट की बात")),
    el("p", { class: "sample-chosen" }, `“${DEMANDS[0]} करा दी गई है।”`),
    voice);
}
