/*
 * Hindi or English for everything the app itself writes (the user's ask of 2027-01-01: a switch on
 * the page, never the browser's language setting). Hindi is the default.
 *
 * The language is fixed for one page load: the switch saves the choice in THIS tab (sessionStorage,
 * never localStorage: CSC centres share computers, see js/store.js) and reloads, so even text made
 * when a module loads (js/text.js) follows it. Unsent work is in sessionStorage too, so the reload
 * loses nothing.
 *
 * What stays as it was written: the case itself (the complaint, the report and its quoted words, the
 * check's explanation, the feedback draft that goes to the office). The app shows it, never rewrites it.
 *
 * In Node (tests/frontend/) there is no window: the language is Hindi unless a test sets one first.
 */
const KEY = "bharatsathi:lang";

function saved() {
  try {
    return window.sessionStorage.getItem(KEY);
  } catch (err) {
    return null;
  }
}

export const LANG = saved() === "en" ? "en" : "hi";
export const isEn = LANG === "en";

// The text in the chosen language: tr("सुनें", "Listen").
export const tr = (hi, en) => (isEn ? en : hi);

// ponytail: without sessionStorage (some private modes) the choice is not kept and the page stays
// Hindi after the reload; a "?lang=en" in the URL would fix that if anyone meets it.
export function switchLang() {
  try {
    window.sessionStorage.setItem(KEY, isEn ? "hi" : "en");
  } catch (err) { /* see above */ }
  window.location.reload();
}

// index.html's own words: each element with data-en gets that text in English. The switch shows the
// OTHER language's name, in that language.
export function applyStatic() {
  document.documentElement.lang = LANG;
  if (isEn) {
    document.querySelectorAll("[data-en]").forEach((node) => { node.textContent = node.dataset.en; });
    document.title = "BharatSathi";
  }
  const key = document.getElementById("nav-lang");
  if (key) {
    key.textContent = isEn ? "हिंदी" : "English";
    key.lang = isEn ? "hi" : "en";
    key.setAttribute("aria-label", isEn ? "हिंदी में देखें (Hindi)" : "View in English (अंग्रेज़ी)");
    key.addEventListener("click", switchLang);
  }
}
