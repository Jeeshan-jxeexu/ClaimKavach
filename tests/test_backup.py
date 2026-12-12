"""The Claude backup takes over when Gemini fails. Offline: both models are faked, no network."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from google.genai import types  # noqa: E402

import claude_client  # noqa: E402
import gemini_client  # noqa: E402
from models import TariffExtract  # noqa: E402


def test_backup_answers_when_gemini_fails(monkeypatch):
    sent = {}

    def gemini_down(*args, **kwargs):
        raise gemini_client.GeminiError(gemini_client.QUOTA_MESSAGE)

    def fake_parse(**kwargs):
        sent.update(kwargs)
        answer = TariffExtract(hospital_name="Test", room_options=[{"category": "Twin", "rate_per_day": 3000}])
        return SimpleNamespace(stop_reason="end_turn", parsed_output=answer, model="fake")

    fake_client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=fake_parse)))
    monkeypatch.setattr(gemini_client, "_generate_gemini", gemini_down)
    monkeypatch.setattr(claude_client, "available", lambda: True)
    monkeypatch.setattr(claude_client, "_get_client", lambda: fake_client)

    photo = types.Part.from_bytes(data=b"\x89PNG fake", mime_type="image/png")
    result = gemini_client._generate([photo, "Read the tariff."], TariffExtract, where="test")

    assert result.room_options[0].rate_per_day == 3000
    assert gemini_client.last_reader() == "Claude (backup)"
    blocks = sent["messages"][0]["content"]
    assert blocks[0]["type"] == "image" and blocks[0]["source"]["media_type"] == "image/png"
    assert blocks[1] == {"type": "text", "text": "Read the tariff."}
    assert sent["output_format"] is TariffExtract


def test_no_backup_key_keeps_gemini_error(monkeypatch):
    def gemini_down(*args, **kwargs):
        raise gemini_client.GeminiError("down")

    monkeypatch.setattr(gemini_client, "_generate_gemini", gemini_down)
    monkeypatch.setattr(claude_client, "available", lambda: False)
    with pytest.raises(gemini_client.GeminiError, match="down"):
        gemini_client._generate(["x"], TariffExtract)
