"""PII Shield: hide personal data before anything is sent to Gemini.

- mask_text(text): replaces Aadhaar, PAN, mobile numbers, emails and the values after
  labels such as "Patient Name" or "Policy No" with [MASKED].
- mask_image(img): finds the same things with Tesseract OCR and draws black boxes.
- mask_top(img, fraction): fallback when OCR is unavailable - blacks out the top band,
  where bills usually print patient details.

Run: python pii_shield.py   (renders the sample bills and saves *_masked.png in samples/)
"""

import io
import re
import shutil
from pathlib import Path

import pytesseract
from PIL import Image, ImageDraw, ImageOps

from config import TESSERACT_CMD

# Point pytesseract at the installed exe if it exists (PATH is not always refreshed).
if Path(TESSERACT_CMD).exists():
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

MASK = "[MASKED]"

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------
AADHAAR = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
MOBILE = re.compile(r"(?:\+91[\s-]?|\b0?)[6-9]\d{4}[\s-]?\d{5}\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")

LABELS = ["Patient Name", "Name of Patient", "UHID", "IP No", "IP Number", "Policy No",
          "Policy Number", "Claim No", "Claim Number", "MRN"]
# Other field names printed on bills: a masked value stops where one of these starts.
OTHER_FIELDS = ["Age", "Sex", "Gender", "Mobile", "Phone", "Room", "Ward", "Bed", "Aadhaar", "Admitted",
                "Admission Date", "DOA", "Date", "Insurer", "TPA", "Consultant", "Doctor", "Bill Date",
                "Bill No", "Address", "Email"]
_label_alt = "|".join(re.escape(label) for label in LABELS)
_field_alt = "|".join(re.escape(f) for f in LABELS + OTHER_FIELDS)
# Label, optional ":" or "-", then the value up to the next field name, a column gap, or end of line.
LABEL_VALUE = re.compile(
    r"\b(?:" + _label_alt + r")\.?\s*[:\-]?\s*"
    r"(?P<value>.+?)(?=\s+(?:" + _field_alt + r")\b\.?\s*[:/]|\s{3,}|$)",
    re.IGNORECASE | re.MULTILINE,
)


def find_sensitive_spans(text: str) -> list[tuple[int, int]]:
    """Character ranges in `text` that contain personal data."""
    spans: list[tuple[int, int]] = []
    for pattern in (AADHAAR, PAN, MOBILE, EMAIL):
        spans += [m.span() for m in pattern.finditer(text)]
    spans += [m.span("value") for m in LABEL_VALUE.finditer(text)]
    return sorted(spans)


def mask_text(text: str) -> str:
    """Replace every sensitive span with [MASKED]."""
    spans = find_sensitive_spans(text)
    # Merge overlapping spans, then replace from the end so offsets stay valid.
    merged: list[list[int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    for start, end in reversed(merged):
        text = text[:start] + MASK + text[end:]
    return text


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------
def tesseract_available() -> bool:
    return Path(pytesseract.pytesseract.tesseract_cmd).exists() or shutil.which("tesseract") is not None


def _ocr_rows(img: Image.Image) -> list[list[dict]]:
    """OCR words grouped into visual rows (across table columns), left to right."""
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT, config="--psm 11")
    words = [
        {"text": data["text"][i].strip(), "left": data["left"][i], "top": data["top"][i],
         "width": data["width"][i], "height": data["height"][i]}
        for i in range(len(data["text"]))
        if data["text"][i].strip() and float(data["conf"][i]) > 0
    ]
    words.sort(key=lambda w: w["top"] + w["height"] / 2)
    rows: list[list[dict]] = []
    for word in words:
        centre = word["top"] + word["height"] / 2
        if rows:
            last = rows[-1]
            last_centre = sum(w["top"] + w["height"] / 2 for w in last) / len(last)
            if abs(centre - last_centre) < max(8, word["height"] * 0.6):
                last.append(word)
                continue
        rows.append([word])
    return [sorted(row, key=lambda w: w["left"]) for row in rows]


def mask_image(img: Image.Image, pad: int = 4) -> tuple[Image.Image, int]:
    """Black out personal data found by OCR. Returns (masked copy, number of boxes)."""
    masked = img.convert("RGB")
    draw = ImageDraw.Draw(masked)
    boxes = 0
    for row in _ocr_rows(masked):
        # Rebuild the row text and remember where each word sits in it.
        text, offsets, prev_right = "", [], 0
        for word in row:
            if text:
                # A wide horizontal gap means a new table column: mark it with spaces.
                text += "    " if word["left"] - prev_right > 3 * word["height"] else " "
            offsets.append((len(text), len(text) + len(word["text"])))
            text += word["text"]
            prev_right = word["left"] + word["width"]
        for start, end in find_sensitive_spans(text):
            for word, (w_start, w_end) in zip(row, offsets):
                if w_start < end and w_end > start:  # word overlaps a sensitive span
                    draw.rectangle(
                        [word["left"] - pad, word["top"] - pad,
                         word["left"] + word["width"] + pad, word["top"] + word["height"] + pad],
                        fill="black",
                    )
                    boxes += 1
    return masked, boxes


def mask_top(img: Image.Image, fraction: float = 0.35) -> Image.Image:
    """Fallback: black out the top part of the page."""
    masked = img.convert("RGB")
    ImageDraw.Draw(masked).rectangle([0, 0, masked.width, int(masked.height * fraction)], fill="black")
    return masked


def prepare_image(data: bytes, max_side: int = 2000) -> Image.Image:
    """Open an uploaded photo: fix phone rotation and shrink very large images."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    img.thumbnail((max_side, max_side))
    return img


def shield_image_bytes(data: bytes) -> tuple[bytes, Image.Image, Image.Image, str]:
    """Mask an uploaded image. Returns (masked PNG bytes, original, masked, method used)."""
    original = prepare_image(data)
    try:
        masked, boxes = mask_image(original)
        method = f"OCR: {boxes} words hidden"
    except Exception:  # Tesseract missing or failed: never send the image unmasked
        masked = mask_top(original)
        method = "Fallback: top of page hidden"
    buf = io.BytesIO()
    masked.save(buf, format="PNG")
    return buf.getvalue(), original, masked, method


def render_pdf_page(pdf_path: Path, page_index: int, scale: float = 2.0) -> Image.Image:
    """Render one PDF page to an image (used for samples and tests)."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(pdf_path))
    return pdf[page_index].render(scale=scale).to_pil().convert("RGB")


if __name__ == "__main__":
    import sys

    from config import SAMPLES_DIR

    sys.stdout.reconfigure(encoding="utf-8")
    print(mask_text("Patient Name: Ramesh K. Shetty   UHID: SVH-2026-004417\n"
                    "Mobile: +91 90000 00001  Aadhaar: 4321 0000 9876  PAN ABCDE1234F  a.b@x.com"))
    sample_pdf = SAMPLES_DIR / "ClaimKavach_sample_documents.pdf"
    pages = {"tariff_sri_varuna": 0, "tariff_netra_care": 1, "bill_sri_varuna": 2, "bill_netra_care": 3}
    for name, index in pages.items():
        page = render_pdf_page(sample_pdf, index)
        page.save(SAMPLES_DIR / f"{name}.png")
        png, _, _, method = shield_image_bytes((SAMPLES_DIR / f"{name}.png").read_bytes())
        (SAMPLES_DIR / f"{name}_masked.png").write_bytes(png)
        print(f"{name}: {method} -> samples/{name}_masked.png")
