"""The optional Piper voice route (backend/tts.py): GET/POST /api/tts.

No test downloads anything. The tests use a fake voice (import_piper() is replaced by one that
writes a short silent WAV, and the "voice file" is an empty file in a temporary folder), except the
last one: it speaks with the real priyamvada voice, and is skipped where piper-tts or the voice is
not installed (README, "Hindi voice").
"""
import io
import json
import time
import wave

import pytest
from fastapi.testclient import TestClient

from backend import tts, tts_premake
from backend.config import ROOT
from backend.main import INVALID_INPUT_MSG, app

SENTENCE = "रिपोर्ट में लिखा है कि हैंडपंप की मरम्मत करा दी गई है।"  # synthetic


class FakeConfig:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FakeVoice:
    """Stands in for piper's PiperVoice: load() + synthesize_wav(text, wav_file, syn_config=...)."""
    loads = 0
    texts: list = []
    configs: list = []
    fail_load = False
    fail_speak = False

    @classmethod
    def load(cls, path):
        cls.loads += 1
        if cls.fail_load:
            raise RuntimeError("broken model file")
        return cls()

    def synthesize_wav(self, text, wav_file, syn_config=None):
        if FakeVoice.fail_speak:
            raise RuntimeError("espeak failed")
        FakeVoice.texts.append(text)
        FakeVoice.configs.append(syn_config)
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(22050)
        wav_file.writeframes(b"\x00\x00" * 2205)  # 0.1 s of silence


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    tts.reset()
    FakeVoice.loads, FakeVoice.texts, FakeVoice.configs = 0, [], []
    FakeVoice.fail_load = FakeVoice.fail_speak = False
    monkeypatch.setenv("PIPER_VOICE", str(tmp_path / "hi_IN-test-medium.onnx"))
    monkeypatch.setenv("TTS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("TTS_PREMADE_DIR", str(tmp_path / "premade"))
    yield
    tts.reset()


@pytest.fixture
def client():
    return TestClient(app)  # no lifespan: these routes never touch the database


@pytest.fixture
def voice_files(tmp_path):
    (tmp_path / "hi_IN-test-medium.onnx").write_bytes(b"")
    (tmp_path / "hi_IN-test-medium.onnx.json").write_text("{}", encoding="utf-8")


@pytest.fixture
def fake_piper(monkeypatch, voice_files):
    monkeypatch.setattr(tts, "import_piper", lambda: (FakeVoice, FakeConfig))


def test_without_the_voice_file_it_says_not_available(client, monkeypatch):
    monkeypatch.setattr(tts, "import_piper", lambda: (FakeVoice, FakeConfig))
    assert client.get("/api/tts").json() == {"available": False, "voice": None, "engine": "piper"}
    response = client.post("/api/tts", json={"text": SENTENCE})
    assert response.status_code == 503
    assert response.json()["detail"] == tts.NO_VOICE_MSG  # Hindi: the browser's voice takes over
    assert FakeVoice.loads == 0


def test_without_the_piper_package_it_says_not_available(client, monkeypatch, voice_files):
    monkeypatch.setattr(tts, "import_piper", lambda: (None, None))
    assert client.get("/api/tts").json()["available"] is False
    assert client.post("/api/tts", json={"text": SENTENCE}).status_code == 503


def test_onnx_without_its_json_is_not_loaded(client, monkeypatch, tmp_path):
    (tmp_path / "hi_IN-test-medium.onnx").write_bytes(b"")
    monkeypatch.setattr(tts, "import_piper", lambda: (FakeVoice, FakeConfig))
    assert client.get("/api/tts").json()["available"] is False
    assert FakeVoice.loads == 0


def test_status_names_the_voice_file(client, fake_piper):
    assert client.get("/api/tts").json() == {"available": True, "voice": "hi_IN-test-medium", "engine": "piper"}


def test_speaks_a_wav_file(client, fake_piper):
    response = client.post("/api/tts", json={"text": f"  {SENTENCE}\n "})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["cache-control"] == "no-store"
    assert response.content[:4] == b"RIFF"
    with wave.open(io.BytesIO(response.content)) as wav_file:
        assert (wav_file.getnchannels(), wav_file.getsampwidth(), wav_file.getframerate()) == (1, 2, 22050)
    assert FakeVoice.texts == [SENTENCE]  # spaces and line breaks around and inside are tidied
    assert FakeVoice.configs[0].kwargs == {"length_scale": tts.LENGTH_SCALE}


def test_the_voice_is_loaded_once_and_a_repeated_text_comes_from_the_cache(client, fake_piper):
    for _ in range(3):
        assert client.post("/api/tts", json={"text": SENTENCE}).status_code == 200
    client.post("/api/tts", json={"text": "दूसरा वाक्य।"})
    assert FakeVoice.loads == 1
    assert FakeVoice.texts == [SENTENCE, "दूसरा वाक्य।"]


def test_the_cache_keeps_only_the_newest_parts(client, fake_piper):
    for i in range(tts.CACHE_ITEMS + 5):
        client.post("/api/tts", json={"text": f"वाक्य {i}।"})
    assert len(tts._cache) == tts.CACHE_ITEMS
    assert "वाक्य 0।" not in tts._cache


def test_without_a_synthesis_config_class_it_still_speaks(client, monkeypatch, voice_files):
    monkeypatch.setattr(tts, "import_piper", lambda: (FakeVoice, None))  # an older piper-tts
    assert client.post("/api/tts", json={"text": SENTENCE}).status_code == 200
    assert FakeVoice.configs == [None]


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_empty_text_is_422_in_hindi(client, fake_piper, text):
    response = client.post("/api/tts", json={"text": text})
    assert response.status_code == 422
    assert response.json()["detail"] == tts.EMPTY_MSG


def test_a_too_long_text_is_refused_before_any_work(client, fake_piper):
    response = client.post("/api/tts", json={"text": "क" * (tts.MAX_TTS_CHARS + 1)})
    assert response.status_code == 413
    assert response.json()["detail"] == tts.TOO_LONG_MSG
    assert FakeVoice.texts == []


@pytest.mark.parametrize("body", [{}, {"text": 5}, {"text": None}, ["text"]])
def test_a_wrong_body_is_422_with_the_hindi_message(client, fake_piper, body):
    response = client.post("/api/tts", json=body)
    assert response.status_code == 422
    assert response.json()["detail"] == INVALID_INPUT_MSG


def test_a_lone_surrogate_is_refused(client, fake_piper):
    raw = json.dumps({"text": "पाठ \ud800"})  # ensure_ascii keeps it as the escape \ud800
    response = client.post("/api/tts", content=raw, headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert FakeVoice.texts == []


def test_a_broken_voice_file_is_not_loaded_again_and_again(client, monkeypatch, voice_files):
    FakeVoice.fail_load = True
    monkeypatch.setattr(tts, "import_piper", lambda: (FakeVoice, FakeConfig))
    assert client.get("/api/tts").json()["available"] is False
    assert client.post("/api/tts", json={"text": SENTENCE}).status_code == 503
    assert FakeVoice.loads == 1


def test_a_failed_synthesis_is_500_in_hindi(client, fake_piper):
    FakeVoice.fail_speak = True
    response = client.post("/api/tts", json={"text": SENTENCE})
    assert response.status_code == 500
    assert response.json()["detail"] == tts.FAILED_MSG
    assert tts._cache == {}


def test_the_default_voice_is_the_local_priyamvada_file(monkeypatch):
    monkeypatch.delenv("PIPER_VOICE")
    assert tts.voice_file() == ROOT / "models" / "piper" / "hi_IN-priyamvada-medium.onnx"


def test_the_tts_module_never_reaches_the_internet():
    # The voice file is placed by hand (README); the route only reads it from disk.
    source = (ROOT / "backend" / "tts.py").read_text(encoding="utf-8")
    for bad in ("http://", "https://", "import urllib", "from urllib", "import requests", "import httpx",
                "import socket", "download_voices"):
        assert bad not in source, bad


def test_the_real_priyamvada_voice_speaks_when_it_is_installed(client, monkeypatch):
    monkeypatch.delenv("PIPER_VOICE")
    voice = tts.DEFAULT_VOICE
    if tts.import_piper()[0] is None or not voice.is_file() or not voice.with_name(voice.name + ".json").is_file():
        pytest.skip("piper-tts or the priyamvada voice is not installed")
    assert client.get("/api/tts").json() == {"available": True, "voice": "hi_IN-priyamvada-medium", "engine": "piper"}
    response = client.post("/api/tts", json={"text": SENTENCE})
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(response.content)) as wav_file:
        assert wav_file.getframerate() == 22050
        assert wav_file.getnframes() / wav_file.getframerate() > 1.0  # real speech, not a silent stub


# ------------------------------------------------------------ audio made ahead

def wait_for(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_prepared_parts_are_made_in_the_background_and_then_served_without_waiting(client, fake_piper):
    texts = ["पहला वाक्य।", "दूसरा वाक्य।", "पहला वाक्य।"]  # a repeat is queued once
    response = client.post("/api/tts/prepare", json={"client": "page-1", "texts": texts})
    assert response.status_code == 202
    assert response.json() == {"queued": 2, "ready": 0}
    assert wait_for(lambda: len(FakeVoice.texts) == 2)
    assert FakeVoice.texts == ["पहला वाक्य।", "दूसरा वाक्य।"]  # in reading order
    assert client.post("/api/tts", json={"text": "दूसरा वाक्य।"}).status_code == 200
    assert len(FakeVoice.texts) == 2  # served from what was made, not made again
    again = client.post("/api/tts/prepare", json={"client": "page-1", "texts": texts})
    assert again.json() == {"queued": 0, "ready": 2}


def test_a_clients_new_list_replaces_its_old_one(client, fake_piper, monkeypatch):
    monkeypatch.setattr(tts, "start_worker", lambda: None)  # keep the queue still to look at it
    client.post("/api/tts/prepare", json={"client": "a", "texts": ["एक।", "दो।"]})
    client.post("/api/tts/prepare", json={"client": "b", "texts": ["तीन।"]})
    client.post("/api/tts/prepare", json={"client": "a", "texts": ["चार।"]})
    assert {k: list(v) for k, v in tts._jobs.items()} == {"b": ["तीन।"], "a": ["चार।"]}


def test_prepare_skips_bad_parts_and_caps_the_list(client, fake_piper, monkeypatch):
    monkeypatch.setattr(tts, "start_worker", lambda: None)
    texts = ["", "क" * (tts.MAX_TTS_CHARS + 1)] + [f"वाक्य {i}।" for i in range(tts.PREPARE_MAX_TEXTS + 10)]
    response = client.post("/api/tts/prepare", json={"client": "a", "texts": texts})
    assert response.json()["queued"] == tts.PREPARE_MAX_TEXTS - 2


def test_prepare_without_the_voice_is_503(client):
    response = client.post("/api/tts/prepare", json={"client": "a", "texts": ["एक।"]})
    assert response.status_code == 503
    assert response.json()["detail"] == tts.NO_VOICE_MSG


def test_a_part_made_before_is_read_from_disk_after_a_restart(client, fake_piper, tmp_path):
    client.post("/api/tts", json={"text": SENTENCE})
    assert (tmp_path / "cache" / tts.audio_name(SENTENCE)).is_file()
    tts.reset()  # memory gone, as after a restart; the disk stays
    assert client.post("/api/tts", json={"text": SENTENCE}).status_code == 200
    assert FakeVoice.texts == [SENTENCE]  # made once only


def test_the_run_time_cache_on_disk_stays_under_its_limit(client, fake_piper, tmp_path, monkeypatch):
    monkeypatch.setattr(tts, "CACHE_DISK_MB", 0.01)  # about 10 KB: one 0.1 s part (4.4 KB) fits twice
    for i in range(5):
        client.post("/api/tts", json={"text": f"वाक्य {i}।"})
    assert len(list((tmp_path / "cache").glob("*.wav"))) == 2


def test_premake_makes_the_fixed_lines_once_and_the_route_uses_them(client, fake_piper, tmp_path, monkeypatch):
    lines = tmp_path / "fixed-lines.txt"
    lines.write_text("पहली पंक्ति।\n\nदूसरी   पंक्ति।\nपहली पंक्ति।\n", encoding="utf-8")
    monkeypatch.setattr(tts_premake, "LINES_FILE", lines)
    assert tts_premake.main([]) == 0
    assert sorted(p.name for p in (tmp_path / "premade").glob("*.wav")) == sorted(
        tts.audio_name(t) for t in ["पहली पंक्ति।", "दूसरी पंक्ति।"])
    assert tts_premake.main([]) == 0  # nothing left to make
    assert len(FakeVoice.texts) == 2
    tts.reset()
    assert client.post("/api/tts", json={"text": "दूसरी पंक्ति।"}).status_code == 200
    assert len(FakeVoice.texts) == 2  # played from premade/


def test_premake_without_the_voice_does_not_fail_the_build(tmp_path, monkeypatch, capsys):
    lines = tmp_path / "fixed-lines.txt"
    lines.write_text("पहली पंक्ति।\n", encoding="utf-8")
    monkeypatch.setattr(tts_premake, "LINES_FILE", lines)
    assert tts_premake.main([]) == 0
    assert "nothing made" in capsys.readouterr().out


def test_the_fixed_lines_file_is_there_and_has_no_case_words():
    lines = tts_premake.fixed_lines()
    assert len(lines) > 40
    assert "जो हिस्सा सुनना है, उसे छुएं, फिर 'सुनें' दबाएं।" in lines  # the hint, said on every screen
    assert all(len(line) <= tts.MAX_TTS_CHARS for line in lines)
