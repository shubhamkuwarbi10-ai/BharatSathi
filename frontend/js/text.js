/*
 * Fixed Hindi text that more than one screen uses. Text used by one screen only stays in that
 * screen's file, so each screen can be read on its own.
 *
 * The English keys ("Addressed", "yes", ...) are what the API sends. They are never shown or spoken.
 * Every sentence here is shown on screen AND spoken by the listen button, so it must be plain Hindi.
 */

// The 5 steps. Home, the step bar, the case cards ("कदम 3 पर रुके") and the wait state all use
// these exact words, so the citizen learns one model of the job.
export const STEPS = ["शिकायत", "रिपोर्ट", "माँगें", "नतीजा", "फ़ीडबैक"];

// The trust line itself is in index.html (trust fold and footer); in Claude mode the text DOES go to an AI service:
export const AI_LINE = "जाँच के लिए पाठ AI सेवा (Claude) को जाता है।";
export const DEMO_BADGE = "काल्पनिक उदाहरण";

// tone = colour family (CSS .chip--<tone>), icon = js/icons.js name. Colour is never the only
// signal: every chip also has an icon and words. Names say who decided: "साफ़ जवाब नहीं" (not
// "टाला गया", which also means "postponed"); "ऐप पक्का नहीं कर पाया" (the APP could not check).
export const LABELS = {
  "Addressed": { hi: "समाधान हुआ", tone: "green", icon: "check" },
  "Unverified": { hi: "पुष्टि बाकी", tone: "amber", icon: "question" },
  "Promised later": { hi: "बाद में करने का वादा", tone: "blue", icon: "clock" },
  "Deflected": { hi: "साफ़ जवाब नहीं", tone: "red", icon: "deflect" },
  "Disputed": { hi: "आपके अनुसार नहीं हुआ", tone: "darkred", icon: "cross" },
  "Evidence not found": { hi: "ऐप पक्का नहीं कर पाया", tone: "grey", icon: "alert" },
};
// "नहीं हुआ" is the action word. An information demand was answered "नहीं मिली".
export const DISPUTED_INFO_HI = "आपके अनुसार जानकारी नहीं मिली";
// Before the citizen's हाँ an Addressed demand names the REPORT as its source, in a neutral chip:
// the app never says "समाधान हुआ" on the report's word alone (the same gate as the case status).
export const ADDRESSED_UNCONFIRMED_HI = { action: "रिपोर्ट के अनुसार हुआ", information: "रिपोर्ट में जवाब मिला" };

// The case status from the server (rules.case_status). tone/icon as for LABELS; filled = the
// citizen decided it (their नहीं, or their हाँ on every demand).
export const STATUS = {
  pending: { hi: "रिपोर्ट का इंतज़ार", tone: "grey", icon: "clock", filled: false },
  disposed: { hi: "जवाब मिला", tone: "neutral", icon: "page", filled: false },
  // Neutral words on purpose: the citizen's "no" can be about work or about information.
  disputed: { hi: "आपने कहा: समाधान नहीं हुआ", tone: "darkred", icon: "cross", filled: true },
  resolved: { hi: "समाधान हुआ", tone: "green", icon: "check", filled: true },
};

// Answer buttons follow the demand type: "हाँ हुआ" is the wrong question for an information demand.
// Both send yes / no / unknown. These words are also in backend/prompts.py: keep them the same.
export const ANSWERS = {
  action: [
    { value: "yes", hi: "हाँ हुआ", icon: "check" },
    { value: "no", hi: "नहीं हुआ", icon: "cross" },
    { value: "unknown", hi: "पता नहीं", icon: "question" },
  ],
  information: [
    { value: "yes", hi: "हाँ, मिली", icon: "check" },
    { value: "no", hi: "नहीं मिली", icon: "cross" },
    { value: "unknown", hi: "पता नहीं", icon: "question" },
  ],
};
export const QUESTIONS = { action: "क्या असल में काम हुआ?", information: "क्या आपको सही और पूरी जानकारी मिली?" };
// What the citizen must judge themselves when the app could not check the report.
export const ASK_YOU = { action: "काम हुआ या नहीं, यह आप ही बताएं।", information: "जानकारी सही मिली या नहीं, यह आप ही बताएं।" };

// When the code could not find the quote in the report, the model's explanation is unchecked too,
// so it is never shown or spoken: these fixed texts are used instead (screen and speech).
export const NOT_FOUND_TEXT = "रिपोर्ट में इस माँग पर पक्की बात नहीं मिली, इसलिए इस नतीजे पर भरोसा न करें।";
// After हाँ/नहीं the label comes from the citizen, so "do not trust" would be wrong.
export const NOT_FOUND_ANSWERED_TEXT = "रिपोर्ट में इस माँग पर पक्की बात नहीं मिली। यह नतीजा आपके जवाब पर आधारित है।";
// Unclear report (every demand is "not found"): the real reason, never the model's text.
export const UNCLEAR_TEXT = "रिपोर्ट का पाठ साफ़ नहीं है या अधूरा है, इसलिए ऐप इस माँग की जाँच नहीं कर पाया।";
export const UNCLEAR_ANSWERED_TEXT = "रिपोर्ट का पाठ साफ़ नहीं था, इसलिए ऐप इस माँग की जाँच नहीं कर पाया। यह नतीजा आपके जवाब पर आधारित है।";
// Shown (and spoken first) at the TOP of the demand list; its fix is the main button right there.
export const UNCLEAR_WARNING = "रिपोर्ट का पाठ साफ़ नहीं है या अधूरा है, इसलिए यह नतीजा पूरा भरोसेमंद नहीं है।";
// A Deflected demand the report never mentions (evidence_status "not_required", no quote).
export const NOT_MENTIONED_TEXT = "रिपोर्ट में इस माँग का ज़िक्र नहीं है।";

// A case is "समाधान हुआ" only after the citizen's हाँ on every demand. Word for word since Phase 0.
export const ANSWER_NEEDED_TEXT = "हर माँग पर अपना जवाब दें। आपके 'हाँ' के बिना ऐप किसी शिकायत को 'समाधान हुआ' नहीं मानता।";
// The citizen's answers stay in this app: saving an answer tells the department nothing.
export const STAYS_HERE_TEXT = "आपकी बात सिर्फ़ इस ऐप में रहेगी।";
export const SAVED_TEXT = "आपकी बात इस ऐप में सहेज ली गई है। यह विभाग को नहीं भेजी गई।";
export const DRAFT_NOTICE = "यह फ़ीडबैक अपने-आप कहीं नहीं भेजा जाता। इसे पढ़ें, ज़रूरत हो तो बदलें, फिर सरकारी पोर्टल पर खुद डालें।";
// ONE message for every "the draft no longer fits the answers" case (a local change or a 409).
export const STALE_DRAFT_TEXT = "आपने जवाब बदले, इसलिए फ़ीडबैक फिर से बनाएं।";
// A saved answer changed on a demand screen but not saved (Steps 3, 4 and 5 say it the same way).
export function unsavedChangeText(n) {
  return `आपका बदला हुआ जवाब अभी सहेजा नहीं गया। माँग ${n} खोलकर 'बदलाव सहेजें' दबाएं।`;
}
// Steps 4 and 5 stop here until every demand has an answer.
export const NEED_ANSWERS = "पहले हर माँग पर अपना जवाब दें।";
// After the answers changed: Steps 4 and 5 use the same words.
export const MAKE_NEW = "नया फ़ीडबैक बनाएं";
// Under the paste box on Steps 1 and 2.
export const PASTE_HELP = "बॉक्स को उँगली से दबाकर रखें, फिर 'चिपकाएँ' दबाएं।";
// A wait that takes longer than SLOW_MS (js/api.js): the checking screen and the feedback draft.
export const SLOW_TEXT = "थोड़ा और समय लग रहा है…";

// How the check was made, in words a citizen can follow (no "provider", no English mode name).
export const CHECKED_BY = { offline: "कंप्यूटर के तय नियमों से, AI नहीं", anthropic: "AI (Claude) से" };
export const RETRIED_TEXT = "सबूत पक्का करने के लिए दोबारा जाँच की गई।";
