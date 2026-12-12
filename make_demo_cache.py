"""Create the offline demo caches by running the REAL Gemini extraction once on the samples.

Run (needs GEMINI_API_KEY in .env and internet): python make_demo_cache.py

Saves cache/demo_policy_*.json, demo_tariff_*.json and demo_bill_*.json, pre-caches the
explanations for the default demo inputs in English, Kannada and Hindi, and compares the
engine totals with the answer key.
"""

import sys

from config import SAMPLES_DIR, format_inr
from engine import admission_guard, admission_summary, bill_summary, check_bill
from gemini_client import GeminiError, explain, extract_bill, extract_policy, extract_tariff, save_demo
from models import LineItem
from pii_shield import shield_image_bytes

# policy cache name -> (policy PDF, sample name, expected total at risk, expected payable)
DEMOS = {
    "new_india": ("Prospectus New India Floater Mediclaim final.pdf", "sri_varuna", 53300, 74900),
    "arogya": ("arogya-sanjeevani-policy-policy-wordings.pdf", "netra_care", 26140, 52060),
}
LANGS = ("en", "kn", "hi")
DEFAULT_SI = 300000   # same default the app uses when the policy has no single sum insured
DEFAULT_DAYS, DEFAULT_LINKED, DEFAULT_MEDS = 4, 76800, 20000  # same defaults as the app inputs


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ok = True
    for policy_name, (pdf, sample, want_risk, want_payable) in DEMOS.items():
        print(f"\n=== {policy_name} + {sample} ===")
        try:
            policy = extract_policy((SAMPLES_DIR / pdf).read_bytes())
            save_demo(f"policy_{policy_name}", policy)
            policy = policy.model_copy(update={"sum_insured": policy.sum_insured or DEFAULT_SI})

            # Images go through the PII Shield first, exactly like in the app.
            tariff_png = shield_image_bytes((SAMPLES_DIR / f"tariff_{sample}.png").read_bytes())[0]
            tariff = extract_tariff(tariff_png, "image/png")
            save_demo(f"tariff_{sample}", tariff)
            bill_png = shield_image_bytes((SAMPLES_DIR / f"bill_{sample}.png").read_bytes())[0]
            bill = extract_bill(bill_png, "image/png")
            save_demo(f"bill_{sample}", bill)
        except GeminiError as err:
            print("FAILED:", err)
            ok = False
            continue

        print("Rooms:", [(r.category, r.rate_per_day) for r in tariff.room_options])
        result = check_bill(policy, bill)
        match = result.total_at_risk == want_risk and result.payable == want_payable
        print(f"Bill: total {format_inr(result.total_bill)}, at risk {format_inr(result.total_at_risk)} "
              f"(answer key {format_inr(want_risk)}), payable {format_inr(result.payable)} -> "
              f"{'MATCHES answer key' if match else 'DIFFERENT from answer key'}")
        ok = ok and match

        est = [LineItem(description="Doctor / OT / nursing (estimate)", amount=DEFAULT_LINKED, category="doctor_fees"),
               LineItem(description="Medicines / tests (estimate)", amount=DEFAULT_MEDS, category="pharmacy")]
        rows = admission_guard(policy, tariff, DEFAULT_DAYS, est)
        for lang in LANGS:
            try:
                items, totals = admission_summary(rows)
                explain([dict(i) for i in items], totals, lang, "admission")
                findings, totals = bill_summary(result)
                explain(findings, totals, lang, "bill")
                print(f"Explanations cached: {lang}")
            except GeminiError as err:
                print(f"Explanation {lang} FAILED:", err)
                ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
