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
import { isEn, tr } from "../lang.js";

// Before the steps: what they add up to, in three short sentences (one listening block).
const STATEMENT = tr("पाँच कदम। हर माँग पर देखिए कि रिपोर्ट ने असल में क्या लिखा। और आख़िरी फ़ैसला हमेशा आपका।",
  "Five steps. For each demand, see what the report really wrote. And the final decision is always yours.");

// Synthetic sample words (no real place, person or case), shared by the samples so they tell one story.
const COMPLAINT = tr("गाँव का हैंडपंप तीन महीने से खराब है, उसकी मरम्मत कराई जाए। गली की नाली भी साफ़ कराई जाए।",
  "The village hand pump has been broken for three months; please get it repaired. Please also get the lane drain cleaned.");
const DEMANDS = [tr("हैंडपंप की मरम्मत", "Hand pump repair"), tr("नाली की सफ़ाई", "Drain cleaning")];
const REPORT = tr("स्थलीय निरीक्षण कराया गया। हैंडपंप की मरम्मत करा दी गई है। नाली की सफ़ाई अगले माह कराई जाएगी।",
  "A site inspection was done. The hand pump has been repaired. The drain will be cleaned next month.");
const QUOTE = tr("नाली की सफ़ाई अगले माह कराई जाएगी।", "The drain will be cleaned next month.");
// Hindi in English mode too: the real feedback draft is always Hindi (the section says so).
const FEEDBACK = "महोदय, मेरी शिकायत की माँग 2 (नाली की सफ़ाई) पर अभी काम नहीं हुआ है। कृपया इसे जल्द पूरा कराएं।";

// kicker: the step it belongs to (the same words as the step bar), name: the listening block's name,
// tint: the section's own pale ground (css/home.css; neighbours always differ).
const SECTIONS = [
  {
    kicker: tr("कदम 1 · शिकायत", "Step 1 · Complaint"), name: tr("शिकायत", "Complaint"), title: tr("अपनी शिकायत डालें", "Add your complaint"), sample: complaintSample, tint: "sand",
    text: [tr("जो शिकायत आप पोर्टल या 1076 पर पहले कर चुके हैं, उसका पाठ चिपकाएं।", "Paste the text of the complaint you already made on the portal or on 1076."),
      tr("ऐप उसे अलग-अलग माँगों में बाँट देता है, ताकि हर माँग की जाँच अलग हो।", "The app splits it into separate demands, so each demand is checked on its own.")],
  },
  {
    kicker: tr("कदम 2 · रिपोर्ट", "Step 2 · Report"), name: tr("रिपोर्ट", "Report"), title: tr("विभाग की रिपोर्ट डालें", "Add the department's report"), sample: reportSample, tint: "mist",
    text: [tr("शिकायत पर विभाग ने जो रिपोर्ट भेजी है, उसका पाठ चिपकाएं।", "Paste the text of the report the department sent on your complaint."),
      tr("जहाँ फोटो की सुविधा चालू है, वहाँ रिपोर्ट की फोटो से भी पाठ पढ़ा जा सकता है।", "Where the photo option is on, the text can also be read from a photo of the report.")],
  },
  {
    kicker: tr("कदम 3 · माँगें", "Step 3 · Demands"), name: tr("रिपोर्ट के शब्द", "The report's words"), title: tr("हर माँग पर रिपोर्ट के अपने शब्द", "The report's own words on each demand"), sample: quoteSample, tint: "sage",
    text: [tr("हर माँग के साथ ऐप रिपोर्ट का वही वाक्य दिखाता है, जिस पर उसकी बात टिकी है।", "With each demand, the app shows the exact sentence of the report that its reading rests on."),
      tr("ऐप जाँचता है कि वह वाक्य सच में रिपोर्ट में लिखा है। न मिले, तो साफ़ बताता है।", "The app checks that the sentence is really in the report. If it is not found, the app says so clearly.")],
  },
  {
    kicker: tr("कदम 3 और 4 · आपका जवाब, नतीजा", "Steps 3 and 4 · Your answer, Result"), name: tr("आपका जवाब", "Your answer"), title: tr("आख़िरी फ़ैसला आपका", "The final decision is yours"), sample: answerSample, tint: "apricot",
    text: [tr("हर माँग पर आप बताते हैं: काम हुआ, नहीं हुआ, या पता नहीं।", "On each demand, you say: work done, not done, or don't know."),
      tr("आपके 'हाँ' के बिना ऐप किसी शिकायत को 'समाधान हुआ' नहीं मानता।", "Without your 'Yes', the app never counts a complaint as 'Resolved'.")],
  },
  {
    kicker: tr("कदम 5 · फ़ीडबैक", "Step 5 · Feedback"), name: tr("फ़ीडबैक", "Feedback"), title: tr("हिंदी फ़ीडबैक, कॉपी के लिए तैयार", "Feedback in Hindi, ready to copy"), sample: feedbackSample, tint: "lilac",
    text: [tr("आपके जवाबों से ऐप हिंदी में फ़ीडबैक लिखता है। आप उसे पढ़ें और चाहें तो बदलें।", "From your answers, the app writes feedback in Hindi. Read it, and change it if you want."),
      tr("फिर उसे कॉपी करके सरकारी पोर्टल पर खुद डालें। ऐप इसे पोर्टल पर नहीं भेजता।", "Then copy it and paste it on the government portal yourself. The app does not send it to the portal.")],
  },
  {
    kicker: tr("हर स्क्रीन पर · सुनना", "On every screen · Listening"), name: tr("सुनना", "Listening"), title: tr("जो चाहें, सुनकर समझें", "Listen to anything to understand it"), sample: listenSample, listen: true, tint: "aqua",
    text: [tr("स्क्रीन का कोई भी हिस्सा छुएं, फिर ऊपर 'सुनें' दबाएं।", "Touch any part of the screen, then press 'Listen' at the top."),
      tr("ऐप वही हिस्सा हिंदी में पढ़कर सुनाता है। पढ़ना ज़रूरी नहीं।", "The app reads that part aloud to you. You do not have to read.")],
  },
];

// The statement. Each word is its own span so it can ink in; the spaces stay plain text, so
// copying and reading aloud are unchanged. Words are split only at spaces (never inside a word:
// Devanagari letters join).
export function statement() {
  const words = STATEMENT.split(" ").flatMap((word, i) => [i ? " " : null, el("span", { class: "w" }, word)]);
  // The scroll position is measured on the words themselves, not the padded box around them.
  return el("div", { class: "statement", "data-tint": "dawn" },
    sayable(el("p", { class: "statement-text", "data-scrub": "ink" }, words), tr("पाँच कदम", "Five steps")));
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
    el("span", { class: "sample-tag" }, tr("नमूना", "Sample")), sample());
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
  return sheet(tr("आपकी शिकायत", "Your complaint"),
    el("p", {}, COMPLAINT),
    note("next", tr(`ऐप ने ${DEMANDS.length} माँगें पहचानीं`, `The app found ${DEMANDS.length} demands`)),
    el("ol", { class: "sample-list" }, DEMANDS.map((text, i) =>
      el("li", {}, el("span", { class: "list-num" }, String(i + 1)), el("span", {}, text)))));
}

function reportSample() {
  return sheet(tr("विभाग की रिपोर्ट", "The department's report"),
    el("p", { class: "quote-text" }, REPORT),
    note("camera", tr("या रिपोर्ट की फोटो", "or a photo of the report")));
}

function quoteSample() {
  const promised = LABELS["Promised later"];
  return sheet(tr(`माँग 2: ${DEMANDS[1]}`, `Demand 2: ${DEMANDS[1]}`),
    el("p", {}, chip({ text: promised.hi, tone: promised.tone, icon: promised.icon })),
    el("div", { class: "quote" },
      el("p", { class: "quote-label" }, icon("page"), el("span", {}, tr("रिपोर्ट में लिखा है:", "The report says:"))),
      el("p", { class: "quote-text" }, `“${QUOTE}”`)),
    note("check", tr("ऐप ने जाँचा: यह वाक्य रिपोर्ट में है", "The app checked: this sentence is in the report")));
}

// The three answers as flat rows (not buttons), with "नहीं हुआ" picked: the sample never shows a
// green "समाधान हुआ", which belongs to a real हाँ only.
function answerSample() {
  return sheet(QUESTIONS.action,
    el("ul", { class: "sample-answers" }, ANSWERS.action.map((a) => {
      const picked = a.value === "no";
      return el("li", { class: `sample-answer sample-answer--${a.value}${picked ? " is-picked" : ""}` },
        icon(a.icon), el("span", {}, a.hi), picked ? el("span", { class: "sample-picked" }, tr("आपका जवाब", "Your answer")) : null);
    })));
}

function feedbackSample() {
  return sheet(tr("फ़ीडबैक का पाठ", "Feedback text"),
    el("p", {}, FEEDBACK),
    note("copy", tr("कॉपी करें, फिर पोर्टल पर खुद डालें", "Copy it, then paste it on the portal yourself")));
}

// The dock and a chosen block, as on every screen. The last line names the voice the server has.
function listenSample() {
  const voice = note("speaker", tr("फोन या कंप्यूटर की अपनी हिंदी आवाज़", "Your phone or computer's own voice"));
  piperReady().then((ok) => {
    // English is never read by Piper (js/speech.js), so the device line stays.
    if (ok && !isEn) voice.lastChild.textContent = tr("साफ़, सहज हिंदी आवाज़ (Piper), ऐप के अपने सर्वर पर", "A clear, natural Hindi voice (Piper), on the app's own server");
  });
  return el("div", { class: "sample-sheet" },
    el("div", { class: "sample-dock" },
      el("span", { class: "sample-key" }, icon("speaker"), el("span", {}, tr("सुनें", "Listen"))),
      el("span", { class: "sample-status" }, tr("चुना: रिपोर्ट की बात", "Chosen: what the report says"))),
    el("p", { class: "sample-chosen" }, tr(`“${DEMANDS[0]} करा दी गई है।”`, `“${DEMANDS[0]} has been done.”`)),
    voice);
}
