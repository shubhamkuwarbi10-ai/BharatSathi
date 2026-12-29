"""API tests with a temporary SQLite file and a fake provider.

No test calls a real LLM or any website: the provider is replaced by FakeProvider,
so these tests do not depend on providers/offline.py or providers/anthropic_llm.py.
Run from the project root:  .venv/Scripts/python.exe -m pytest tests/test_api.py -q
"""
import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend import config, db, seed
from backend.main import (
    ANSWERS_CHANGED_MSG, INVALID_INPUT_MSG, PHOTO_SIZE_UNKNOWN_MSG, PHOTO_TOO_LARGE_MSG, PHOTO_TYPE_MSG, app,
    clear_draft, get_provider_dep,
)
from backend.providers.base import OCR_NEEDS_KEY_HI, Provider, ProviderError
from backend.schemas import FeedbackInput, LabelledDemand, LabelOutput, OcrResult

# Synthetic text only: no real people, places or ID numbers.
COMPLAINT = (
    "हमारे गाँव का हैंडपंप तीन महीने से खराब है, उसकी मरम्मत कराई जाए। "
    "गली में नाली का निर्माण कराया जाए। "
    "पात्र परिवारों की राशन कार्ड सूची उपलब्ध कराई जाए।"
)
REPORT = (
    "शिकायत की जाँच की गई। हैंडपंप की मरम्मत करा दी गई है। "
    "नाली निर्माण हेतु बजट प्राप्त होने पर कार्य कराया जाएगा। "
    "पात्र परिवारों की राशन कार्ड सूची ग्राम पंचायत कार्यालय में उपलब्ध है।"
)

# (demand_hi, demand_type, label, evidence_quote). Every quote is in REPORT word for word.
GOOD_ROWS = [
    ("हैंडपंप की मरम्मत", "action", "Unverified", "हैंडपंप की मरम्मत करा दी गई है"),
    ("नाली का निर्माण", "action", "Promised later", "बजट प्राप्त होने पर कार्य कराया जाएगा"),
    ("राशन कार्ड सूची", "information", "Addressed", "राशन कार्ड सूची ग्राम पंचायत कार्यालय में उपलब्ध है"),
]
FAIL_MESSAGE = "नकली प्रदाता: सेवा अभी उपलब्ध नहीं है।"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 100  # only the type and size matter here


class FakeProvider(Provider):
    """Returns fixed answers. A test can change .rows, .fail, .supports_ocr or .while_drafting."""

    name = "fake"

    def __init__(self):
        self.rows = list(GOOD_ROWS)
        self.fail = False
        self.supports_ocr = False
        self.label_calls = 0
        self.feedback_inputs: list[FeedbackInput] = []
        # Called inside draft_feedback / label_demands before they return: what happens during a slow model call.
        self.while_drafting = None
        self.while_labelling = None

    def split_demands(self, complaint):
        if self.fail:
            raise ProviderError(FAIL_MESSAGE)
        return [row[0] for row in self.rows]

    def label_demands(self, complaint, report, demands, retry_hint=None):
        self.label_calls += 1
        if self.while_labelling:
            self.while_labelling()
        # Same answer on the retry too, so a bad quote fails both times.
        return LabelOutput(
            demands=[
                LabelledDemand(
                    id=i, demand_hi=demands[i - 1], demand_type=demand_type, label=label,
                    evidence_quote=quote, explanation_hi="सरल व्याख्या", next_step_hi="अगला कदम",
                )
                for i, (_, demand_type, label, quote) in enumerate(self.rows, start=1)
            ]
        )

    def draft_feedback(self, data):
        self.feedback_inputs.append(data)
        if self.while_drafting:
            self.while_drafting()
        return "माननीय महोदय, निस्तारण रिपोर्ट पर मेरा फीडबैक: " + "; ".join(i.demand_hi for i in data.items)

    def extract_text(self, image, media_type):
        if not self.supports_ocr:
            return super().extract_text(image, media_type)
        return OcrResult(text=REPORT, unclear=False, note_hi="")


@pytest.fixture
def temp_db(tmp_path):
    db.configure(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    db.init_db()
    yield
    # Close the temp file (Windows locks open SQLite files) and point back at the normal
    # database URL, so other test files never see this temp DB. No file is created here.
    db.configure(config.DATABASE_URL)


@pytest.fixture
def fake():
    return FakeProvider()


@pytest.fixture
def client(temp_db, fake):
    app.dependency_overrides[get_provider_dep] = lambda: fake
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def create(client, report=REPORT, **extra):
    r = client.post("/api/cases", json={"complaint": COMPLAINT, "report": report, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def confirm(client, case_id, answers):
    return client.post(f"/api/cases/{case_id}/confirm", json={"answers": answers})


def count(model) -> int:
    with db.SessionLocal() as session:
        return session.scalar(select(func.count()).select_from(model))


# --- health and creating cases ------------------------------------------------

def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"provider": "fake", "model": None, "ocr": False}


def test_create_with_report_is_disposed(client):
    case = create(client)
    assert case["status"] == "disposed"
    assert case["provider"] == "fake"
    assert case["retried"] is False and case["answered"] is False
    assert case["synthetic"] is False and case["feedback_draft"] is None
    assert case["title"] == db.default_title(COMPLAINT)
    assert [d["position"] for d in case["demands"]] == [1, 2, 3]
    assert [d["shown_label"] for d in case["demands"]] == ["Unverified", "Promised later", "Addressed"]
    assert all(d["evidence_status"] == "found" for d in case["demands"])
    assert all(d["answer"] is None and d["note"] == "" for d in case["demands"])
    # Reading the case again gives the same result.
    assert client.get(f"/api/cases/{case['id']}").json() == case


def test_create_without_report_is_pending_then_report_disposes(client):
    case = create(client, report=None, title="हैंडपंप की शिकायत")
    assert case["status"] == "pending"
    assert case["report"] is None and case["provider"] is None and case["demands"] == []
    assert case["title"] == "हैंडपंप की शिकायत"

    r = client.post(f"/api/cases/{case['id']}/report", json={"report": REPORT})
    assert r.status_code == 200, r.text
    case = r.json()
    assert case["status"] == "disposed"
    assert case["report"] == REPORT
    assert len(case["demands"]) == 3


def test_empty_complaint_or_report_is_400(client):
    r = client.post("/api/cases", json={"complaint": "   ", "report": REPORT})
    assert r.status_code == 400
    assert isinstance(r.json()["detail"], str) and r.json()["detail"]
    case = create(client, report=None)
    r = client.post(f"/api/cases/{case['id']}/report", json={"report": " \n "})
    assert r.status_code == 400
    assert count(db.Case) == 1  # the empty complaint was not saved


# --- code rules ------------------------------------------------------------------

def test_bad_quote_twice_shows_evidence_not_found(client, fake):
    fake.rows = [("हैंडपंप की मरम्मत", "action", "Unverified", "यह वाक्य रिपोर्ट में कहीं नहीं है")]
    case = create(client)
    assert fake.label_calls == 2  # first try + one retry
    assert case["retried"] is True
    demand = case["demands"][0]
    assert demand["evidence_status"] == "not_found"
    assert demand["shown_label"] == "Evidence not found"
    assert case["status"] == "disposed"


def test_action_addressed_is_shown_as_unverified(client, fake):
    fake.rows = [("हैंडपंप की मरम्मत", "action", "Addressed", "हैंडपंप की मरम्मत करा दी गई है")]
    demand = create(client)["demands"][0]
    assert demand["model_label"] == "Unverified"
    assert demand["shown_label"] == "Unverified"
    assert demand["rule_note"]


# --- citizen answers -------------------------------------------------------------

def list_status(client, case_id):
    """The status the case list (GET /api/cases) shows for one case."""
    return {item["id"]: item["status"] for item in client.get("/api/cases").json()}[case_id]


def test_confirm_yes_on_all_resolves(client):
    case = create(client)
    ids = [d["id"] for d in case["demands"]]
    # हाँ on every demand but the last (an Addressed information demand, unanswered): not resolved yet.
    r = confirm(client, case["id"], [{"demand_id": i, "answer": "yes"} for i in ids[:-1]])
    assert r.json()["status"] == "disposed" and list_status(client, case["id"]) == "disposed"
    r = confirm(client, case["id"], [{"demand_id": i, "answer": "yes"} for i in ids])
    assert r.status_code == 200, r.text
    case = r.json()
    assert case["answered"] is True
    assert case["status"] == "resolved" and list_status(client, case["id"]) == "resolved"
    assert all(d["shown_label"] == "Addressed" for d in case["demands"])


# Two information demands the checker keeps Addressed (quote found, no rule fires): a case can then
# look "all Addressed" before the citizen has answered anything.
INFO_REPORT = (
    "पात्र परिवारों की राशन कार्ड सूची ग्राम पंचायत कार्यालय में उपलब्ध है। "
    "आँगनबाड़ी केंद्र प्रतिदिन प्रातः 9 बजे से दोपहर 12 बजे तक खुलता है।"
)
INFO_ROWS = [
    ("राशन कार्ड सूची की जानकारी दी जाए", "information", "Addressed", "राशन कार्ड सूची ग्राम पंचायत कार्यालय में उपलब्ध है"),
    ("आँगनबाड़ी केंद्र खुलने का समय बताया जाए", "information", "Addressed",
     "आँगनबाड़ी केंद्र प्रतिदिन प्रातः 9 बजे से दोपहर 12 बजे तक खुलता है"),
]


def test_all_addressed_but_unanswered_is_disposed_not_resolved(client, fake):
    # Safety invariant: a case is "resolved" ONLY when the citizen answered हाँ on every demand.
    fake.rows = list(INFO_ROWS)
    case = create(client, report=INFO_REPORT)
    assert [(d["demand_type"], d["shown_label"], d["evidence_status"]) for d in case["demands"]] == \
        [("information", "Addressed", "found")] * 2
    assert case["status"] == "disposed"
    assert list_status(client, case["id"]) == "disposed"


def test_all_addressed_becomes_resolved_only_after_yes_on_every_demand(client, fake):
    fake.rows = list(INFO_ROWS)
    case = create(client, report=INFO_REPORT)
    first, second = (d["id"] for d in case["demands"])
    steps = [
        ([{"demand_id": first, "answer": "yes"}], "disposed"),  # the second demand is still unanswered
        ([{"demand_id": second, "answer": "unknown"}], "disposed"),  # "पता नहीं" is not हाँ
        ([{"demand_id": second, "answer": "yes"}], "resolved"),  # हाँ on every demand
        ([{"demand_id": first, "answer": "no"}], "disputed"),
    ]
    for answers, status in steps:
        r = confirm(client, case["id"], answers)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == status, answers
        # The case list computes the status from the same labels AND answers as the case itself.
        assert list_status(client, case["id"]) == status, answers
        assert client.get(f"/api/cases/{case['id']}").json()["status"] == status, answers


def test_confirm_no_disputes_and_answer_can_change(client):
    case = create(client)
    first = case["demands"][0]  # Unverified action demand
    r = confirm(client, case["id"], [{"demand_id": first["id"], "answer": "no", "note": "हैंडपंप अभी भी खराब है"}])
    case = r.json()
    assert case["status"] == "disputed"
    assert case["demands"][0]["shown_label"] == "Disputed"
    assert case["demands"][0]["answer"] == "no"
    assert case["demands"][0]["note"] == "हैंडपंप अभी भी खराब है"

    # Answering again updates the one current answer instead of adding a second one.
    case = confirm(client, case["id"], [{"demand_id": first["id"], "answer": "yes"}]).json()
    assert case["demands"][0]["shown_label"] == "Addressed"
    assert count(db.Confirmation) == 1


def test_confirm_with_foreign_demand_id_is_400(client):
    mine = create(client)
    other = create(client)
    answers = [
        {"demand_id": mine["demands"][0]["id"], "answer": "yes"},
        {"demand_id": other["demands"][0]["id"], "answer": "yes"},
    ]
    r = confirm(client, mine["id"], answers)
    assert r.status_code == 400
    assert count(db.Confirmation) == 0  # nothing was saved, not even the valid answer


def test_new_report_clears_old_answers_and_draft(client):
    case = create(client)
    old_ids = {d["id"] for d in case["demands"]}
    confirm(client, case["id"], [{"demand_id": d["id"], "answer": "no"} for d in case["demands"]])
    client.post(f"/api/cases/{case['id']}/feedback")

    case = client.post(f"/api/cases/{case['id']}/report", json={"report": REPORT}).json()
    assert case["answered"] is False and case["status"] == "disposed"
    assert case["feedback_draft"] is None
    assert count(db.Confirmation) == 0 and count(db.Demand) == 3
    assert old_ids.isdisjoint(d["id"] for d in case["demands"])  # ids are never reused


def test_invalid_answer_is_422_with_hindi_detail(client):
    case = create(client)
    r = confirm(client, case["id"], [{"demand_id": case["demands"][0]["id"], "answer": "maybe"}])
    assert r.status_code == 422
    assert r.json()["detail"] == INVALID_INPUT_MSG
    assert "प्रारूप" not in INVALID_INPUT_MSG  # a plain word the citizen knows


# --- feedback and list -------------------------------------------------------------

def test_feedback_returns_draft_and_saves_it(client, fake):
    case = create(client)
    first = case["demands"][0]
    confirm(client, case["id"], [{"demand_id": first["id"], "answer": "no", "note": "मरम्मत नहीं हुई"}])

    r = client.post(f"/api/cases/{case['id']}/feedback")
    assert r.status_code == 200, r.text
    draft = r.json()["draft_hi"]
    assert draft.startswith("माननीय महोदय")
    assert client.get(f"/api/cases/{case['id']}").json()["feedback_draft"] == draft

    sent = fake.feedback_inputs[0]
    assert sent.complaint == COMPLAINT and sent.report == REPORT
    assert [i.final_label for i in sent.items] == ["Disputed", "Promised later", "Addressed"]
    assert sent.items[0].answer == "no" and sent.items[0].note == "मरम्मत नहीं हुई"


def test_changing_an_answer_clears_the_old_draft(client, fake):
    # An old draft may say the opposite of the new answer, so it must not be shown again.
    case = create(client)
    first = case["demands"][0]
    confirm(client, case["id"], [{"demand_id": first["id"], "answer": "no"}])
    assert client.post(f"/api/cases/{case['id']}/feedback").status_code == 200
    r = confirm(client, case["id"], [{"demand_id": first["id"], "answer": "yes"}])
    assert r.status_code == 200 and r.json()["feedback_draft"] is None


def test_answer_saved_while_the_draft_is_written_gives_409_and_no_draft(client, fake):
    # A slow model call: the citizen saves a new answer (through the API) before the draft is ready.
    # The draft was built from the OLD answer, so it must not be stored.
    case = create(client)
    first = case["demands"][0]
    confirm(client, case["id"], [{"demand_id": first["id"], "answer": "yes"}])
    fake.while_drafting = lambda: confirm(client, case["id"], [{"demand_id": first["id"], "answer": "no"}])

    r = client.post(f"/api/cases/{case['id']}/feedback")
    assert r.status_code == 409 and r.json() == {"detail": ANSWERS_CHANGED_MSG}
    after = client.get(f"/api/cases/{case['id']}").json()
    assert after["feedback_draft"] is None
    assert after["demands"][0]["answer"] == "no" and after["status"] == "disputed"

    # Asked again, the draft is built from the new answer and saved.
    fake.while_drafting = None
    r = client.post(f"/api/cases/{case['id']}/feedback")
    assert r.status_code == 200 and fake.feedback_inputs[-1].items[0].answer == "no"
    assert client.get(f"/api/cases/{case['id']}").json()["feedback_draft"] == r.json()["draft_hi"]


def test_note_changed_in_another_session_while_drafting_gives_409(client, fake):
    case = create(client)
    first = case["demands"][0]
    confirm(client, case["id"], [{"demand_id": first["id"], "answer": "no", "note": "हैंडपंप खराब है"}])

    def change_note():  # a second database session, as another request would use
        with db.SessionLocal() as other:
            other.get(db.Demand, first["id"]).confirmation.note = "हैंडपंप अब भी खराब है, पानी नहीं आता"
            other.commit()

    fake.while_drafting = change_note
    r = client.post(f"/api/cases/{case['id']}/feedback")
    assert r.status_code == 409
    assert client.get(f"/api/cases/{case['id']}").json()["feedback_draft"] is None


def test_saving_answers_clears_a_draft_saved_after_they_were_read(client):
    # The race the other way round: /confirm has read the case (no draft yet), then a /feedback call
    # saves its draft, then /confirm saves. Its "clear the draft" must still reach the database.
    case = create(client)
    with db.SessionLocal() as confirm_session:
        loaded = confirm_session.get(db.Case, case["id"])
        assert loaded.feedback_draft is None
        assert client.post(f"/api/cases/{case['id']}/feedback").status_code == 200
        clear_draft(loaded)  # what /confirm does before it commits
        confirm_session.commit()
    assert client.get(f"/api/cases/{case['id']}").json()["feedback_draft"] is None


def test_new_report_clears_a_draft_saved_while_it_was_checked(client, fake):
    # The report is re-checked (a slow model call) and a draft for the OLD report is saved meanwhile.
    case = create(client)
    fake.while_labelling = lambda: client.post(f"/api/cases/{case['id']}/feedback")
    r = client.post(f"/api/cases/{case['id']}/report", json={"report": REPORT})
    assert r.status_code == 200 and fake.feedback_inputs  # the draft really was made during the check
    assert client.get(f"/api/cases/{case['id']}").json()["feedback_draft"] is None


def test_feedback_items_carry_the_demand_type(client, fake):
    case = create(client)
    client.post(f"/api/cases/{case['id']}/feedback")
    assert [i.demand_type for i in fake.feedback_inputs[0].items] == [d["demand_type"] for d in case["demands"]]


def test_feedback_needs_a_report(client):
    case = create(client, report=None)
    assert client.post(f"/api/cases/{case['id']}/feedback").status_code == 400


def test_list_cases_newest_first(client):
    pending = create(client, report=None)
    disposed = create(client)
    r = client.get("/api/cases")
    assert r.status_code == 200
    items = r.json()
    assert [i["id"] for i in items] == [disposed["id"], pending["id"]]
    assert set(items[0]) == {
        "id", "title", "status", "synthetic", "created_at", "demand_count", "answered_count", "has_draft"}
    assert (items[0]["status"], items[0]["demand_count"]) == ("disposed", 3)
    assert (items[1]["status"], items[1]["demand_count"]) == ("pending", 0)
    assert (items[0]["answered_count"], items[0]["has_draft"]) == (0, False)
    assert (items[1]["answered_count"], items[1]["has_draft"]) == (0, False)


def test_list_cases_says_how_far_each_case_got(client):
    # The Home card resumes at the right step from these two fields (frontend/js/labels.js resumeFor).
    case = create(client)
    first = case["demands"][0]["id"]
    client.post(f"/api/cases/{case['id']}/confirm", json={"answers": [{"demand_id": first, "answer": "yes"}]})
    item = client.get("/api/cases").json()[0]
    assert (item["answered_count"], item["has_draft"]) == (1, False)
    client.post(f"/api/cases/{case['id']}/feedback")
    item = client.get("/api/cases").json()[0]
    assert (item["answered_count"], item["has_draft"]) == (1, True)
    # A new answer deletes the draft (it was written for the old answers), and the list says so.
    client.post(f"/api/cases/{case['id']}/confirm", json={"answers": [{"demand_id": first, "answer": "no"}]})
    assert client.get("/api/cases").json()[0]["has_draft"] is False


def test_photo_messages_name_no_sizes_or_file_types():
    # A first-time phone user knows neither "MB" nor "JPG"; the messages say what to do instead.
    for message in (PHOTO_TOO_LARGE_MSG, PHOTO_TYPE_MSG, PHOTO_SIZE_UNKNOWN_MSG):
        assert not re.search(r"[A-Za-z]", message), message
        assert "चुनें" in message


# --- photo OCR ---------------------------------------------------------------------

def test_ocr_without_ocr_provider_is_501(client):
    r = client.post("/api/ocr", files={"photo": ("report.png", PNG_BYTES, "image/png")})
    assert r.status_code == 501
    assert r.json()["detail"] == OCR_NEEDS_KEY_HI
    assert "AI" in r.json()["detail"] and "API key" not in r.json()["detail"]


def test_ocr_too_large_is_413(client):
    big = b"0" * (config.MAX_PHOTO_BYTES + 1)
    r = client.post("/api/ocr", files={"photo": ("report.jpg", big, "image/jpeg")})
    assert r.status_code == 413


def test_ocr_huge_upload_is_refused_from_its_content_length(client):
    # Declared as text/plain on purpose: the route itself would answer 400 for that type, so a 413
    # can only come from the size middleware, which refuses the body from its Content-Length header
    # before anything reads it.
    huge = b"0" * (config.MAX_PHOTO_BYTES + 200 * 1024)
    r = client.post("/api/ocr", files={"photo": ("report.txt", huge, "text/plain")})
    assert r.status_code == 413 and r.json()["detail"] == PHOTO_TOO_LARGE_MSG


def test_ocr_upload_without_content_length_is_411(client, fake):
    # A chunked body (a generator) has no Content-Length, so its size is unknown before reading it.
    # The photo inside is small and valid: without the middleware the route would answer 200.
    fake.supports_ocr = True
    boundary = "bharatsathi-test"
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="report.png"\r\n'
        "Content-Type: image/png\r\n\r\n".encode(),
        PNG_BYTES,
        f"\r\n--{boundary}--\r\n".encode(),
    ]
    r = client.post(
        "/api/ocr",
        content=(part for part in parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    assert "content-length" not in r.request.headers  # the request really was sent without a length
    assert r.status_code == 411 and isinstance(r.json()["detail"], str)


def test_ocr_wrong_type_is_400(client):
    r = client.post("/api/ocr", files={"photo": ("report.txt", b"not a photo", "text/plain")})
    assert r.status_code == 400


def test_ocr_declared_image_that_is_not_an_image_is_400(client, fake):
    fake.supports_ocr = True
    r = client.post("/api/ocr", files={"photo": ("report.png", b"not really a png", "image/png")})
    assert r.status_code == 400


def test_ocr_with_ocr_provider_returns_text(client, fake):
    fake.supports_ocr = True
    r = client.post("/api/ocr", files={"photo": ("report.webp", PNG_BYTES, "image/webp")})
    assert r.status_code == 200, r.text
    assert r.json() == {"text": REPORT, "unclear": False, "note_hi": ""}


# --- errors ------------------------------------------------------------------------

def test_provider_error_is_502_and_nothing_is_saved(client, fake):
    pending = create(client, report=None)
    fake.fail = True
    r = client.post("/api/cases", json={"complaint": COMPLAINT, "report": REPORT})
    assert r.status_code == 502
    assert r.json() == {"detail": FAIL_MESSAGE}
    assert count(db.Case) == 1  # only the pending case

    r = client.post(f"/api/cases/{pending['id']}/report", json={"report": REPORT})
    assert r.status_code == 502
    assert client.get(f"/api/cases/{pending['id']}").json()["status"] == "pending"


def test_unknown_llm_provider_setting_gives_citizens_hindi_only(temp_db, monkeypatch, caplog):
    # The real get_provider (no fake): a typo in .env must not show an English setting name to citizens.
    monkeypatch.setattr(config, "LLM_PROVIDER", "claude")
    app.dependency_overrides.clear()
    with TestClient(app) as c, caplog.at_level("WARNING"):
        responses = [c.get("/api/health"), c.post("/api/cases", json={"complaint": COMPLAINT, "report": REPORT})]
    for r in responses:
        assert r.status_code == 502
        assert r.json() == {"detail": "AI सेवा अभी चालू नहीं है। थोड़ी देर बाद फिर कोशिश करें।"}
    assert "LLM_PROVIDER" in caplog.text and "'claude'" in caplog.text  # the fix for the team is in the log
    assert count(db.Case) == 0


def test_unknown_case_is_404(client):
    assert client.get("/api/cases/999").status_code == 404
    assert client.post("/api/cases/999/report", json={"report": REPORT}).status_code == 404
    assert confirm(client, 999, []).status_code == 404
    assert client.post("/api/cases/999/feedback").status_code == 404
    assert isinstance(client.get("/api/cases/999").json()["detail"], str)


# --- seed --------------------------------------------------------------------------

def test_seed_loads_synthetic_cases_once(temp_db, tmp_path):
    folder = tmp_path / "cases"
    folder.mkdir()
    (folder / "dev_001.json").write_text(
        json.dumps({"id": "dev_001", "title": "हैंडपंप और नाली", "complaint": COMPLAINT, "report": REPORT}),
        encoding="utf-8",
    )
    (folder / "dev_002.json").write_text(
        json.dumps({"id": "dev_002", "complaint": "सड़क की मरम्मत कराई जाए।", "report": None}),
        encoding="utf-8",
    )
    files = sorted(folder.glob("*.json"))
    assert seed.load_cases(files, FakeProvider()) == 2
    assert seed.load_cases(files, FakeProvider()) == 0  # second run adds no duplicates

    with db.SessionLocal() as session:
        cases = session.scalars(select(db.Case).order_by(db.Case.id)).all()
        # Hindi titles only: the synthetic flag (Hindi badge in the app) marks demo cases, not an English prefix.
        assert [c.title for c in cases] == ["हैंडपंप और नाली", "सड़क की मरम्मत कराई जाए।"]
        assert all(c.synthetic for c in cases)
        assert len(cases[0].demands) == 3 and cases[0].provider == "fake"
        assert cases[1].report is None and cases[1].demands == []


def test_reseeding_removes_the_old_english_title_prefix(temp_db, tmp_path, capsys):
    # A database seeded by an older version has "[SYNTHETIC] " titles; re-seeding (no --reset) fixes them.
    with db.SessionLocal() as session:
        session.add_all([
            db.Case(title="[SYNTHETIC] हैंडपंप और नाली", complaint=COMPLAINT, synthetic=True),
            db.Case(title="[SYNTHETIC] ", complaint="सड़क की मरम्मत कराई जाए।", synthetic=True),
            # Not synthetic: a citizen's own case with the same text is never touched.
            db.Case(title="[SYNTHETIC] मेरी शिकायत", complaint=COMPLAINT, synthetic=False),
        ])
        session.commit()
    folder = tmp_path / "cases"
    folder.mkdir()
    for name, complaint in (("dev_001.json", COMPLAINT), ("dev_002.json", "सड़क की मरम्मत कराई जाए।")):
        (folder / name).write_text(json.dumps({"title": "नया शीर्षक", "complaint": complaint, "report": None}),
                                   encoding="utf-8")
    files = sorted(folder.glob("*.json"))

    assert seed.load_cases(files, FakeProvider()) == 0  # nothing added: both are duplicates
    assert "English prefix removed" in capsys.readouterr().out
    with db.SessionLocal() as session:
        titles = [c.title for c in session.scalars(select(db.Case).order_by(db.Case.id))]
    assert titles == ["हैंडपंप और नाली", db.default_title("सड़क की मरम्मत कराई जाए।"), "[SYNTHETIC] मेरी शिकायत"]
    assert count(db.Case) == 3

    assert seed.load_cases(files, FakeProvider()) == 0  # a second run changes nothing more
    assert "skip  dev_001.json: already in the database" in capsys.readouterr().out


# What an older seed stored: texts the current code no longer gives (here the action buttons on an
# information demand), on a report the case file no longer has.
STALE_DEMAND = dict(position=1, demand_hi="पुरानी माँग", demand_type="information", model_label="Addressed",
                    evidence_quote=None, evidence_status="not_required", rule_note=None,
                    explanation_hi="पुराना पाठ", next_step_hi="सही लगे तो 'हाँ हुआ' चुनें।")
OTHER_COMPLAINT = "सड़क की मरम्मत कराई जाए।"


def write_case_files(folder, *complaints):
    folder.mkdir()
    for i, complaint in enumerate(complaints, start=1):
        (folder / f"dev_{i:03d}.json").write_text(
            json.dumps({"title": "नया शीर्षक", "complaint": complaint, "report": REPORT}), encoding="utf-8")
    return sorted(folder.glob("*.json"))


def test_reseeding_re_runs_the_check_only_for_cases_with_no_answers(temp_db, tmp_path, capsys):
    with db.SessionLocal() as session:
        cases = [
            db.Case(title="[SYNTHETIC] हैंडपंप और नाली", complaint=COMPLAINT, report="पुरानी रिपोर्ट", synthetic=True,
                    feedback_draft="पुराना ड्राफ़्ट", demands=[db.Demand(**STALE_DEMAND)]),
            # The citizen answered: a new check would delete the answer, so this case is kept as it is.
            db.Case(title="[SYNTHETIC] सड़क", complaint=OTHER_COMPLAINT, report="पुरानी रिपोर्ट", synthetic=True,
                    demands=[db.Demand(**STALE_DEMAND, confirmation=db.Confirmation(answer="no", note="नहीं हुआ"))]),
            # Not synthetic: a citizen's own case with the same text is never touched.
            db.Case(title="मेरी शिकायत", complaint=COMPLAINT, report="पुरानी रिपोर्ट", demands=[db.Demand(**STALE_DEMAND)]),
        ]
        session.add_all(cases)
        session.commit()
        ids = [c.id for c in cases]
    files = write_case_files(tmp_path / "cases", COMPLAINT, OTHER_COMPLAINT)
    fake = FakeProvider()

    assert seed.load_cases(files, fake) == 0  # nothing added: both are duplicates
    assert fake.label_calls == 1  # one check, for the case with no answers
    out = capsys.readouterr().out
    assert "dev_001.json: already in the database, English prefix removed from 1 title(s), " \
           "check re-run for 1 case(s) with no answers" in out
    assert "dev_002.json: already in the database, English prefix removed from 1 title(s)\n" in out

    with db.SessionLocal() as session:
        refreshed, answered, mine = (session.get(db.Case, i) for i in ids)
        # The same result a new seed gives: the file's report, the provider's labels and texts.
        assert (refreshed.title, refreshed.report, refreshed.provider) == ("हैंडपंप और नाली", REPORT, "fake")
        assert refreshed.feedback_draft is None  # it was written for the old check
        assert [(d.demand_hi, d.model_label, d.evidence_status) for d in refreshed.demands] == \
            [(row[0], row[2], "found") for row in GOOD_ROWS]
        assert all(d.next_step_hi == "अगला कदम" for d in refreshed.demands)
        assert answered.title == "सड़क" and answered.report == "पुरानी रिपोर्ट"
        assert [(d.next_step_hi, d.confirmation.answer) for d in answered.demands] == \
            [(STALE_DEMAND["next_step_hi"], "no")]
        assert mine.report == "पुरानी रिपोर्ट" and [d.demand_hi for d in mine.demands] == ["पुरानी माँग"]
    assert count(db.Case) == 3 and count(db.Confirmation) == 1


def test_reseeding_keeps_the_old_check_when_the_provider_fails(temp_db, tmp_path, capsys):
    with db.SessionLocal() as session:
        session.add(db.Case(title="[SYNTHETIC] हैंडपंप और नाली", complaint=COMPLAINT, report="पुरानी रिपोर्ट",
                            synthetic=True, demands=[db.Demand(**STALE_DEMAND)]))
        session.commit()
    fake = FakeProvider()
    fake.fail = True
    assert seed.load_cases(write_case_files(tmp_path / "cases", COMPLAINT), fake) == 0
    assert f"error dev_001.json: check not re-run ({FAIL_MESSAGE})" in capsys.readouterr().out
    with db.SessionLocal() as session:
        case = session.scalars(select(db.Case)).one()
        assert case.title == "हैंडपंप और नाली"  # the title fix is still saved
        assert case.report == "पुरानी रिपोर्ट" and [d.demand_hi for d in case.demands] == ["पुरानी माँग"]
