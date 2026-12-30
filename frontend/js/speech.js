/*
 * Hindi text-to-speech: no key, no cost. Two voices, in this order:
 *   1. Piper (js/piper.js): a smoother neural Hindi voice that runs on the app's own server, when
 *      the team installed it (README, "Hindi voice (Piper, optional)").
 *   2. The browser's own Hindi voice (Web Speech API): when the server has no Piper voice, or a part
 *      could not be made or played. The rest of the block is then read by this voice.
 * Speech never starts by itself: only the सुनें button in the listen dock (js/listen.js) starts it.
 * It stops on every screen change.
 *
 * Privacy: Piper's text goes only to this app's own server. Of the browser's voices, only one that
 * runs ON the phone or computer is used (voice.localService). Some browsers also offer an online
 * voice (desktop Chrome's "Google हिन्दी", Edge's "... Online"), which sends the spoken text (report,
 * notes, the feedback draft) to that company's server. Those are not used unless the team turns
 * ALLOW_NETWORK_VOICE on (docs/DECISIONS.md).
 *
 * The text helpers at the top are pure (tests/frontend/ checks them with Node).
 */
import { toast } from "./dom.js";
import { canPlayAudio, piperMaybe, piperReady, playParts, preparePiper, stopPiper, unlock } from "./piper.js";

// ------------------------------------------------------------ text -> short utterances (pure)

// About 8-10 seconds at rate 0.9: well under Chrome's ~15 second cut-off for one utterance.
export const SPEECH_MAX_WORDS = 20;

function wordCount(text) {
  return text.split(/\s+/).filter(Boolean).length;
}

// Split on the danda (।), "!", "?" and line breaks, not on "." (dates like 12.03.2026 have dots).
export function sentences(text) {
  return (String(text).match(/[^।!?\n]+[।!?]*/g) || []).map((s) => s.trim()).filter(Boolean);
}

// A "/" between two Hindi letters is read as "या" (some voices say "slash" in "महोदय/महोदया").
// A slash next to anything else stays, so dates (5/3/2027) and letter numbers are read as written.
// Around the slash: spaces on the same line only (also U+00A0 from PDF text), never a line break.
const HINDI_SLASH = /([\u0900-\u0963\u0971-\u097F])[^\S\n\r\v\f\u2028\u2029]*\/[^\S\n\r\v\f\u2028\u2029]*(?=[\u0900-\u0963\u0971-\u097F])/g;
// "और/या" already contains "या": read it as "और या", not "और या या".
const AUR_YA = /और[^\S\n\r\v\f\u2028\u2029]*\/[^\S\n\r\v\f\u2028\u2029]*या(?![\u0900-\u0963\u0971-\u097F])/g;

export function readSlashes(text) {
  return String(text).replace(AUR_YA, "और या").replace(HINDI_SLASH, "$1 या ");
}

// A long sentence is cut at its commas and quote marks, where a listener expects a pause; the
// pieces are packed back up to the word limit.
function splitLong(sentence) {
  if (wordCount(sentence) <= SPEECH_MAX_WORDS) return [sentence];
  const pieces = (sentence.match(/[^,'"‘’“”]+[,'"‘’“”]*/g) || []).flatMap(cutWords);
  const out = [];
  for (const piece of pieces.map((p) => p.trim()).filter(Boolean)) {
    const last = out.length - 1;
    if (last >= 0 && wordCount(out[last]) + wordCount(piece) <= SPEECH_MAX_WORDS) out[last] += " " + piece;
    else out.push(piece);
  }
  return out;
}

// Last resort for a stretch with no comma or quote mark: nearly equal parts of at most
// SPEECH_MAX_WORDS words each. Words keep their order.
function cutWords(piece) {
  const words = piece.split(/\s+/).filter(Boolean);
  if (words.length <= SPEECH_MAX_WORDS) return [piece];
  const size = Math.ceil(words.length / Math.ceil(words.length / SPEECH_MAX_WORDS));
  const out = [];
  for (let i = 0; i < words.length; i += size) out.push(words.slice(i, i + size).join(" "));
  return out;
}

// Text (a string or a list of strings) -> the list of short utterances that speak() queues.
export function speechParts(texts) {
  return [].concat(texts).filter(Boolean).map(readSlashes).flatMap(sentences).flatMap(splitLong);
}

// ------------------------------------------------------------ the browser's voice

// false: never use an online voice (see the top of this file). A team decision, not a bug fix.
export const ALLOW_NETWORK_VOICE = false;
const NO_VOICE = "इस फोन या कंप्यूटर में हिंदी आवाज़ नहीं मिली। स्क्रीन पर पढ़ें या किसी से पढ़वाएं।";

// The Hindi voice to use from a voice list, or null (pure). Voice names differ between browsers;
// the language code ("hi-IN" or "hi_IN") is what matters. A voice on the device always wins.
export function chooseHindiVoice(voices, allowNetwork = ALLOW_NETWORK_VOICE) {
  const hindi = voices.filter((v) => /^hi(-|$)/.test((v.lang || "").toLowerCase().replace("_", "-")));
  return hindi.find((v) => v.localService === true) || (allowNetwork ? hindi[0] : null) || null;
}

// The browser's own speech (Web Speech API). The page can speak when it has that OR can play the
// Piper voice's clips in an <audio> element (every current browser can).
const hasSynth = typeof window !== "undefined"
  && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
export const canSpeak = hasSynth || canPlayAudio;
let hindiVoice = null;
let run = 0; // goes up on every start and stop: an "end" event from an older run is ignored
let ending = null; // what to call when the speech now playing is over

function pickHindiVoice() {
  try {
    hindiVoice = chooseHindiVoice(window.speechSynthesis.getVoices());
  } catch (err) {
    hindiVoice = null;
  }
}

if (hasSynth) {
  pickHindiVoice();
  // Chrome loads its voice list a moment after the page; this event says the list is ready.
  // Safari 15 and older have no addEventListener here: a failure must never stop the app loading.
  try {
    const synth = window.speechSynthesis;
    if (typeof synth.addEventListener === "function") synth.addEventListener("voiceschanged", pickHindiVoice);
    else synth.onvoiceschanged = pickHindiVoice;
  } catch (err) { /* speak() picks the voice again on every press */ }
}
// Ask the server now whether it has the Piper voice, so the first press of सुनें does not wait.
if (canPlayAudio) piperReady();

// The speech of run myRun is over: call its onEnd once (an older run's late event is ignored).
function finish(myRun) {
  if (myRun !== run) return;
  const done = ending;
  ending = null;
  if (done) done();
}

// Speak the texts. onEnd runs once when this speech is over for any reason: spoken to the end,
// stopped (stop(), a new speak(), a screen change) or failed, so the dock can go back to "सुनें".
// Returns false when nothing was started because there is no usable Hindi voice. While the server
// may have Piper this is known only later: then true is returned and the speech simply ends.
export function speak(texts, onEnd) {
  if (!canSpeak) return false;
  stop(); // never two voices at once
  const myRun = run;
  const parts = speechParts(texts);
  if (!parts.length) {
    // Nothing to say: finish on the next tick, after the caller has marked its button as speaking.
    ending = onEnd || null;
    setTimeout(() => finish(myRun), 0);
    return true;
  }
  if (!(canPlayAudio && piperMaybe())) {
    if (!speakWithBrowser(parts, myRun)) return false;
    ending = onEnd || null;
    return true;
  }
  ending = onEnd || null;
  unlock(); // still inside the tap: lets an iPhone play the clips that come later (piper.js)
  piperReady().then((ok) => {
    if (myRun !== run) return; // stopped or replaced while the server was asked
    if (ok) playParts(parts, () => finish(myRun), (i) => fallBack(parts.slice(i), myRun));
    else fallBack(parts, myRun);
  });
  return true;
}

// Let the server make these texts' Piper audio before they are asked for (js/listen.js sends the
// screen's blocks when it opens). Only the Piper voice needs this: the browser's voice is instant.
export function prepare(texts) {
  if (canPlayAudio && piperMaybe()) preparePiper(speechParts(texts));
}

// The rest of a speech in the browser's voice (Piper is missing, or part i failed). Without a
// browser voice the speech ends here; the toast says why.
function fallBack(parts, myRun) {
  if (myRun !== run) return;
  if (!speakWithBrowser(parts, myRun)) finish(myRun);
}

// Queues the parts in the browser's Hindi voice; the last one ends run myRun. false (and the
// toast) when there is no usable Hindi voice.
function speakWithBrowser(parts, myRun) {
  if (!hasSynth) {
    toast(NO_VOICE);
    return false;
  }
  const synth = window.speechSynthesis;
  if (!hindiVoice) pickHindiVoice();
  // A loaded voice list without a usable Hindi voice: say so on EVERY press and do not read Hindi
  // with an English voice. An empty list means the voices are not known (some Android builds never
  // list them): then the phone's own speech engine is asked for Hindi by language code.
  if (!hindiVoice && synth.getVoices().length) {
    toast(NO_VOICE);
    return false;
  }
  parts.forEach((part, i) => {
    const utterance = new SpeechSynthesisUtterance(part);
    utterance.lang = "hi-IN";
    if (hindiVoice) utterance.voice = hindiVoice;
    utterance.rate = 0.9; // a little slower than normal, easier to follow
    if (i === parts.length - 1) {
      utterance.addEventListener("end", () => finish(myRun));
      utterance.addEventListener("error", () => finish(myRun));
    }
    synth.speak(utterance);
  });
  return true;
}

// Stop speaking (also on every screen change), in either voice. The stopped speech's onEnd still runs.
export function stop() {
  run += 1;
  if (hasSynth) window.speechSynthesis.cancel();
  stopPiper();
  const done = ending;
  ending = null;
  if (done) done();
}
