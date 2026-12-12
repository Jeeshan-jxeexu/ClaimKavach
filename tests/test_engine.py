"""Tests for the rules engine. All objects are built by hand; no Gemini, no files.

Run: python -m pytest -v
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import admission_guard, check_bill, eligible_rate, savings_if_shift  # noqa: E402
from models import (  # noqa: E402
    BillExtract, Limit, LineItem, PolicyExtract, RoomOption, TariffExtract,
)


# ---------------------------------------------------------------------------
# Policies
# ---------------------------------------------------------------------------
def new_india() -> PolicyExtract:
    """New India Floater: room 1% of SI, medicines/consumables/implants/tests exempt, no co-pay."""
    return PolicyExtract(
        insurer="The New India Assurance Co. Ltd.",
        product_name="New India Floater Mediclaim",
        sum_insured=300000,
        room_rent_limit=Limit(type="percent_of_si", value=1, clause_text="Room rent up to 1% of SI per day"),
        copay_percent=0,
        proportionate_deduction_exceptions=["pharmacy", "consumables", "implants", "diagnostics"],
        proportionate_deduction_clause="Proportionate deduction except for medicines, consumables, implants and diagnostics",
    )


def arogya() -> PolicyExtract:
    """Arogya Sanjeevani: room 2% of SI capped at 5000/day, only medicines exempt, 5% co-pay."""
    return PolicyExtract(
        insurer="ICICI Lombard",
        product_name="Arogya Sanjeevani Policy",
        sum_insured=300000,
        room_rent_limit=Limit(type="percent_of_si", value=2, max_per_day=5000, clause_text="2% of SI max 5000/day"),
        copay_percent=5,
        copay_clause="5% co-payment on all claims",
        proportionate_deduction_exceptions=["pharmacy"],
    )


def linked(amount: float) -> list[LineItem]:
    """Estimated doctor / OT / nursing charges as one item."""
    return [LineItem(description="Doctor, OT and nursing (estimate)", amount=amount, category="doctor_fees")]


# ---------------------------------------------------------------------------
# Eligible rate
# ---------------------------------------------------------------------------
def test_eligible_rate_percent():
    assert eligible_rate(new_india()) == pytest.approx(3000)


def test_eligible_rate_percent_with_cap():
    assert eligible_rate(arogya()) == pytest.approx(5000)  # 2% of 3L = 6000, capped at 5000


def test_eligible_rate_fixed_and_none():
    fixed = PolicyExtract(sum_insured=300000, room_rent_limit=Limit(type="fixed_amount", value=4000))
    assert eligible_rate(fixed) == pytest.approx(4000)
    assert eligible_rate(PolicyExtract(sum_insured=300000)) is None


# ---------------------------------------------------------------------------
# A) Admission Guard on New India
# ---------------------------------------------------------------------------
def test_a_admission_guard_new_india():
    tariff = TariffExtract(hospital_name="Sri Varuna", room_options=[
        RoomOption(category="Twin sharing", rate_per_day=3000),
        RoomOption(category="Single AC", rate_per_day=6000),
        RoomOption(category="Deluxe", rate_per_day=9000),
    ])
    # Medicines are exempt under New India, so adding them must not change anything.
    est = linked(76800) + [LineItem(description="Medicines (estimate)", amount=20000, category="pharmacy")]
    rows = {r.category: r for r in admission_guard(new_india(), tariff, days=4, est_items=est)}

    assert rows["Twin sharing"].total_at_risk == pytest.approx(0)
    assert rows["Single AC"].room_loss == pytest.approx(12000)
    assert rows["Single AC"].linked_loss == pytest.approx(38400)
    assert rows["Single AC"].total_at_risk == pytest.approx(50400)
    assert rows["Deluxe"].total_at_risk == pytest.approx(75200)

    recommended = [r.category for r in rows.values() if r.recommended]
    assert recommended == ["Twin sharing"]


def test_a_recommends_highest_room_among_zero_loss():
    """If two rooms both lose nothing, recommend the nicer (higher-rate) one."""
    tariff = TariffExtract(room_options=[
        RoomOption(category="General ward", rate_per_day=1500),
        RoomOption(category="Twin sharing", rate_per_day=3000),
        RoomOption(category="Single AC", rate_per_day=6000),
    ])
    rows = admission_guard(new_india(), tariff, days=4, est_items=linked(76800))
    assert [r.category for r in rows if r.recommended] == ["Twin sharing"]


# ---------------------------------------------------------------------------
# B) Sample Bill 1 (Sri Varuna) on New India
# ---------------------------------------------------------------------------
def bill_1() -> BillExtract:
    items = [
        ("Surgeon fee", 30000, "doctor_fees"),
        ("Anaesthetist fee", 8000, "doctor_fees"),
        ("Consultant visits", 9600, "doctor_fees"),
        ("RMO charges", 4000, "doctor_fees"),
        ("OT charges", 18000, "ot_charges"),
        ("Nursing charges", 7200, "nursing"),
        ("Pharmacy", 14500, "pharmacy"),
        ("Consumables", 3200, "consumables"),
        ("Diagnostics", 6800, "diagnostics"),
        ("Admission kit", 1200, "non_payable"),
        ("Registration", 500, "non_payable"),
        ("Attendant charges", 1200, "non_payable"),
    ]
    return BillExtract(
        bill_type="interim", days_billed=4,
        room=RoomOption(category="Single AC", rate_per_day=6000),
        line_items=[LineItem(description=d, amount=a, category=c) for d, a, c in items],
    )


def test_b_bill_1_new_india():
    result = check_bill(new_india(), bill_1())
    assert result.total_bill == pytest.approx(128200)
    assert result.total_at_risk == pytest.approx(53300)
    assert result.payable == pytest.approx(74900)

    # Every finding must quote a reason and a fix.
    assert all(f.reason and f.fix for f in result.findings)
    # Exempt items (pharmacy etc.) must not appear as findings.
    assert not any(f.item == "Pharmacy" for f in result.findings)
    # Room finding: 4 days x (6000 - 3000)
    room = [f for f in result.findings if "room" in f.item.lower()]
    assert room and room[0].risk_amount == pytest.approx(12000)


# ---------------------------------------------------------------------------
# C) Sample Bill 2 (Netra Care) on Arogya Sanjeevani
# ---------------------------------------------------------------------------
def bill_2() -> BillExtract:
    items = [
        ("Surgeon fee", 20000, "doctor_fees"),
        ("Doctor visits", 4500, "doctor_fees"),
        ("OT charges", 12000, "ot_charges"),
        ("Nursing charges", 4500, "nursing"),
        ("Diagnostics", 4000, "diagnostics"),
        ("Pharmacy", 9800, "pharmacy"),
        ("Gloves and masks", 900, "non_payable"),
    ]
    return BillExtract(
        bill_type="interim", days_billed=3,
        room=RoomOption(category="Single room", rate_per_day=7500),
        line_items=[LineItem(description=d, amount=a, category=c) for d, a, c in items],
    )


def test_c_bill_2_arogya():
    result = check_bill(arogya(), bill_2())
    assert result.total_bill == pytest.approx(78200)
    assert result.total_at_risk == pytest.approx(26140)
    assert result.payable == pytest.approx(52060)

    copay = [f for f in result.findings if "co-pay" in f.item.lower()]
    assert copay and copay[0].risk_amount == pytest.approx(2740)
    assert copay[0].clause_text == "5% co-payment on all claims"

    # Diagnostics are NOT exempt under Arogya, so they are cut by one third.
    diag = [f for f in result.findings if f.item == "Diagnostics"]
    assert diag and diag[0].risk_amount == pytest.approx(4000 / 3)


# ---------------------------------------------------------------------------
# D) No room cap
# ---------------------------------------------------------------------------
def test_d_no_room_cap():
    policy = PolicyExtract(sum_insured=300000)  # room_rent_limit type "none"
    result = check_bill(policy, bill_1())
    # Only the non-payable items (1200 + 500 + 1200) are lost.
    assert result.total_at_risk == pytest.approx(2900)
    assert not any("room" in f.item.lower() for f in result.findings)
    assert all(f.reason.startswith("Not payable") for f in result.findings)


def test_consumables_covered_rescues_consumable_non_payables():
    """With a consumables rider, consumable non-payables (gloves) are not lost."""
    policy = arogya().model_copy(update={"consumables_covered": True})
    result = check_bill(policy, bill_2())
    assert not any(f.item == "Gloves and masks" for f in result.findings)


def test_savings_if_shift_bill_1():
    # Shifting to the eligible 3,000/day room avoids room loss 12,000 + linked 38,400.
    assert savings_if_shift(new_india(), bill_1()) == pytest.approx(50400)
