# ClaimKavach — project spec (hackathon: MLH x Google Gemini, deadline 2:30 PM)

Work in phases, run checks, `git commit` after each phase. Do not push. Never read, print, or edit .env.

## Product
Patient-side assistant for Indian health insurance. A family photographs a hospital room tariff or interim bill; the app shows how many rupees the insurer will cut and why, citing the exact policy clause, in English/Kannada/Hindi. Tagline: "stops the claim cut at the admission desk".

## Core rule: "Gemini reads, our engine calculates"
- Gemini ONLY extracts structured JSON from PDFs/photos and writes the final plain-language explanation.
- Every rupee figure comes from our deterministic Python engine (engine.py). Gemini never does arithmetic.
- Every finding carries the policy clause text.

## Environment
- Windows, venv in .venv (streamlit, google-genai, pydantic, pillow, pytesseract, gTTS, python-dotenv, pytest).
- Run with `python -m streamlit run app.py` and `python -m pytest` (the .exe launchers are blocked by Smart App Control).
- Keep pandas==2.3.3 (pandas 3.x DLL is blocked by Smart App Control).
- SDK: `from google import genai`, `from google.genai import types`. Model "gemini-4-hydrogen" (constant MODEL in config.py). Key: GEMINI_API_KEY from .env via python-dotenv.
- Tesseract at C:\Program Files\Tesseract-OCR (on PATH; also set pytesseract.pytesseract.tesseract_cmd to that exe if it exists).
- samples/ has: two policy PDFs (Arogya Sanjeevani - ICICI Lombard, New India Floater Mediclaim prospectus) and ClaimKavach_sample_documents.pdf (pages: tariff Sri Varuna, tariff Netra Care, bill Sri Varuna, bill Netra Care, answer key) plus any phone photos we add.

## Files
config.py, models.py, engine.py, tests/test_engine.py, prompts.py, gemini_client.py, pii_shield.py, app.py, README.md, cache/ (saved Gemini JSON), .streamlit/config.toml.

## Schemas (models.py, Pydantic v2)
Category = Literal["room","icu","doctor_fees","nursing","ot_charges","pharmacy","consumables","implants","diagnostics","non_payable","other"]
- Limit: type (percent_of_si|fixed_amount|category|none), value, max_per_day (optional cap), category_name, clause_text
- PolicyExtract: insurer, product_name, sum_insured, room_rent_limit: Limit, icu_limit: Limit, copay_percent, copay_clause, proportionate_deduction_exceptions: list[Category], proportionate_deduction_clause, consumables_covered: bool, sub_limits [{treatment, limit_amount, clause_text}], waiting_periods [{condition, months, clause_text}]
- TariffExtract: hospital_name, room_options [{category, rate_per_day}]
- BillExtract: bill_type, days_billed, room {category, rate_per_day}, line_items [{description, amount, category}], missing_documents [str]
- Finding: item, amount, risk_amount, reason, clause_text, fix
- Explanation: headline, explanation, questions_to_ask_billing_desk [str], language

## Engine rules (engine.py, pure functions, no I/O)
1. Eligible room rate: percent_of_si → sum_insured × value/100, then min with max_per_day if set; fixed_amount → value; none → no cap.
2. Room loss = days × max(0, actual − eligible).
3. If actual > eligible: ratio = eligible/actual. Items in categories doctor_fees, nursing, ot_charges, other, plus any of pharmacy/consumables/implants/diagnostics NOT in the policy's exceptions list, lose amount × (1 − ratio). Room and non_payable are never in this group.
4. non_payable items: full amount lost (unless consumables_covered and it is a consumable).
5. Co-pay last: copay_percent% of the admissible amount (everything payable after steps 2–4).
Functions: eligible_rate(policy), check_bill(policy, bill) → {findings, total_bill, total_at_risk, payable}, admission_guard(policy, tariff, days, est_items) → one row per room option with total_at_risk and a recommended flag (highest-rate room among those with the lowest loss). Each Finding gets a clear reason, the policy clause_text and a fix (e.g. "Ask to shift to twin sharing").

## Test cases (tests/test_engine.py, objects built by hand, no Gemini)
A) New India: SI 300000, room 1%, exceptions [pharmacy, consumables, implants, diagnostics], co-pay 0. Room 6000 × 4 days with linked 76,800 → 12,000 + 38,400 = 50,400. Room 3000 → 0. Room 9000 → 75,200.
B) Bill 1, same policy: room 6000×4; doctor_fees 30000 + 8000 + 9600 + 4000; ot_charges 18000; nursing 7200; pharmacy 14500; consumables 3200; diagnostics 6800; non_payable 1200 + 500 + 1200. Total 128,200 → at risk 53,300, payable 74,900.
C) Arogya Sanjeevani: SI 300000, room 2% with max_per_day 5000, exceptions [pharmacy], co-pay 5. Bill 2: room 7500×3; doctor_fees 20000 + 4500; ot_charges 12000; nursing 4500; diagnostics 4000; pharmacy 9800; non_payable 900. Total 78,200 → at risk 26,140 (7,500 + 15,000 + 900 + 2,740), payable 52,060.
D) Room limit type none → no room loss, no proportionate deduction.

## Phases (commit after each)
1. config.py (MODEL, load_dotenv, format_inr → "₹1,28,200", paths), models.py, hello_gemini.py (one prompt, print reply). Commit "Setup, schemas, first Gemini call".
2. Tests first, then engine.py until `python -m pytest -v` is green. Commit.
3. prompts.py + gemini_client.py: extract_policy(pdf_bytes), extract_tariff(img_bytes), extract_bill(img_bytes), explain(findings, totals, language). types.Part.from_bytes, response_mime_type="application/json", response_schema=<Pydantic model>, temperature=0; validate; retry once. Prompts: copy numbers exactly, copy clause_text word for word, null if missing, never calculate; map exception wording to Category names ("except cost of medicines" → ["pharmacy"]); non_payable only for admission kit, registration, attendant charges, gloves, masks and similar; explain() uses given rupee numbers exactly, languages en/kn/hi, simple words for an elderly parent. Cache every result in cache/ keyed by sha256 of input bytes; load_demo(name). Run extract_policy on both policy PDFs and show key fields. Commit.
4. pii_shield.py: mask_text (Aadhaar 4-4-4, PAN, Indian mobile w/ optional +91, email, values after "Patient Name", "UHID", "IP No", "Policy No", "Claim No", "MRN"), mask_image via pytesseract.image_to_data + Pillow black boxes, fallback mask_top(fraction). Test on rendered bill pages (pypdfium2). Save *_masked.png. Commit.
5. (12:30) app.py Admission Guard end to end. Wide page; header; sidebar: policy upload or "Use demo policy" (New India), policy summary, language select (English/ಕನ್ನಡ/हिन्दी), toggles "Demo mode" and "Show what Gemini sees"; tabs Admission Guard / Bill Watch / Policy X-Ray. Admission Guard: left = tariff photo upload, days (4), est. doctor/OT/nursing (76800), est. medicines/tests (20000), "Check all rooms"; right = big green card "Choose <room> — <next room> would cost you ₹X more", room table green ₹0 / red losses, explanation box with gTTS audio (st.audio, try/except), expander with clause. Badges "Read by Gemini" / "Calculated by our engine". st.spinner("Gemini is reading…"). Images go through pii_shield before Gemini. Light theme .streamlit/config.toml, primaryColor "#1a7f37". Commit.
6. (1:30) Bill Watch: upload bill → original vs masked (if toggle) → big ₹-at-risk + st.progress → findings table → "Ask the billing desk" → missing documents → explanation + audio. Policy X-Ray: 4 st.metric cards, exempt list, waiting periods, clause expanders. Demo mode loads cache/demo_*.json (created by running real extraction once on samples). Commit.
7. README.md: pitch; problem (₹26,000 crore of health claims cut or rejected in FY 2023-24, IRDAI data); architecture (upload → PII Shield → Gemini reads → schema check → rules engine → Gemini explains → UI); table of Gemini calls with file and schema; engine formula and test results; privacy; how to run (3 commands); limits (guidance only, not legal advice). Commit.

## Style
Simple, readable, commented, type-hinted. No FastAPI, no database, no extra frameworks. On failure show a clear st.error, never crash. Ask only if truly blocked.
