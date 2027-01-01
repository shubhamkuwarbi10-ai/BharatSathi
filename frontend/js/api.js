/*
 * Every server call goes through api(): JSON in and out, a time limit, and a readable Hindi error.
 * All paths start with /api on the server that served this page. Nothing goes to any other site,
 * and nothing is ever submitted to a government portal.
 */
import { isEn, tr } from "./lang.js";

// Time limits (ms). The check and the feedback draft can call an AI model twice, which can take a
// minute on a slow line; a phone with no answer after this long gets a message and a retry button.
export const TIMEOUT = {
  normal: 20000, // reading or saving
  check: 150000, // POST /api/cases/{id}/report: split + label (+ one retry)
  ocr: 90000, // POST /api/ocr: reading a photo
  feedback: 120000, // POST /api/cases/{id}/feedback: drafting the feedback
  speech: 30000, // POST /api/tts: one part (at most 20 words) in the Piper voice
};

// After this long a wait screen adds "थोड़ा और समय लग रहा है…".
export const SLOW_MS = 20000;

const OFFLINE_MSG = tr("सर्वर से संपर्क नहीं हो सका। इंटरनेट जाँचें और थोड़ी देर बाद दोबारा कोशिश करें।", "Could not reach the server. Check the internet and try again after a while.");
// In English the server answers its error messages in English too.
const LANG_HEADER = isEn ? { "X-Lang": "en" } : {};
const TIMEOUT_MSG = tr("जवाब आने में बहुत देर हुई। इंटरनेट जाँचें और फिर कोशिश करें।", "The reply took too long. Check the internet and try again.");

// api("/api/cases", { method: "POST", body: {...}, timeout: TIMEOUT.check })
// Throws an Error whose message is Hindi; err.status is the HTTP status (0 = no answer),
// err.timeout is true when the time limit ran out.
export async function api(path, options = {}) {
  const init = { method: options.method || "GET", headers: { Accept: "application/json", ...LANG_HEADER } };
  if (options.body instanceof FormData) {
    init.body = options.body; // the browser sets the multipart Content-Type itself
  } else if (options.body !== undefined) {
    init.body = JSON.stringify(options.body);
    init.headers["Content-Type"] = "application/json";
  }
  const controller = new AbortController();
  init.signal = controller.signal;
  const timer = setTimeout(() => controller.abort(), options.timeout || TIMEOUT.normal);
  let response;
  try {
    response = await fetch(path, init);
  } catch (err) {
    throw failure(controller.signal.aborted ? TIMEOUT_MSG : OFFLINE_MSG, 0, controller.signal.aborted);
  } finally {
    clearTimeout(timer);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw failure(errorText(data, response.status), response.status, false);
  // Every /api answer is JSON. A 200 that is not (e.g. a Wi-Fi login page in between) is a failed
  // request, not an empty result that a screen would then trip over.
  if (data === null) throw failure(OFFLINE_MSG, response.status, false);
  return data;
}

// POST JSON and get audio back (the Piper voice, POST /api/tts): a Blob, or an Error as api() throws.
// signal: an AbortSignal from the caller, so "रोकें" also cancels a part still being made.
export async function apiAudio(path, body, { signal, timeout = TIMEOUT.speech } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  const abort = () => controller.abort();
  if (signal) signal.addEventListener("abort", abort, { once: true });
  try {
    const response = await fetch(path, {
      method: "POST", body: JSON.stringify(body), signal: controller.signal,
      headers: { Accept: "audio/wav", "Content-Type": "application/json", ...LANG_HEADER },
    });
    if (!response.ok) throw failure(errorText(await response.json().catch(() => null), response.status), response.status, false);
    // A 200 that is not audio (a Wi-Fi login page in between) is a failure, not a clip that cannot play.
    if (!(response.headers.get("Content-Type") || "").startsWith("audio/")) throw failure(OFFLINE_MSG, response.status, false);
    return await response.blob();
  } catch (err) {
    if (err.status !== undefined) throw err;
    throw failure(controller.signal.aborted ? TIMEOUT_MSG : OFFLINE_MSG, 0, controller.signal.aborted);
  } finally {
    clearTimeout(timer);
    if (signal) signal.removeEventListener("abort", abort);
  }
}

function failure(message, status, timeout) {
  const error = new Error(message);
  error.status = status;
  error.timeout = timeout;
  return error;
}

// The backend sends errors as {"detail": "<Hindi message>"}; that message is shown as it is.
function errorText(data, status) {
  const detail = data && data.detail;
  if (typeof detail === "string" && detail) return detail;
  return tr(`कुछ गड़बड़ हो गई (त्रुटि ${status})। दोबारा कोशिश करें।`, `Something went wrong (error ${status}). Please try again.`);
}

// GET /api/health: { provider, model, ocr }, or null if the server did not answer. A good answer is
// kept for the page load; a failed one is NOT, so the next screen asks again (the AI notices depend
// on it and must not stay hidden after one network blip).
let health = null;
export function getHealth() {
  if (!health) health = api("/api/health").catch(() => { health = null; return null; });
  return health;
}
