"""Hindi read-aloud with Piper: a free neural voice that runs on THIS server (no online voice service).

    GET  /api/tts                -> {"available": bool, "voice": "hi_IN-priyamvada-medium" | null, "engine": "piper"}
    POST /api/tts {"text": "…"}  -> audio/wav of that text (one short part; frontend/js/piper.js sends
                                    the parts of a block one by one, so the first part plays quickly)
    POST /api/tts/prepare {"client": "…", "texts": ["…"]}
                                 -> 202 {"queued": n, "ready": m}: the parts of the screen now open,
                                    made in the background before anyone presses सुनें

Audio made ahead (2026-12-30, "make the audio in advance for any deployment"): on a slow host
(Render's free plan, 0.1 CPU) Piper makes 1 s of speech in about 1.3 s, so a block read part by
part had pauses of up to 7 s. Two things remove most of them, on any host:
  1. Fixed lines (the same on every case: titles, the tour, questions, buttons said aloud) are made
     once at build time by `python -m backend.tts_premake` into <voice folder>/premade/.
  2. When a screen opens, the browser sends its parts to /api/tts/prepare; one background thread
     makes them in order, into <voice folder>/cache/. A real सुनें request always goes first.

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
import hashlib
import threading
import time
import wave
from collections import OrderedDict, deque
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
CACHE_ITEMS = 48  # recent parts kept in memory as WAV bytes (about 15 MB at most); the rest is read from disk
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
_cache_lock = threading.Lock()  # the memory cache is read without waiting for a synthesis

# The background queue: client (one page load) -> its parts, in the order they will be read.
# Small on purpose: one screen per client, a few clients at a time.
PREPARE_MAX_TEXTS = 120
PREPARE_MAX_CLIENTS = 16
CACHE_DISK_MB = 100  # audio made at run time, on disk; the oldest files go first (premade/ never)
_jobs: "OrderedDict[str, deque]" = OrderedDict()
_jobs_cond = threading.Condition()
_live = 0  # सुनें requests waiting for the voice: the background thread waits for them
_worker: Optional[threading.Thread] = None
_generation = 0  # reset() raises it: a background thread from before then ends


class TtsIn(BaseModel):
    text: str


class PrepareIn(BaseModel):
    client: str
    texts: list[str]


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
        with _cache_lock:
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


def clean(text: str) -> str:
    """The text as it is spoken and stored: one space between words. HTTPException when unusable."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate: espeak-ng would fail on it
        raise HTTPException(status_code=422, detail=BROKEN_MSG) from None
    text = " ".join(text.split())
    if not text:
        raise HTTPException(status_code=422, detail=EMPTY_MSG)
    if len(text) > MAX_TTS_CHARS:
        raise HTTPException(status_code=413, detail=TOO_LONG_MSG)
    return text


# ------------------------------------------------------------ audio on disk

def premade_dir() -> Path:
    """Fixed lines made at build time (backend/tts_premake.py). Never deleted by the server."""
    raw = os.getenv("TTS_PREMADE_DIR", "").strip()
    return Path(raw) if raw else voice_file().parent / "premade"


def cache_dir() -> Path:
    """Parts made while the app runs. Lost on a host whose disk is wiped at restart; that is fine."""
    raw = os.getenv("TTS_CACHE_DIR", "").strip()
    return Path(raw) if raw else voice_file().parent / "cache"


def audio_name(text: str) -> str:
    """The file name of a text's audio: changes with the voice and the speed, so an old file is never played."""
    key = f"{voice_file().stem}|{LENGTH_SCALE}|{text}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest() + ".wav"


def lookup(text: str) -> Optional[bytes]:
    """A text's audio if it was made before (memory, then premade/, then cache/), else None."""
    with _cache_lock:
        audio = _cache.get(text)
        if audio is not None:
            _cache.move_to_end(text)
            return audio
    name = audio_name(text)
    for folder in (premade_dir(), cache_dir()):
        try:
            audio = (folder / name).read_bytes()
        except OSError:
            continue
        remember(text, audio)
        return audio
    return None


def remember(text: str, audio: bytes) -> None:
    with _cache_lock:
        _cache[text] = audio
        _cache.move_to_end(text)
        while len(_cache) > CACHE_ITEMS:
            _cache.popitem(last=False)


def save(folder: Path, text: str, audio: bytes) -> None:
    """Write one part's audio (a half-written file is never read: it is renamed into place)."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / (audio_name(text) + ".part")
        part.write_bytes(audio)
        os.replace(part, folder / audio_name(text))
    except OSError:
        log.warning("could not save a voice part in %s", folder)


def trim_cache() -> None:
    """Keep cache/ under CACHE_DISK_MB: the files used longest ago go first."""
    try:
        files = sorted((f.stat().st_mtime, f.stat().st_size, f) for f in cache_dir().glob("*.wav"))
    except OSError:
        return
    total = sum(size for _, size, _ in files)
    for _, size, path in files:
        if total <= CACHE_DISK_MB * 1024 * 1024:
            break
        try:
            path.unlink()
            total -= size
        except OSError:
            pass


def make(voice, text: str, folder: Optional[Path] = None) -> bytes:
    """The audio of one part, made now (call with _synth_lock held), kept in memory and on disk."""
    audio = synthesize(voice, text)
    remember(text, audio)
    save(folder or cache_dir(), text, audio)
    if folder is None:
        trim_cache()
    log_memory(f"spoke {len(text)} chars")
    return audio


# ------------------------------------------------------------ the routes

@router.post("/api/tts")
def tts(body: TtsIn):
    global _live
    text = clean(body.text)
    voice = get_voice()
    if voice is None:
        raise HTTPException(status_code=503, detail=NO_VOICE_MSG)
    audio = lookup(text)  # made ahead: answered at once, even while the background thread works
    if audio is None:
        with _jobs_cond:
            _live += 1
        try:
            with _synth_lock:
                audio = lookup(text)  # the background thread may have just made it
                if audio is None:
                    try:
                        audio = make(voice, text)
                    except Exception:
                        log.exception("Piper could not speak a text of %d characters", len(text))
                        raise HTTPException(status_code=500, detail=FAILED_MSG) from None
        finally:
            with _jobs_cond:
                _live -= 1
                _jobs_cond.notify_all()
    # The text came in a POST body, so no shared cache could key on it anyway; say so plainly.
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.post("/api/tts/prepare", status_code=202)
def tts_prepare(body: PrepareIn):
    """Queue the parts of the screen now open, in reading order. A client's new list replaces its
    old one (the citizen moved on). Parts already made are not queued again."""
    client = body.client.strip()[:64]
    if not client:
        raise HTTPException(status_code=422, detail=EMPTY_MSG)
    if get_voice() is None:
        raise HTTPException(status_code=503, detail=NO_VOICE_MSG)
    todo, ready, seen = [], 0, set()
    for raw in body.texts[:PREPARE_MAX_TEXTS]:
        try:
            text = clean(raw)
        except HTTPException:
            continue  # one bad part does not stop the rest; /api/tts will say why if it is asked for
        if text in seen:
            continue
        seen.add(text)
        if lookup(text) is None:
            todo.append(text)
        else:
            ready += 1
    with _jobs_cond:
        _jobs.pop(client, None)
        if todo:
            _jobs[client] = deque(todo)
            while len(_jobs) > PREPARE_MAX_CLIENTS:
                _jobs.popitem(last=False)
        _jobs_cond.notify_all()
    if todo:
        start_worker()
    return {"queued": len(todo), "ready": ready}


def start_worker() -> None:
    global _worker
    with _jobs_cond:
        if _worker is not None and _worker.is_alive():
            return
        _worker = threading.Thread(target=work, args=(_generation,), name="tts-prepare", daemon=True)
        _worker.start()


def next_job(generation: int) -> Optional[str]:
    """The next part to make: clients take turns, one part each. Waits while a सुनें request is
    waiting for the voice; None after 60 s with nothing to do, or after reset() (the thread then ends)."""
    with _jobs_cond:
        while True:
            if generation != _generation:
                return None
            if _jobs and _live == 0:
                client, queue = next(iter(_jobs.items()))
                text = queue.popleft()
                if queue:
                    _jobs.move_to_end(client)
                else:
                    del _jobs[client]
                return text
            if not _jobs and not _jobs_cond.wait(timeout=60) and not _jobs:
                return None
            if _live:
                _jobs_cond.wait(timeout=1)


def work(generation: int) -> None:
    """The background thread: makes queued parts one by one."""
    global _worker
    while True:
        text = next_job(generation)
        if text is None:
            with _jobs_cond:
                if generation != _generation or not _jobs:
                    if _worker is threading.current_thread():
                        _worker = None
                    return
            continue
        voice = get_voice()
        if voice is None:
            continue
        with _synth_lock:
            if lookup(text) is None:
                try:
                    make(voice, text)
                except Exception:
                    log.exception("Piper could not make a prepared part of %d characters", len(text))
        time.sleep(0)  # let a waiting सुनें request take the voice next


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
    global _voice, _voice_path, _failed, _generation, _worker
    with _jobs_cond:
        _jobs.clear()
        _generation += 1
        _worker = None
        _jobs_cond.notify_all()
    with _load_lock, _synth_lock:
        _voice, _voice_path, _failed = None, None, None
        with _cache_lock:
            _cache.clear()
