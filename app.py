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
from gemini_client import (  # noqa: E402
    GeminiError, explain, extract_bill, extract_policy, extract_tariff, load_demo, save_demo,
)
from models import BillExtract, LineItem, PolicyExtract, RoomCheck, TariffExtract  # noqa: E402
from pii_shield import shield_image_bytes  # noqa: E402
from frame_border import DANGER, SAFE, framed, inject_frame_css  # noqa: E402
from voice_orb import render_voice_orb  # noqa: E402

inject_frame_css()

GREEN, RED = "#1a7f37", "#cf222e"

# Demo policy -> (demo cache name, sample PDF, sample name used for tariff/bill photos)
DEMO_POLICIES = {
    "New India Floater (demo)": ("policy_new_india", "Prospectus New India Floater Mediclaim final.pdf", "sri_varuna"),
    "Arogya Sanjeevani (demo)": ("policy_arogya", "arogya-sanjeevani-policy-policy-wordings.pdf", "netra_care"),
}
UPLOAD_POLICY = "Upload policy PDF"
CATEGORY_NAMES = {
    "doctor_fees": "doctor fees", "nursing": "nursing", "ot_charges": "OT charges", "other": "other charges",
    "pharmacy": "medicines", "consumables": "consumables", "implants": "implants", "diagnostics": "tests",
}


# ---------------------------------------------------------------------------
# Small UI helpers
# ---------------------------------------------------------------------------
def gemini_badge() -> None:
    st.badge("Read by Gemini", icon=":material/visibility:", color="blue")


def engine_badge() -> None:
    st.badge("Calculated by our engine", icon=":material/calculate:", color="green")


@st.cache_data(show_spinner=False)
def text_to_mp3(text: str, lang: str) -> bytes:
    """Turn text into speech with gTTS (needs internet)."""
    from gtts import gTTS
    buf = io.BytesIO()
    gTTS(text=text, lang=lang).write_to_fp(buf)
    return buf.getvalue()


def play_voice(text: str, lang: str) -> None:
    """Speak the explanation through the Voice Orb. Voice must never crash the app."""
    try:
        mp3 = text_to_mp3(text, lang)
    except Exception:
        st.caption("🔇 Voice is not available right now (it needs internet).")
        return
    try:
        render_voice_orb(mp3, f"Listen in {LANGUAGE_NAMES.get(lang, 'English')}")
    except Exception:
        st.audio(mp3, format="audio/mp3")  # plain player if the orb cannot render


@st.cache_data(show_spinner=False)
def shield(data: bytes) -> tuple[bytes, object, object, str]:
    """PII Shield, cached so re-runs do not repeat OCR."""
    return shield_image_bytes(data)


@st.cache_data(show_spinner=False)
def cached_explain(items_json: str, totals_json: str, lang: str, context: str) -> tuple[dict | None, str | None]:
    """Gemini explanation; failures are cached too so we do not retry on every click."""
    try:
        result = explain(json.loads(items_json), json.loads(totals_json), lang, context)
        return result.model_dump(), None
    except GeminiError as err:
        return None, str(err)


def get_explanation(items: list, totals: dict, lang: str, context: str) -> tuple[dict | None, str | None]:
    items_json = json.dumps([i.model_dump() if hasattr(i, "model_dump") else i for i in items],
                            ensure_ascii=False)
    with st.spinner("Gemini is writing the explanation…"):
        return cached_explain(items_json, json.dumps(totals), lang, context)


def explanation_box(data: dict | None, error: str | None, lang: str, fallback_headline: str,
                    fallback_text: str, show_questions: bool = True) -> None:
    """Gemini's explanation, or our own English summary if Gemini is unavailable."""
    with st.container(border=True):
        if data:
            gemini_badge()
            st.markdown(f"#### {data['headline']}")
            st.write(data["explanation"])
            if show_questions and data["questions_to_ask_billing_desk"]:
                st.markdown("**Ask the billing desk:**")
                for q in data["questions_to_ask_billing_desk"]:
                    st.markdown(f"- {q}")
            play_voice(f"{data['headline']} {data['explanation']}", lang)
        else:
            st.warning(f"Gemini explanation unavailable, showing a plain summary instead. ({error})")
            st.markdown(f"#### {fallback_headline}")
            st.write(fallback_text)
            play_voice(f"{fallback_headline} {fallback_text}", "en")


def describe_limit(policy: PolicyExtract, which: str = "room") -> str:
    limit = policy.room_rent_limit if which == "room" else policy.icu_limit
    if limit.type == "percent_of_si" and limit.value is not None:
        rate = (policy.sum_insured or 0) * limit.value / 100
        if limit.max_per_day:
            rate = min(rate, limit.max_per_day)
        cap = f", max {format_inr(limit.max_per_day)}" if limit.max_per_day else ""
        return f"{limit.value:g}% of sum insured{cap} = {format_inr(rate)}/day"
    if limit.type == "fixed_amount":
        return f"{format_inr(limit.value)}/day"
    if limit.type == "category":
        return f"Room category: {limit.category_name}"
    return "No limit"


def show_masked_pair(doc: dict) -> None:
    if doc.get("original") is None:
        return
    left, right = st.columns(2)
    left.image(doc["original"], caption="Your photo (stays on this computer)", width="stretch")
    right.image(doc["masked"], caption=f"What Gemini sees — {doc['method']}", width="stretch")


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
            st.info("Upload a policy PDF to begin.")
            return None
        with st.spinner("Gemini is reading the policy…"):
            return extract_policy(uploaded.getvalue())
    except GeminiError as err:
        st.error(f"Could not read the policy: {err}")
    except Exception as err:  # unexpected: show, never crash
        st.error(f"Could not load the policy: {type(err).__name__}: {err}")
    return None


def read_image_document(uploaded, sample_png: str, demo_name: str, demo_mode: bool, schema, extractor) -> dict:
    """Shared path for tariffs and bills: PII Shield -> Gemini -> validated model.

    Returns {"model", "original", "masked", "method", "source"}. In demo mode without an
    upload, the sample is still masked locally (to show the shield) but the saved
    Gemini result is loaded instead of calling Gemini.
    """
    sample_path = SAMPLES_DIR / sample_png
    if uploaded is not None:
        data, source = uploaded.getvalue(), uploaded.name
    elif sample_path.exists():
        data, source = sample_path.read_bytes(), f"sample {sample_png}"
    else:
        data, source = None, "demo"
    doc = {"original": None, "masked": None, "method": "", "source": source}
    masked_png = None
    if data is not None:
        masked_png, doc["original"], doc["masked"], doc["method"] = shield(data)
    if demo_mode and uploaded is None:
        doc["model"] = load_demo(demo_name, schema)
    else:
        with st.spinner("Gemini is reading…"):
            doc["model"] = extractor(masked_png, "image/png")
    return doc


def run_reader(state_key: str, what: str, **kwargs) -> None:
    """Call read_image_document and store the result, showing errors instead of crashing."""
    try:
        st.session_state[state_key] = read_image_document(**kwargs)
    except GeminiError as err:
        st.error(f"Could not read the {what}: {err}")
    except Exception as err:
        st.error(f"Something went wrong reading the {what}: {type(err).__name__}: {err}")


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Your policy")
    choice = st.radio("Policy", [*DEMO_POLICIES, UPLOAD_POLICY], label_visibility="collapsed")
    uploaded_policy = None
    if choice == UPLOAD_POLICY:
        uploaded_policy = st.file_uploader("Policy wording or prospectus (PDF)", type=["pdf"])
    demo_mode = st.toggle("Demo mode", value=False, help="Use saved Gemini results; works without internet.")
    show_masked = st.toggle("Show what Gemini sees", value=True,
                            help="Show the photo after the PII Shield has hidden personal details.")
    language_label = st.selectbox("Explanation language", list(LANGUAGES))
    lang = LANGUAGES[language_label]

    policy = get_policy(choice, uploaded_policy, demo_mode)
    if policy is not None:
        si = st.number_input("Your sum insured (₹)", min_value=50000, step=50000,
                             value=int(policy.sum_insured or 300000), key=f"si_{choice}")
        policy = policy.model_copy(update={"sum_insured": float(si)})
        st.divider()
        gemini_badge()
        st.markdown(f"**{policy.product_name or 'Policy'}**  \n{policy.insurer or ''}")
        st.markdown(f"🛏️ **Room:** {describe_limit(policy)}")
        st.markdown(f"💸 **Co-pay:** {policy.copay_percent:g}%")
        exempt = ", ".join(CATEGORY_NAMES.get(c, c) for c in policy.proportionate_deduction_exceptions) or "none"
        st.markdown(f"🛡️ **Never cut for room choice:** {exempt}")

sample = DEMO_POLICIES[choice][2] if choice in DEMO_POLICIES else "sri_varuna"

# ---------------------------------------------------------------------------
# Header and tabs
# ---------------------------------------------------------------------------
st.title("🛡️ ClaimKavach")
st.caption("Stops the claim cut at the admission desk. Gemini reads your documents; our engine does the maths.")

if policy is None:
    st.stop()

tab_guard, tab_bill, tab_xray = st.tabs(["🏥 Admission Guard", "🧾 Bill Watch", "🔍 Policy X-Ray"])


# ---------------------------------------------------------------------------
# Admission Guard
# ---------------------------------------------------------------------------
def rooms_table(rows: list[RoomCheck]) -> None:
    df = pd.DataFrame([{
        "Room": ("⭐ " if r.recommended else "") + r.category,
        "Rate / day": r.rate_per_day,
        "Policy pays / day": r.eligible_rate if r.eligible_rate is not None else r.rate_per_day,
        "Room rent cut": r.room_loss,
        "Doctor/OT/nursing cut": r.linked_loss,
        "Total at risk": r.total_at_risk,
    } for r in rows])
    money = [c for c in df.columns if c != "Room"]
    styled = (df.style
              .format({c: format_inr for c in money})
              .map(lambda v: f"color: {GREEN if v == 0 else RED}; font-weight: 700", subset=["Total at risk"]))
    st.dataframe(styled, hide_index=True, width="stretch")


with tab_guard:
    left, right = st.columns([2, 3], gap="large")
    with left:
        st.subheader("Before admission")
        tariff_file = st.file_uploader("Photo of the hospital room tariff", type=["png", "jpg", "jpeg"],
                                       key="tariff_upload")
        if tariff_file is None:
            st.caption(f"No photo? We will use the sample tariff ({sample.replace('_', ' ').title()}).")
        days = st.number_input("Expected days in hospital", min_value=1, max_value=60, value=4)
        est_linked = st.number_input("Estimated doctor / OT / nursing charges (₹)", min_value=0,
                                     step=1000, value=76800)
        est_meds = st.number_input("Estimated medicines / tests (₹)", min_value=0, step=1000, value=20000,
                                   help="Counted as medicines (pharmacy).")
        if st.button("Check all rooms", type="primary", width="stretch"):
            run_reader("tariff_doc", "tariff", uploaded=tariff_file, sample_png=f"tariff_{sample}.png",
                       demo_name=f"tariff_{sample}", demo_mode=demo_mode,
                       schema=TariffExtract, extractor=extract_tariff)

    with right:
        doc = st.session_state.get("tariff_doc")
        tariff: TariffExtract | None = doc["model"] if doc else None
        if tariff is None:
            st.info("Upload a tariff photo (or use the sample) and press **Check all rooms**.")
        elif not tariff.room_options:
            st.error("Gemini could not find any room rates in this photo. Try a clearer photo.")
        else:
            est_items = [
                LineItem(description="Doctor / OT / nursing (estimate)", amount=est_linked, category="doctor_fees"),
                LineItem(description="Medicines / tests (estimate)", amount=est_meds, category="pharmacy"),
            ]
            rows = admission_guard(policy, tariff, int(days), est_items)
            best, nxt, extra = next_room_cost(rows)

            # Room names come from Gemini's reading of a photo: escape them before using HTML.
            best_name = html.escape(best.category)
            if nxt is not None:
                second_line = f"{html.escape(nxt.category)} would cost you <b>{format_inr(extra)}</b> more."
            else:
                second_line = "It has the lowest cut of all rooms on this tariff."
            at_risk_line = ("" if best.total_at_risk == 0 else
                            f"<div>Even this room: {format_inr(best.total_at_risk)} may be cut.</div>")
            st.markdown(framed(
                f'<div style="font-size:1.7rem;font-weight:700;color:{GREEN}">Choose {best_name}</div>'
                f'<div style="font-size:1.15rem">{second_line}</div>{at_risk_line}',
                SAFE, background="#e6f4ea"), unsafe_allow_html=True)
            st.write("")
            gemini_badge()
            st.caption(f"Rooms read from: {tariff.hospital_name or doc['source']}")
            engine_badge()
            rooms_table(rows)
            if best.copay:
                st.caption(f"Co-pay of about {format_inr(best.copay)} applies whichever room you choose.")

            items, totals = admission_summary(rows)
            data, error = get_explanation(items, totals, lang, "admission")
            fallback = (f"Your policy pays up to {format_inr(best.eligible_rate)} per day for the room. "
                        f"Rooms above that also cut doctor, OT and nursing charges in the same ratio."
                        if best.eligible_rate is not None else "Your policy has no room rent limit.")
            headline = f"Choose {best.category}" + (
                f" — {nxt.category} would cost you {format_inr(extra)} more." if nxt else ".")
            explanation_box(data, error, lang, headline, fallback)

            with st.expander("📜 Policy clause (exact words)"):
                st.markdown("**Room rent limit**")
                st.write(policy.room_rent_limit.clause_text or "Not found in the policy.")
                if policy.proportionate_deduction_clause:
                    st.markdown("**Proportionate deduction**")
                    st.write(policy.proportionate_deduction_clause)

            if show_masked:
                with st.expander("👁️ What Gemini sees", expanded=False):
                    show_masked_pair(doc)


# ---------------------------------------------------------------------------
# Bill Watch
# ---------------------------------------------------------------------------
with tab_bill:
    st.subheader("During the stay: check the interim bill")
    up_col, btn_col = st.columns([3, 1], vertical_alignment="bottom")
    bill_file = up_col.file_uploader("Photo of the interim or final bill", type=["png", "jpg", "jpeg"],
                                     key="bill_upload")
    if btn_col.button("Check my bill", type="primary", width="stretch"):
        run_reader("bill_doc", "bill", uploaded=bill_file, sample_png=f"bill_{sample}.png",
                   demo_name=f"bill_{sample}", demo_mode=demo_mode,
                   schema=BillExtract, extractor=extract_bill)
    if bill_file is None:
        st.caption(f"No photo? We will use the sample bill ({sample.replace('_', ' ').title()}).")

    bill_doc = st.session_state.get("bill_doc")
    if bill_doc is None:
        st.info("Upload a bill photo (or use the sample) and press **Check my bill**.")
    else:
        bill: BillExtract = bill_doc["model"]
        if show_masked:
            show_masked_pair(bill_doc)

        result = check_bill(policy, bill)
        share = result.total_at_risk / result.total_bill if result.total_bill else 0.0

        engine_badge()
        big, m1, m2 = st.columns([2, 1, 1])
        big.markdown(framed(
            f'<div style="font-size:1rem;color:#57606a">Likely to be cut by the insurer</div>'
            f'<div style="font-size:3rem;font-weight:800;color:{RED};line-height:1.1">'
            f'{format_inr(result.total_at_risk)}</div>',
            DANGER), unsafe_allow_html=True)
        m1.metric("Total bill", format_inr(result.total_bill))
        m2.metric("Likely payable by insurer", format_inr(result.payable))
        st.progress(min(share, 1.0), text=f"{share:.0%} of this bill is at risk")

        if result.findings:
            df = pd.DataFrame([{
                "Item": f.item, "Charged": f.amount, "At risk": f.risk_amount,
                "Why": f.reason, "Policy clause": f.clause_text or "—", "What you can do": f.fix,
            } for f in result.findings])
            st.dataframe(
                df.style.format({"Charged": format_inr, "At risk": format_inr})
                  .map(lambda _: f"color: {RED}; font-weight: 700", subset=["At risk"]),
                hide_index=True, width="stretch",
                column_config={"Why": st.column_config.TextColumn(width="large"),
                               "Policy clause": st.column_config.TextColumn(width="medium")},
            )
        else:
            st.success("Nothing in this bill looks likely to be cut. 🎉")

        items, totals = bill_summary(result)
        data, error = get_explanation(items, totals, lang, "bill")

        st.markdown("### 🙋 Ask the billing desk")
        questions = (data or {}).get("questions_to_ask_billing_desk") or list(
            dict.fromkeys(f.fix for f in result.findings))
        for q in questions:
            st.markdown(f"- {q}")

        if bill.missing_documents:
            st.markdown("### 📎 Documents to collect")
            gemini_badge()
            for d in bill.missing_documents:
                st.markdown(f"- {d}")

        fallback_headline = f"{format_inr(result.total_at_risk)} of your {format_inr(result.total_bill)} bill may be cut."
        fallback_text = " ".join(
            f"{f.item}: {format_inr(f.risk_amount)}." for f in sorted(result.findings, key=lambda f: -f.risk_amount)[:4])
        explanation_box(data, error, lang, fallback_headline, fallback_text, show_questions=False)


# ---------------------------------------------------------------------------
# Policy X-Ray
# ---------------------------------------------------------------------------
with tab_xray:
    st.subheader(f"Policy X-Ray: {policy.product_name or 'your policy'}")
    gemini_badge()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Sum insured", format_inr(policy.sum_insured), border=True)
    room_rate = eligible_rate(policy)
    c2.metric("Room rent limit / day", format_inr(room_rate) if room_rate else "No cap", border=True,
              help=describe_limit(policy))
    c3.metric("ICU limit", describe_limit(policy, "icu"), border=True)
    c4.metric("Co-pay", f"{policy.copay_percent:g}%", border=True)

    linked = linked_categories(policy)
    exempt_col, cut_col = st.columns(2)
    with exempt_col:
        st.markdown("#### ✅ Never cut because of your room choice")
        exempt = [CATEGORY_NAMES.get(c, c) for c in policy.proportionate_deduction_exceptions]
        st.write(", ".join(exempt) if exempt else "Nothing: every linked charge can be cut.")
        st.markdown("#### ✂️ Cut in proportion if your room is above the limit")
        st.write(", ".join(CATEGORY_NAMES.get(c, c) for c in sorted(linked)))
    with cut_col:
        st.markdown("#### 🧴 Consumables")
        st.write("Covered by this policy." if policy.consumables_covered
                 else "Not covered: gloves, masks and similar items are paid by you.")

    if policy.waiting_periods:
        st.markdown("#### ⏳ Waiting periods")
        st.dataframe(pd.DataFrame([{"Condition": w.condition, "Months": w.months} for w in policy.waiting_periods]),
                     hide_index=True, width="stretch")
    if policy.sub_limits:
        st.markdown("#### 📏 Sub-limits")
        st.dataframe(pd.DataFrame([{"Treatment": s.treatment, "Limit": format_inr(s.limit_amount)}
                                   for s in policy.sub_limits]), hide_index=True, width="stretch")

    st.markdown("#### 📜 Exact clauses")
    clauses = [
        ("Room rent limit", policy.room_rent_limit.clause_text),
        ("ICU limit", policy.icu_limit.clause_text),
        ("Co-pay", policy.copay_clause),
        ("Proportionate deduction", policy.proportionate_deduction_clause),
        *[(f"Waiting period: {w.condition}", w.clause_text) for w in policy.waiting_periods],
        *[(f"Sub-limit: {s.treatment}", s.clause_text) for s in policy.sub_limits],
    ]
    for title, text in clauses:
        if text:
            with st.expander(title):
                st.write(text)

st.divider()
st.caption("ClaimKavach gives guidance only, not legal or financial advice. The insurer / TPA makes the final decision.")
