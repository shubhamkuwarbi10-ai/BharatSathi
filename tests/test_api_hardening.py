"""The API answers odd but possible requests with JSON {"detail": "<Hindi>"}, never a plain-text 500.

Found by the live adversarial test (2026-12-28): two first-time saves of one case at the same moment,
a citizen note with no length limit, text that is not valid Unicode (a lone surrogate "\\ud800", bytes
that are not UTF-8) and a case id too large for SQLite. docs/ARCHITECTURE.md promises Hindi errors.
Synthetic text only; the provider is a fake, so no test calls a real API.
"""
import json
import re
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError

from backend import config, db, main
from backend.main import (BROKEN_TEXT_MSG, INVALID_INPUT_MSG, MAX_NOTE_CHARS, SAVE_AGAIN_MSG, AnswerIn, app,
                          get_provider_dep, save_answers)
from backend.providers.base import Provider
from backend.schemas import LabelledDemand, LabelOutput

COMPLAINT = "हमारे गाँव का हैंडपंप खराब है, उसकी मरम्मत कराई जाए। गली की नाली साफ कराई जाए। राशन कार्ड सूची दी जाए।"
REPORT = ("शिकायत की जाँच की गई। हैंडपंप की मरम्मत करा दी गई है। नाली की सफाई हेतु बजट मिलने पर कार्य कराया जाएगा। "
          "राशन कार्ड सूची ग्राम पंचायत कार्यालय में उपलब्ध है।")
ROWS = [  # (demand, type, label, quote): every quote is in REPORT word for word
    ("हैंडपंप की मरम्मत", "action", "Unverified", "हैंडपंप की मरम्मत करा दी गई है"),
    ("नाली की सफाई", "action", "Promised later", "बजट मिलने पर कार्य कराया जाएगा"),
    ("राशन कार्ड सूची", "information", "Addressed", "राशन कार्ड सूची ग्राम पंचायत कार्यालय में उपलब्ध है"),
]
LONE = "\ud800"  # a lone surrogate: Python and JSON allow it, UTF-8 (and so SQLite) cannot hold it
OUT_OF_RANGE_IDS = [2**63, 2**64, 10**20, -(2**63) - 1, 0, -1, 2**63 - 1]  # the last is valid but unused


class FakeProvider(Provider):
    name = "fake"

    def __init__(self):
        self.label_calls = 0

    def split_demands(self, complaint):
        return [row[0] for row in ROWS]

    def label_demands(self, complaint, report, demands, retry_hint=None):
        self.label_calls += 1
        return LabelOutput(demands=[
            LabelledDemand(id=i, demand_hi=demands[i - 1], demand_type=dtype, label=label, evidence_quote=quote,
                           explanation_hi="सरल व्याख्या", next_step_hi="अगला कदम")
            for i, (_, dtype, label, quote) in enumerate(ROWS, start=1)])

    def draft_feedback(self, data):
        return "फ़ीडबैक: " + "; ".join(item.note for item in data.items)


@pytest.fixture
def fake():
    return FakeProvider()


@pytest.fixture
def client(tmp_path, fake):
    db.configure(f"sqlite:///{(tmp_path / 'hardening.db').as_posix()}")  # a file: two connections can race
    db.init_db()
    app.dependency_overrides[get_provider_dep] = lambda: fake
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    db.configure(config.DATABASE_URL)  # close the temp file; no file is created here


def create(client, report=REPORT):
    r = client.post("/api/cases", json={"complaint": COMPLAINT, "report": report})
    assert r.status_code == 201, r.text
    return r.json()


def confirm(client, case_id, answers):
    return client.post(f"/api/cases/{case_id}/confirm", json={"answers": answers})


def raw_post(client, path, payload):
    # json.dumps escapes every non-ASCII character, so a lone surrogate travels as the six characters
    # \ud800, the way a browser's JSON.stringify sends it.
    return client.post(path, content=json.dumps(payload).encode("ascii"), headers={"Content-Type": "application/json"})


def count(model) -> int:
    with db.SessionLocal() as session:
        return session.scalar(select(func.count()).select_from(model))


def saved_answers(client, case_id):
    return [d["answer"] for d in client.get(f"/api/cases/{case_id}").json()["demands"]]


def assert_hindi_error(r, status, detail=None):
    assert r.status_code == status, r.text[:300]
    assert r.headers["content-type"].startswith("application/json")
    got = r.json()["detail"]
    assert isinstance(got, str) and re.search("[\u0900-\u097F]", got), got
    if detail is not None:
        assert got == detail


# --- 1. two first-time saves of one case at the same moment ----------------------------------------------

def test_two_first_saves_at_once_both_succeed_and_one_full_answer_set_wins(client):
    case = create(client)
    ids = [d["id"] for d in case["demands"]]
    both_read = threading.Barrier(2, timeout=10)
    this_thread = threading.local()
    clashes = []

    def hold_first_write(session, flush_context, instances):
        # Each request's first write waits for the other request: both have then read "no answer yet",
        # as in the live test, but every time instead of by chance.
        if not getattr(this_thread, "waited", False):
            this_thread.waited = True
            both_read.wait()

    def note_clash(context):
        if isinstance(context.sqlalchemy_exception, IntegrityError):
            clashes.append(context.sqlalchemy_exception)

    results = {}

    def send(answer):
        try:
            results[answer] = confirm(client, case["id"], [{"demand_id": i, "answer": answer} for i in ids])
        except Exception as exc:  # the test client re-raises a server error (a browser gets a plain 500)
            results[answer] = exc

    event.listen(db.SessionLocal, "before_flush", hold_first_write)
    event.listen(db.engine, "handle_error", note_clash)
    try:
        threads = [threading.Thread(target=send, args=(answer,)) for answer in ("yes", "no")]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
    finally:
        event.remove(db.SessionLocal, "before_flush", hold_first_write)
        event.remove(db.engine, "handle_error", note_clash)

    assert clashes, "no race: neither save ran into the other one's answer rows"
    assert sorted(results) == ["no", "yes"]
    for answer, r in results.items():
        assert getattr(r, "status_code", None) == 200, (answer, r if isinstance(r, Exception) else r.text[:200])
    assert saved_answers(client, case["id"]) in (["yes"] * 3, ["no"] * 3)  # one request's full set
    assert count(db.Confirmation) == 3


def test_a_save_writes_its_whole_answer_set_over_answers_saved_after_it_read_them(client):
    case = create(client)
    ids = [d["id"] for d in case["demands"]]
    assert confirm(client, case["id"], [{"demand_id": i, "answer": "yes"} for i in ids]).status_code == 200
    with db.SessionLocal() as slow:  # a save that has read the case and every answer ...
        loaded = slow.get(db.Case, case["id"])
        assert [d.confirmation.answer for d in loaded.demands] == ["yes"] * 3
        meanwhile = [{"demand_id": i, "answer": a} for i, a in zip(ids, ["no", "no", "unknown"])]
        assert confirm(client, case["id"], meanwhile).status_code == 200  # ... when another one lands
        save_answers(loaded, [AnswerIn(demand_id=i, answer=a) for i, a in zip(ids, ["yes", "yes", "no"])])
        slow.commit()
    # Its full set, not a mix: "yes" looked unchanged to it, but must still overwrite the other "no".
    assert saved_answers(client, case["id"]) == ["yes", "yes", "no"]


def test_answers_for_demands_a_new_report_replaced_meanwhile_are_a_hindi_400(client):
    # A new report that lands between this save's read and its write deletes the demands it answers: the
    # UPDATE matches no row (StaleDataError, a plain 500 before). The retry reads the case again.
    case = create(client)
    ids = [d["id"] for d in case["demands"]]
    assert confirm(client, case["id"], [{"demand_id": i, "answer": "yes"} for i in ids]).status_code == 200
    armed = [True]

    def new_report_lands(session, flush_context, instances):
        if armed[0]:  # the save's first write only
            armed[0] = False
            with db.SessionLocal() as other:  # what POST /report does to the old demands and their answers
                other.get(db.Case, case["id"]).demands = []
                other.commit()

    event.listen(db.SessionLocal, "before_flush", new_report_lands)
    try:
        r = confirm(client, case["id"], [{"demand_id": i, "answer": "no"} for i in ids])
    finally:
        event.remove(db.SessionLocal, "before_flush", new_report_lands)
    assert not armed[0]  # the report really landed in between
    assert_hindi_error(r, 400)
    assert count(db.Confirmation) == 0


def test_a_save_that_keeps_clashing_is_a_hindi_409_and_saves_nothing(client, monkeypatch):
    case = create(client)

    def always_clash(case, answers):
        raise IntegrityError("INSERT INTO confirmations ...", {}, Exception("UNIQUE constraint failed"))

    monkeypatch.setattr(main, "save_answers", always_clash)
    r = confirm(client, case["id"], [{"demand_id": case["demands"][0]["id"], "answer": "yes"}])
    assert_hindi_error(r, 409, SAVE_AGAIN_MSG)
    assert count(db.Confirmation) == 0


# --- 2. the citizen's note has a length limit --------------------------------------------------------------

@pytest.mark.parametrize("length", [MAX_NOTE_CHARS + 1, 2_000_000])
def test_a_note_over_the_limit_is_a_hindi_413_and_saves_nothing(client, length):
    case = create(client)
    first, second = (d["id"] for d in case["demands"][:2])
    r = confirm(client, case["id"], [{"demand_id": first, "answer": "no", "note": "हैंडपंप अभी भी खराब है"},
                                     {"demand_id": second, "answer": "no", "note": "न" * length}])
    assert_hindi_error(r, 413)
    assert str(MAX_NOTE_CHARS) in r.json()["detail"]
    assert count(db.Confirmation) == 0  # all or nothing: not even the short note


def test_a_note_of_exactly_the_limit_is_saved_once_trimmed(client):
    case = create(client)
    note = "  " + "न" * MAX_NOTE_CHARS + "\n"  # the spaces around it are trimmed before the limit counts
    r = confirm(client, case["id"], [{"demand_id": case["demands"][0]["id"], "answer": "no", "note": note}])
    assert r.status_code == 200, r.text[:200]
    assert len(r.json()["demands"][0]["note"]) == MAX_NOTE_CHARS


def test_the_note_box_allows_exactly_as_many_characters_as_the_server():
    source = (config.ROOT / "frontend" / "js" / "screens" / "demand.js").read_text(encoding="utf-8")
    number = re.search(r"const MAX_NOTE_CHARS = ([\d_]+);", source)
    assert number and int(number.group(1).replace("_", "")) == MAX_NOTE_CHARS
    assert re.search(r'el\("textarea", \{[^}]*\bmaxlength: MAX_NOTE_CHARS\b', source)  # and the box uses it


# --- 3. text that is not valid Unicode, and ids SQLite cannot hold ---------------------------------------

@pytest.mark.parametrize("field", ["complaint", "report", "title"])
def test_a_new_case_with_broken_text_is_a_hindi_422_before_any_check(client, fake, field):
    payload = {"complaint": COMPLAINT, "report": REPORT, "title": "हैंडपंप"}
    payload[field] += LONE
    assert_hindi_error(raw_post(client, "/api/cases", payload), 422, BROKEN_TEXT_MSG)
    assert fake.label_calls == 0 and count(db.Case) == 0


def test_a_report_with_broken_text_is_a_hindi_422_before_any_check(client, fake):
    case = create(client, report=None)
    r = raw_post(client, f"/api/cases/{case['id']}/report", {"report": REPORT + LONE})
    assert_hindi_error(r, 422, BROKEN_TEXT_MSG)
    assert fake.label_calls == 0 and client.get(f"/api/cases/{case['id']}").json()["status"] == "pending"


def test_a_note_with_broken_text_is_a_hindi_422_and_saves_nothing(client):
    case = create(client)
    first, second = (d["id"] for d in case["demands"][:2])
    r = raw_post(client, f"/api/cases/{case['id']}/confirm", {"answers": [
        {"demand_id": first, "answer": "yes", "note": ""}, {"demand_id": second, "answer": "no", "note": "a" + LONE}]})
    assert_hindi_error(r, 422, BROKEN_TEXT_MSG)
    assert count(db.Confirmation) == 0


@pytest.mark.parametrize("item", [{"answer": LONE}, {"demand_id": LONE}])
def test_broken_text_in_a_field_that_is_wrong_anyway_is_still_a_hindi_422(client, item):
    # The validation handler used to echo the input back, and a lone surrogate cannot be written as JSON.
    case = create(client)
    answer = {"demand_id": case["demands"][0]["id"], "answer": "no", **item}
    r = raw_post(client, f"/api/cases/{case['id']}/confirm", {"answers": [answer]})
    assert_hindi_error(r, 422, INVALID_INPUT_MSG)


def test_a_body_that_is_not_utf8_is_a_hindi_422(client):
    r = client.post("/api/cases", content=b'{"complaint": "\xff\xfe"}', headers={"Content-Type": "application/json"})
    assert_hindi_error(r, 422, BROKEN_TEXT_MSG)
    assert count(db.Case) == 0


def test_an_emoji_sent_as_a_surrogate_pair_is_fine(client):
    # JSON.stringify sends an emoji as a PAIR of surrogates ("\ud83d\ude4f"): that is valid text.
    case = create(client)
    r = raw_post(client, f"/api/cases/{case['id']}/confirm", {"answers": [
        {"demand_id": case["demands"][0]["id"], "answer": "no", "note": "धन्यवाद \U0001F64F"}]})
    assert r.status_code == 200 and r.json()["demands"][0]["note"] == "धन्यवाद \U0001F64F"


@pytest.mark.parametrize("case_id", OUT_OF_RANGE_IDS)
def test_an_id_no_case_can_have_is_a_hindi_404_on_every_route(client, case_id):
    for r in (client.get(f"/api/cases/{case_id}"),
              client.post(f"/api/cases/{case_id}/report", json={"report": REPORT}),
              confirm(client, case_id, []),
              client.post(f"/api/cases/{case_id}/feedback")):
        assert_hindi_error(r, 404)
