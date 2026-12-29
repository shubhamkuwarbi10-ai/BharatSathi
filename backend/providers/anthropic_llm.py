"""Claude provider: split, label, feedback draft and photo OCR through the official anthropic SDK.

Importing this file never needs an API key: the SDK client is created on the first real
call. Tests pass a fake client instead (AnthropicProvider(client=fake)), so no test calls the API.
"""
import base64
import json
import logging
from typing import Optional

import anthropic
from pydantic import ValidationError

from .. import config, prompts
from ..schemas import FeedbackInput, LabelOutput, OcrResult
from .base import SERVICE_OFF_HI, Provider, ProviderError

log = logging.getLogger(__name__)

MAX_TOKENS = 16000  # room for adaptive thinking + the JSON; a non-streaming call stays under SDK timeouts
# Server-side refusal fallback (beta): if the model declines, the API re-runs the
# same request on a server-chosen fallback model inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")

# Messages shown to the citizen (HTTP 502): simple Hindi only, and only steps a citizen can take.
# What the team must fix (key, model name, internet of the server) goes to the server log instead.
KEY_MSG = SERVICE_OFF_HI  # "AI सेवा अभी चालू नहीं है। ...", the same text as for an unknown LLM_PROVIDER
KEY_LOG = "No valid Claude credentials: run `ant auth login`, or set ANTHROPIC_API_KEY as an environment variable."
RATE_MSG = "AI सेवा अभी व्यस्त है। एक मिनट बाद फिर कोशिश करें।"
TIMEOUT_MSG = "AI सेवा ने समय पर जवाब नहीं दिया। फिर कोशिश करें।"
CONNECT_MSG = "AI सेवा से जुड़ नहीं पाए। थोड़ी देर बाद फिर कोशिश करें।"
STATUS_MSG = "AI सेवा में अभी दिक्कत है। थोड़ी देर बाद फिर कोशिश करें।"
REFUSAL_MSG = "AI ने यह अनुरोध पूरा नहीं किया। अपना पाठ जाँचकर फिर कोशिश करें।"
CUT_MSG = "AI का जवाब बीच में कट गया। पाठ छोटा करके फिर कोशिश करें।"
FORMAT_MSG = "AI का जवाब ठीक से नहीं मिला। फिर कोशिश करें।"
IMAGE_MSG = "इस तरह की फोटो नहीं पढ़ी जा सकती। गैलरी से कागज़ की फोटो चुनें।"  # no file-type names
CITIZEN_MESSAGES = (KEY_MSG, RATE_MSG, TIMEOUT_MSG, CONNECT_MSG, STATUS_MSG, REFUSAL_MSG, CUT_MSG, FORMAT_MSG, IMAGE_MSG)


def _fail(citizen_msg: str, team_detail: str) -> ProviderError:
    """The error the citizen sees, after writing the technical detail to the server log for the team."""
    log.warning("Claude provider: %s", team_detail)
    return ProviderError(citizen_msg)


def _status_hint(status: int, message: str, model: str) -> str:
    """What the team should look at for an HTTP error (401 and 429 are handled before this).

    Only an unknown model (404, or a 400 that names the model) points to LLM_MODEL; a wrong hint
    would send the team to the wrong setting.
    """
    if status == 404 or (status == 400 and ("model" in message.lower() or (model and model in message))):
        return "check LLM_MODEL"
    if status == 403:
        return "key lacks permission for this model or organisation"
    if status >= 500:  # 500, 503, 529 (overloaded): nothing to change on our side
        return "server busy or error, retry later"
    return "request rejected"


class AnthropicProvider(Provider):
    name = "anthropic"
    supports_ocr = True

    def __init__(self, client=None):
        self._client = client  # None = create the real SDK client on first use
        self.model = config.LLM_MODEL
        self.effort = config.LLM_EFFORT

    @property
    def client(self):
        if self._client is None:
            # Reads ANTHROPIC_API_KEY (config.py loaded .env) or an `ant auth login` profile.
            self._client = anthropic.Anthropic()
        return self._client

    # ---- one request -------------------------------------------------------

    def _send(self, system: str, content, schema: dict):
        """One API call. SDK errors become ProviderError with a Hindi message.

        The SDK already retries HTTP errors (429, 5xx, connection) twice, so there is no retry loop here.
        """
        try:
            return self.client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": content}],
                # Thinking is always adaptive on this model: no `thinking` and no
                # temperature/top_p/top_k (those return 400). Effort sets the depth.
                output_config={"format": {"type": "json_schema", "schema": schema}, "effort": self.effort},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        # Most specific first: AuthenticationError and RateLimitError are APIStatusErrors,
        # and APITimeoutError is an APIConnectionError.
        except anthropic.AuthenticationError as e:
            raise _fail(KEY_MSG, KEY_LOG) from e
        except anthropic.RateLimitError as e:
            raise _fail(RATE_MSG, "rate limited (HTTP 429)") from e
        except anthropic.APIStatusError as e:
            message = str(e.message)  # the hint reads all of it; the log shows the first 200 characters
            detail = f"API error {e.status_code}: {message[:200]} ({_status_hint(e.status_code, message, self.model)})"
            raise _fail(STATUS_MSG, detail) from e
        except anthropic.APITimeoutError as e:
            raise _fail(TIMEOUT_MSG, "request timed out") from e
        except anthropic.APIConnectionError as e:
            raise _fail(CONNECT_MSG, "could not connect to the API (check this computer's internet)") from e
        except anthropic.CredentialsError as e:  # a broken `ant auth login` profile
            raise _fail(KEY_MSG, KEY_LOG) from e
        except TypeError as e:
            # With no key and no profile the SDK raises TypeError("Could not resolve authentication method ...").
            if "authentication" in str(e):
                raise _fail(KEY_MSG, KEY_LOG) from e
            raise

    def _call(self, system: str, content, schema: dict) -> dict:
        """Send the request, check stop_reason, and return the parsed JSON object."""
        for _attempt in range(2):
            response = self._send(system, content, schema)
            stop = getattr(response, "stop_reason", None)
            if stop == "end_turn":
                return _parse_json(response)
            if stop == "schema_enforcement_failed":
                # The output never matched the schema. Discard it; one resend can succeed.
                continue
            if stop == "refusal":
                raise _fail(REFUSAL_MSG, "the model refused the request")
            if stop == "max_tokens":
                raise _fail(CUT_MSG, "answer cut off at max_tokens")
            raise _fail(FORMAT_MSG, f"unexpected stop_reason={stop}")
        raise _fail(FORMAT_MSG, "schema_enforcement_failed twice")

    # ---- the four Provider methods -------------------------------------------

    def split_demands(self, complaint: str) -> list[str]:
        data = self._call(prompts.SPLIT_SYSTEM, prompts.split_user(complaint), prompts.SPLIT_SCHEMA)
        return [d.strip() for d in data.get("demands", []) if isinstance(d, str) and d.strip()]

    def label_demands(
        self, complaint: str, report: str, demands: list[str], retry_hint: Optional[str] = None
    ) -> LabelOutput:
        user = prompts.label_user(complaint, report, demands, retry_hint)
        data = self._call(prompts.LABEL_SYSTEM, user, prompts.LABEL_SCHEMA)
        out = _validate(LabelOutput, data)
        # Keep the model's own demand_hi: checker._align compares it with the input list to catch
        # answers written for the wrong demand, and only then puts the input text back.
        return LabelOutput(demands=sorted(out.demands, key=lambda d: d.id), report_unclear=out.report_unclear)

    def draft_feedback(self, data: FeedbackInput) -> str:
        out = self._call(prompts.FEEDBACK_SYSTEM, prompts.feedback_user(data), prompts.FEEDBACK_SCHEMA)
        draft = str(out.get("draft_hi", "")).strip()
        if not draft:
            raise _fail(FORMAT_MSG, "empty feedback draft")
        return draft

    def extract_text(self, image: bytes, media_type: str) -> OcrResult:
        if media_type not in IMAGE_TYPES:
            raise _fail(IMAGE_MSG, f"unsupported image type {media_type}")
        b64 = base64.standard_b64encode(image).decode()
        content = [
            {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": b64}},
            {"type": "text", "text": prompts.OCR_PROMPT},
        ]
        data = self._call(prompts.OCR_SYSTEM, content, prompts.OCR_SCHEMA)
        return _validate(OcrResult, data)


def _parse_json(response) -> dict:
    """The JSON is in the LAST text block; thinking (and fallback) blocks are skipped."""
    texts = [b.text for b in (response.content or []) if getattr(b, "type", None) == "text"]
    if not texts:
        raise _fail(FORMAT_MSG, "no text block in the answer")
    try:
        data = json.loads(texts[-1])
    except json.JSONDecodeError as e:
        raise _fail(FORMAT_MSG, f"answer is not JSON: {e}") from e
    if not isinstance(data, dict):
        raise _fail(FORMAT_MSG, "answer JSON is not an object")
    return data


def _validate(model, data: dict):
    """Check the JSON against our pydantic shape; a bad shape is a ProviderError, not a crash."""
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise _fail(FORMAT_MSG, f"answer does not match {model.__name__}: {e.error_count()} errors") from e
