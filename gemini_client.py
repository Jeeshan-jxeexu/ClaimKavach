"""Every Gemini call in ClaimKavach lives here.

Gemini only (a) reads documents into our Pydantic schemas and (b) writes the
plain-language explanation. All rupee arithmetic happens in engine.py.

Every result is cached in cache/ keyed by the sha256 of the input bytes, so the
same document is never sent twice and the demo can run offline.

Run: python gemini_client.py   (extracts both sample policies and prints key fields)
"""

import hashlib
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

import claude_client
from config import CACHE_DIR, LANGUAGE_NAMES, MODEL, TEMPERATURE, format_inr, get_api_key
from models import BillExtract, Explanation, Finding, PolicyExtract, TariffExtract

T = TypeVar("T", bound=BaseModel)

_client: genai.Client | None = None

# Retries for passing problems (429 rate limit, 5xx overload, timeouts): wait 1s, 3s, 6s.
RETRY_DELAYS: tuple[float, ...] = (1, 3, 6)
REQUEST_TIMEOUT_S = 90            # one request may take this long before we call it a timeout
TRANSIENT_CODES = {429, 500, 502, 503, 504}
QUOTA_MESSAGE = "Gemini free-tier quota is used up for now. Switch on Demo mode, or try again later."

# Real errors go to the terminal, and the latest one is kept for the Presenter settings panel.
log = logging.getLogger("claimkavach.gemini")
if not log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s [Gemini] %(levelname)s %(message)s"))
    log.addHandler(_handler)
    log.setLevel(logging.INFO)
    log.propagate = False

_last_error: dict | None = None
QUOTA_PAUSE_S = 600               # after a daily-quota error, do not call Gemini again for 10 minutes
_quota_paused_until = 0.0


class GeminiError(RuntimeError):
    """Raised with a user-friendly message when Gemini cannot give a valid answer."""


def _redact(text: str) -> str:
    """Never let the API key reach a log or the screen."""
    key = get_api_key()
    return text.replace(key, "[API key]") if key else text


def _record_error(where: str, message: str) -> None:
    global _last_error
    message = _redact(message)[:600]
    _last_error = {"time": datetime.now().strftime("%H:%M:%S"), "where": where, "message": message}
    log.warning("%s: %s", where, message)


def last_error() -> dict | None:
    """The most recent Gemini problem: {"time", "where", "message"}, or None."""
    return _last_error


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        key = get_api_key()
        if not key:
            raise GeminiError("GEMINI_API_KEY is missing. Copy .env.example to .env and add your key.")
        _client = genai.Client(api_key=key)
    return _client


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------
def _cache_file(kind: str, data: bytes) -> Path:
    digest = hashlib.sha256(data).hexdigest()[:24]
    return CACHE_DIR / f"{kind}_{digest}.json"


def _read_cache(kind: str, data: bytes, schema: type[T]) -> T | None:
    path = _cache_file(kind, data)
    if path.exists():
        try:
            return schema.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError:
            return None  # stale cache from an older schema: ask Gemini again
    return None


def _write_cache(kind: str, data: bytes, result: BaseModel) -> None:
    _cache_file(kind, data).write_text(result.model_dump_json(indent=2), encoding="utf-8")


def save_demo(name: str, result: BaseModel) -> None:
    """Save a result as cache/demo_<name>.json for offline demo mode."""
    (CACHE_DIR / f"demo_{name}.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")


def load_demo(name: str, schema: type[T]) -> T:
    """Load cache/demo_<name>.json, e.g. load_demo("policy_new_india", PolicyExtract)."""
    path = CACHE_DIR / f"demo_{name}.json"
    if not path.exists():
        raise GeminiError(f"Demo file {path.name} not found. Run: python make_demo_cache.py")
    return schema.model_validate_json(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Core call: structured JSON, temperature 0, validated, retried
# ---------------------------------------------------------------------------
def _is_transient(exc: Exception) -> bool:
    """Rate limit (429), server overload (5xx) or timeout: worth waiting and trying again."""
    if isinstance(exc, genai_errors.APIError):
        return exc.code in TRANSIENT_CODES
    name = type(exc).__name__.lower()
    return "timeout" in name or "timed out" in str(exc).lower()


def _is_daily_quota(exc: Exception) -> bool:
    """The free tier's daily limit: retrying only burns more requests, so stop at once."""
    text = str(exc)
    return "PerDay" in text or "per day" in text.lower()


def _generate(contents: list, schema: type[T], check=None, where: str = "Gemini call") -> T:
    """Gemini first; if it fails and ANTHROPIC_API_KEY is set, the same request goes to Claude (backup)."""
    global _last_reader
    try:
        result = _generate_gemini(contents, schema, check, where)
        _last_reader = "Gemini"
        return result
    except GeminiError as gemini_exc:
        if not claude_client.available():
            raise
        log.warning("%s: Gemini failed (%s), trying the backup", where, gemini_exc)
        parts = [p if isinstance(p, str) else (p.inline_data.data, p.inline_data.mime_type) for p in contents]
        try:
            result = claude_client.generate(parts, schema, check, where)
        except claude_client.ClaudeError as backup_exc:
            _record_error(where, f"Backup: {backup_exc}")
            raise GeminiError(f"{gemini_exc} Backup also failed: {backup_exc}") from backup_exc
        _last_reader = "Claude (backup)"
        return result


_last_reader = "Gemini"


def last_reader() -> str:
    """Which model answered the most recent request: 'Gemini' or 'Claude (backup)'."""
    return _last_reader


def _generate_gemini(contents: list, schema: type[T], check=None, where: str = "Gemini call") -> T:
    """Call Gemini with a response schema and validate the answer.

    - 429 / 5xx / timeout: retried with back-off (RETRY_DELAYS), then a clear GeminiError.
    - Daily quota used up, bad key, bad request: no retry.
    - Answer not matching the schema, or failing `check` (returns an error message or None):
      asked once more.
    Every real error is logged to the terminal and kept for last_error().
    """
    config = types.GenerateContentConfig(
        temperature=TEMPERATURE,
        response_mime_type="application/json",
        response_schema=schema,
        http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_S * 1000),
    )
    global _quota_paused_until
    if time.time() < _quota_paused_until:   # quota already known to be used up: no wasted request
        raise GeminiError(QUOTA_MESSAGE)
    bad_answers = 0
    waits = list(RETRY_DELAYS)
    while True:
        started = time.monotonic()
        try:
            response = _get_client().models.generate_content(model=MODEL, contents=contents, config=config)
            result = schema.model_validate_json(response.text or "")
            problem = check(result) if check else None
        except GeminiError:
            raise
        except ValidationError as exc:
            problem = f"Gemini's answer did not match the {schema.__name__} schema ({exc.error_count()} errors)."
        except Exception as exc:  # network, quota, overload, timeout, safety block, ...
            _record_error(where, f"{type(exc).__name__}: {exc}")
            if _is_daily_quota(exc):
                _quota_paused_until = time.time() + QUOTA_PAUSE_S
                raise GeminiError(QUOTA_MESSAGE) from exc
            if _is_transient(exc) and waits:
                delay = waits.pop(0)
                log.info("%s: retrying in %ss", where, delay)
                time.sleep(delay)
                continue
            if isinstance(exc, genai_errors.APIError) and exc.code == 429:
                raise GeminiError(QUOTA_MESSAGE) from exc
            raise GeminiError(f"Gemini call failed: {type(exc).__name__}") from exc
        if problem is None:
            log.info("%s: OK in %.1fs", where, time.monotonic() - started)
            return result
        _record_error(where, problem)
        bad_answers += 1
        if bad_answers >= 2:          # first answer + one more try
            raise GeminiError(problem)


def _extract(kind: str, data: bytes, mime_type: str, prompt: str, schema: type[T]) -> T:
    cached = _read_cache(kind, data, schema)
    if cached is not None:
        return cached
    result = _generate([types.Part.from_bytes(data=data, mime_type=mime_type), prompt], schema,
                       where=f"extract_{kind}")
    _write_cache(kind, data, result)
    return result


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------
def extract_policy(pdf_bytes: bytes) -> PolicyExtract:
    """Read a policy PDF into PolicyExtract."""
    return _extract("policy", pdf_bytes, "application/pdf", prompts.POLICY_PROMPT, PolicyExtract)


def extract_tariff(img_bytes: bytes, mime_type: str = "image/png") -> TariffExtract:
    """Read a room tariff photo (already masked by pii_shield) into TariffExtract."""
    return _extract("tariff", img_bytes, mime_type, prompts.TARIFF_PROMPT, TariffExtract)


def extract_bill(img_bytes: bytes, mime_type: str = "image/png") -> BillExtract:
    """Read a bill photo (already masked by pii_shield) into BillExtract."""
    return _extract("bill", img_bytes, mime_type, prompts.BILL_PROMPT, BillExtract)


# A ₹ amount must end in a digit, so "₹1,200," (comma from the sentence) is read as "₹1,200".
_RUPEE_PATTERN = re.compile(r"₹\s?\d(?:[\d,]*\d)?")


def _money_values(payload: object) -> set[int]:
    """Every ₹ amount inside the payload as whole rupees, so "₹50,400" and "₹ 50400" count as the same."""
    text = json.dumps(payload, ensure_ascii=False)
    return {int(re.sub(r"\D", "", m)) for m in _RUPEE_PATTERN.findall(text)}


def explain_payload(findings: list[Finding] | list[dict], totals: dict[str, float]) -> str:
    """The exact JSON Gemini sees for an explanation: amounts pre-formatted, no clause text."""
    rows = [f.model_dump() if isinstance(f, BaseModel) else dict(f) for f in findings]
    payload = {
        "totals": {k: format_inr(v) for k, v in totals.items()},
        "items": [
            {k: (format_inr(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and k != "days" else v)
             for k, v in row.items() if k != "clause_text"}
            for row in rows
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def scenario_hash(payload_json: str, context: str) -> str:
    """Identifies one set of engine results; the same scenario in another language shares it."""
    return hashlib.sha256(f"{context}|{payload_json}".encode("utf-8")).hexdigest()[:24]


def _explain_cache_file(scenario: str, language: str) -> Path:
    return CACHE_DIR / f"explain_{scenario}_{language}.json"


def cached_explanation(payload_json: str, context: str, language: str) -> Explanation | None:
    """A saved explanation for (scenario, language), or None. Never calls Gemini."""
    path = _explain_cache_file(scenario_hash(payload_json, context), language)
    legacy = _cache_file("explain", f"{language}|{context}|{payload_json}".encode("utf-8"))  # older file name
    for candidate in (path, legacy):
        if candidate.exists():
            try:
                result = Explanation.model_validate_json(candidate.read_text(encoding="utf-8"))
            except ValidationError:
                continue
            if candidate is legacy:   # move it to the new name once
                path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
            return result
    return None


def explain(
    findings: list[Finding] | list[dict],
    totals: dict[str, float],
    language: str = "en",
    context: str = "bill",
    offline: bool = False,
) -> Explanation:
    """Ask Gemini to explain engine results in plain language (en / kn / hi).

    Results are cached in cache/ by (scenario hash, language). offline=True (Demo mode)
    only reads that cache and never calls Gemini. The answer is rejected (and asked
    once more) if it contains a rupee amount we did not give it.
    """
    payload_json = explain_payload(findings, totals)
    cached = cached_explanation(payload_json, context, language)
    if cached is not None:
        return cached
    if offline:
        raise GeminiError("This explanation is not saved for Demo mode yet. Run: python make_demo_cache.py")

    allowed = _money_values(json.loads(payload_json))
    prompt = prompts.EXPLAIN_PROMPT.format(
        language_rule=prompts.LANGUAGE_RULES.get(language, prompts.LANGUAGE_RULES["en"]),
        language_code=language,
        context=prompts.CONTEXTS.get(context, context),
        payload=payload_json,
    )

    def only_our_numbers(result: Explanation) -> str | None:
        invented = _money_values(result.model_dump()) - allowed
        if invented:
            return f"Gemini used rupee amounts we did not calculate: {sorted(invented)}"
        return None

    result = _generate([prompt], Explanation, check=only_our_numbers, where=f"explain {context}/{language}")
    result.language = language
    _explain_cache_file(scenario_hash(payload_json, context), language).write_text(
        result.model_dump_json(indent=2), encoding="utf-8")
    return result


# ---------------------------------------------------------------------------
# Manual check: python gemini_client.py
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    from config import SAMPLES_DIR

    sys.stdout.reconfigure(encoding="utf-8")
    pdfs = {
        "new_india": SAMPLES_DIR / "Prospectus New India Floater Mediclaim final.pdf",
        "arogya": SAMPLES_DIR / "arogya-sanjeevani-policy-policy-wordings.pdf",
    }
    for name, path in pdfs.items():
        print(f"\n=== {name}: {path.name} ({LANGUAGE_NAMES['en']}) ===")
        try:
            policy = extract_policy(path.read_bytes())
        except GeminiError as err:
            print("FAILED:", err)
            continue
        save_demo(f"policy_{name}", policy)
        r = policy.room_rent_limit
        print("Insurer / product :", policy.insurer, "/", policy.product_name)
        print("Sum insured       :", policy.sum_insured)
        print("Room rent limit   :", r.type, r.value, "cap", r.max_per_day, "|", (r.clause_text or "")[:160])
        print("ICU limit         :", policy.icu_limit.type, policy.icu_limit.value, policy.icu_limit.max_per_day)
        print("Co-pay            :", policy.copay_percent, "|", (policy.copay_clause or "")[:120])
        print("PD exceptions     :", policy.proportionate_deduction_exceptions)
        print("PD clause         :", (policy.proportionate_deduction_clause or "")[:200])
        print("Consumables cover :", policy.consumables_covered)
        print("Sub-limits        :", len(policy.sub_limits), "| Waiting periods:", len(policy.waiting_periods))
