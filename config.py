"""Shared settings for ClaimKavach: model name, paths, API key loading, rupee formatting."""

import os
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
SAMPLES_DIR = BASE_DIR / "samples"   # demo PDFs and photos
CACHE_DIR = BASE_DIR / "cache"       # saved Gemini JSON (also used by demo mode)
CACHE_DIR.mkdir(exist_ok=True)

# Load GEMINI_API_KEY from .env (the file is never printed or edited by our code).
load_dotenv(BASE_DIR / ".env")

# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------
MODEL = "gemini-4-hydrogen"  # change the model in this one place
TEMPERATURE = 0.0


def get_api_key() -> str | None:
    """Return the Gemini API key from the environment, or None if it is missing."""
    return os.getenv("GEMINI_API_KEY")


# Backup reader: Claude is used only when a Gemini call fails (quota, outage, bad answer).
CLAUDE_MODEL = "claude-opus-5-5"


def get_claude_key() -> str | None:
    """Return the Anthropic API key (backup) from the environment, or None if it is missing."""
    return os.getenv("ANTHROPIC_API_KEY")


# ---------------------------------------------------------------------------
# OCR (used by pii_shield.py)
# ---------------------------------------------------------------------------
TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# ---------------------------------------------------------------------------
# Languages offered in the UI: label -> code used by Gemini and gTTS
# ---------------------------------------------------------------------------
LANGUAGES = {"English": "en", "ಕನ್ನಡ": "kn", "हिन्दी": "hi"}
LANGUAGE_NAMES = {"en": "English", "kn": "Kannada", "hi": "Hindi"}


# ---------------------------------------------------------------------------
# Rupee formatting
# ---------------------------------------------------------------------------
def format_inr(amount: float | int | None) -> str:
    """Format a number the Indian way: 128200 -> '₹1,28,200'.

    The last three digits form one group; every group before that has two digits.
    Amounts are rounded to whole rupees.
    """
    if amount is None:
        return "—"
    rupees = int(round(amount))
    sign = "-" if rupees < 0 else ""
    digits = str(abs(rupees))
    if len(digits) <= 3:
        grouped = digits
    else:
        head, tail = digits[:-3], digits[-3:]
        pairs = []
        while len(head) > 2:          # peel off two digits at a time from the right
            pairs.insert(0, head[-2:])
            head = head[:-2]
        pairs.insert(0, head)
        grouped = ",".join(pairs) + "," + tail
    return f"{sign}₹{grouped}"


if __name__ == "__main__":
    # Quick self-check: python config.py
    for n in (0, 999, 1000, 74900, 128200, 1234567, 12345678.4):
        print(n, "->", format_inr(n))
    print("Model:", MODEL)
    print("API key found:", bool(get_api_key()))  # never print the key itself
