"""Backup reader: Claude, used only when a Gemini call fails (quota used up, outage, bad answer).

Same contract as Gemini: read the document, return JSON that matches our Pydantic schema,
never calculate. Our engine still computes every rupee figure.
The key comes from ANTHROPIC_API_KEY in .env; without it the backup is simply off.
"""

from __future__ import annotations

import base64
import logging
from typing import Callable, TypeVar

import anthropic
from pydantic import BaseModel

from config import CLAUDE_MODEL, get_claude_key

T = TypeVar("T", bound=BaseModel)
log = logging.getLogger("claimkavach.claude")

# One part of the request: plain text, or (file bytes, mime type) for a PDF / photo.
Part = str | tuple[bytes, str]

REQUEST_TIMEOUT_S = 120
SYSTEM = ("You read Indian health-insurance documents and answer only with JSON matching the given schema. "
          "Copy numbers and clause text exactly as written. Use null when something is missing. "
          "Never calculate or invent numbers.")


class ClaudeError(RuntimeError):
    """A clear, user-facing message (the key is never included)."""


_client: anthropic.Anthropic | None = None


def available() -> bool:
    """True when a backup key is configured."""
    return bool(get_claude_key())


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=get_claude_key(), timeout=REQUEST_TIMEOUT_S, max_retries=2)
    return _client


def _block(part: Part) -> dict:
    """Turn one part into a Claude content block (PDF -> document, photo -> image)."""
    if isinstance(part, str):
        return {"type": "text", "text": part}
    data, mime = part
    b64 = base64.standard_b64encode(data).decode("ascii")
    kind = "document" if mime == "application/pdf" else "image"
    return {"type": kind, "source": {"type": "base64", "media_type": mime, "data": b64}}


def generate(parts: list[Part], schema: type[T], check: Callable[[T], str | None] | None = None,
             where: str = "Claude call") -> T:
    """Ask Claude for `schema`, validated by the SDK; one more try if `check` finds a problem."""
    if not available():
        raise ClaudeError("No backup key (ANTHROPIC_API_KEY) is set.")
    content = [_block(p) for p in parts]          # files first, then the instructions
    problem = None
    for _ in range(2):
        try:
            response = _get_client().beta.messages.parse(
                model=CLAUDE_MODEL,
                max_tokens=16000,
                system=SYSTEM,
                messages=[{"role": "user", "content": content}],
                output_format=schema,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",              # if a safety filter declines, the API retries on another model
            )
        except anthropic.AuthenticationError as exc:
            raise ClaudeError("The backup key (ANTHROPIC_API_KEY) was rejected.") from exc
        except anthropic.RateLimitError as exc:
            raise ClaudeError("The backup (Claude) is rate limited. Try again in a minute.") from exc
        except anthropic.APIStatusError as exc:
            raise ClaudeError(f"Backup call failed (HTTP {exc.status_code}).") from exc
        except anthropic.APIConnectionError as exc:
            raise ClaudeError("Backup call failed: no connection.") from exc
        if response.stop_reason == "refusal":
            raise ClaudeError("The backup model declined this request.")
        result = response.parsed_output
        if result is None:
            problem = f"Backup answer did not match the {schema.__name__} schema."
            continue
        problem = check(result) if check else None
        if problem is None:
            log.info("%s: answered by backup (%s)", where, response.model)
            return result
    raise ClaudeError(problem or "Backup answer was not usable.")
