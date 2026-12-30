"""Hindi read-aloud with Piper: a free neural voice that runs on THIS server (no online voice service).

    GET  /api/tts                -> {"available": bool, "voice": "hi_IN-priyamvada-medium" | null, "engine": "piper"}
    POST /api/tts {"text": "…"}  -> audio/wav of that text (one short part; frontend/js/piper.js sends
                                    the parts of a block one by one, so the first part plays quickly)

Why on the server and not in the browser (WASM): the voice is a 63 MB file. A cheap phone on a
mobile line would have to download it, plus the ONNX runtime, before the first word; here it is
loaded once, on the computer that already runs the app. The spoken text goes only to this app's own
server, which already holds the case. Decision and trade-offs: docs/DECISIONS.md ("Piper voice").

Piper is optional. Without the piper-tts package or the voice file, GET says available=false, POST
answers 503, and the browser uses the device's own Hindi voice instead (frontend/js/speech.js).
Nothing is ever downloaded here: the voice file is placed by hand (README, "Hindi voice (Piper, optional)").
"""
import importlib
import io
import json
import logging
import os
import threading
import wave
from collections import OrderedDict
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from . import config  # loads .env, so PIPER_VOICE can be set there

log = logging.getLogger(__name__)
router = APIRouter()

# priyamvada: the official Hindi voice the user chose by ear on 2026-12-29 ("use priyamvada voice").
# Licence CC BY-NC-SA 4.0 (non-commercial, credit, share-alike): credited in the README and in the
# app's "ऐप के बारे में" fold. Another voice: set PIPER_VOICE in .env.
DEFAULT_VOICE = config.ROOT / "models" / "piper" / "hi_IN-priyamvada-medium.onnx"
# One part is at most 20 words (speech.js SPEECH_MAX_WORDS), well under this; a longer text is
# refused so one request can never keep the CPU busy for minutes.
MAX_TTS_CHARS = 500
CACHE_ITEMS = 48  # recent parts kept as WAV bytes (about 15 MB at most): hearing a block again is instant
LENGTH_SCALE = 1.1  # a little slower than Piper's normal speed, like the browser voice's rate 0.9

NO_VOICE_MSG = "हिंदी आवाज़ (Piper) इस सर्वर पर चालू नहीं है।"
EMPTY_MSG = "सुनाने के लिए कोई पाठ नहीं मिला।"
TOO_LONG_MSG = "एक बार में इतना लंबा पाठ नहीं सुनाया जा सकता।"
BROKEN_MSG = "पाठ में कुछ अक्षर टूटे हुए हैं। पाठ फिर से डालें।"
FAILED_MSG = "आवाज़ बनाने में गड़बड़ हुई।"

_load_lock = threading.Lock()  # the voice is loaded once, even when two requests come together
_synth_lock = threading.Lock()  # one synthesis at a time: a small server stays responsive
_voice = None
_voice_path: Optional[Path] = None
_failed: Optional[tuple] = None  # (path, size, mtime) of a file that would not load: not retried
_cache: "OrderedDict[str, bytes]" = OrderedDict()


class TtsIn(BaseModel):
    text: str


def voice_file() -> Path:
    raw = os.getenv("PIPER_VOICE", "").strip()
    return Path(raw) if raw else DEFAULT_VOICE


def import_piper():
    """(PiperVoice, SynthesisConfig or None), or (None, None) when piper-tts is not installed.
    From piper-tts 1.9.0 the module is piper_tts; the old name piper still works until 2.0."""
    for name in ("piper_tts", "piper"):
        try:
            module = importlib.import_module(name)
        except ImportError:
            continue
        voice_cls = getattr(module, "PiperVoice", None)
        if voice_cls is not None:
            return voice_cls, getattr(module, "SynthesisConfig", None)
    return None, None


def load_lean(voice_cls, path: Path):
    """The voice with ONNX Runtime's CPU memory arena off.

    PiperVoice.load() keeps the arena on. The arena grows to fit every new text length and never
    gives memory back: measured 2026-12-30 with priyamvada, 80 parts of 4 to 20 words took the
    process from about 145 MB to about 430 MB. With the arena off it stayed at about 148 MB, for
    0.26 s per part instead of 0.18 s. That keeps the app under a 512 MB host (Render's free tier).
    PiperVoice is a dataclass (config + session), so the session is built here the way load() does.
    If a later piper-tts changes that, its own load() is used instead."""
    fields = getattr(voice_cls, "__dataclass_fields__", {})
    try:
        import onnxruntime
        config_cls = importlib.import_module(voice_cls.__module__.rsplit(".", 1)[0] + ".config").PiperConfig
    except (ImportError, AttributeError, ValueError):
        config_cls = None
    if config_cls is None or "session" not in fields or "config" not in fields:
        return voice_cls.load(str(path))
    options = onnxruntime.SessionOptions()
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    # Render's free plan: 0.1 CPU on a many-core host. By default ONNX Runtime starts one thread per
    # host core, and each thread's buffers took the server past 512 MB there (2026-12-30). render.yaml
    # sets PIPER_THREADS=1; empty or 0 = ONNX Runtime's own choice (fastest on a laptop).
    threads = os.getenv("PIPER_THREADS", "").strip()
    if threads.isdigit() and int(threads) > 0:
        options.intra_op_num_threads = options.inter_op_num_threads = int(threads)
    with open(f"{path}.json", "r", encoding="utf-8") as config_file:
        config = config_cls.from_dict(json.load(config_file))
    session = onnxruntime.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
    return voice_cls(config=config, session=session)


def get_voice():
    """The loaded voice, or None. Loaded on first use (a second or two), then kept in memory."""
    global _voice, _voice_path, _failed
    path = voice_file()
    with _load_lock:
        if _voice is not None and _voice_path == path:
            return _voice
        # Piper needs the .onnx file AND its .onnx.json (the phoneme map) beside it.
        config_file = Path(f"{path}.json")
        if not path.is_file() or not config_file.is_file():
            return None
        stat = path.stat()
        key = (path, stat.st_size, stat.st_mtime)
        if _failed == key:
            return None  # the same broken file: do not spend seconds on it at every request
        voice_cls, _ = import_piper()
        if voice_cls is None:
            return None
        try:
            voice = load_lean(voice_cls, path)
        except Exception:  # a half-downloaded or wrong file: no Piper, the browser's voice is used
            log.exception("Piper could not load the voice %s", path)
            _failed = key
            return None
        _voice, _voice_path, _failed = voice, path, None
        _cache.clear()
        log_memory("voice loaded")
        return voice


def synthesize(voice, text: str) -> bytes:
    """One WAV file (16-bit mono, the voice's own sample rate: 22050 Hz for the medium voices)."""
    _, config_cls = import_piper()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        if config_cls is not None:
            voice.synthesize_wav(text, wav_file, syn_config=config_cls(length_scale=LENGTH_SCALE))
        else:
            voice.synthesize_wav(text, wav_file)
    give_memory_back()
    return buffer.getvalue()


def _load_trim():
    """glibc's malloc_trim, or None (Windows, macOS, musl)."""
    try:
        import ctypes
        return ctypes.CDLL("libc.so.6").malloc_trim
    except (OSError, AttributeError):
        return None


_malloc_trim = _load_trim()


def give_memory_back() -> None:
    """Hand the memory freed by one synthesis back to the OS (Linux with glibc only).

    One part's buffers are freed when it is made, but glibc keeps them in its heap: on Render the
    server then swung between 235 and 440 MB and peaked at 517 MB (2026-12-30). Serving every large
    block with mmap (MALLOC_MMAP_THRESHOLD_) fixed that but made each part about 35% slower, so the
    voice could no longer keep up with playback. One trim per part costs a few milliseconds."""
    if _malloc_trim is not None:
        _malloc_trim(0)


@router.get("/api/tts")
def tts_status():
    # Asked once per page load by the frontend. Loading the voice here means the first सुनें
    # press does not wait for it.
    voice = get_voice()
    return {"available": voice is not None, "voice": voice_file().stem if voice else None, "engine": "piper"}


@router.post("/api/tts")
def tts(body: TtsIn):
    try:
        body.text.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate: espeak-ng would fail on it
        raise HTTPException(status_code=422, detail=BROKEN_MSG) from None
    text = " ".join(body.text.split())
    if not text:
        raise HTTPException(status_code=422, detail=EMPTY_MSG)
    if len(text) > MAX_TTS_CHARS:
        raise HTTPException(status_code=413, detail=TOO_LONG_MSG)
    voice = get_voice()
    if voice is None:
        raise HTTPException(status_code=503, detail=NO_VOICE_MSG)
    with _synth_lock:
        audio = _cache.get(text)
        if audio is None:
            try:
                audio = synthesize(voice, text)
            except Exception:
                log.exception("Piper could not speak a text of %d characters", len(text))
                raise HTTPException(status_code=500, detail=FAILED_MSG) from None
            _cache[text] = audio
            log_memory(f"spoke {len(text)} chars")
            while len(_cache) > CACHE_ITEMS:
                _cache.popitem(last=False)
        else:
            _cache.move_to_end(text)
    # The text came in a POST body, so no shared cache could key on it anyway; say so plainly.
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


def log_memory(event: str) -> None:
    """With TTS_LOG_MEMORY=1 (render.yaml), print the server's resident memory, Linux only.
    Render's free plan shows no memory graph; this line in its Logs tab is how the 512 MB limit is checked."""
    if os.getenv("TTS_LOG_MEMORY", "").strip() != "1":
        return
    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith(("VmRSS", "VmHWM")):
                    event += f" {line.split()[0]} {int(line.split()[1]) // 1024} MB"
    except OSError:
        return
    print(f"tts memory: {event}", flush=True)


def reset() -> None:
    """Forget the loaded voice and the cache (tests, or after replacing the voice file)."""
    global _voice, _voice_path, _failed
    with _load_lock, _synth_lock:
        _voice, _voice_path, _failed = None, None, None
        _cache.clear()
