# 🛡️ ClaimKavach

**Stops the claim cut at the admission desk.** Photograph a hospital room tariff or an interim bill, and ClaimKavach shows how many rupees your health insurer will cut, why, and the exact policy clause behind it, in English, ಕನ್ನಡ or हिन्दी.

## The problem

Indian families find out about claim cuts at discharge, when it is too late to change anything. In FY 2023-24, about **₹26,000 crore of health insurance claims were cut or rejected** (IRDAI data). The biggest silent cause is the room rent limit. Pick a room above your policy's limit and the insurer cuts the room rent. It also cuts doctor, OT and nursing charges in the same proportion. A ₹3,000 difference in room rent can cost a family ₹50,000.

ClaimKavach gives that warning **before admission**, and again on every interim bill.

## How it works

```
upload (photo / PDF)
   → PII Shield (Tesseract OCR + black boxes, on this computer)
   → Gemini reads (structured JSON only)
   → schema check (Pydantic; invalid answer → one retry)
   → rules engine (our Python: every rupee figure)
   → Gemini explains (plain language, en / kn / hi, only our numbers)
   → Streamlit UI (+ gTTS voice)
```

**Core rule: "Gemini reads, our engine calculates."** Gemini never does arithmetic. Every rupee on screen comes from `engine.py`. An explanation that contains a ₹ amount the engine did not produce is rejected and retried once. Every finding carries the policy's exact clause text, so the family can check it.

### The three tabs

| Tab | When | What you get |
|---|---|---|
| 🏥 Admission Guard | At the admission desk | Every room on the tariff compared: "Choose Twin Sharing — Single Room AC would cost you ₹50,400 more" |
| 🧾 Bill Watch | During the stay | ₹ at risk on the interim bill, item by item, with reason, clause, fix, questions for the billing desk and missing documents |
| 🔍 Policy X-Ray | Any time | Sum insured, room/ICU limits, co-pay, what is and is not cut, waiting periods, exact clauses |

### Every Gemini call

| Function | File | Input | Output schema (`models.py`) |
|---|---|---|---|
| `extract_policy(pdf_bytes)` | `gemini_client.py` | Policy wording / prospectus PDF | `PolicyExtract` |
| `extract_tariff(img_bytes)` | `gemini_client.py` | Masked tariff photo | `TariffExtract` |
| `extract_bill(img_bytes)` | `gemini_client.py` | Masked bill photo | `BillExtract` |
| `explain(findings, totals, language)` | `gemini_client.py` | Engine results (pre-formatted ₹ strings) | `Explanation` |

All calls use `response_mime_type="application/json"`, a Pydantic `response_schema` and `temperature=0`. Prompts are in `prompts.py`. Results are cached in `cache/`, keyed by the SHA-256 of the input, so the same document is never sent twice. Demo mode reads `cache/demo_*.json` and runs without internet.

## The rules engine (`engine.py`)

1. **Eligible room rate** = sum insured × limit % (capped at `max_per_day` if the policy has one), a fixed amount, or no cap.
2. **Room loss** = days × max(0, actual rate − eligible rate).
3. **Proportionate deduction**: if the room is above the limit, ratio = eligible ÷ actual. Doctor fees, nursing, OT and other charges lose `amount × (1 − ratio)`. So do medicines, consumables, implants and tests, unless the policy exempts them.
4. **Non-payable items** (admission kit, registration, attendant, gloves, masks…) are lost in full, unless consumables are covered.
5. **Co-pay** is taken last, on whatever is still admissible.

### Test results (`python -m pytest -v`: 14 passed)

| Case | Policy | Result |
|---|---|---|
| A | New India Floater, 1% of ₹3,00,000 | Single AC 6,000 × 4 days → ₹50,400 · Twin 3,000 → ₹0 · Deluxe 9,000 → ₹75,200 |
| B | New India, Sri Varuna interim bill ₹1,28,200 | At risk ₹53,300 · payable ₹74,900 |
| C | Arogya Sanjeevani, 2% capped ₹5,000, 5% co-pay; Netra Care bill ₹78,200 | ₹7,500 + ₹15,000 + ₹900 + ₹2,740 = ₹26,140 at risk · payable ₹52,060 |
| D | No room limit | No room loss, no proportionate deduction |

The tests also cover the PII Shield's text masking (Aadhaar, PAN, mobile, email, labelled IDs).

## Privacy

- **PII Shield before Gemini:** photos are OCR'd locally with Tesseract. Patient name, UHID, IP number, policy/claim number, MRN, Aadhaar, PAN, mobile numbers and emails are blacked out before anything leaves the computer. If OCR fails, the top of the page is blacked out instead. The image is never sent unmasked.
- **"Show what Gemini sees"** puts the original and the masked image side by side.
- The API key is read from `.env` and is never printed, logged or committed.
- No database, no accounts. Cached results stay in the local `cache/` folder.

## How to run

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt      # also install Tesseract OCR (UB Mannheim build on Windows)
python -m streamlit run app.py       # copy .env.example to .env and add GEMINI_API_KEY first
```

Tests: `python -m pytest -v`. Offline demo caches: `python make_demo_cache.py` (run once, online).
On Windows with Smart App Control, always use `python -m ...`; the `.exe` launchers are blocked.

## Files

`config.py` (model, paths, `format_inr`) · `models.py` (schemas) · `engine.py` (rules) · `prompts.py` + `gemini_client.py` (all Gemini calls) · `pii_shield.py` · `scenarios.py` (engine results arranged for the app and demo cache) · `speech.py` (voice, cached for offline demo) · `app.py` (UI) · `ui.py` (design tokens, stamp, room cards) · `voice_orb.py` (speaking orb) · `frame_border.py` (glowing frame) · `make_demo_cache.py` · `tests/` · `samples/` (policy PDFs, fictional tariffs and bills) · `cache/`

## Limits

- **Guidance only, not legal or financial advice.** The insurer / TPA makes the final decision.
- Covers the most common cuts: room rent limits, proportionate deduction, non-payable items and co-pay. Sub-limits and waiting periods are shown but not yet applied to bills.
- Room limits stated as a room *category* ("single private AC room") have no rupee value and are not costed.
- Non-payable classification follows the usual IRDAI list; each policy's annexure can differ.
- Sample hospitals, patients and bills are fictional.

## Team

| Person | Role | Files |
|---|---|---|
| _(Jeeshan D Silva)_ | Gemini calls, prompts, schema validation, Kannada/Hindi explanation | `gemini_client.py`, `prompts.py` |
| _(Dhruva v)_ | Streamlit UI: upload screens, ₹-at-risk meter, findings, language switch | `app.py`, `ui.py` |
| _(Sinchana Hegde)_ | Rules engine and its tests | `engine.py`, `tests/` |
| _(Khalifa Mohammed Faran)_ | PII Shield, sample documents, README, demo script | `pii_shield.py`, `README.md`, `samples/` |
