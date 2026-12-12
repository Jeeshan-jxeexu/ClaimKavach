"""ClaimKavach - stops the claim cut at the admission desk.

Run: python -m streamlit run app.py

Flow: upload -> PII Shield -> Gemini reads -> schema check -> rules engine -> Gemini explains -> UI.
Gemini never calculates: every rupee number on screen comes from engine.py.
"""

import html
import io
import json

import pandas as pd
import streamlit as st

st.set_page_config(page_title="ClaimKavach", page_icon="🛡️", layout="wide")

from config import LANGUAGE_NAMES, LANGUAGES, SAMPLES_DIR, format_inr  # noqa: E402
from engine import (  # noqa: E402
    admission_guard, admission_summary, bill_summary, check_bill, eligible_rate,
    linked_categories, next_room_cost,
)
from frame_border import DANGER, framed, inject_frame_css  # noqa: E402
from gemini_client import (  # noqa: E402
    GeminiError, explain, extract_bill, extract_policy, extract_tariff, load_demo, save_demo,
)
from models import BillExtract, LineItem, PolicyExtract, TariffExtract  # noqa: E402
from pii_shield import shield_image_bytes  # noqa: E402
from ui import PAGE_CSS, bill_hero_html, chip, header_html, room_cards_html, stamp_html  # noqa: E402
from voice_orb import render_voice_orb  # noqa: E402

# Demo policy -> (demo cache name, sample PDF, sample used for tariff and bill photos)
DEMO_POLICIES = {
    "New India Floater (demo)": ("policy_new_india", "Prospectus New India Floater Mediclaim final.pdf", "sri_varuna"),
    "Arogya Sanjeevani (demo)": ("policy_arogya", "arogya-sanjeevani-policy-policy-wordings.pdf", "netra_care"),
}
UPLOAD_POLICY = "Upload my policy PDF"
CATEGORY_NAMES = {
    "doctor_fees": "doctor fees", "nursing": "nursing", "ot_charges": "OT charges", "other": "other charges",
    "pharmacy": "medicines", "consumables": "consumables", "implants": "implants", "diagnostics": "tests",
}


# ---------------------------------------------------------------------------
# Cached helpers
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def text_to_mp3(text: str, lang: str) -> bytes:
    """Speech for the explanation (gTTS, needs internet)."""
    from gtts import gTTS
    buf = io.BytesIO()
    gTTS(text=text, lang=lang).write_to_fp(buf)
    return buf.getvalue()


@st.cache_data(show_spinner=False)
def shield(data: bytes) -> tuple[bytes, object, object, str]:
    """PII Shield, cached so re-runs do not repeat OCR."""
    return shield_image_bytes(data)


@st.cache_data(show_spinner=False, ttl=120)
def cached_explain(items_json: str, totals_json: str, lang: str, context: str) -> tuple[dict | None, str | None]:
    """Gemini explanation. Failures are kept for 2 minutes only, so a recovered quota is used again."""
    try:
        return explain(json.loads(items_json), json.loads(totals_json), lang, context).model_dump(), None
    except GeminiError as err:
        return None, str(err)


# ---------------------------------------------------------------------------
# Small UI helpers
# ---------------------------------------------------------------------------
def show_html(snippet: str) -> None:
    st.markdown(snippet, unsafe_allow_html=True)


def speak(text: str, lang: str) -> None:
    """Voice Orb for the explanation. Voice must never crash the app."""
    try:
        mp3 = text_to_mp3(text, lang)
    except Exception:
        st.caption("Voice needs internet; it is not available right now.")
        return
    try:
        render_voice_orb(mp3, f"Listen in {LANGUAGE_NAMES.get(lang, 'English')}")
    except Exception:
        st.audio(mp3, format="audio/mp3")


def explanation_card(items: list, totals: dict, lang: str, context: str,
                     fallback_headline: str, fallback_text: str, show_questions: bool = True) -> dict | None:
    """Plain-language card: Gemini's words if available, otherwise our own English summary."""
    items_json = json.dumps([i.model_dump() if hasattr(i, "model_dump") else i for i in items], ensure_ascii=False)
    with st.spinner("Gemini is writing the explanation…"):
        data, _error = cached_explain(items_json, json.dumps(totals), lang, context)
    with st.container(border=True):
        if data:
            show_html(chip("ai"))
            st.markdown(f"### {data['headline']}")
            st.write(data["explanation"])
            if show_questions and data["questions_to_ask_billing_desk"]:
                st.markdown("**Ask the hospital**")
                st.markdown("\n".join(f"{n}. {q}" for n, q in enumerate(data["questions_to_ask_billing_desk"], 1)))
            speak(f"{data['headline']} {data['explanation']}", lang)
        else:
            show_html(chip("plain"))
            st.markdown(f"### {fallback_headline}")
            st.write(fallback_text)
            speak(f"{fallback_headline} {fallback_text}", "en")
    return data


def describe_limit(policy: PolicyExtract, which: str = "room") -> str:
    limit = policy.room_rent_limit if which == "room" else policy.icu_limit
    if limit.type == "percent_of_si" and limit.value is not None:
        rate = (policy.sum_insured or 0) * limit.value / 100
        if limit.max_per_day:
            rate = min(rate, limit.max_per_day)
        return f"{limit.value:g}% = {format_inr(rate)}/day"
    if limit.type == "fixed_amount":
        return f"{format_inr(limit.value)}/day"
    if limit.type == "category":
        return str(limit.category_name)
    return "No limit"


def masked_preview(doc: dict) -> None:
    """Original photo next to what Gemini receives after the PII Shield."""
    if doc.get("original") is None:
        return
    with st.expander("👁 What Gemini sees"):
        left, right = st.columns(2)
        left.image(doc["original"], caption="Your photo (stays on this computer)", width="stretch")
        right.image(doc["masked"], caption=f"Sent to Gemini · {doc['method']}", width="stretch")


# ---------------------------------------------------------------------------
# Loading documents
# ---------------------------------------------------------------------------
def get_policy(choice: str, uploaded, demo_mode: bool) -> PolicyExtract | None:
    """Policy from the demo cache, the sample PDF, or the user's upload."""
    try:
        if choice in DEMO_POLICIES:
            demo_name, pdf_name, _ = DEMO_POLICIES[choice]
            try:
                return load_demo(demo_name, PolicyExtract)
            except GeminiError:
                if demo_mode:
                    raise
            with st.spinner("Gemini is reading the policy…"):
                policy = extract_policy((SAMPLES_DIR / pdf_name).read_bytes())
            save_demo(demo_name, policy)
            return policy
        if uploaded is None:
            return None
        with st.spinner("Gemini is reading the policy…"):
            return extract_policy(uploaded.getvalue())
    except GeminiError as err:
        st.error(f"Could not read the policy. {err}")
    except Exception as err:  # unexpected: show, never crash
        st.error(f"Could not load the policy ({type(err).__name__}).")
    return None


def read_document(state_key: str, what: str, uploaded, sample: str, demo_mode: bool, schema, extractor) -> None:
    """Tariff or bill: PII Shield -> Gemini (or saved demo result) -> session state."""
    sample_path = SAMPLES_DIR / f"{sample}.png"
    data = uploaded.getvalue() if uploaded is not None else sample_path.read_bytes()
    try:
        masked_png, original, masked, method = shield(data)
        if demo_mode and uploaded is None:
            model = load_demo(sample, schema)
        else:
            with st.spinner("Gemini is reading…"):
                model = extractor(masked_png, "image/png")
        st.session_state[state_key] = {"model": model, "original": original, "masked": masked, "method": method}
    except GeminiError as err:
        st.error(f"Could not read the {what}. {err}")
    except Exception as err:
        st.error(f"Could not read the {what} ({type(err).__name__}). Try a clearer photo.")


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------
show_html(PAGE_CSS)
inject_frame_css()
show_html(header_html())

with st.sidebar:
    st.markdown("### Your policy")
    choice = st.selectbox("Policy", [*DEMO_POLICIES, UPLOAD_POLICY], label_visibility="collapsed")
    uploaded_policy = None
    if choice == UPLOAD_POLICY:
        uploaded_policy = st.file_uploader("Policy wording or prospectus (PDF)", type=["pdf"])
    demo_mode = st.toggle("Demo mode", value=False, help="Use saved Gemini results. Works without internet.")
    show_seen = st.toggle("Show what Gemini sees", value=True, help="Show each photo after personal details are hidden.")

    policy = get_policy(choice, uploaded_policy, demo_mode)
    if policy is not None:
        si = st.number_input("Sum insured (₹)", min_value=50000, step=50000,
                             value=int(policy.sum_insured or 300000), key=f"si_{choice}")
        policy = policy.model_copy(update={"sum_insured": float(si)})
        with st.container(border=True):
            st.markdown(f"**{html.escape(policy.product_name or 'Policy')}**")
            st.markdown(f"Sum insured **{format_inr(policy.sum_insured)}**  \n"
                        f"Room cap **{describe_limit(policy)}**  \n"
                        f"ICU cap **{describe_limit(policy, 'icu')}**  \n"
                        f"Co-pay **{policy.copay_percent:g}%**")
            show_html(chip("read"))

    st.markdown("### Language")
    language_label = st.segmented_control("Language", list(LANGUAGES), default="English",
                                          label_visibility="collapsed") or "English"
    lang = LANGUAGES[language_label]

if policy is None:
    st.info("Choose a demo policy, or upload your policy PDF in the sidebar to begin.")
    st.stop()

sample = DEMO_POLICIES[choice][2] if choice in DEMO_POLICIES else "sri_varuna"
tab_guard, tab_bill, tab_xray = st.tabs(["Admission Guard", "Bill Watch", "Policy X-Ray"])


# ---------------------------------------------------------------------------
# Admission Guard: which room keeps the claim whole?
# ---------------------------------------------------------------------------
with tab_guard:
    left, right = st.columns([1, 2], gap="large")
    with left, st.container(border=True):
        st.markdown("### Inputs")
        tariff_file = st.file_uploader("Room tariff photo", type=["png", "jpg", "jpeg"], key="tariff_upload")
        if tariff_file is None:
            st.caption(f"No photo? The sample tariff ({sample.replace('_', ' ').title()}) is used.")
        days = st.number_input("Days in hospital", min_value=1, max_value=60, value=4)
        est_linked = st.number_input("Doctor, OT, nursing estimate (₹)", min_value=0, step=1000, value=76800)
        est_meds = st.number_input("Medicines and tests estimate (₹)", min_value=0, step=1000, value=20000)
        if st.button("Check all rooms", type="primary", width="stretch"):
            read_document(f"tariff_{choice}", "tariff", tariff_file, f"tariff_{sample}",
                          demo_mode, TariffExtract, extract_tariff)

    with right:
        doc = st.session_state.get(f"tariff_{choice}")
        if doc is None:
            st.info("Add the tariff photo (or use the sample) and press **Check all rooms**.")
        elif not doc["model"].room_options:
            st.error("No room rates found in this photo. Try a clearer, straight-on photo.")
        else:
            est_items = [
                LineItem(description="Doctor, OT, nursing (estimate)", amount=est_linked, category="doctor_fees"),
                LineItem(description="Medicines and tests (estimate)", amount=est_meds, category="pharmacy"),
            ]
            rows = admission_guard(policy, doc["model"], int(days), est_items)
            best, nxt, extra = next_room_cost(rows)

            show_html(stamp_html(best, nxt, extra))
            show_html(chip("engine"))
            show_html(room_cards_html(rows))
            if best.copay:
                st.caption(f"Co-pay of about {format_inr(best.copay)} applies whichever room you choose.")

            items, totals = admission_summary(rows)
            limit_text = (f"Your policy pays room rent up to {format_inr(best.eligible_rate)} a day. "
                          "A costlier room also cuts doctor, OT and nursing charges in the same ratio."
                          if best.eligible_rate is not None else "Your policy has no room rent limit.")
            headline = f"Choose {best.category}" + (
                f": {nxt.category} would cost you {format_inr(extra)} more." if nxt else ".")
            explanation_card(items, totals, lang, "admission", headline, limit_text)

            with st.expander("Why? Show the policy clause"):
                st.markdown("**Room rent limit**")
                st.write(policy.room_rent_limit.clause_text or "Not found in the policy.")
                if policy.proportionate_deduction_clause:
                    st.markdown("**Proportionate deduction**")
                    st.write(policy.proportionate_deduction_clause)
            with st.expander("See the full breakdown"):
                st.dataframe(pd.DataFrame([{
                    "Room": r.category, "Rate / day": format_inr(r.rate_per_day),
                    "Room rent cut": format_inr(r.room_loss), "Doctor, OT, nursing cut": format_inr(r.linked_loss),
                    "Total you lose": format_inr(r.total_at_risk),
                } for r in rows]), hide_index=True, width="stretch")
            if show_seen:
                masked_preview(doc)


# ---------------------------------------------------------------------------
# Bill Watch: what will be cut from this bill?
# ---------------------------------------------------------------------------
with tab_bill:
    with st.container(border=True):
        up_col, btn_col = st.columns([3, 1], vertical_alignment="bottom")
        bill_file = up_col.file_uploader("Interim or final bill photo", type=["png", "jpg", "jpeg"], key="bill_upload")
        if btn_col.button("Check my bill", type="primary", width="stretch"):
            read_document(f"bill_{choice}", "bill", bill_file, f"bill_{sample}", demo_mode, BillExtract, extract_bill)
        if bill_file is None:
            st.caption(f"No photo? The sample bill ({sample.replace('_', ' ').title()}) is used.")

    bill_doc = st.session_state.get(f"bill_{choice}")
    if bill_doc is None:
        st.info("Add the bill photo (or use the sample) and press **Check my bill**.")
    else:
        bill: BillExtract = bill_doc["model"]
        result = check_bill(policy, bill)

        show_html(framed(bill_hero_html(result.total_at_risk, result.total_bill, result.payable), DANGER))
        show_html(chip("engine"))
        if result.findings:
            st.dataframe(pd.DataFrame([{
                "Item": f.item, "Charged": format_inr(f.amount), "At risk": format_inr(f.risk_amount),
                "What you can do": f.fix,
            } for f in result.findings]), hide_index=True, width="stretch")
        else:
            st.success("Nothing in this bill looks likely to be cut.")

        items, totals = bill_summary(result)
        with st.spinner("Gemini is writing the explanation…"):
            data, _ = cached_explain(json.dumps([f.model_dump() for f in items], ensure_ascii=False),
                                     json.dumps(totals), lang, "bill")
        ask_col, docs_col = st.columns(2, gap="large")
        with ask_col:
            st.markdown("### Ask the billing desk")
            questions = (data or {}).get("questions_to_ask_billing_desk") or list(
                dict.fromkeys(f.fix for f in result.findings))
            st.markdown("\n".join(f"{n}. {q}" for n, q in enumerate(questions, 1)) or "Nothing to ask.")
        with docs_col:
            st.markdown("### Documents to collect")
            st.markdown("\n".join(f"- {d}" for d in bill.missing_documents) or "Nothing missing.")

        top = sorted(result.findings, key=lambda f: -f.risk_amount)[:3]
        explanation_card(items, totals, lang, "bill",
                         f"{format_inr(result.total_at_risk)} of your {format_inr(result.total_bill)} bill may be cut.",
                         " ".join(f"{f.item}: {format_inr(f.risk_amount)}." for f in top),
                         show_questions=False)

        with st.expander("Why is each item cut? Show the policy clauses"):
            for f in result.findings:
                st.markdown(f"**{f.item}**: {format_inr(f.risk_amount)}")
                st.write(f.reason)
                if f.clause_text:
                    st.caption(f"Policy: {f.clause_text}")
        if show_seen:
            masked_preview(bill_doc)


# ---------------------------------------------------------------------------
# Policy X-Ray: the rules that decide every cut
# ---------------------------------------------------------------------------
with tab_xray:
    show_html(chip("read"))
    c1, c2, c3, c4 = st.columns(4)
    room_rate = eligible_rate(policy)
    c1.metric("Sum insured", format_inr(policy.sum_insured), border=True)
    c2.metric("Room rent / day", format_inr(room_rate) if room_rate else "No cap", border=True)
    c3.metric("ICU", describe_limit(policy, "icu"), border=True)
    c4.metric("Co-pay", f"{policy.copay_percent:g}%", border=True)

    safe_col, cut_col = st.columns(2, gap="large")
    with safe_col, st.container(border=True):
        st.markdown("### Never cut for your room choice")
        exempt = [CATEGORY_NAMES.get(c, c) for c in policy.proportionate_deduction_exceptions]
        st.write(", ".join(exempt).capitalize() if exempt else "Nothing. Every charge can be cut.")
        st.caption("Consumables: " + ("covered." if policy.consumables_covered else "not covered, you pay for them."))
    with cut_col, st.container(border=True):
        st.markdown("### Cut if the room is above the limit")
        st.write(", ".join(CATEGORY_NAMES.get(c, c) for c in sorted(linked_categories(policy))).capitalize())

    if policy.waiting_periods:
        with st.expander(f"Waiting periods ({len(policy.waiting_periods)})"):
            for w in policy.waiting_periods:
                st.markdown(f"**{w.condition}**: {w.months or '?'} months")
                if w.clause_text:
                    st.caption(w.clause_text)
    if policy.sub_limits:
        with st.expander(f"Sub-limits ({len(policy.sub_limits)})"):
            for s in policy.sub_limits:
                st.markdown(f"**{s.treatment}**: {format_inr(s.limit_amount)}")
                if s.clause_text:
                    st.caption(s.clause_text)
    for title, text in [("Room rent clause", policy.room_rent_limit.clause_text),
                        ("ICU clause", policy.icu_limit.clause_text),
                        ("Co-pay clause", policy.copay_clause),
                        ("Proportionate deduction clause", policy.proportionate_deduction_clause)]:
        if text:
            with st.expander(title):
                st.write(text)

st.caption("Guidance only, not legal or financial advice. The insurer or TPA makes the final decision.")
