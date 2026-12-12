"""ClaimKavach - stops the claim cut at the admission desk.

Run: python -m streamlit run app.py

Flow: upload -> PII Shield -> Gemini reads -> schema check -> rules engine -> Gemini explains -> UI.
Gemini never calculates: every rupee number on screen comes from engine.py.
"""

import io
import json

import pandas as pd
import streamlit as st

st.set_page_config(page_title="ClaimKavach", page_icon="🛡️", layout="wide")

from config import LANGUAGES, SAMPLES_DIR, format_inr  # noqa: E402
from engine import admission_guard, admission_summary, eligible_rate, next_room_cost  # noqa: E402
from gemini_client import (  # noqa: E402
    GeminiError, explain, extract_policy, extract_tariff, load_demo, save_demo,
)
from models import LineItem, PolicyExtract, RoomCheck, TariffExtract  # noqa: E402
from pii_shield import shield_image_bytes  # noqa: E402

GREEN, RED = "#1a7f37", "#cf222e"

DEMO_POLICIES = {
    "New India Floater (demo)": ("policy_new_india", "Prospectus New India Floater Mediclaim final.pdf"),
    "Arogya Sanjeevani (demo)": ("policy_arogya", "arogya-sanjeevani-policy-policy-wordings.pdf"),
}
UPLOAD_POLICY = "Upload policy PDF"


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
    """Voice must never crash the app."""
    try:
        st.audio(text_to_mp3(text, lang), format="audio/mp3")
    except Exception:
        st.caption("🔇 Voice is not available right now (it needs internet).")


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


def show_explanation(items: list, totals: dict, lang: str, context: str,
                     fallback_headline: str, fallback_text: str) -> None:
    """Explanation box with Gemini's words, or our own English text if Gemini is unavailable."""
    items_json = json.dumps([i.model_dump() if hasattr(i, "model_dump") else i for i in items],
                            ensure_ascii=False)
    with st.container(border=True):
        with st.spinner("Gemini is writing the explanation…"):
            data, error = cached_explain(items_json, json.dumps(totals), lang, context)
        if data:
            gemini_badge()
            st.markdown(f"#### {data['headline']}")
            st.write(data["explanation"])
            if data["questions_to_ask_billing_desk"]:
                st.markdown("**Ask the billing desk:**")
                for q in data["questions_to_ask_billing_desk"]:
                    st.markdown(f"- {q}")
            play_voice(f"{data['headline']} {data['explanation']}", lang)
        else:
            st.warning(f"Gemini explanation unavailable, showing a plain summary instead. ({error})")
            st.markdown(f"#### {fallback_headline}")
            st.write(fallback_text)
            play_voice(f"{fallback_headline} {fallback_text}", "en")


def describe_room_limit(policy: PolicyExtract) -> str:
    limit = policy.room_rent_limit
    rate = eligible_rate(policy)
    if limit.type == "percent_of_si":
        cap = f", max {format_inr(limit.max_per_day)}" if limit.max_per_day else ""
        return f"{limit.value:g}% of sum insured{cap} = {format_inr(rate)}/day"
    if limit.type == "fixed_amount":
        return f"{format_inr(rate)}/day"
    if limit.type == "category":
        return f"Room category: {limit.category_name}"
    return "No room rent limit"


# ---------------------------------------------------------------------------
# Loading documents
# ---------------------------------------------------------------------------
def get_policy(choice: str, uploaded, demo_mode: bool) -> PolicyExtract | None:
    """Policy from the demo cache, the sample PDF, or the user's upload."""
    try:
        if choice in DEMO_POLICIES:
            demo_name, pdf_name = DEMO_POLICIES[choice]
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


def read_image_document(kind: str, uploaded, sample_png: str, demo_name: str,
                        demo_mode: bool, show_masked: bool, schema, extractor):
    """Shared path for tariffs and bills: PII Shield -> Gemini -> validated model."""
    if demo_mode and uploaded is None:
        return load_demo(demo_name, schema)
    data = uploaded.getvalue() if uploaded is not None else (SAMPLES_DIR / sample_png).read_bytes()
    masked_png, original, masked, method = shield(data)
    if show_masked:
        left, right = st.columns(2)
        left.image(original, caption="Your photo (stays on this computer)", width="stretch")
        right.image(masked, caption=f"What Gemini sees — {method}", width="stretch")
    with st.spinner("Gemini is reading…"):
        return extractor(masked_png, "image/png")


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
        st.markdown(f"🛏️ **Room:** {describe_room_limit(policy)}")
        st.markdown(f"💸 **Co-pay:** {policy.copay_percent:g}%")
        exempt = ", ".join(policy.proportionate_deduction_exceptions) or "none"
        st.markdown(f"🛡️ **Not cut if room is too costly:** {exempt}")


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
            st.caption("No photo? We will use the sample Sri Varuna tariff.")
        days = st.number_input("Expected days in hospital", min_value=1, max_value=60, value=4)
        est_linked = st.number_input("Estimated doctor / OT / nursing charges (₹)", min_value=0,
                                     step=1000, value=76800)
        est_meds = st.number_input("Estimated medicines / tests (₹)", min_value=0, step=1000, value=20000,
                                   help="Counted as medicines (pharmacy).")
        if st.button("Check all rooms", type="primary", width="stretch"):
            try:
                st.session_state["tariff"] = read_image_document(
                    "tariff", tariff_file, "tariff_sri_varuna.png", "tariff_sri_varuna",
                    demo_mode, show_masked, TariffExtract, extract_tariff)
            except GeminiError as err:
                st.error(f"Could not read the tariff: {err}")
            except Exception as err:
                st.error(f"Something went wrong reading the tariff: {type(err).__name__}: {err}")

    with right:
        tariff: TariffExtract | None = st.session_state.get("tariff")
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

            if nxt is not None:
                second_line = f"{nxt.category} would cost you <b>{format_inr(extra)}</b> more."
            else:
                second_line = "It has the lowest cut of all rooms on this tariff."
            at_risk_line = ("" if best.total_at_risk == 0 else
                            f"<div>Even this room: {format_inr(best.total_at_risk)} may be cut.</div>")
            st.markdown(
                f"""<div style="background:#e6f4ea;border:2px solid {GREEN};border-radius:14px;padding:18px 22px;">
                <div style="font-size:1.7rem;font-weight:700;color:{GREEN}">Choose {best.category}</div>
                <div style="font-size:1.15rem">{second_line}</div>{at_risk_line}</div>""",
                unsafe_allow_html=True,
            )
            st.write("")
            gemini_badge()
            st.caption(f"Rooms read from: {tariff.hospital_name or 'tariff photo'}")
            engine_badge()
            rooms_table(rows)
            if best.copay:
                st.caption(f"Co-pay of about {format_inr(best.copay)} applies whichever room you choose.")

            items, totals = admission_summary(rows)
            fallback = (f"Your policy pays up to {format_inr(best.eligible_rate)} per day for the room. "
                        f"Rooms above that also cut doctor, OT and nursing charges in the same ratio."
                        if best.eligible_rate is not None else "Your policy has no room rent limit.")
            headline = f"Choose {best.category}" + (
                f" — {nxt.category} would cost you {format_inr(extra)} more." if nxt else ".")
            show_explanation(items, totals, lang, "admission", headline, fallback)

            with st.expander("📜 Policy clause (exact words)"):
                st.markdown("**Room rent limit**")
                st.write(policy.room_rent_limit.clause_text or "Not found in the policy.")
                if policy.proportionate_deduction_clause:
                    st.markdown("**Proportionate deduction**")
                    st.write(policy.proportionate_deduction_clause)

with tab_bill:
    st.info("Bill Watch is coming in the next phase.")

with tab_xray:
    st.info("Policy X-Ray is coming in the next phase.")
