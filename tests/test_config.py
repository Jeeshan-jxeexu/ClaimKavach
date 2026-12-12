"""Tests for Indian rupee formatting.

Run: python -m pytest -v
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import format_inr  # noqa: E402


def test_format_inr_indian_grouping():
    assert format_inr(128200) == "₹1,28,200"
    assert format_inr(50400) == "₹50,400"
    assert format_inr(0) == "₹0"
    assert format_inr(1234567) == "₹12,34,567"
    assert format_inr(999) == "₹999"
