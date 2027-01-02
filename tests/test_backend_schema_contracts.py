"""Input and output shape contracts shared across backend providers."""

import pytest
from pydantic import ValidationError

from backend.schemas import FeedbackItem, LabelOutput, LabelledDemand, OcrResult


def test_label_output_defaults_to_a_clear_report():
    assert LabelOutput(demands=[]).report_unclear is False


def test_labelled_demand_rejects_unknown_labels_and_demand_types():
    fields = {
        "id": 1,
        "demand_hi": "Repair the pump",
        "demand_type": "action",
        "label": "Addressed",
        "explanation_hi": "The report mentions the repair.",
        "next_step_hi": "Confirm whether it is done.",
    }
    with pytest.raises(ValidationError):
        LabelledDemand(**{**fields, "label": "Done"})
    with pytest.raises(ValidationError):
        LabelledDemand(**{**fields, "demand_type": "maintenance"})


def test_feedback_item_defaults_to_an_action_without_an_answer():
    item = FeedbackItem(demand_hi="Repair the pump", final_label="Unverified")

    assert item.demand_type == "action"
    assert item.answer is None
    assert item.evidence_quote is None
    assert item.note == ""


def test_ocr_result_defaults_to_an_empty_note():
    result = OcrResult(text="recognized text", unclear=False)

    assert result.note_hi == ""
