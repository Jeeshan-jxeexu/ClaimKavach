"""Create the offline demo caches, so Demo mode never needs a live Gemini call.

Run (needs GEMINI_API_KEY in .env and internet): python make_demo_cache.py

1. Policies, tariffs and bills: the REAL Gemini extraction of the samples, saved as
   cache/demo_*.json (reused if already saved; pass --fresh to read them again).
2. Explanations for every demo scenario in English, Kannada and Hindi:
   Admission Guard (New India + Sri Varuna tariff, Arogya + Netra Care tariff, default inputs)
   and Bill Watch (Bill 1 Sri Varuna, Bill 2 Netra Care).
3. The voice clip (gTTS mp3) for each explanation.
It also checks the engine totals against the answer key.

The scenarios are built with scenarios.py, the same code the app uses, so the app finds
these files under exactly the same cache keys.
"""

import sys

from config import SAMPLES_DIR, format_inr
from gemini_client import GeminiError, explain, extract_bill, extract_policy, extract_tariff, load_demo, save_demo
from models import BillExtract, PolicyExtract, TariffExtract
from pii_shield import shield_image_bytes
from scenarios import (
    DEFAULT_DAYS, DEFAULT_LINKED, DEFAULT_MEDS, DEFAULT_SI, admission_scenario, bill_scenario,
)
from speech import speech_mp3

# policy cache name -> (policy PDF, sample hospital, expected bill at risk, expected payable)
DEMOS = {
    "policy_new_india": ("Prospectus New India Floater Mediclaim final.pdf", "sri_varuna", 53300, 74900),
    "policy_arogya": ("arogya-sanjeevani-policy-policy-wordings.pdf", "netra_care", 26140, 52060),
}
LANGS = ("en", "kn", "hi")


def saved_or_read(name: str, schema, read, fresh: bool):
    """Use cache/demo_<name>.json if present (saves quota), otherwise ask Gemini and save it."""
    if not fresh:
        try:
            return load_demo(name, schema)
        except GeminiError:
            pass
    result = read()
    save_demo(name, result)
    return result


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    fresh = "--fresh" in sys.argv
    ok = True
    for policy_name, (pdf, sample, want_risk, want_payable) in DEMOS.items():
        print(f"\n=== {policy_name} + {sample} ===")
        try:
            policy = saved_or_read(policy_name, PolicyExtract,
                                   lambda: extract_policy((SAMPLES_DIR / pdf).read_bytes()), fresh)
            # Images go through the PII Shield first, exactly like in the app.
            tariff = saved_or_read(f"tariff_{sample}", TariffExtract, lambda: extract_tariff(
                shield_image_bytes((SAMPLES_DIR / f"tariff_{sample}.png").read_bytes())[0], "image/png"), fresh)
            bill = saved_or_read(f"bill_{sample}", BillExtract, lambda: extract_bill(
                shield_image_bytes((SAMPLES_DIR / f"bill_{sample}.png").read_bytes())[0], "image/png"), fresh)
        except GeminiError as err:
            print("FAILED:", err)
            ok = False
            continue

        # Same sum insured the app starts with.
        policy = policy.model_copy(update={"sum_insured": float(int(policy.sum_insured or DEFAULT_SI))})
        result, bill_items, bill_totals = bill_scenario(policy, bill)
        match = result.total_at_risk == want_risk and result.payable == want_payable
        print(f"Bill: total {format_inr(result.total_bill)}, at risk {format_inr(result.total_at_risk)} "
              f"(answer key {format_inr(want_risk)}), payable {format_inr(result.payable)} -> "
              f"{'MATCHES answer key' if match else 'DIFFERENT from answer key'}")
        ok = ok and match
        _rows, guard_items, guard_totals = admission_scenario(policy, tariff, DEFAULT_DAYS, DEFAULT_LINKED,
                                                              DEFAULT_MEDS)

        for context, items, totals in (("admission", guard_items, guard_totals), ("bill", bill_items, bill_totals)):
            for lang in LANGS:
                try:
                    exp = explain(items, totals, lang, context)
                except GeminiError as err:
                    print(f"  {context}/{lang}: explanation FAILED: {err}")
                    ok = False
                    continue
                try:
                    speech_mp3(f"{exp.headline} {exp.explanation}", lang)
                    voice = "voice saved"
                except Exception as err:  # voice is optional
                    voice = f"voice FAILED ({type(err).__name__})"
                print(f"  {context}/{lang}: explanation saved, {voice}")
    print("\nALL DEMO CACHES READY" if ok else "\nSOME STEPS FAILED (see above)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
