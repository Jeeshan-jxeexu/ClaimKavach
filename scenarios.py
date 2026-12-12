"""Shared glue between the engine, the app and make_demo_cache.py.

The app and the demo-cache builder both build Gemini's explanation input here, so a
pre-generated explanation is found again by exactly the same cache key in the app.
No arithmetic beyond what engine.py returns: this module only arranges its results.
"""

from config import format_inr
from engine import admission_guard, admission_summary, bill_summary, check_bill, eligible_rate
from models import BillCheck, BillExtract, LineItem, PolicyExtract, RoomCheck, TariffExtract

# Defaults of the Admission Guard inputs (a typical hospital cost estimate).
DEFAULT_DAYS = 4
DEFAULT_LINKED = 76800      # doctor, OT, nursing
DEFAULT_MEDS = 20000        # medicines and tests
DEFAULT_SI = 300000         # used when a policy has no single sum insured

# Demo policy cache name -> sample hospital used with it (tariff_<x>.png / bill_<x>.png).
DEMO_SAMPLES = {"policy_new_india": "sri_varuna", "policy_arogya": "netra_care"}
SAMPLE_NAMES = {"sri_varuna": "Sri Varuna", "netra_care": "Netra Care"}

CATEGORY_WORDS = {
    "doctor_fees": "doctor fees", "nursing": "nursing", "ot_charges": "operation theatre", "other": "other charges",
    "pharmacy": "medicines", "consumables": "consumables", "implants": "implants", "diagnostics": "tests",
}


def estimate_items(est_linked: float, est_meds: float) -> list[LineItem]:
    return [
        LineItem(description="Doctor, OT, nursing (estimate)", amount=est_linked, category="doctor_fees"),
        LineItem(description="Medicines and tests (estimate)", amount=est_meds, category="pharmacy"),
    ]


def admission_scenario(policy: PolicyExtract, tariff: TariffExtract, days: int, est_linked: float,
                       est_meds: float) -> tuple[list[RoomCheck], list[dict], dict[str, float]]:
    """Engine rows for every room, plus the items/totals handed to explain()."""
    rows = admission_guard(policy, tariff, int(days), estimate_items(est_linked, est_meds))
    items, totals = admission_summary(rows)
    return rows, [dict(i) for i in items], totals


def bill_scenario(policy: PolicyExtract, bill: BillExtract) -> tuple[BillCheck, list[dict], dict[str, float]]:
    """Engine check of a bill, plus the items/totals handed to explain()."""
    result = check_bill(policy, bill)
    findings, totals = bill_summary(result)
    return result, [f.model_dump() for f in findings], totals


def exempt_items(policy: PolicyExtract, bill: BillExtract) -> list[LineItem]:
    """Bill lines the policy shields from the room-rent cut (e.g. medicines), shown as 'not cut'."""
    exempt = set(policy.proportionate_deduction_exceptions)
    return [i for i in bill.line_items if i.category in exempt]


def desk_questions(policy: PolicyExtract, result: BillCheck, limit: int = 3) -> list[str]:
    """Plain questions for the billing desk, built from the engine's findings (no Gemini needed).

    Biggest money first, one question per kind of cut, never repeated.
    """
    eligible = eligible_rate(policy)
    questions: list[tuple[float, str]] = []
    room = [f for f in result.findings if f.item.startswith("Room rent")]
    linked = [f for f in result.findings if f.reason.startswith("Proportionate deduction")]
    non_payable = [f for f in result.findings if f.reason.startswith("Not payable")]
    copay = [f for f in result.findings if f.item.startswith("Co-pay")]

    if room and eligible is not None:
        questions.append((room[0].risk_amount,
                          f"Can I shift to a room at or below {format_inr(eligible)} a day?"))
    if linked:
        questions.append((sum(f.risk_amount for f in linked),
                          "If I move to a room within my limit, will doctor, OT and nursing charges "
                          "be paid in full?"))
    if non_payable:
        names = ", ".join(f.item for f in non_payable[:2]) + (" and others" if len(non_payable) > 2 else "")
        questions.append((sum(f.risk_amount for f in non_payable),
                          f"Can you remove or waive the charges for {names}?"))
    if copay:
        questions.append((copay[0].risk_amount,
                          f"Please confirm the co-pay of {format_inr(copay[0].risk_amount)} I must pay myself."))
    ordered = [q for _, q in sorted(questions, key=lambda x: -x[0])]
    return list(dict.fromkeys(ordered))[:limit]
