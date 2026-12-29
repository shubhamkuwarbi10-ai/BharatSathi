"""Data shapes shared by the checker, the API, the CLI and the eval.

Every provider (Claude or the offline rules) must return these shapes, so the
rest of the code never cares which one produced the answer.
"""
from typing import Literal, Optional, get_args

from pydantic import BaseModel

Label = Literal["Addressed", "Deflected", "Promised later", "Unverified"]
# "Disputed" is never produced by a model: only code sets it, after the citizen says "no".
# "Evidence not found" means the code could not verify the model's quote (see rules.shown_label).
FinalLabel = Literal["Addressed", "Deflected", "Promised later", "Unverified", "Disputed", "Evidence not found"]
DemandType = Literal["information", "action"]
Answer = Literal["yes", "no", "unknown"]
# found = quote is in the report; not_required = null quote on a "not mentioned" Deflected;
# not_found = quote missing or not in the report, so the label must not be trusted.
EvidenceStatus = Literal["found", "not_required", "not_found"]

LABELS: tuple[str, ...] = get_args(Label)


class LabelledDemand(BaseModel):
    """One demand as a provider returns it, before any code checks."""

    id: int  # 1-based, same order as the demand list given to the provider
    demand_hi: str
    demand_type: DemandType
    label: Label
    evidence_quote: Optional[str] = None
    explanation_hi: str
    next_step_hi: str


class LabelOutput(BaseModel):
    """What provider.label_demands() returns."""

    demands: list[LabelledDemand]
    report_unclear: bool = False


class CheckedDemand(LabelledDemand):
    """A demand after the code checks in checker.py."""

    evidence_status: EvidenceStatus
    # Hindi notes of the code rules, joined: the type rule's note (rules.TYPE_NOTE: information ->
    # action, the label stays) and/or one label rule's note (Addressed -> a safer label). None: no rule.
    rule_note: Optional[str] = None


class CheckResult(BaseModel):
    """Final output of checker.check_case()."""

    demands: list[CheckedDemand]
    report_unclear: bool = False
    provider: str
    retried: bool = False  # True if the evidence retry was used


class OcrResult(BaseModel):
    """Text read from a photo of a disposal report."""

    text: str
    unclear: bool  # True if the photo is blurred, cut off or not a report
    note_hi: str = ""  # short Hindi note for the user, e.g. what could not be read


class FeedbackItem(BaseModel):
    """One demand, as given to provider.draft_feedback()."""

    demand_hi: str
    # Information demands need different words ("जानकारी नहीं मिली", not "काम नहीं हुआ").
    demand_type: DemandType = "action"
    final_label: FinalLabel  # what the citizen sees: rules.shown_label()
    # Only a quote the code found in the report. None means the draft must not say what the
    # report claims about this demand (it may only say there is no clear answer).
    evidence_quote: Optional[str] = None
    answer: Optional[Answer] = None
    note: str = ""  # what the citizen says really happened


class FeedbackInput(BaseModel):
    complaint: str
    report: str
    items: list[FeedbackItem]
