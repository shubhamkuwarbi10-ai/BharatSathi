"""FastAPI app: the /api routes (see docs/ARCHITECTURE.md) and the static frontend.

Run from the project root with the venv's Python (README, "Run"):
    python -m uvicorn backend.main:app --reload   then open http://127.0.0.1:8000

Every route is a plain `def`, not `async def`: FastAPI runs it in a worker thread,
so a slow provider (LLM) call does not block other requests.
The only outbound call is through the provider. Nothing is ever submitted to any
portal: the citizen copies the feedback draft and submits it themselves.
"""
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Optional

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel
from pydantic_core import PydanticCustomError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import checker, config, db, messages_en, rules, tts
from .providers import get_provider, provider_model
from .providers.base import OCR_NEEDS_KEY_HI, Provider, ProviderError
from .schemas import Answer, FeedbackInput, FeedbackItem, OcrResult

PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}
FRONTEND_DIR = config.ROOT / "frontend"
# Shown to citizens: simple Hindi, and only a step they can take.
INVALID_INPUT_MSG = "भेजी गई जानकारी सही नहीं है। पेज दोबारा खोलकर फिर कोशिश करें।"
ANSWERS_CHANGED_MSG = "आपके जवाब बदल गए हैं। फ़ीडबैक दोबारा तैयार करें।"
# Photo messages name no file sizes or file types ("5 MB", "JPG"): a first-time phone user knows
# neither. They say what to do instead: pick another photo. The limits are in docs/ARCHITECTURE.md.
PHOTO_TYPE_MSG = "यह फोटो नहीं खुली। गैलरी से कागज़ की फोटो चुनें।"
PHOTO_TOO_LARGE_MSG = "यह फोटो बहुत बड़ी है। कोई दूसरी फोटो चुनें।"
PHOTO_SIZE_UNKNOWN_MSG = "फोटो ठीक से नहीं पहुँची। फोटो दोबारा चुनें।"
# Text that is not valid Unicode (a lone surrogate, or bytes that are not UTF-8) cannot be saved.
BROKEN_TEXT_MSG = "पाठ के कुछ अक्षर ठीक से नहीं पहुँचे। पाठ दोबारा लिखें या पेस्ट करें, फिर कोशिश करें।"
SAVE_AGAIN_MSG = "आपके जवाब अभी सहेजे नहीं जा सके। फिर से कोशिश करें।"
NOT_FOUND_MSG = "यह शिकायत नहीं मिली।"
OTHER_DEMANDS_MSG = "एक या अधिक माँगें इस शिकायत की नहीं हैं। पेज दोबारा खोलें।"
EMPTY_COMPLAINT_MSG = "शिकायत का पाठ खाली है। कृपया अपनी शिकायत लिखें या पेस्ट करें।"
EMPTY_REPORT_MSG = "रिपोर्ट का पाठ खाली है। कृपया विभाग की रिपोर्ट पेस्ट करें।"
EMPTY_PHOTO_MSG = "फोटो खाली है। दोबारा फोटो लें।"
REPORT_FIRST_MSG = "पहले विभाग की रिपोर्ट जोड़ें, फिर फ़ीडबैक बनाएं।"
TOO_LONG_TEMPLATE = "{what} बहुत लंबा है ({limit} अक्षरों से कम रखें)।"  # the 413 for a too-long text
COMPLAINT_WHAT = "शिकायत का पाठ"
REPORT_WHAT = "रिपोर्ट का पाठ"
# A note says what really happened on ONE demand: a few lines. 2,000 characters (about a page of Hindi)
# is far more than that and keeps the feedback draft and the model prompt short. The note box's maxlength
# in frontend/js/screens/demand.js must be the same number (tests/test_api_hardening.py checks it).
MAX_NOTE_CHARS = 2_000
NOTE_WHAT = "आपका लिखा पाठ"  # the note, in the 413 message
MAX_DB_ID = 2**63 - 1  # SQLite's largest integer: no case can have a larger id
SAVE_TRIES = 3  # a save that loses a race (see confirm) is read and written again, at most this often
UPLOAD_SLACK = 64 * 1024  # room for the multipart headers around the photo


# ---------------------------------------------------------------------------
# Request and response shapes (the JSON in docs/ARCHITECTURE.md)
# ---------------------------------------------------------------------------

def valid_unicode(text: str) -> str:
    """Refuse a lone surrogate (JSON "\\ud800"): SQLite cannot store it, so the save failed with a plain
    500, sometimes after the whole check had run. Checked while the request is read, before any route code."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise PydanticCustomError("broken_text", "text is not valid Unicode") from None
    return text


UserText = Annotated[str, AfterValidator(valid_unicode)]  # every text a citizen sends


class CaseCreate(BaseModel):
    complaint: UserText
    report: Optional[UserText] = None
    title: Optional[UserText] = None


class ReportIn(BaseModel):
    report: UserText


class AnswerIn(BaseModel):
    demand_id: int
    answer: Answer  # yes / no / unknown
    note: UserText = ""


class ConfirmIn(BaseModel):
    answers: list[AnswerIn]


class DemandOut(BaseModel):
    id: int
    position: int
    demand_hi: str
    demand_type: str
    model_label: str
    shown_label: str  # computed by rules.shown_label(), never stored
    evidence_quote: Optional[str]
    evidence_status: str
    rule_note: Optional[str]
    explanation_hi: str
    next_step_hi: str
    answer: Optional[str]
    note: str


class CaseOut(BaseModel):
    id: int
    title: str
    created_at: datetime
    synthetic: bool
    status: str  # computed by rules.case_status(), never stored
    complaint: str
    report: Optional[str]
    report_unclear: bool
    provider: Optional[str]
    retried: bool
    answered: bool
    feedback_draft: Optional[str]
    demands: list[DemandOut]


class CaseListItem(BaseModel):
    id: int
    title: str
    status: str
    synthetic: bool
    created_at: datetime
    demand_count: int
    # For the Home card's one "resume" button: how many demands have a saved answer, and whether a
    # feedback draft is stored. Read-only; both come from the same case_out() as GET /api/cases/{id}.
    answered_count: int
    has_draft: bool


class FeedbackOut(BaseModel):
    draft_hi: str


class HealthOut(BaseModel):
    provider: str
    model: Optional[str]
    ocr: bool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_provider_dep() -> Provider:
    """The checker provider for this request. Tests replace this with a fake provider."""
    return get_provider()


def demand_out(d: db.Demand) -> DemandOut:
    answer = d.confirmation.answer if d.confirmation else None
    return DemandOut(
        id=d.id,
        position=d.position,
        demand_hi=d.demand_hi,
        demand_type=d.demand_type,
        model_label=d.model_label,
        shown_label=rules.shown_label(d.model_label, d.evidence_status, answer),
        evidence_quote=d.evidence_quote,
        evidence_status=d.evidence_status,
        rule_note=d.rule_note,
        explanation_hi=d.explanation_hi,
        next_step_hi=d.next_step_hi,
        answer=answer,
        note=d.confirmation.note if d.confirmation else "",
    )


def case_out(case: db.Case) -> CaseOut:
    """Build the Case JSON. Labels and status are computed here on every read."""
    demands = [demand_out(d) for d in case.demands]
    answered = any(d.answer is not None for d in demands)  # any confirmation for this case
    status = rules.case_status(case.report is not None, [d.shown_label for d in demands], [d.answer for d in demands])
    return CaseOut(
        id=case.id,
        title=case.title,
        created_at=case.created_at,
        synthetic=case.synthetic,
        status=status,
        complaint=case.complaint,
        report=case.report,
        report_unclear=case.report_unclear,
        provider=case.provider,
        retried=case.retried,
        answered=answered,
        feedback_draft=case.feedback_draft,
        demands=demands,
    )


def get_case_or_404(session: Session, case_id: int) -> db.Case:
    # Ids start at 1, and SQLite cannot even look up one above MAX_DB_ID (OverflowError, a plain 500).
    case = session.get(db.Case, case_id) if 1 <= case_id <= MAX_DB_ID else None
    if case is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND_MSG)
    return case


def saved_answers(case: db.Case) -> tuple:
    """What a feedback draft is built from: the report and each demand's saved answer and note.

    Demand ids change when the report is replaced, so a new report also counts as a change.
    """
    return case.report, [
        (d.id, d.confirmation.answer, d.confirmation.note) if d.confirmation else (d.id, None, "")
        for d in case.demands
    ]


def clear_draft(case: db.Case) -> None:
    """Delete the feedback draft, because the answers it was written from are changing.

    The column is written even when it already looks empty in this request: a slow /feedback
    call may have saved a draft after this request read the case, and that draft must go too.
    """
    case.feedback_draft = None
    flag_modified(case, "feedback_draft")  # force the UPDATE even if the value seems unchanged


def check_length(text: str, what: str, limit: Optional[int] = None) -> None:
    limit = limit or config.MAX_TEXT_CHARS  # complaints and reports; notes pass MAX_NOTE_CHARS
    if len(text) > limit:
        raise HTTPException(status_code=413, detail=TOO_LONG_TEMPLATE.format(what=what, limit=limit))


def save_answers(case: db.Case, answers: list[AnswerIn]) -> None:
    """Put the citizen's answers on the case's demands and clear the draft. Nothing is committed here."""
    by_id = {d.id: d for d in case.demands}
    # Check every id first, so a bad request changes nothing.
    if any(a.demand_id not in by_id for a in answers):
        raise HTTPException(status_code=400, detail=OTHER_DEMANDS_MSG)
    for a in answers:
        demand = by_id[a.demand_id]
        if demand.confirmation is None:
            demand.confirmation = db.Confirmation(answer=a.answer, note=a.note.strip())
        else:  # one current answer per demand: update it
            saved = demand.confirmation
            saved.answer, saved.note, saved.created_at = a.answer, a.note.strip(), db.now()
            # Written even when they look unchanged: another save may have changed the row since it was
            # read here, and what is stored must be one request's full answer set, never a mix of two.
            flag_modified(saved, "answer")
            flag_modified(saved, "note")
    # An old draft may now say the opposite of the new answers: the citizen makes a fresh one.
    clear_draft(case)


def check_and_save(case: db.Case, report: str, provider: Provider) -> None:
    # The check runs BEFORE anything changes: if the provider fails (ProviderError -> 502),
    # the session is never committed, so the case keeps its old report and answers.
    result = checker.check_case(case.complaint, report, provider)
    db.save_check(case, report, result)
    clear_draft(case)  # also a draft that a /feedback call saved while this (slow) check ran


def sniff_image(data: bytes) -> Optional[str]:
    """The real image type from the file's first bytes; the browser's declared type is not trusted."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


# ---------------------------------------------------------------------------
# App, error handlers and routes
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()  # create the tables on startup if they do not exist
    yield


app = FastAPI(title="BharatSathi", lifespan=lifespan)
# Compress responses (JS, CSS, JSON) for slow phone networks: the vendored three.js drops from
# about 2.2 MB to about 430 KB. Small replies are not worth compressing.
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def limit_photo_upload(request: Request, call_next):
    # The whole multipart body is received before the /api/ocr route runs, so a huge upload
    # is refused here, from its Content-Length header, before it is read at all.
    if request.method == "POST" and request.url.path == "/api/ocr":
        length = request.headers.get("content-length", "")
        if not length.isdigit():
            return JSONResponse(status_code=411, content={"detail": messages_en.pick(request, PHOTO_SIZE_UNKNOWN_MSG)})
        if int(length) > config.MAX_PHOTO_BYTES + UPLOAD_SLACK:
            return JSONResponse(status_code=413, content={"detail": messages_en.pick(request, PHOTO_TOO_LARGE_MSG)})
    return await call_next(request)


@app.exception_handler(ProviderError)
async def provider_error_handler(request: Request, exc: ProviderError) -> JSONResponse:
    # The provider's message is written for the user already, so pass it on as is.
    return JSONResponse(status_code=502, content={"detail": messages_en.pick(request, str(exc))})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Keep the API promise that "detail" is one Hindi message; "errors" helps developers debug. The input
    # is not echoed: it may be megabytes long, or hold a lone surrogate that cannot be written as JSON
    # (this handler itself then failed with a plain 500).
    errors = [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
    broken = any(e["type"] == "broken_text" for e in errors)
    detail = messages_en.pick(request, BROKEN_TEXT_MSG if broken else INVALID_INPUT_MSG)
    return JSONResponse(status_code=422, content={"detail": detail, "errors": errors})


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # FastAPI answers a body that is not UTF-8 with an English 400. It is broken text, like a lone surrogate.
    if isinstance(exc.__cause__, UnicodeDecodeError):
        return JSONResponse(status_code=422, content={"detail": messages_en.pick(request, BROKEN_TEXT_MSG)})
    exc.detail = messages_en.pick(request, exc.detail)  # English only with X-Lang: en, and only a known message
    return await http_exception_handler(request, exc)  # FastAPI's own handler for everything else


@app.get("/api/health", response_model=HealthOut)
def health(provider: Provider = Depends(get_provider_dep)):
    # The Claude provider uses config.LLM_MODEL; the offline rules have no model.
    return HealthOut(provider=provider.name, model=provider_model(provider), ocr=provider.supports_ocr)


@app.post("/api/cases", status_code=201, response_model=CaseOut)
def create_case(
    body: CaseCreate,
    request: Request,
    session: Session = Depends(db.get_session),
    provider: Provider = Depends(get_provider_dep),
):
    complaint = body.complaint.strip()
    if not complaint:
        raise HTTPException(status_code=400, detail=EMPTY_COMPLAINT_MSG)
    report = (body.report or "").strip()
    check_length(complaint, COMPLAINT_WHAT)
    check_length(report, REPORT_WHAT)
    title = (body.title or "").strip() or db.default_title(complaint)
    case = db.Case(title=title[:200], complaint=complaint)
    if report:  # no report yet -> the case stays "pending"
        check_and_save(case, report, provider)
    session.add(case)
    session.commit()
    return messages_en.case_for(request, case_out(case))


@app.get("/api/cases", response_model=list[CaseListItem])
def list_cases(request: Request, session: Session = Depends(db.get_session)):
    # selectinload fetches all demands and answers in two extra queries, not one per case.
    stmt = (
        select(db.Case)
        .options(selectinload(db.Case.demands).selectinload(db.Demand.confirmation))
        .order_by(db.Case.id.desc())  # newest first
    )
    items = []
    for case in session.scalars(stmt):
        # The same case_out as GET /api/cases/{id}: the status reads the shown labels AND the answers,
        # so the list can never show "resolved" for a case the citizen has not answered हाँ on everywhere.
        full = case_out(case)
        items.append(
            CaseListItem(
                id=case.id,
                title=messages_en.case_title(request, case.title),
                status=full.status,
                synthetic=case.synthetic,
                created_at=case.created_at,
                demand_count=len(full.demands),
                answered_count=sum(1 for d in full.demands if d.answer is not None),
                has_draft=full.feedback_draft is not None,
            )
        )
    return items


@app.get("/api/cases/{case_id}", response_model=CaseOut)
def get_case(case_id: int, request: Request, session: Session = Depends(db.get_session)):
    return messages_en.case_for(request, case_out(get_case_or_404(session, case_id)))


@app.post("/api/cases/{case_id}/report", response_model=CaseOut)
def add_report(
    case_id: int,
    body: ReportIn,
    request: Request,
    session: Session = Depends(db.get_session),
    provider: Provider = Depends(get_provider_dep),
):
    case = get_case_or_404(session, case_id)
    report = body.report.strip()
    if not report:
        raise HTTPException(status_code=400, detail=EMPTY_REPORT_MSG)
    check_length(report, REPORT_WHAT)
    check_and_save(case, report, provider)  # replaces old demands and clears old answers
    session.commit()
    return messages_en.case_for(request, case_out(case))


@app.post("/api/ocr", response_model=OcrResult)
def ocr(photo: UploadFile = File(...), provider: Provider = Depends(get_provider_dep)):
    if photo.content_type not in PHOTO_TYPES:
        raise HTTPException(status_code=400, detail=PHOTO_TYPE_MSG)
    # Read at most one byte more than the limit: enough to know the photo is too large.
    data = photo.file.read(config.MAX_PHOTO_BYTES + 1)
    if len(data) > config.MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail=PHOTO_TOO_LARGE_MSG)
    if not data:
        raise HTTPException(status_code=400, detail=EMPTY_PHOTO_MSG)
    media_type = sniff_image(data)
    if media_type is None:
        raise HTTPException(status_code=400, detail=PHOTO_TYPE_MSG)
    if not provider.supports_ocr:
        raise HTTPException(status_code=501, detail=OCR_NEEDS_KEY_HI)
    return provider.extract_text(data, media_type)


@app.post("/api/cases/{case_id}/confirm", response_model=CaseOut)
def confirm(case_id: int, body: ConfirmIn, request: Request, session: Session = Depends(db.get_session)):
    for a in body.answers:  # before anything is read: a too-long note saves nothing
        check_length(a.note.strip(), NOTE_WHAT, MAX_NOTE_CHARS)
    for _ in range(SAVE_TRIES):
        case = get_case_or_404(session, case_id)
        try:
            save_answers(case, body.answers)
            session.commit()
        except (IntegrityError, StaleDataError):
            # IntegrityError: two FIRST saves for one case at the same moment: both read "no answer yet", and
            # the other one inserted its rows first (one row per demand). Undo ours, read its rows and write
            # ours over them, as with two updates: one full answer set wins, and neither request gets a 500.
            # StaleDataError: a new report replaced the demands after this save read them (the UPDATE found
            # no row). Read again: the next try answers the Hindi 400 for demands that are gone.
            session.rollback()
            continue
        return messages_en.case_for(request, case_out(case))
    raise HTTPException(status_code=409, detail=SAVE_AGAIN_MSG)


@app.post("/api/cases/{case_id}/feedback", response_model=FeedbackOut)
def feedback(
    case_id: int,
    session: Session = Depends(db.get_session),
    provider: Provider = Depends(get_provider_dep),
):
    case = get_case_or_404(session, case_id)
    if case.report is None:
        raise HTTPException(status_code=400, detail=REPORT_FIRST_MSG)
    used = saved_answers(case)  # the draft below is built from exactly these answers
    items = []
    for d in case.demands:
        out = demand_out(d)
        items.append(
            FeedbackItem(
                demand_hi=out.demand_hi,
                demand_type=out.demand_type,
                # The citizen will paste this on the official portal, so use only what the
                # code verified: the shown label, and the quote only if it was found.
                final_label=out.shown_label,
                evidence_quote=out.evidence_quote if out.evidence_status == "found" else None,
                answer=out.answer,
                note=out.note,
            )
        )
    data = FeedbackInput(complaint=case.complaint, report=case.report, items=items)
    # Nothing is written yet. End this read: no database connection is held during the slow
    # model call, and the rows loaded so far are forgotten, so they are read again fresh below.
    session.rollback()
    draft = provider.draft_feedback(data)

    # A model call takes seconds; the citizen may have saved other answers meanwhile. Write the
    # draft first (on SQLite this takes the write lock, so no answer can be saved between the
    # check and the commit), then keep it only if the answers are still the ones it was built from.
    case = get_case_or_404(session, case_id)
    case.feedback_draft = draft
    session.flush()
    if saved_answers(case) != used:
        session.rollback()  # never store a draft that may contradict the saved answers
        raise HTTPException(status_code=409, detail=ANSWERS_CHANGED_MSG)
    session.commit()
    return FeedbackOut(draft_hi=draft)


# Hindi read-aloud with the optional Piper voice (GET/POST /api/tts): its own file, backend/tts.py.
app.include_router(tts.router)

# Mounted LAST: the routes above are matched first, so /api/... and /docs keep working.
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
