"""Focused contracts for database helpers used by the backend."""

from datetime import datetime

import pytest
from sqlalchemy import select

from backend import config, db


@pytest.fixture
def isolated_database(tmp_path):
    """Keep database helper tests away from the developer's configured database."""
    db.configure(f"sqlite:///{(tmp_path / 'backend-contracts.db').as_posix()}")
    db.init_db()
    try:
        yield
    finally:
        db.configure(config.DATABASE_URL)


def test_default_title_collapses_whitespace_without_truncating_short_text():
    assert db.default_title("  repair   the   village pump ") == "repair the village pump"


def test_default_title_truncates_at_a_word_boundary():
    title = db.default_title("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda")

    assert title.endswith("…")
    assert not title.removesuffix("…").endswith(" ")
    assert "kappa" not in title


def test_database_tables_can_store_and_read_a_case(isolated_database):
    with db.SessionLocal() as session:
        case = db.Case(title="Pump repair", complaint="Repair the pump", report=None)
        session.add(case)
        session.commit()
        case_id = case.id

    with db.SessionLocal() as session:
        saved = session.scalar(select(db.Case).where(db.Case.id == case_id))

    assert saved is not None
    assert saved.title == "Pump repair"
    assert saved.report is None
    assert isinstance(saved.created_at, datetime)
    assert saved.created_at.microsecond == 0
