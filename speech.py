"""Text to speech for the explanation (gTTS), saved in cache/ so demo audio works offline."""

import hashlib
import io

from config import CACHE_DIR


def _speech_file(text: str, lang: str):
    digest = hashlib.sha256(f"{lang}|{text}".encode("utf-8")).hexdigest()[:24]
    return CACHE_DIR / f"tts_{lang}_{digest}.mp3"


def speech_mp3(text: str, lang: str, offline: bool = False) -> bytes:
    """MP3 bytes for `text` in `lang` (en / kn / hi). offline=True only reads the saved file.

    Raises an exception when the voice cannot be made (no internet and nothing saved).
    """
    path = _speech_file(text, lang)
    if path.exists():
        return path.read_bytes()
    if offline:
        raise FileNotFoundError("Voice for this text is not saved for Demo mode.")
    from gtts import gTTS  # imported here: only needed when a new voice clip is made
    buf = io.BytesIO()
    gTTS(text=text, lang=lang).write_to_fp(buf)
    path.write_bytes(buf.getvalue())
    return buf.getvalue()
