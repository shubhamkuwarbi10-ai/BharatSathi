"""Settings, read from the local .env file. The API key is never hard-coded."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# auto = Claude if ANTHROPIC_API_KEY is set, else the offline rule-based checker.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").strip().lower()
LLM_MODEL = os.getenv("LLM_MODEL", "claude-opus-5-6").strip()
LLM_EFFORT = os.getenv("LLM_EFFORT", "medium").strip()  # low / medium / high / xhigh / max
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(ROOT / 'bharatsathi.db').as_posix()}")
MAX_PHOTO_BYTES = 5 * 1024 * 1024  # larger photos are rejected; resize them first
MAX_TEXT_CHARS = 20_000  # longer complaints or reports are rejected: real ones are far shorter
