/*
 * Work in progress kept in THIS browser tab (sessionStorage), so nothing typed or chosen is lost
 * when the citizen goes back, reloads, or the phone switches apps. It is gone when the tab closes.
 * Never localStorage: CSC centres share computers, and the next person must not see this text.
 * Saved cases live on the server; this file only holds what is not sent yet.
 */

const PREFIX = "bharatsathi:";

// sessionStorage can be missing or full (private mode, old phones): then the app still works,
// it just cannot keep unsent work across a reload.
function read(key) {
  try {
    const raw = window.sessionStorage.getItem(PREFIX + key);
    return raw ? JSON.parse(raw) : null;
  } catch (err) {
    return null;
  }
}

function write(key, value) {
  try {
    window.sessionStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch (err) { /* not kept; see above */ }
}

function remove(key) {
  try {
    window.sessionStorage.removeItem(PREFIX + key);
  } catch (err) { /* nothing to do */ }
}

// ---- Step 1: the complaint text and its optional short name, before any case exists.
export function getComplaint() {
  return read("complaint") || { text: "", title: "" };
}
export function setComplaint(text, title) {
  write("complaint", { text, title });
}

// ---- Step 2: the report text being typed. scope = "new" (new case) or a case id.
export function getReport(scope) {
  return read(`report:${scope}`) || "";
}
export function setReport(scope, text) {
  write(`report:${scope}`, text);
}
export function clearReport(scope) {
  remove(`report:${scope}`);
}

// ---- Step 2, new case: the case made by the first POST /api/cases, so a retry after a timeout
// reuses it and never makes a second copy. It belongs to the complaint text it was made from.
export function getNewCase() {
  return read("newCase"); // { id, complaint } or null
}
export function setNewCase(id, complaint) {
  write("newCase", { id, complaint });
}
export function clearNewCase() {
  remove("newCase"); // e.g. the server no longer has that case (404): the next try makes a new one
}

// The whole "new case" form is done: forget its texts and its case id.
export function clearNewFlow() {
  remove("complaint");
  remove("report:new");
  remove("newCase");
}

// ---- After a case was made: #/new and #/new/report send the citizen Home, so the phone's back key
// never reopens the old form or runs the check again. Home's start button clears it.
// The case id is kept too, so a new-case form still open in this tab can go to that case instead
// of making a second one (report.js).
export function markCreated(caseId) {
  write("created", { id: caseId });
}
export function wasCreated() {
  return read("created") !== null;
}
export function createdCaseId() {
  const value = read("created");
  return value && typeof value === "object" ? value.id : null;
}
export function clearCreated() {
  remove("created");
}

// ---- Step 3: answers chosen but not saved on the server yet, per case:
// { "<demand id>": { answer: "yes" | "no" | "unknown" | null, note: "..." } }.
// Keyed by demand id, so answers for an old report (whose demands are gone) are never used.
export function getAnswers(caseId) {
  return read(`answers:${caseId}`) || {};
}
export function setAnswer(caseId, demandId, answer, note) {
  const all = getAnswers(caseId);
  all[demandId] = { answer: answer || null, note: note || "" };
  write(`answers:${caseId}`, all);
}
export function clearAnswers(caseId) {
  remove(`answers:${caseId}`);
}
// One demand's entry only (an edit saved on Step 4 must not drop another demand's pending change).
export function clearAnswer(caseId, demandId) {
  const all = getAnswers(caseId);
  delete all[demandId];
  if (Object.keys(all).length) write(`answers:${caseId}`, all);
  else clearAnswers(caseId);
}

// ---- Step 5: the citizen's own changes to the feedback draft. base = the server draft they
// started from: when the server makes a new draft, the old changes no longer fit and are dropped.
export function getFeedbackEdit(caseId, base) {
  const saved = read(`feedback:${caseId}`);
  return saved && saved.base === base ? saved.text : null;
}
export function setFeedbackEdit(caseId, base, text) {
  write(`feedback:${caseId}`, { base, text });
}
export function clearFeedbackEdit(caseId) {
  remove(`feedback:${caseId}`);
}

// ---- Step 4 "बदलें" -> the edit screen: after "बदलाव सहेजें" the edit screen goes BACK to the
// result entry instead of adding a second one (one back press must always do something).
export function setEditReturn(hash) {
  write("editReturn", hash);
}
export function takeEditReturn(hash) {
  const match = read("editReturn") === hash;
  remove("editReturn");
  return match;
}
export function clearEditReturn() {
  remove("editReturn");
}

// ---- A feedback draft that was deleted because the answers changed: Steps 4 and 5 show the one
// stale message ("आपने जवाब बदले...") once.
export function markDraftStale(caseId) {
  write(`stale:${caseId}`, true);
}
export function isDraftStale(caseId) {
  return read(`stale:${caseId}`) === true;
}
export function clearDraftStale(caseId) {
  remove(`stale:${caseId}`);
}

// ---- Home: "मामला सहेज लिया" once, right after Step 2's "मामला सहेजें", for this case id.
export function setSavedNotice(caseId) {
  write("savedNotice", caseId);
}
export function takeSavedNotice() {
  const id = read("savedNotice");
  remove("savedNotice");
  return id;
}
