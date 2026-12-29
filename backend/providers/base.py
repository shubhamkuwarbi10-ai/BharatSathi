"""The interface every checker provider implements (Claude, offline rules, ...).

To add another LLM later (Gemini, OpenAI, a local model), write one new file
with a class like this and register it in providers/__init__.py.
"""
from typing import Optional

from ..schemas import FeedbackInput, LabelOutput, OcrResult


# Shown to citizens, so no developer words like "API key" (the README tells the team what to set).
OCR_NEEDS_KEY_HI = "फोटो से पाठ पढ़ने की सुविधा अभी चालू नहीं है (इसके लिए AI सेवा चाहिए)। अभी रिपोर्ट का पाठ टाइप या पेस्ट करें।"
# The checker cannot run because of a server setting (no key, unknown LLM_PROVIDER). The citizen
# can only wait; what the team must fix goes to the server log (logging.warning), never to this text.
SERVICE_OFF_HI = "AI सेवा अभी चालू नहीं है। थोड़ी देर बाद फिर कोशिश करें।"


class ProviderError(Exception):
    """A provider could not produce a usable answer. The message is shown to the user."""


class Provider:
    name = "base"
    supports_ocr = False

    def split_demands(self, complaint: str) -> list[str]:
        """Split a complaint into short Hindi demand phrases, in order."""
        raise NotImplementedError

    def label_demands(
        self, complaint: str, report: str, demands: list[str], retry_hint: Optional[str] = None
    ) -> LabelOutput:
        """Label each demand against the report.

        Must return exactly one LabelledDemand per input demand, with id = position (1-based).
        demand_hi is the demand the answer is about, as the provider wrote it: do not overwrite
        it with the input text, because checker._align compares the two to catch answers given
        for the wrong demand (it restores the input text afterwards). retry_hint is set on the
        evidence retry and lists the quotes that were not found in the report.
        """
        raise NotImplementedError

    def draft_feedback(self, data: FeedbackInput) -> str:
        """Draft polite Hindi feedback the citizen can paste on the portal themselves."""
        raise NotImplementedError

    def extract_text(self, image: bytes, media_type: str) -> OcrResult:
        """Read the text of a photographed disposal report."""
        raise ProviderError(OCR_NEEDS_KEY_HI)
