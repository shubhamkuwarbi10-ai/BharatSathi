/*
 * Step 2's bookkeeping for a NEW case (report.js uses it): which case the form checks, and when its
 * unsent texts may be forgotten. The rules: a retry never makes a second copy of the case; a case
 * that already has a report is never checked again from the new-case form; and a check that ends
 * after the citizen started another new case in this tab never touches that other case's texts.
 */
import { api } from "../api.js";
import {
  clearNewCase, clearNewFlow, createdCaseId, getComplaint, getNewCase, markCreated, setNewCase,
} from "../store.js";

// The new case's id: the one an earlier try made for this same complaint, or a new pending case
// (report null: no check, fast). Kept in this tab, so a retry after a timeout never makes a copy.
// The earlier case is looked at first: { done: id } when it already has a report (finished from its
// Home card, or a check that ended after the time limit).
export async function newCaseId(o) {
  const prev = getNewCase();
  if (prev && prev.complaint === o.complaint) {
    let c = null;
    try {
      c = await api(`/api/cases/${prev.id}`);
    } catch (err) {
      if (err.status !== 404) throw err;
      clearNewCase(); // that case is gone: make a new one below
    }
    if (c) return c.report === null ? { id: prev.id, reused: true } : { done: prev.id };
  }
  const c = await api("/api/cases", { method: "POST", body: { complaint: o.complaint, report: null, title: o.title || null } });
  setNewCase(c.id, o.complaint);
  return { id: c.id, reused: false };
}

// The new case exists now: forget its unsent texts, and mark it "created" so the back key skips
// the form. Only while that state is still this case's (see forgetNewFlow).
export function endNewFlow(id) {
  if (forgetNewFlow(id)) markCreated(id);
}

// Returns false (and keeps the texts) when a later new-case flow owns them: another case id, or
// Step 1 now holds a different complaint.
export function forgetNewFlow(id) {
  const prev = getNewCase();
  if (!prev || prev.id !== id) return false;
  if ((getComplaint().text || "").trim() !== prev.complaint) {
    clearNewCase(); // only the id goes: Step 1's text is not this case's any more
    return false;
  }
  clearNewFlow();
  return true;
}

// A new-case form still on screen after its case was made (e.g. a check that finished after the
// citizen went back and forward again): pressing it again must not make a second case.
export function leaveStale() {
  const id = createdCaseId();
  location.replace(id ? `#/case/${id}` : "#/");
}
