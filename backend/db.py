"""Database tables (SQLAlchemy 2.0) and the session the API uses.

Three tables:
- cases:         one grievance: complaint, disposal report, feedback draft
- demands:       the checker's result for each demand in the complaint
- confirmations: the citizen's current answer for one demand (at most one per demand)

The case status is NOT stored. main.py computes it from these rows on every read.
"""
from datetime import datetime
from typing import Iterator, Optional

from sqlalchemy import ForeignKey, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from . import config
from .schemas import CheckResult


def now() -> datetime:
    # Local time without microseconds, shown in the API as e.g. 2026-12-27T10:00:00.
    return datetime.now().replace(microsecond=0)


TITLE_CHARS = 40  # a default case title is at most this long, plus "…"


def default_title(complaint: str) -> str:
    """First ~40 characters of the complaint, cut at a word so no Hindi word is broken."""
    text = " ".join(complaint.split())
    if len(text) <= TITLE_CHARS:
        return text
    cut = text[:TITLE_CHARS]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut + "…"


class Base(DeclarativeBase):
    pass


class Case(Base):
    __tablename__ = "cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    complaint: Mapped[str] = mapped_column(Text)
    report: Mapped[Optional[str]] = mapped_column(Text)  # None = no report yet (status "pending")
    report_unclear: Mapped[bool] = mapped_column(default=False)
    provider: Mapped[Optional[str]] = mapped_column(String(50))  # who ran the check, e.g. "offline"
    retried: Mapped[bool] = mapped_column(default=False)  # True if the evidence retry was used
    synthetic: Mapped[bool] = mapped_column(default=False)  # True for demo cases from data/cases
    feedback_draft: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)

    # delete-orphan: a demand removed from this list is deleted from the table too.
    demands: Mapped[list["Demand"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", order_by="Demand.position"
    )


class Demand(Base):
    __tablename__ = "demands"
    # Never reuse the id of a deleted demand, so an answer sent from an old page
    # (before the report was re-checked) can never land on a new demand.
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    position: Mapped[int]  # 1-based order in the complaint
    demand_hi: Mapped[str] = mapped_column(Text)
    demand_type: Mapped[str] = mapped_column(String(20))  # information / action
    # The checker's label after the code rules, before the citizen answers.
    model_label: Mapped[str] = mapped_column(String(30))
    evidence_quote: Mapped[Optional[str]] = mapped_column(Text)
    evidence_status: Mapped[str] = mapped_column(String(20))  # found / not_required / not_found
    rule_note: Mapped[Optional[str]] = mapped_column(Text)
    explanation_hi: Mapped[str] = mapped_column(Text)
    next_step_hi: Mapped[str] = mapped_column(Text)

    case: Mapped[Case] = relationship(back_populates="demands")
    # Deleting a demand also deletes its confirmation.
    confirmation: Mapped[Optional["Confirmation"]] = relationship(
        back_populates="demand", cascade="all, delete-orphan"
    )


class Confirmation(Base):
    __tablename__ = "confirmations"

    id: Mapped[int] = mapped_column(primary_key=True)
    # unique = one current answer per demand; answering again updates this row.
    demand_id: Mapped[int] = mapped_column(ForeignKey("demands.id"), unique=True)
    answer: Mapped[str] = mapped_column(String(10))  # yes / no / unknown
    note: Mapped[str] = mapped_column(Text, default="")  # what the citizen says really happened
    created_at: Mapped[datetime] = mapped_column(default=now)

    demand: Mapped[Demand] = relationship(back_populates="confirmation")


def save_check(case: Case, report: str, result: CheckResult) -> None:
    """Store a checker result on a case, replacing any earlier check.

    The old demands are deleted with their confirmations (cascade), and the old
    feedback draft is cleared, because both were about the old report.
    """
    case.report = report
    case.report_unclear = result.report_unclear
    case.provider = result.provider
    case.retried = result.retried
    case.feedback_draft = None
    case.demands = [
        Demand(
            position=position,
            demand_hi=d.demand_hi,
            demand_type=d.demand_type,
            model_label=d.label,
            evidence_quote=d.evidence_quote,
            evidence_status=d.evidence_status,
            rule_note=d.rule_note,
            explanation_hi=d.explanation_hi,
            next_step_hi=d.next_step_hi,
        )
        for position, d in enumerate(result.demands, start=1)
    ]


# ---------------------------------------------------------------------------
# Engine and sessions
# ---------------------------------------------------------------------------

def _make_engine(url: str):
    # FastAPI runs routes in worker threads, so SQLite must allow use from other threads.
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


engine = _make_engine(config.DATABASE_URL)  # SQLite creates the file on first use, not here
SessionLocal = sessionmaker(bind=engine)


def configure(url: str) -> None:
    """Point everything at another database, e.g. a temporary file in tests.

    We build a new engine and re-bind the same SessionLocal to it. All code reads
    `engine` / `SessionLocal` from this module when it runs, so this is enough.
    Call init_db() afterwards to create the tables.
    """
    global engine
    engine.dispose()  # close the old connections (on Windows an open SQLite file stays locked)
    engine = _make_engine(url)
    SessionLocal.configure(bind=engine)


def init_db() -> None:
    """Create the tables that do not exist yet. Existing data is kept."""
    Base.metadata.create_all(engine)


def reset_db() -> None:
    """Delete all tables and data, then create empty tables (used by seed --reset)."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request. Closing it rolls back anything not committed."""
    with SessionLocal() as session:
        yield session
