"""Label rules enforced in code, not only in the prompt (see docs/DECISIONS.md).

Every rule here can only move a result to the SAFER side: towards "not resolved",
never towards "Addressed". A model mistake should cost the citizen a click, not a
wrongly closed complaint.
"""
import re
from typing import Iterable, Optional

from .hindi_text import (alternatives, claims_work_done, clauses, content_words, is_vague_future, mentions,
                         quote_clauses, rule_units, same_word, subject_words)
from .hindi_text import demand_type as keyword_demand_type

# Used when one demand gets a mixed reply: the weakest outcome wins.
WEAKEST_FIRST = ("Deflected", "Promised later", "Unverified", "Addressed")

# Rule notes are shown to the citizen on the result screen, so they are in simple Hindi.
# When a rule changes the label, the provider's explanation was written for the OLD label, so the
# code shows one of the fixed texts below instead (see rule_texts). Each one says only what is true.
# Information demands have other answer buttons ('हाँ, मिली' / 'नहीं मिली' / 'पता नहीं') and never
# get "काम" (work) wording, so they have their own texts (the *_INFO ones).
TYPE_NOTE = "यह माँग काम की है, सिर्फ़ जानकारी की नहीं, इसलिए इसे काम वाली माँग माना गया।"
# Unverified, and the quoted part of the sentence says the work for THIS demand was COMPLETED.
UNVERIFIED_NOTE = "रिपोर्ट में काम होने की बात है, पर जब तक आप 'हाँ हुआ' न चुनें, इसे 'समाधान हुआ' नहीं माना जाएगा।"
UNVERIFIED_EXPLANATION = "रिपोर्ट कहती है कि काम हो गया है, पर आपकी पुष्टि बाकी है।"
UNVERIFIED_NEXT_STEP = "अगर काम सच में हुआ है तो 'हाँ हुआ' चुनें, नहीं तो 'नहीं हुआ' चुनकर बताएं।"
# Unverified by a rule, with no claim about what the report says on this demand. The next step does
# not say the quote is "above": the card may be heard, not read.
CONFIRM_NOTE = "काम वाली माँग तभी 'समाधान हुआ' मानी जाती है, जब आप 'हाँ हुआ' चुनें।"
CONFIRM_NOTE_INFO = "इस जवाब को तभी 'समाधान हुआ' माना जाएगा, जब आप 'हाँ, मिली' चुनें।"
CONFIRM_EXPLANATION = "ऐप के नियम के अनुसार इस माँग की पुष्टि आपको करनी है।"
CONFIRM_NEXT_STEP = "रिपोर्ट में लिखी बात सही और पूरी हो तो 'हाँ हुआ' चुनें, नहीं तो 'नहीं हुआ' चुनें।"
CONFIRM_NEXT_STEP_INFO = "रिपोर्ट में लिखी जानकारी सही और पूरी हो तो 'हाँ, मिली' चुनें, नहीं तो 'नहीं मिली' चुनें।"
# Promised later, because the "answer" is a future promise with no specific date.
PROMISED_NOTE = "रिपोर्ट में यह बात आगे की है और कोई पक्की तारीख नहीं दी गई, इसलिए इसे 'समाधान हुआ' नहीं माना गया।"
PROMISED_EXPLANATION = "रिपोर्ट में यह बात आगे करने की है, अभी हुई नहीं है, और कोई पक्की तारीख नहीं दी गई है।"
PROMISED_NEXT_STEP = "फ़ीडबैक में पक्की तारीख और पूरी जानकारी माँगें। बात सच में पूरी हो गई हो तो 'हाँ हुआ' चुनें।"
PROMISED_NEXT_STEP_INFO = "फ़ीडबैक में पक्की तारीख और पूरी जानकारी माँगें। पूरी जानकारी मिल गई हो तो 'हाँ, मिली' चुनें।"
# After the type rule made a demand "action", the model's texts were written for an information demand
# ("'हाँ, मिली' चुनें") while the screen shows 'हाँ हुआ' / 'नहीं हुआ'. These replace them (see action_texts);
# none says more about the report than the label already does.
PROMISED_DATED_EXPLANATION = "रिपोर्ट में यह काम आगे करने की बात है, अभी हुआ नहीं है।"
DEFLECTED_EXPLANATION = "ऐप की जाँच में रिपोर्ट में इस माँग पर कोई साफ़ जवाब नहीं मिला।"
DEFLECTED_NEXT_STEP = "काम फिर भी हो गया हो तो 'हाँ हुआ' चुनें। नहीं तो फ़ीडबैक में यह माँग दोबारा लिखें।"

# "समाधान हुआ" is the citizen's word (the screen shows it only after their हाँ), so a model
# explanation that says the problem IS solved is replaced (see says_solved), even with "रिपोर्ट के
# अनुसार" in front. Caught: "समाधान / निराकरण ... हो गया / हुआ / कर दिया (गया) / किया गया", also in
# the completed passive form ("... जा चुका"), and "हल हो गई / हल की गई", "दूर कर दी गई", "सुलझ गई".
# Not caught: a negation ("समाधान नहीं हुआ"), a question ("हुआ है या नहीं"), a promise or work in
# progress ("कर दिया जाएगा", "किया जा रहा है"), a condition ("समाधान होने पर", "हो गया हो तो"),
# a distance ("गाँव से दूर"), and the label's own name in quotes after "तभी" (the rule notes' "तभी
# 'समाधान हुआ' मानी जाती है, जब ..."). Quoted anywhere else it is a claim ("समस्या का 'समाधान हुआ' है"),
# and so is a quoted noun ("'समाधान' कर दिया गया"). "नही" also matches "नहीं". A wrong catch only swaps
# in the fixed text for the label; a miss shows "solved" before हाँ. The report's own words still show
# in the verified quote.

# A Devanagari letter or sign, not the danda (। ॥): हल, दूर and the verb must be whole words
# ("पहल", "मजदूर", "कर दीजिए").
_DEVA = r"[\u0900-\u0963\u0966-\u097F]"
_Q = r"['‘’\"“”]"  # a quote mark
_TO = rf"(?<!{_DEVA})तो(?!{_DEVA})"  # the word "तो": "... हो गया हो तो" is a condition
# The words between समाधान / निराकरण and the verb: same sentence, no "नहीं", no "तो", and no quote mark
# (so not into a quoted button name: "हो गया हो तो 'हाँ हुआ' चुनें").
_GAP = rf"(?:(?!नही|{_TO})[^।.!?|'‘’\"“”]){{0,25}}?"
_DONE = (r"(?:हो\s*(?:गया|गई|गईं|गयी|गए|गये|चुका|चुकी|चुके)|हुआ|हुई|हुईं|हुए"
         r"|(?:कर|करा|करवा)\s*(?:दिया|दी|दिए|दिये|लिया|ली)(?:\s*(?:गया|गई|गईं|गयी|गए|गये))?"
         r"|(?:किया|की|कराया|कराई|करवाया|करवाई)\s*(?:गया|गई|गईं|गयी|गए|गये)"
         r"|(?:किया|की|कराया|कराई|करवाया|करवाई|(?:कर|करा)\s*(?:दिया|दी))\s*जा\s*(?:चुका|चुकी|चुके))")
_SOLVED_BY = (r"सुलझ\s*(?:गया|गई|गयी|गए|चुका|चुकी)|सुलझा\s*(?:दिया|दी|लिया|ली)(?:\s*(?:गया|गई|गयी))?"
              r"|सुलझाया\s*गया|सुलझाई\s*(?:गई|गयी)|सुलझा(?:या|ई|ए)\s*जा\s*(?:चुका|चुकी|चुके)")
_SOLVED = re.compile(
    # हल / दूर: the verb right after the word; "X से दूर" is a distance. A quote mark may close the noun.
    rf"(?:(?:समाधान|निराकरण){_Q}?{_GAP}{_DONE}|(?<!{_DEVA})(?:हल|(?<!से\s)दूर)(?!{_DEVA}){_Q}?\s*{_DONE}|{_SOLVED_BY})"
    # Then: the verb word ends; no "जा" (promise); no "नहीं" soon after (denial, question); no "(हो/है) तो".
    rf"(?!{_DEVA})(?!\s*जा)(?![^।.!?|]{{0,15}}नही)(?!(?:\s*(?:हो|है))?\s*{_TO})")
# "तभी (इसे) 'समाधान हुआ' मानी जाती है": the label's name in a rule, not a claim. Only after "तभी".
_LABEL_NAME = re.compile(r"तभी\s+(?:\S+\s+)?['‘’\"“”]समाधान हुआ['‘’\"“”]")


def says_solved(text: Optional[str]) -> bool:
    """Does this text say, in its own voice, that the problem is solved?"""
    return bool(text) and _SOLVED.search(_LABEL_NAME.sub(" ", text)) is not None


def safe_demand_type(model_type: str, demand_text: str) -> tuple[str, Optional[str]]:
    """The model may not call a work request "information" to escape the Unverified rule.

    If the demand has no information words (कब, क्या, स्थिति, जानकारी, ...) or asks for work first
    ("मरम्मत कराकर ..."), it is treated as an action demand, whatever the model said. Never the other way.
    """
    if model_type == "information" and keyword_demand_type(demand_text) == "action":
        return "action", TYPE_NOTE
    return model_type, None


def enforce_unverified_rule(demand_type: str, label: str) -> tuple[str, Optional[str]]:
    """A claim that work was done is never Addressed until the citizen confirms it.

    Returns (label, note). The note is set only when the rule changed the label.
    """
    if demand_type == "action" and label == "Addressed":
        # Neutral note: this rule does not read the report (the evidence may not even be found).
        return "Unverified", CONFIRM_NOTE
    return label, None


def enforce_claim_rule(label: str, evidence_sentence: Optional[str]) -> tuple[str, Optional[str]]:
    """Addressed must not rest on a sentence that says the office COMPLETED work ("करा दी गई है").

    This catches work requests phrased as questions ("सड़क की मरम्मत कब होगी?"), which keep
    the "information" type, and a model or injected text that calls such a claim Addressed.
    It reads the WHOLE sentence, so a claim in any clause moves the label (the safe side); which
    texts the citizen sees depends on whether the claim is about this demand (work_claim_in_quote).
    A promise ("करा दी जाएगी") or informing the complainant ("अवगत करा दिया गया") is not a claim.
    """
    if label == "Addressed" and claims_work_done(evidence_sentence):
        return "Unverified", UNVERIFIED_NOTE
    return label, None


def enforce_future_rule(label: str, evidence_sentence: Optional[str],
                        quote: Optional[str] = None) -> tuple[str, Optional[str]]:
    """Addressed must not rest on a vague promise ("पाइपलाइन शीघ्र बिछाई जाएगी", "बजट मिलने पर").

    A "when" question answered with a specific date stays Addressed (docs/DECISIONS.md), but the date
    must belong to the quoted promise: a date in another clause of the sentence does not count.
    """
    if label == "Addressed" and is_vague_future(evidence_sentence, quote):
        return "Promised later", PROMISED_NOTE
    return label, None


def work_claim_in_quote(sentence: Optional[str], quote: Optional[str], demand: str,
                        other_demands: Iterable[str] = ()) -> bool:
    """Does the completed-work claim belong to THIS answer?

    Only a claim in the quote's own clauses counts, and not one in a clause about another demand
    (a hand pump repair in one clause, "पेंशन स्वीकृत है" in the next, for the pension question).
    If not, the label still becomes Unverified, but the demand keeps its type and gets neutral texts.
    """
    others = list(other_demands)
    for clause in quote_clauses(sentence, quote):
        about_another = not mentions(demand, clause) and any(mentions(o, clause) for o in others)
        if not about_another and claims_work_done(clause):
            return True
    return False


def rule_texts(label: str, demand_type: str, work_claim: bool) -> tuple[str, str, str]:
    """(note, explanation, next step) to show after a rule moved a found answer to `label`.

    The "work is done" texts only when the quoted part really claims completed work for this demand
    (it is then an action demand); otherwise a neutral text, so the citizen is never told the report
    says something it does not say. Information demands get their own button names.
    """
    info = demand_type == "information"
    if label == "Promised later":
        return PROMISED_NOTE, PROMISED_EXPLANATION, PROMISED_NEXT_STEP_INFO if info else PROMISED_NEXT_STEP
    if work_claim and not info:
        return UNVERIFIED_NOTE, UNVERIFIED_EXPLANATION, UNVERIFIED_NEXT_STEP
    if info:
        return CONFIRM_NOTE_INFO, CONFIRM_EXPLANATION, CONFIRM_NEXT_STEP_INFO
    return CONFIRM_NOTE, CONFIRM_EXPLANATION, CONFIRM_NEXT_STEP


def neutral_explanation(label: str, demand_type: str, work_claim: bool) -> str:
    """The fixed explanation for `label`, used in place of a model text that says_solved(): it says
    nothing the label does not already say."""
    if label == "Deflected":
        return DEFLECTED_EXPLANATION
    return rule_texts(label, demand_type, work_claim)[1]


def action_texts(label: str, work_claim: bool, vague: bool) -> tuple[str, str]:
    """(explanation, next step) for a found answer whose type the code changed to "action" while no label
    rule replaced the model's texts. vague: the quoted promise has no date of its own."""
    if label == "Unverified":
        return (UNVERIFIED_EXPLANATION, UNVERIFIED_NEXT_STEP) if work_claim else (CONFIRM_EXPLANATION, CONFIRM_NEXT_STEP)
    if label == "Promised later":
        return (PROMISED_EXPLANATION if vague else PROMISED_DATED_EXPLANATION), PROMISED_NEXT_STEP
    return DEFLECTED_EXPLANATION, DEFLECTED_NEXT_STEP  # Deflected (an action demand is never Addressed here)


def claim_on_subject(report: str, demand: str, other_demands: Iterable[str] = ()) -> Optional[tuple[str, bool]]:
    """A report clause that claims completed work on this demand's subject, or None. (clause, own).

    For an information answer shown Addressed whose own quote holds no claim: another sentence may claim
    the very work asked about ("... मरम्मत की स्थिति जानने हेतु आवेदन दिया गया। सड़क की मरम्मत करा दी गई
    है।"). own = the clause names every subject word of the demand and no other demand: the answer is
    really "the work is done". A clause naming two or more subject words (not all) still blocks Addressed,
    with neutral texts. One shared word is not enough: "कूड़ा उठान करा दिया गया है" says nothing about
    "कूड़ा गाड़ी आने का समय" (dev_010), nor "नाली की सफाई ..." about the sweeper's duty days (dev_004).
    """
    subject = subject_words(demand)
    if not subject:
        return None
    alts = [alternatives(w) for w in subject]
    others = list(other_demands)
    related = None
    for unit in rule_units(report):
        for clause in clauses(unit):
            if not claims_work_done(clause):  # cheap first test: most clauses claim nothing
                continue
            words = content_words(clause)
            covered = sum(any(same_word(a, w) for a in alt for w in words) for alt in alts)
            if covered == len(subject) and not any(mentions(o, clause) for o in others):
                return clause, True
            if related is None and covered >= min(2, len(subject)):
                related = clause
    return (related, False) if related else None


def null_quote_allowed(label: str) -> bool:
    """Only a demand the report never mentions (Deflected) may have no quote."""
    return label == "Deflected"


def needs_relevant_quote(label: str) -> bool:
    """Addressed and Unverified claim something happened, so their quote must come from
    a sentence about THIS demand. Deflected and Promised later quotes are often generic
    lines ("बजट उपलब्ध होने पर कार्य कराया जाएगा") that never name the demand."""
    return label in ("Addressed", "Unverified")


def final_label(model_label: str, answer: Optional[str]) -> str:
    """Combine the checker's label with the citizen's answer (yes / no / unknown / None)."""
    if answer == "yes":
        return "Addressed"
    if answer == "no" and model_label in ("Unverified", "Addressed"):
        return "Disputed"
    return model_label


def shown_label(model_label: str, evidence_status: str, answer: Optional[str]) -> str:
    """The label the citizen sees. Without valid evidence we show no label,
    unless the citizen has answered (their answer is evidence of its own)."""
    if evidence_status == "not_found":
        if answer == "yes":
            return "Addressed"
        # "No" proves the work was not done, not that the report deflected or promised.
        return "Disputed" if answer == "no" else "Evidence not found"
    return final_label(model_label, answer)


def case_status(has_report: bool, shown_labels: Iterable[str], answers: Iterable[Optional[str]] = ()) -> str:
    """pending / resolved / disputed / disposed, computed from the demands (labels and answers in order).

    resolved ONLY when there is a report, at least one demand, and the citizen answered "yes" (हाँ) on
    EVERY demand. The keyword rules cannot know every Hindi verb form, so no check result alone, not even
    "Addressed" on every demand, can close a case: only the citizen can. disputed means the citizen said
    "no" (नहीं) for at least one demand. Everything else is disposed; answering only "पता नहीं" disputes
    nothing.
    """
    labels, answers = list(shown_labels), list(answers)
    if not has_report:
        return "pending"
    if labels and len(answers) == len(labels) and all(answer == "yes" for answer in answers) \
            and all(label == "Addressed" for label in labels):  # "yes" always shows Addressed: a cross-check
        return "resolved"
    if any(answer == "no" for answer in answers):
        return "disputed"
    return "disposed"
