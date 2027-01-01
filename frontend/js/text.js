/*
 * Fixed Hindi text that more than one screen uses. Text used by one screen only stays in that
 * screen's file, so each screen can be read on its own.
 *
 * The English keys ("Addressed", "yes", ...) are what the API sends. They are never shown or spoken.
 * Every sentence here is shown on screen AND spoken by the listen button, so it must be plain Hindi.
 */
import { tr } from "./lang.js";

// The 5 steps. Home, the step bar, the case cards ("कदम 3 पर रुके") and the wait state all use
// these exact words, so the citizen learns one model of the job.
export const STEPS = tr(["शिकायत", "रिपोर्ट", "माँगें", "नतीजा", "फ़ीडबैक"], ["Complaint", "Report", "Demands", "Result", "Feedback"]);

// In Claude mode the text DOES go to an AI service (Home's card; index.html has the same line for the other screens):
export const AI_LINE = tr("जाँच के लिए पाठ AI सेवा (Claude) को जाता है।", "For the check, the text goes to an AI service (Claude).");
export const DEMO_BADGE = tr("काल्पनिक उदाहरण", "Made-up example");

// tone = colour family (CSS .chip--<tone>), icon = js/icons.js name. Colour is never the only
// signal: every chip also has an icon and words. Names say who decided: "साफ़ जवाब नहीं" (not
// "टाला गया", which also means "postponed"); "ऐप पक्का नहीं कर पाया" (the APP could not check).
export const LABELS = {
  "Addressed": { hi: tr("समाधान हुआ", "Resolved"), tone: "green", icon: "check" },
  "Unverified": { hi: tr("पुष्टि बाकी", "Not yet confirmed"), tone: "amber", icon: "question" },
  "Promised later": { hi: tr("बाद में करने का वादा", "Promised for later"), tone: "blue", icon: "clock" },
  "Deflected": { hi: tr("साफ़ जवाब नहीं", "No clear answer"), tone: "red", icon: "deflect" },
  "Disputed": { hi: tr("आपके अनुसार नहीं हुआ", "Not done, as you say"), tone: "darkred", icon: "cross" },
  "Evidence not found": { hi: tr("ऐप पक्का नहीं कर पाया", "The app could not confirm"), tone: "grey", icon: "alert" },
};
// "नहीं हुआ" is the action word. An information demand was answered "नहीं मिली".
export const DISPUTED_INFO_HI = tr("आपके अनुसार जानकारी नहीं मिली", "Information not received, as you say");
// Before the citizen's हाँ an Addressed demand names the REPORT as its source, in a neutral chip:
// the app never says "समाधान हुआ" on the report's word alone (the same gate as the case status).
export const ADDRESSED_UNCONFIRMED_HI = { action: tr("रिपोर्ट के अनुसार हुआ", "Done, according to the report"), information: tr("रिपोर्ट में जवाब मिला", "Answered in the report") };

// The case status from the server (rules.case_status). tone/icon as for LABELS; filled = the
// citizen decided it (their नहीं, or their हाँ on every demand).
export const STATUS = {
  pending: { hi: tr("रिपोर्ट का इंतज़ार", "Waiting for the report"), tone: "grey", icon: "clock", filled: false },
  disposed: { hi: tr("जवाब मिला", "Reply received"), tone: "neutral", icon: "page", filled: false },
  // Neutral words on purpose: the citizen's "no" can be about work or about information.
  disputed: { hi: tr("आपने कहा: समाधान नहीं हुआ", "You said: not resolved"), tone: "darkred", icon: "cross", filled: true },
  resolved: { hi: tr("समाधान हुआ", "Resolved"), tone: "green", icon: "check", filled: true },
};

// Answer buttons follow the demand type: "हाँ हुआ" is the wrong question for an information demand.
// Both send yes / no / unknown. These words are also in backend/prompts.py: keep them the same.
export const ANSWERS = {
  action: [
    { value: "yes", hi: tr("हाँ हुआ", "Yes, done"), icon: "check" },
    { value: "no", hi: tr("नहीं हुआ", "Not done"), icon: "cross" },
    { value: "unknown", hi: tr("पता नहीं", "Don't know"), icon: "question" },
  ],
  information: [
    { value: "yes", hi: tr("हाँ, मिली", "Yes, received"), icon: "check" },
    { value: "no", hi: tr("नहीं मिली", "Not received"), icon: "cross" },
    { value: "unknown", hi: tr("पता नहीं", "Don't know"), icon: "question" },
  ],
};
export const QUESTIONS = { action: tr("क्या असल में काम हुआ?", "Was the work really done?"), information: tr("क्या आपको सही और पूरी जानकारी मिली?", "Did you get correct and complete information?") };
// What the citizen must judge themselves when the app could not check the report.
export const ASK_YOU = { action: tr("काम हुआ या नहीं, यह आप ही बताएं।", "Only you can say whether the work was done."), information: tr("जानकारी सही मिली या नहीं, यह आप ही बताएं।", "Only you can say whether the information you got is correct.") };

// When the code could not find the quote in the report, the model's explanation is unchecked too,
// so it is never shown or spoken: these fixed texts are used instead (screen and speech).
export const NOT_FOUND_TEXT = tr("रिपोर्ट में इस माँग पर पक्की बात नहीं मिली, इसलिए इस नतीजे पर भरोसा न करें।", "The report says nothing definite about this demand, so do not trust this result.");
// After हाँ/नहीं the label comes from the citizen, so "do not trust" would be wrong.
export const NOT_FOUND_ANSWERED_TEXT = tr("रिपोर्ट में इस माँग पर पक्की बात नहीं मिली। यह नतीजा आपके जवाब पर आधारित है।", "The report says nothing definite about this demand. This result is based on your answer.");
// Unclear report (every demand is "not found"): the real reason, never the model's text.
export const UNCLEAR_TEXT = tr("रिपोर्ट का पाठ साफ़ नहीं है या अधूरा है, इसलिए ऐप इस माँग की जाँच नहीं कर पाया।", "The report text is unclear or incomplete, so the app could not check this demand.");
export const UNCLEAR_ANSWERED_TEXT = tr("रिपोर्ट का पाठ साफ़ नहीं था, इसलिए ऐप इस माँग की जाँच नहीं कर पाया। यह नतीजा आपके जवाब पर आधारित है।", "The report text was unclear, so the app could not check this demand. This result is based on your answer.");
// Shown (and spoken first) at the TOP of the demand list; its fix is the main button right there.
export const UNCLEAR_WARNING = tr("रिपोर्ट का पाठ साफ़ नहीं है या अधूरा है, इसलिए यह नतीजा पूरा भरोसेमंद नहीं है।", "The report text is unclear or incomplete, so this result is not fully reliable.");
// A Deflected demand the report never mentions (evidence_status "not_required", no quote).
export const NOT_MENTIONED_TEXT = tr("रिपोर्ट में इस माँग का ज़िक्र नहीं है।", "The report does not mention this demand.");

// A case is "समाधान हुआ" only after the citizen's हाँ on every demand. Word for word since Phase 0.
export const ANSWER_NEEDED_TEXT = tr("हर माँग पर अपना जवाब दें। आपके 'हाँ' के बिना ऐप किसी शिकायत को 'समाधान हुआ' नहीं मानता।", "Give your answer on every demand. Without your 'Yes', the app never counts a complaint as 'Resolved'.");
// The citizen's answers stay in this app: saving an answer tells the department nothing.
export const STAYS_HERE_TEXT = tr("आपकी बात सिर्फ़ इस ऐप में रहेगी।", "What you say stays only in this app.");
export const SAVED_TEXT = tr("आपकी बात इस ऐप में सहेज ली गई है। यह विभाग को नहीं भेजी गई।", "What you said is saved in this app. It was not sent to the department.");
export const DRAFT_NOTICE = tr("यह फ़ीडबैक अपने-आप कहीं नहीं भेजा जाता। इसे पढ़ें, ज़रूरत हो तो बदलें, फिर सरकारी पोर्टल पर खुद डालें।", "This feedback is never sent anywhere by itself. Read it, change it if needed, then post it yourself on the government portal.");
// ONE message for every "the draft no longer fits the answers" case (a local change or a 409).
export const STALE_DRAFT_TEXT = tr("आपने जवाब बदले, इसलिए फ़ीडबैक फिर से बनाएं।", "You changed your answers, so make the feedback again.");
// A saved answer changed on a demand screen but not saved (Steps 3, 4 and 5 say it the same way).
export function unsavedChangeText(n) {
  return tr(`आपका बदला हुआ जवाब अभी सहेजा नहीं गया। माँग ${n} खोलकर 'बदलाव सहेजें' दबाएं।`, `Your changed answer is not saved yet. Open demand ${n} and press 'Save changes'.`);
}
// Steps 4 and 5 stop here until every demand has an answer.
export const NEED_ANSWERS = tr("पहले हर माँग पर अपना जवाब दें।", "First give your answer on every demand.");
// After the answers changed: Steps 4 and 5 use the same words.
export const MAKE_NEW = tr("नया फ़ीडबैक बनाएं", "Make new feedback");
// Under the paste box on Steps 1 and 2.
export const PASTE_HELP = tr("बॉक्स को उँगली से दबाकर रखें, फिर 'चिपकाएँ' दबाएं।", "Press and hold the box with your finger, then press 'Paste'.");
// A wait that takes longer than SLOW_MS (js/api.js): the checking screen and the feedback draft.
export const SLOW_TEXT = tr("थोड़ा और समय लग रहा है…", "This is taking a little longer…");

// How the check was made, in words a citizen can follow (no "provider", no English mode name).
export const CHECKED_BY = { offline: tr("कंप्यूटर के तय नियमों से, AI नहीं", "By the computer's fixed rules, not AI"), anthropic: tr("AI (Claude) से", "By AI (Claude)") };
export const RETRIED_TEXT = tr("सबूत पक्का करने के लिए दोबारा जाँच की गई।", "The check was run again to confirm the evidence.");
