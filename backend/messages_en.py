"""English for the fixed messages the API shows the citizen, used only when a request has `X-Lang: en`.

The page's हिंदी / English switch sends that header (never the browser's language setting). The table is
keyed by the Hindi constants themselves, so a reworded Hindi message drops out of it instead of showing
stale English; tests/test_messages_en.py fails if a Hindi message has no entry. The check's own
fixed sentences are in case_table() below; what the citizen, the office or the AI wrote is never translated.
English style: as plain as the Hindi, a step the citizen can take, no sizes, file types or setting names.
"""
from functools import lru_cache

from starlette.requests import Request


def wants_english(request: Request) -> bool:
    return request.headers.get("x-lang", "").strip().lower() == "en"


def table() -> dict[str, str]:
    """Hindi message -> English. Built on each call (only for English errors), so a changed limit is seen."""
    from . import checker, config, main, tts  # imported here: main imports this module
    from .providers import anthropic_llm, base

    en = {
        # main.py
        main.INVALID_INPUT_MSG: "Something was sent wrongly. Open the page again and try again.",
        main.ANSWERS_CHANGED_MSG: "Your answers have changed. Make the feedback again.",
        main.PHOTO_TYPE_MSG: "This photo did not open. Choose a photo of the paper from your gallery.",
        main.PHOTO_TOO_LARGE_MSG: "This photo is too big. Choose another photo.",
        main.PHOTO_SIZE_UNKNOWN_MSG: "The photo did not arrive properly. Choose the photo again.",
        main.BROKEN_TEXT_MSG: "Some letters of the text did not arrive properly. Type or paste the text again, then try again.",
        main.SAVE_AGAIN_MSG: "Your answers could not be saved just now. Try again.",
        main.NOT_FOUND_MSG: "This complaint was not found.",
        main.OTHER_DEMANDS_MSG: "One or more demands are not from this complaint. Open the page again.",
        main.EMPTY_COMPLAINT_MSG: "The complaint is empty. Please type or paste your complaint.",
        main.EMPTY_REPORT_MSG: "The report is empty. Please paste the office's report.",
        main.EMPTY_PHOTO_MSG: "The photo is empty. Take the photo again.",
        main.REPORT_FIRST_MSG: "First add the office's report, then make the feedback.",
        # providers and checker
        base.OCR_NEEDS_KEY_HI: "Reading text from a photo is not on right now (it needs the AI service). For now, type or paste the report.",
        base.SERVICE_OFF_HI: "The AI service is not on right now. Try again after a while.",
        anthropic_llm.RATE_MSG: "The AI service is busy right now. Try again after a minute.",
        anthropic_llm.TIMEOUT_MSG: "The AI service did not answer in time. Try again.",
        anthropic_llm.CONNECT_MSG: "Could not reach the AI service. Try again after a while.",
        anthropic_llm.STATUS_MSG: "The AI service has a problem right now. Try again after a while.",
        anthropic_llm.REFUSAL_MSG: "The AI did not do this request. Check your text and try again.",
        anthropic_llm.CUT_MSG: "The AI's answer was cut off. Make the text shorter and try again.",
        anthropic_llm.FORMAT_MSG: "The AI's answer did not come properly. Try again.",
        anthropic_llm.IMAGE_MSG: "This kind of photo cannot be read. Choose a photo of the paper from your gallery.",
        checker.WRONG_DEMANDS_MSG: "The check could not finish properly. Try again after a while.",
        checker.NO_DEMANDS_MSG: "No demand was found in the complaint. Check the complaint text.",
        # tts.py (read-aloud)
        tts.NO_VOICE_MSG: "The Hindi voice is not on for this server.",
        tts.EMPTY_MSG: "There is no text to read aloud.",
        tts.TOO_LONG_MSG: "This much text cannot be read aloud at once.",
        tts.BROKEN_MSG: "Some letters in the text are broken. Put in the text again.",
        tts.FAILED_MSG: "Something went wrong while making the voice.",
    }
    # The 413 for a too-long text names what was too long and its limit: one entry per real use.
    for what, what_en, limit in ((main.COMPLAINT_WHAT, "The complaint", config.MAX_TEXT_CHARS),
                                 (main.REPORT_WHAT, "The report", config.MAX_TEXT_CHARS),
                                 (main.NOTE_WHAT, "Your text", main.MAX_NOTE_CHARS)):
        en[main.TOO_LONG_TEMPLATE.format(what=what, limit=limit)] = f"{what_en} is too long (keep it under {limit} letters)."
    return en


def pick(request: Request, hindi):
    """The message for this request: English with X-Lang: en and a known message, otherwise unchanged."""
    if isinstance(hindi, str) and wants_english(request):
        return table().get(hindi, hindi)
    return hindi


# ---------------------------------------------------------------------------
# The check's own fixed sentences (2027-01-01)
# ---------------------------------------------------------------------------
# The offline check, and the rules that replace a model's text, write an explanation, a next step and
# a rule note that are always one of the fixed sentences below. Those are the app's words, so they
# follow the switch. What the citizen or the office wrote (complaint, report, quotes, demands), the
# AI's own per-case sentences and the feedback draft for the office have no entry and stay as written.

@lru_cache(maxsize=1)  # built once per process: fixed sentences, read on every English case request
def case_table() -> dict[str, str]:
    """Fixed check sentence (Hindi) -> English. Same button names as the page: 'Yes, done' and so on."""
    from . import checker, rules
    from .providers import offline
    t, i = offline.TEMPLATES, offline.INFO_TEXTS
    return {
        rules.TYPE_NOTE: "This demand asks for work, not only for information, so it is treated as a work demand.",
        rules.UNVERIFIED_NOTE: "The report says the work is done, but it is not counted as 'Resolved' until you choose 'Yes, done'.",
        rules.UNVERIFIED_EXPLANATION: "The report says the work is done, but your confirmation is still needed.",
        rules.UNVERIFIED_NEXT_STEP: "If the work was really done, choose 'Yes, done'; if not, choose 'Not done' and tell us.",
        rules.CONFIRM_NOTE: "A work demand counts as 'Resolved' only when you choose 'Yes, done'.",
        rules.CONFIRM_NOTE_INFO: "This answer will count as 'Resolved' only when you choose 'Yes, received'.",
        rules.CONFIRM_EXPLANATION: "By the app's rule, you have to confirm this demand.",
        rules.CONFIRM_NEXT_STEP: "If what the report says is correct and complete, choose 'Yes, done'; if not, choose 'Not done'.",
        rules.CONFIRM_NEXT_STEP_INFO: "If the information in the report is correct and complete, choose 'Yes, received'; if not, choose 'Not received'.",
        rules.PROMISED_NOTE: "The report talks about later and gives no fixed date, so this is not counted as 'Resolved'.",
        rules.PROMISED_EXPLANATION: "The report says this will be done later; it is not done yet, and no fixed date is given.",
        rules.PROMISED_NEXT_STEP: "In the feedback, ask for a fixed date and full details. If it really is done, choose 'Yes, done'.",
        rules.PROMISED_NEXT_STEP_INFO: "In the feedback, ask for a fixed date and full details. If you got the full information, choose 'Yes, received'.",
        rules.PROMISED_DATED_EXPLANATION: "The report says this work will be done later; it is not done yet.",
        rules.DEFLECTED_EXPLANATION: "The app's check found no clear answer to this demand in the report.",
        rules.DEFLECTED_NEXT_STEP: "If the work got done anyway, choose 'Yes, done'. If not, write this demand again in the feedback.",
        checker.UNCLEAR_HI: "The report's text could not be read clearly, so this demand could not be checked.",
        checker.UNCLEAR_NEXT_HI: "Paste the full, clear text of the report again.",
        t["answered"][1]: "The report gives the information you asked for.",
        t["answered"][2]: "The information from the report is shown above (you can hear it with the Listen button). If it looks right, choose 'Yes, done'; if it is wrong or incomplete, choose 'Not done'.",
        t["later"][1]: "The report says this work will happen later; it has not happened yet.",
        t["later"][2]: "The date or condition from the report is shown above; remember it. If the work is still not done after that, write it in the feedback.",
        t["transfer"][1]: "According to the report, this demand belongs to another office or department. No work is mentioned here.",
        t["rejected"][1]: "According to the report, your demand was turned down, or the complaint was called wrong.",
        t["rejected"][2]: "If you do not agree, choose 'Not done' and write what is true in the feedback.",
        t["generic"][1]: "The report does not name this demand; it only says something general like 'necessary action'.",
        t["no_action"][1]: "The report talks about this, but does not say that any work was done.",
        t["partial"][1]: "According to the report, only part of the work was done; it does not say the whole work was done.",
        t["info_missing"][1]: "The information you asked for is not clearly given in the report.",
        t["info_missing"][2]: "In the feedback, ask for this information again in clear words.",
        t["info_claimed"][1]: "The report says you were given this information, but the information is not written in the report.",
        t["info_claimed"][2]: "If you really got the information, choose 'Yes, received'; if not, choose 'Not received'.",
        t["not_mentioned"][1]: "The report does not mention this demand at all.",
        t["not_mentioned"][2]: "Write this demand again in the feedback so that it gets an answer.",
        t["unclear"][1]: "The report's text could not be read clearly, so the check could not be done.",
        t["unclear"][2]: "Paste the full text of the report again.",
        i["answered"][1]: "The information from the report is shown above (you can hear it with the Listen button). If it looks right, choose 'Yes, received'; if it is wrong or incomplete, choose 'Not received'.",
        i["later"][0]: "The report says this will happen later; it has not happened yet.",
        i["later"][1]: "The date or condition from the report is shown above. If you got firm information, choose 'Yes, received'; if not, ask in the feedback.",
        i["transfer"][0]: "According to the report, this demand belongs to another office or department. The information asked for is not given here.",
        i["transfer"][1]: "If you got the information anyway, choose 'Yes, received'. If not, ask for it again in the feedback.",
        i["rejected"][1]: "If you do not agree, choose 'Not received' and write what is true in the feedback.",
        i["no_action"][0]: "The report talks about this, but does not give the information asked for.",
        i["partial"][0]: "According to the report, this is only partly done so far.",
    }


def case_text(text):
    """One fixed check sentence in English. A rule note can be two notes joined by a space. Anything
    else (the AI's own words) comes back unchanged."""
    if not text:
        return text
    t = case_table()
    if text in t:
        return t[text]
    for first, first_en in t.items():
        if text.startswith(first + " ") and text[len(first) + 1:] in t:
            return f"{first_en} {t[text[len(first) + 1:]]}"
    return text


@lru_cache(maxsize=1)  # the case files are read once per process, not on every request
def _title_table() -> dict[str, str]:
    """The example cases' titles: "title" -> "title_en" from data/cases/dev (the seeded split)."""
    import json
    from . import config
    out = {}
    for path in sorted((config.ROOT / "data" / "cases" / "dev").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("title") and data.get("title_en"):
            out[data["title"]] = data["title_en"]
    return out


def case_title(request: Request, title: str) -> str:
    return _title_table().get(title, title) if wants_english(request) else title


def case_for(request: Request, out):
    """A CaseOut as the citizen sees it: the check's fixed sentences and an example's title in English
    when the request asks for it. The stored case is never changed."""
    if not wants_english(request):
        return out
    demands = [d.model_copy(update={"explanation_hi": case_text(d.explanation_hi),
                                    "next_step_hi": case_text(d.next_step_hi),
                                    "rule_note": case_text(d.rule_note)}) for d in out.demands]
    return out.model_copy(update={"title": case_title(request, out.title), "demands": demands})
