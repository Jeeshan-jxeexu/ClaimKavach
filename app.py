"""ClaimKavach - stops the claim cut at the admission desk.

Run: python -m streamlit run app.py

Flow: upload -> PII Shield -> Gemini reads -> schema check -> rules engine -> Gemini explains -> UI.
Gemini never calculates: every rupee number on screen comes from engine.py.
Layout: one column, numbered steps top to bottom, result directly below the steps.
"""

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
from ui import (  # noqa: E402
    PAGE_CSS, bill_hero_html, bill_stamp_html, brand_html, chip, hero_html, note_html, receipt_html,
    room_cards_html, scroll_to_html, stamp_html, step_html, tags_html,
)
from voice_orb import render_voice_orb  # noqa: E402

# Demo policy -> (demo cache name, sample PDF, sample used for the room price list and bill)
DEMO_POLICIES = {
    "New India Floater (demo)": ("policy_new_india", "Prospectus New India Floater Mediclaim final.pdf", "sri_varuna"),
    "Arogya Sanjeevani (demo)": ("policy_arogya", "arogya-sanjeevani-policy-policy-wordings.pdf", "netra_care"),
}
UPLOAD_POLICY = "Upload my policy"
CATEGORY_NAMES = {
    "doctor_fees": "doctor fees", "nursing": "nursing", "ot_charges": "operation theatre", "other": "other charges",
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
        st.caption("Voice needs internet. It is not available right now.")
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
        return f"{limit.value:g}% = {format_inr(rate)}\u00a0a\u00a0day"  # no-break: keep "a day" with the amount
    if limit.type == "fixed_amount":
        return f"{format_inr(limit.value)}\u00a0a\u00a0day"
    if limit.type == "category":
        return str(limit.category_name)
    return "No limit"


def pick_source(kind: str, uploaded, sample_png: str) -> tuple[str | None, bytes | None]:
    """Which document the family chose for this step: their photo or the sample. Latest action wins."""
    key = f"{kind}_src_{choice}"
    if uploaded is not None and st.session_state.get(f"{key}_id") != uploaded.file_id:
        st.session_state[f"{key}_id"] = uploaded.file_id      # a new photo was just added
        st.session_state[key] = "upload"
        st.session_state.pop(f"{kind}_{choice}", None)         # old result no longer matches
    if uploaded is None and st.session_state.get(key) == "upload":
        st.session_state[key] = None
    if st.session_state.get(key) == "upload" and uploaded is not None:
        return "upload", uploaded.getvalue()
    if st.session_state.get(key) == "sample":
        return "sample", (SAMPLES_DIR / sample_png).read_bytes()
    return None, None


def use_sample(kind: str) -> None:
    """Button callback: choose the sample document and clear any old result."""
    st.session_state[f"{kind}_src_{choice}"] = "sample"
    st.session_state.pop(f"{kind}_{choice}", None)


def source_step(kind: str, upload_label: str, sample_label: str, sample_png: str) -> tuple[str | None, bytes | None]:
    """Step 1 body: upload a photo OR use the sample, then a clear confirmation with a thumbnail."""
    up_col, sample_col = st.columns(2, gap="medium")
    uploaded = up_col.file_uploader(upload_label, type=["png", "jpg", "jpeg"], key=f"{kind}_upload_{choice}")
    sample_col.markdown("**Or try it first**")
    sample_col.button(sample_label, key=f"{kind}_sample_btn_{choice}", width="stretch",
                      on_click=use_sample, args=(kind,))
    source, data = pick_source(kind, uploaded, sample_png)
    if source:
        thumb_col, text_col = st.columns([1, 5], vertical_alignment="center")
        try:
            thumb_col.image(data, width=110)
        except Exception:
            pass  # unreadable image: the check step will explain
        text_col.markdown(f'<div class="ck-ok">✓ {"Photo added" if source == "upload" else sample_label.replace("Use ", "").capitalize() + " selected"}</div>',
                          unsafe_allow_html=True)
    return source, data


def read_document(kind: str, what: str, source: str | None, data: bytes | None, demo_name: str,
                  schema, extractor) -> None:
    """PII Shield -> Gemini (or the saved demo result) -> session state, with plain-language errors."""
    if source is None:
        st.error(f"First add a photo in Step 1, or press 'Use sample {what}'.")
        return
    try:
        masked_png, original, masked, method = shield(data)
        if demo_mode and source == "sample":
            model = load_demo(demo_name, schema)
        else:
            with st.spinner("Gemini is reading the photo…"):
                model = extractor(masked_png, "image/png")
        st.session_state[f"{kind}_{choice}"] = {"model": model, "original": original, "masked": masked,
                                                "method": method}
        st.session_state["scroll_to_result"] = kind
    except GeminiError as err:
        if "quota" in str(err).lower():
            st.error(f"We couldn't read this photo right now: the reading service reached today's limit. "
                     f"Press 'Use sample {what}', or turn on Demo mode in Presenter settings.")
        else:
            st.error(f"We couldn't read this photo. Try a clearer photo, or press 'Use sample {what}'.")
    except Exception:
        st.error(f"We couldn't read this photo. Try a clearer photo, or press 'Use sample {what}'.")


def masked_pair(original, masked, method: str) -> None:
    left, right = st.columns(2)
    left.image(original, caption="Your photo (stays on this computer)", width="stretch")
    right.image(masked, caption=f"Sent to Gemini: personal details hidden ({method})", width="stretch")


def result_anchor(kind: str) -> None:
    """'Your result' heading; scrolls into view right after a check."""
    show_html(f'<div id="ck-result-{kind}" class="ck-result-title">Your result</div>')
    if st.session_state.get("scroll_to_result") == kind:
        st.session_state.pop("scroll_to_result")
        st.iframe(scroll_to_html(f"ck-result-{kind}"), height=1)


# ---------------------------------------------------------------------------
# Loading the policy
# ---------------------------------------------------------------------------
def get_policy(choice: str, uploaded, demo_mode: bool) -> PolicyExtract | None:
    """Policy from the demo cache, the sample PDF, or the family's upload."""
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
    except Exception:
        st.error("We couldn't read this policy file. Try another PDF, or choose a demo policy.")
    return None


# ---------------------------------------------------------------------------
# Page: header, hero, sidebar
# ---------------------------------------------------------------------------
show_html(PAGE_CSS)
inject_frame_css()

brand_col, lang_col = st.columns([5, 4], vertical_alignment="center")
with brand_col:
    show_html(brand_html())
with lang_col, st.container(horizontal_alignment="right"):
    language_label = st.segmented_control("Language", list(LANGUAGES), default="English", key="lang",
                                          label_visibility="collapsed") or "English"
lang = LANGUAGES[language_label]
show_html(hero_html())

# Presenter toggles live at the bottom of the sidebar but are needed earlier: read them from state.
demo_mode = st.session_state.get("demo_mode", False)
show_seen = st.session_state.get("show_seen", True)

with st.sidebar:
    st.markdown("## Step 0 · Your policy")
    choice = st.selectbox("Which policy do you have?", [*DEMO_POLICIES, UPLOAD_POLICY])
    uploaded_policy = None
    if choice == UPLOAD_POLICY:
        uploaded_policy = st.file_uploader("Your policy document (PDF)", type=["pdf"])
        st.caption("The policy wording or prospectus from your insurer.")
    policy = get_policy(choice, uploaded_policy, demo_mode)

    if policy is not None:
        si_key = f"si_{choice}"
        si = st.session_state.get(si_key, int(policy.sum_insured or 300000))
        policy = policy.model_copy(update={"sum_insured": float(si)})
        with st.container(border=True):
            st.markdown(f"**{policy.product_name or 'Your policy'}**")
            st.markdown(f"Sum insured: **{format_inr(policy.sum_insured)}**  \n"
                        f"Room limit: **{describe_limit(policy)}**  \n"
                        f"ICU limit: **{describe_limit(policy, 'icu')}**  \n"
                        f"Co-pay: **{policy.copay_percent:g}%**")
            show_html(chip("read"))
        with st.expander("Change sum insured"):
            st.number_input("Sum insured (₹)", min_value=50000, step=50000, value=int(si), key=si_key)
            st.caption(f"= {format_inr(st.session_state.get(si_key, si))}")

    st.divider()
    with st.expander("Presenter settings"):
        st.toggle("Demo mode", value=False, key="demo_mode")
        st.caption("Uses saved results for the samples, so it works without internet.")
        st.toggle("Show what Gemini sees", value=True, key="show_seen")
        st.caption("Shows each photo after personal details are hidden.")

if policy is None:
    show_html(note_html("Start with Step 0: choose your policy in the left panel."))
    st.stop()

sample = DEMO_POLICIES[choice][2] if choice in DEMO_POLICIES else "sri_varuna"
tab_guard, tab_bill, tab_xray = st.tabs(["🛏️ Before admission: choose a room", "🧾 During stay: check my bill",
                                         "📜 My policy, explained"])


# ---------------------------------------------------------------------------
# Before admission: which room keeps the claim whole?
# ---------------------------------------------------------------------------
with tab_guard:
    with st.container(border=True):
        show_html(step_html(1, "Add the room price list (tariff)",
                            "A clear phone photo of the hospital's room rate chart."))
        src, data = source_step("tariff", "📷 Upload a photo", "Use sample tariff", f"tariff_{sample}.png")

    with st.container(border=True):
        show_html(step_html(2, "Check the details", "Ask the hospital for its cost estimate. Defaults are typical."))
        c1, c2, c3 = st.columns(3)
        days = c1.number_input("Days in hospital", min_value=1, max_value=60, value=4, step=1)
        c1.caption(f"= {int(days)} {'day' if days == 1 else 'days'}")
        est_linked = c2.number_input("Doctor, OT, nursing estimate (₹)", min_value=0, step=1000, value=76800)
        c2.caption(f"= {format_inr(est_linked)}")
        est_meds = c3.number_input("Medicines and tests estimate (₹)", min_value=0, step=1000, value=20000)
        c3.caption(f"= {format_inr(est_meds)}")

    with st.container(border=True):
        show_html(step_html(3, "See which room is safe"))
        if st.button("Check all rooms →", type="primary", width="stretch"):
            read_document("tariff", "tariff", src, data, f"tariff_{sample}", TariffExtract, extract_tariff)

    doc = st.session_state.get(f"tariff_{choice}")
    if doc is None:
        show_html(note_html("Your result will appear here after Step 3."))
    elif not doc["model"].room_options:
        st.error("We couldn't find room prices in this photo. Try a clearer photo, or press 'Use sample tariff'.")
    else:
        result_anchor("tariff")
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
                      "A costlier room also makes the insurer cut doctor, operation and nursing charges."
                      if best.eligible_rate is not None else "Your policy has no room rent limit.")
        headline = f"Choose {best.category}" + (
            f". {nxt.category} would cost you {format_inr(extra)} more." if nxt else ".")
        explanation_card(items, totals, lang, "admission", headline, limit_text)

        with st.expander("Why? Show the policy clause"):
            st.markdown("**Room rent limit**")
            st.write(policy.room_rent_limit.clause_text or "Not found in the policy.")
            if policy.proportionate_deduction_clause:
                st.markdown("**Cut on other charges when the room costs more (proportionate deduction)**")
                st.write(policy.proportionate_deduction_clause)
        with st.expander("See the full breakdown"):
            st.dataframe(pd.DataFrame([{
                "Room": r.category, "Price a day": format_inr(r.rate_per_day),
                "Room rent cut": format_inr(r.room_loss), "Doctor, OT, nursing cut": format_inr(r.linked_loss),
                "Total you lose": format_inr(r.total_at_risk),
            } for r in rows]), hide_index=True, width="stretch")
        if show_seen and doc.get("original") is not None:
            with st.expander("What Gemini saw"):
                masked_pair(doc["original"], doc["masked"], doc["method"])


# ---------------------------------------------------------------------------
# During stay: what will be cut from this bill?
# ---------------------------------------------------------------------------
with tab_bill:
    step = 1
    with st.container(border=True):
        show_html(step_html(step, "Add the hospital bill", "A clear phone photo of the interim or final bill."))
        bill_src, bill_data = source_step("bill", "📷 Upload a photo", "Use sample bill", f"bill_{sample}.png")

    if show_seen:
        step += 1
        with st.container(border=True):
            show_html(step_html(step, "Review what Gemini will see",
                                "Name, phone, Aadhaar and ID numbers are blacked out before anything is sent."))
            if bill_src is None:
                st.caption("Add the bill in Step 1 first.")
            else:
                try:
                    _, original, masked, method = shield(bill_data)
                    masked_pair(original, masked, method)
                except Exception:
                    st.caption("This photo cannot be opened. Try another photo.")

    step += 1
    with st.container(border=True):
        show_html(step_html(step, "See what the insurer will cut"))
        if st.button("Check this bill →", type="primary", width="stretch"):
            read_document("bill", "bill", bill_src, bill_data, f"bill_{sample}", BillExtract, extract_bill)

    bill_doc = st.session_state.get(f"bill_{choice}")
    if bill_doc is None:
        show_html(note_html(f"Your result will appear here after Step {step}."))
    else:
        result_anchor("bill")
        bill: BillExtract = bill_doc["model"]
        result = check_bill(policy, bill)

        show_html(framed(bill_hero_html(result.total_at_risk, result.total_bill, result.payable), DANGER))
        show_html(bill_stamp_html(result))
        show_html(chip("engine"))
        if result.findings:
            show_html(receipt_html(result.findings, result.total_at_risk))

        items, totals = bill_summary(result)
        with st.spinner("Gemini is writing the explanation…"):
            data_bill, _ = cached_explain(json.dumps([f.model_dump() for f in items], ensure_ascii=False),
                                          json.dumps(totals), lang, "bill")
        with st.container(border=True):
            st.markdown("### Ask the billing desk")
            st.caption("Tick each one as you ask it.")
            questions = (data_bill or {}).get("questions_to_ask_billing_desk") or list(
                dict.fromkeys(f.fix for f in result.findings))
            for n, q in enumerate(questions):
                st.checkbox(q, key=f"ask_{choice}_{n}")
            if not questions:
                st.write("Nothing to ask.")
        if bill.missing_documents:
            with st.container(border=True):
                st.markdown("### Documents to collect")
                st.markdown("\n".join(f"- {d}" for d in bill.missing_documents))

        top = sorted(result.findings, key=lambda f: -f.risk_amount)[:3]
        explanation_card(items, totals, lang, "bill",
                         f"{format_inr(result.total_at_risk)} of your {format_inr(result.total_bill)} bill may be cut.",
                         " ".join(f"{f.item}: {format_inr(f.risk_amount)}." for f in top),
                         show_questions=False)

        with st.expander("Why? Show the policy clauses"):
            for f in result.findings:
                st.markdown(f"**{f.item}**: {format_inr(f.risk_amount)}")
                st.caption(f"Policy: {f.clause_text}" if f.clause_text else "Usual list of items insurers do not pay.")


# ---------------------------------------------------------------------------
# My policy, explained
# ---------------------------------------------------------------------------
with tab_xray:
    show_html(chip("read"))
    c1, c2, c3, c4 = st.columns(4)
    room_rate = eligible_rate(policy)
    c1.metric("Sum insured", format_inr(policy.sum_insured), border=True)
    c2.metric("Room rent a day", format_inr(room_rate) if room_rate else "No limit", border=True)
    c3.metric("ICU", describe_limit(policy, "icu"), border=True)
    c4.metric("Co-pay", f"{policy.copay_percent:g}%", border=True)

    with st.container(border=True):
        st.markdown("### Not cut by room deduction")
        st.caption("Paid in full even if you choose a costlier room.")
        exempt = [CATEGORY_NAMES.get(c, c) for c in policy.proportionate_deduction_exceptions]
        show_html(tags_html(exempt, "safe") if exempt else note_html("Nothing: every charge can be cut."))
        st.markdown("### Cut if the room costs more than the limit")
        show_html(tags_html([CATEGORY_NAMES.get(c, c) for c in sorted(linked_categories(policy))], "cut"))
        st.caption("Consumables (gloves, masks): " + ("covered." if policy.consumables_covered else "not covered."))

    if policy.waiting_periods:
        st.markdown("### Waiting periods")
        st.dataframe(pd.DataFrame([{"Condition": w.condition, "Months to wait": w.months}
                                   for w in policy.waiting_periods]), hide_index=True, width="stretch")
    if policy.sub_limits:
        st.markdown("### Limits for specific treatments")
        st.dataframe(pd.DataFrame([{"Treatment": s.treatment, "Most the insurer pays": format_inr(s.limit_amount)}
                                   for s in policy.sub_limits]), hide_index=True, width="stretch")
    st.markdown("### The exact policy words")
    for title, text in [("Room rent", policy.room_rent_limit.clause_text), ("ICU", policy.icu_limit.clause_text),
                        ("Co-pay", policy.copay_clause),
                        ("Cut on other charges (proportionate deduction)", policy.proportionate_deduction_clause)]:
        if text:
            with st.expander(title):
                st.write(text)

st.divider()
st.caption("Guidance only, not legal or financial advice. The insurer or TPA makes the final decision.")
