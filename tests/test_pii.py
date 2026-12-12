"""Tests for the PII Shield text masking (no OCR needed).

Run: python -m pytest -v
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pii_shield import mask_text  # noqa: E402


def test_masks_ids_phone_email():
    text = "Aadhaar: 4321 0000 9876, PAN ABCDE1234F, call +91 90000 00001 or 9876543210, mail ram@example.com"
    masked = mask_text(text)
    for secret in ("4321", "9876 ", "ABCDE1234F", "90000", "9876543210", "ram@example.com"):
        assert secret not in masked


def test_masks_label_values_but_keeps_neighbours():
    text = "Patient Name: Ramesh K. Shetty UHID: SVH-2026-004417\nAge / Sex: 62 / M IP No: IP/26/12/0389"
    masked = mask_text(text)
    assert "Ramesh" not in masked and "Shetty" not in masked
    assert "SVH-2026-004417" not in masked and "IP/26/12/0389" not in masked
    assert "Age / Sex: 62 / M" in masked  # non-personal fields stay readable


def test_masks_policy_and_claim_numbers():
    masked = mask_text("Policy No: NIA/FLT/2026/000123   Claim No: CL-998877   MRN 445566")
    assert "000123" not in masked and "CL-998877" not in masked and "445566" not in masked


def test_leaves_bill_amounts_alone():
    text = "Surgeon Fee 1 30,000.00 30,000.00  GROSS TOTAL 1,28,200.00  Admitted: 08-12-2026"
    assert mask_text(text) == text
