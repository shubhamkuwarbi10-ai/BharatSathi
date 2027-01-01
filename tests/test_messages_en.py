"""Every fixed Hindi message the API can send has English for `X-Lang: en`; without the header it stays Hindi."""
import re

from fastapi.testclient import TestClient

from backend import checker, config, main, messages_en, tts
from backend.providers import anthropic_llm, base

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# Sentences the check writes per demand: not error messages, so they are in case_table() instead.
CASE_CONTENT = {checker.UNCLEAR_HI, checker.UNCLEAR_NEXT_HI}


def test_every_hindi_message_has_english():
    hindi = {value for module in (main, tts, checker, base, anthropic_llm)
             for name, value in vars(module).items()
             if name.endswith(("_MSG", "_HI")) and isinstance(value, str) and DEVANAGARI.search(value)}
    missing = hindi - CASE_CONTENT - set(messages_en.table())
    assert not missing, f"add English for these in backend/messages_en.py: {missing}"
    assert all(not DEVANAGARI.search(en) for en in messages_en.table().values())
    # A Hindi message written inline would miss the table: keep each one a named constant.
    for path in (config.ROOT / "backend").rglob("*.py"):
        inline = re.findall(r'(?:detail=|ProviderError\()f?"[^"]*[\u0900-\u097F]', path.read_text(encoding="utf-8"))
        assert not inline, f"{path.name}: make these named constants: {inline}"


def test_missing_case_in_both_languages():
    client = TestClient(main.app)  # id 0 is refused before any database read
    assert client.get("/api/cases/0").json()["detail"] == main.NOT_FOUND_MSG
    assert client.get("/api/cases/0", headers={"X-Lang": "hi"}).json()["detail"] == main.NOT_FOUND_MSG
    r = client.get("/api/cases/0", headers={"X-Lang": "EN"})
    assert r.status_code == 404
    assert r.json()["detail"] == "This complaint was not found."


def _fixed_check_sentences():
    from backend import rules
    from backend.providers import offline
    out = {v for n, v in vars(rules).items() if n.isupper() and re.search("NOTE|EXPLANATION|NEXT_STEP", n) and isinstance(v, str)}
    out |= CASE_CONTENT
    out |= {text for (_, *texts) in offline.TEMPLATES.values() for text in texts}
    out |= {text for texts in offline.INFO_TEXTS.values() for text in texts}
    return out


def test_every_fixed_check_sentence_has_english():
    missing = _fixed_check_sentences() - set(messages_en.case_table())
    assert not missing, f"add English for these in messages_en.case_table(): {missing}"
    assert all(not DEVANAGARI.search(en) for en in messages_en.case_table().values())
    # two rule notes joined by a space, as checker.py writes them
    from backend import rules
    assert messages_en.case_text(f"{rules.TYPE_NOTE} {rules.UNVERIFIED_NOTE}").startswith("This demand asks for work")
    assert messages_en.case_text("मॉडल का अपना वाक्य।") == "मॉडल का अपना वाक्य।"  # the AI's own words stay


def test_an_example_case_in_english(tmp_path):
    """The offline check of a demo case: its fixed sentences and title follow the header, its own words do not."""
    import json
    from backend import db
    from backend.providers.offline import OfflineProvider
    data = json.loads((config.ROOT / "data" / "cases" / "dev" / "dev_005.json").read_text(encoding="utf-8"))
    db.configure(f"sqlite:///{(tmp_path / 'en.db').as_posix()}")
    db.init_db()
    main.app.dependency_overrides[main.get_provider_dep] = OfflineProvider
    try:
        with TestClient(main.app) as client:
            body = {"complaint": data["complaint"], "report": data["report"], "title": data["title"]}
            case_id = client.post("/api/cases", json=body).json()["id"]
            hi = client.get(f"/api/cases/{case_id}").json()
            en = client.get(f"/api/cases/{case_id}", headers={"X-Lang": "en"}).json()
            listed = client.get("/api/cases", headers={"X-Lang": "en"}).json()
    finally:
        main.app.dependency_overrides.clear()
        db.configure(config.DATABASE_URL)
    assert hi["title"] == data["title"] and en["title"] == listed[0]["title"] == data["title_en"]
    assert en["complaint"] == hi["complaint"] and en["report"] == hi["report"]
    for d_hi, d_en in zip(hi["demands"], en["demands"]):
        assert d_en["demand_hi"] == d_hi["demand_hi"] and d_en["evidence_quote"] == d_hi["evidence_quote"]
        assert d_en["shown_label"] == d_hi["shown_label"]
        for field in ("explanation_hi", "next_step_hi", "rule_note"):
            assert not (d_en[field] and DEVANAGARI.search(d_en[field])), (field, d_en[field])
