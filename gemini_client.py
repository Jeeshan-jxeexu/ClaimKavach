"""Every Gemini call in ClaimKavach lives here.

Gemini only (a) reads documents into our Pydantic schemas and (b) writes the
plain-language explanation. All rupee arithmetic happens in engine.py.

Every result is cached in cache/ keyed by the sha256 of the input bytes, so the
same document is never sent twice and the demo can run offline.

Run: python gemini_client.py   (extracts both sample policies and prints key fields)
"""

import hashlib
import json
import re
from pathlib import Path
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

import prompts
from config import CACHE_DIR, LANGUAGE_NAMES, MODEL, TEMPERATURE, format_inr, get_api_key
from models import BillExtract, Explanation, Finding, PolicyExtract, TariffExtract

T = TypeVar("T", bound=BaseModel)

_client: genai.Client | None = None


class GeminiError(RuntimeError):
    """Raised with a user-friendly message when Gemini cannot give a valid answer."""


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
# Core call: structured JSON, temperature 0, validated, one retry
# ---------------------------------------------------------------------------
def _generate(contents: list, schema: type[T], check=None) -> T:
    """Call Gemini with a response schema and validate the answer.

    `check` is an optional function that returns an error message (or None) for a
    valid-but-wrong answer; that also triggers the single retry.
    """
    config = types.GenerateContentConfig(
        temperature=TEMPERATURE,
        response_mime_type="application/json",
        response_schema=schema,
    )
    last_error = "unknown error"
    for _attempt in range(2):  # first try + one retry
        try:
            response = _get_client().models.generate_content(model=MODEL, contents=contents, config=config)
            result = schema.model_validate_json(response.text)
        except ValidationError as exc:
            last_error = f"Gemini's answer did not match the {schema.__name__} schema ({exc.error_count()} errors)."
            continue
        except GeminiError:
            raise
        except Exception as exc:  # network, quota, safety block, ...
            if "RESOURCE_EXHAUSTED" in str(exc) or "429" in str(exc):
                # Retrying would only waste quota: stop with a clear message.
                raise GeminiError("Gemini free-tier quota is used up for now. Switch on Demo mode, "
                                  "or try again later.") from exc
            last_error = f"Gemini call failed: {type(exc).__name__}: {exc}"
            continue
        problem = check(result) if check else None
        if problem is None:
            return result
        last_error = problem
    raise GeminiError(last_error)


def _extract(kind: str, data: bytes, mime_type: str, prompt: str, schema: type[T]) -> T:
    cached = _read_cache(kind, data, schema)
    if cached is not None:
        return cached
    result = _generate([types.Part.from_bytes(data=data, mime_type=mime_type), prompt], schema)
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


def _money_strings(payload: object) -> set[str]:
    """All ₹ strings inside the payload, normalised (no spaces)."""
    return {m.replace(" ", "") for m in _RUPEE_PATTERN.findall(json.dumps(payload, ensure_ascii=False))}


def explain(
    findings: list[Finding] | list[dict],
    totals: dict[str, float],
    language: str = "en",
    context: str = "bill",
) -> Explanation:
    """Ask Gemini to explain engine results in plain language (en / kn / hi).

    All amounts are pre-formatted with format_inr, and the answer is rejected (and
    retried once) if it contains a rupee amount we did not give it.
    """
    rows = [f.model_dump() if isinstance(f, BaseModel) else dict(f) for f in findings]
    payload = {
        "totals": {k: format_inr(v) for k, v in totals.items()},
        "items": [
            {k: (format_inr(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and k != "days" else v)
             for k, v in row.items() if k != "clause_text"}
            for row in rows
        ],
    }
    allowed = _money_strings(payload)
    payload_json = json.dumps(payload, ensure_ascii=False, indent=2)

    cache_key = f"{language}|{context}|{payload_json}".encode("utf-8")
    cached = _read_cache("explain", cache_key, Explanation)
    if cached is not None:
        return cached

    prompt = prompts.EXPLAIN_PROMPT.format(
        language_rule=prompts.LANGUAGE_RULES.get(language, prompts.LANGUAGE_RULES["en"]),
        language_code=language,
        context=prompts.CONTEXTS.get(context, context),
        payload=payload_json,
    )

    def only_our_numbers(result: Explanation) -> str | None:
        used = _money_strings(result.model_dump())
        invented = used - allowed
        if invented:
            return f"Gemini used rupee amounts we did not calculate: {sorted(invented)}"
        return None

    result = _generate([prompt], Explanation, check=only_our_numbers)
    result.language = language
    _write_cache("explain", cache_key, result)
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
