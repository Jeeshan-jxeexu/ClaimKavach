"""ClaimKavach - stops the claim cut at the admission desk.

Run: python -m streamlit run app.py

Flow: upload -> PII Shield -> Gemini reads -> schema check -> rules engine -> Gemini explains -> UI.
Gemini never calculates: every rupee number on screen comes from engine.py.
Layout: one column, numbered steps top to bottom, result directly below the steps.

State: the engine result is stored in st.session_state when "Check" is pressed, so changing
the language only re-runs explain() + voice (both cached), never the engine or the photo reading.
"""

import base64
import io
import json
import logging
import time

import pandas as pd
import streamlit as st

st.set_page_config(page_title="ClaimKavach", page_icon="🛡️", layout="wide")

import gemini_client  # noqa: E402
from config import LANGUAGES, SAMPLES_DIR, format_inr  # noqa: E402
from engine import linked_categories, next_room_cost  # noqa: E402
from frame_border import DANGER, framed, inject_frame_css  # noqa: E402
from gemini_client import (  # noqa: E402
    GeminiError, explain, extract_bill, extract_policy, extract_tariff, load_demo, save_demo,
)
from models import BillExtract, Limit, PolicyExtract, TariffExtract  # noqa: E402
from pii_shield import shield_image_bytes  # noqa: E402
from scenarios import (  # noqa: E402
    CATEGORY_WORDS, DEFAULT_DAYS, DEFAULT_LINKED, DEFAULT_MEDS, DEFAULT_SI, DEMO_SAMPLES, SAMPLE_NAMES,
    admission_scenario, bill_scenario, desk_questions, exempt_items,
)
from speech import speech_mp3  # noqa: E402
from ui import (  # noqa: E402
    PAGE_CSS, bill_hero_html, bill_stamp_html, brand_html, chip, metric_cards_html, note_html, picked_html,
    receipt_html, room_cards_html, scroll_to_html, stamp_html, summary_rows_html, t, tags_html, title_html,
)
from voice_orb import render_voice_orb  # noqa: E402

log = logging.getLogger("claimkavach.app")

# Demo policy -> (demo cache name, sample PDF)
DEMO_POLICIES = {
    "New India Floater (demo)": ("policy_new_india", "Prospectus New India Floater Mediclaim final.pdf"),
    "Arogya Sanjeevani (demo)": ("policy_arogya", "arogya-sanjeevani-policy-policy-wordings.pdf"),
}
UPLOAD_POLICY = "Upload my policy"
SCHEMAS = {"PolicyExtract": PolicyExtract, "TariffExtract": TariffExtract, "BillExtract": BillExtract}
LANGUAGE_LABELS = {code: label for label, code in LANGUAGES.items()}   # "kn" -> "ಕನ್ನಡ"


# ---------------------------------------------------------------------------
# Cached heavy work (shared by every visitor, kept in memory)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def demo_result(name: str, schema_name: str):
    """A saved Gemini result from cache/demo_<name>.json."""
    return load_demo(name, SCHEMAS[schema_name])


@st.cache_data(show_spinner=False)
def sample_bytes(file_name: str) -> bytes:
    return (SAMPLES_DIR / file_name).read_bytes()


@st.cache_data(show_spinner=False)
def thumbnail_b64(data: bytes) -> str | None:
    """Small PNG preview of a photo, as base64 for an <img> tag."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data)).convert("RGB")
        img.thumbnail((240, 240))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


@st.cache_data(show_spinner=False)
def shield(data: bytes) -> tuple[bytes, object, object, str]:
    """PII Shield, cached so re-runs do not repeat OCR."""
    return shield_image_bytes(data)


@st.cache_data(show_spinner=False)
def explanation(items_json: str, totals_json: str, lang: str, context: str, offline: bool) -> dict:
    """Gemini explanation (disk-cached by scenario + language). Raises on failure, so failures are not cached."""
    return explain(json.loads(items_json), json.loads(totals_json), lang, context, offline=offline).model_dump()


@st.cache_data(show_spinner=False)
def voice(text: str, lang: str, offline: bool) -> bytes:
    return speech_mp3(text, lang, offline=offline)


# ---------------------------------------------------------------------------
# Small UI helpers
# ---------------------------------------------------------------------------
def show_html(snippet: str) -> None:
    st.markdown(snippet, unsafe_allow_html=True)


def speak(text: str, lang: str) -> None:
    """Voice Orb for the explanation. Voice must never crash the app."""
    try:
        mp3 = voice(text, lang, demo_mode)
    except Exception as exc:
        log.warning("Voice not made (%s): %s", lang, exc)
        st.caption("Voice needs internet. Read the text above for now.")
        return
    try:
        render_voice_orb(mp3, f"{t('tap_to_listen', lang)} · {LANGUAGE_LABELS.get(lang, 'English')}")
    except Exception:
        st.audio(mp3, format="audio/mp3")


EXPLAIN_RETRY_AFTER_S = 60   # a failed explanation is not asked for again on every re-run


def get_explanation(items: list, totals: dict, context: str) -> dict | None:
    """Gemini's explanation in the chosen language, or None (then we show our own Quick summary)."""
    items_json, totals_json = json.dumps(items, ensure_ascii=False), json.dumps(totals)
    failed = st.session_state.setdefault("explain_failed", {})
    fail_key = f"{context}|{lang}|{demo_mode}|{hash(items_json + totals_json)}"
    if time.time() - failed.get(fail_key, 0) < EXPLAIN_RETRY_AFTER_S:
        return None
    try:
        return explanation(items_json, totals_json, lang, context, demo_mode)
    except GeminiError as err:
        failed[fail_key] = time.time()
        log.warning("Explanation not available (%s/%s): %s", context, lang, err)
        if demo_mode:   # a missing demo explanation is worth knowing about too
            gemini_client._record_error(f"explain {context}/{lang} (Demo mode)", str(err))
    except Exception as exc:  # never let the explanation break the page
        failed[fail_key] = time.time()
        gemini_client._record_error(f"explain {context}/{lang}", f"{type(exc).__name__}: {exc}")
    return None


def explanation_card(data: dict | None, fallback_headline: str, fallback_text: str,
                     show_questions: bool = True) -> None:
    """Plain-language card: Gemini's words if we have them, otherwise our own Quick summary in English."""
    with st.container(border=True):
        if data:
            show_html(chip("ai"))
            st.markdown(f"### {data['headline']}")
            st.write(data["explanation"])
            if show_questions and data["questions_to_ask_billing_desk"]:
                st.markdown("**Ask the hospital**")
                questions = list(dict.fromkeys(data["questions_to_ask_billing_desk"]))[:3]
                st.markdown("\n".join(f"{n}. {q}" for n, q in enumerate(questions, 1)))
            speak(f"{data['headline']} {data['explanation']}", lang)
        else:
            show_html(chip("plain"))
            st.markdown(f"### {fallback_headline}")
            st.write(fallback_text)
            speak(f"{fallback_headline} {fallback_text}", "en")


def limit_parts(policy: PolicyExtract, which: str = "room") -> tuple[str, str, bool]:
    """(amount, small caption, is per day) for a room or ICU limit, e.g.
    ('₹5,000', '2% of sum insured = ₹6,000 a day, capped at ₹5,000', True)."""
    limit: Limit = policy.room_rent_limit if which == "room" else policy.icu_limit
    if limit.type == "percent_of_si" and limit.value is not None:
        rate = (policy.sum_insured or 0) * limit.value / 100
        if limit.max_per_day is not None and limit.max_per_day < rate:
            return (format_inr(limit.max_per_day),
                    f"{limit.value:g}% of sum insured = {format_inr(rate)} a day, capped at {format_inr(limit.max_per_day)}",
                    True)
        return format_inr(rate), f"{limit.value:g}% of sum insured a day", True
    if limit.type == "fixed_amount":
        return format_inr(limit.value), "Fixed amount a day", True
    if limit.type == "category":
        return str(limit.category_name), "Room type allowed", False
    return "No limit", "Any room is paid", False


def per_day(amount: str, daily: bool) -> str:
    return f"{amount} a day" if daily else amount   # no-break: keep "a day" with the amount


# ---------------------------------------------------------------------------
# Choosing a photo (kept when the policy changes) and running a check
# ---------------------------------------------------------------------------
def clear_results() -> None:
    """Policy changed: old results no longer apply. The chosen photo / sample is kept."""
    for key in ("tariff_result", "bill_result", "tariff_error", "bill_error"):
        st.session_state.pop(key, None)


def use_sample(kind: str) -> None:
    """'Use sample …' button: choose the sample document and clear any old result."""
    st.session_state[f"{kind}_src"] = "sample"
    st.session_state.pop(f"{kind}_result", None)
    st.session_state.pop(f"{kind}_error", None)


def request_check(kind: str) -> None:
    """'Check …' button callback: the request survives even if this run is interrupted."""
    st.session_state[f"run_{kind}"] = True


def pick_source(kind: str, uploaded) -> tuple[str | None, bytes | None, str]:
    """(source, bytes, label) for the photo the family chose. Latest action wins."""
    key = f"{kind}_src"
    if uploaded is not None and st.session_state.get(f"{key}_id") != uploaded.file_id:
        st.session_state[f"{key}_id"] = uploaded.file_id      # a new photo was just added
        st.session_state[key] = "upload"
        st.session_state.pop(f"{kind}_result", None)           # old result no longer matches
    if uploaded is None and st.session_state.get(key) == "upload":
        st.session_state[key] = None
    if st.session_state.get(key) == "upload" and uploaded is not None:
        return "upload", uploaded.getvalue(), "Photo added"
    if st.session_state.get(key) == "sample":
        return "sample", sample_bytes(f"{kind}_{sample}.png"), f"Sample: {SAMPLE_NAMES[sample]} {kind}"
    return None, None, ""


def source_step(kind: str, title: str) -> tuple[str | None, bytes | None]:
    """'Use sample' and Upload side by side, then one slim line: 40px thumbnail + '✓ Sample: …'."""
    show_html(f'<div class="ck-label">{title}</div>')
    sample_col, up_col = st.columns(2, gap="small")
    sample_col.button("Use sample", key=f"{kind}_sample_btn", width="stretch", on_click=use_sample, args=(kind,))
    uploaded = up_col.file_uploader(f"Upload a photo of the {kind}", type=["png", "jpg", "jpeg"],
                                    key=f"{kind}_upload", label_visibility="collapsed")
    source, data, label = pick_source(kind, uploaded)
    if source:
        show_html(picked_html(thumbnail_b64(data), label))
    else:
        st.caption("Use the sample, or upload a clear phone photo.")
    return source, data


def read_document(kind: str, what: str, source: str | None, data: bytes | None, schema, extractor) -> object | None:
    """PII Shield -> Gemini (or the saved demo result). Returns (model, images) or None with a plain error."""
    st.session_state.pop(f"{kind}_error", None)
    if source is None:
        st.session_state[f"{kind}_error"] = f"First add a photo in Step 1, or press 'Use sample'."
        return None
    try:
        masked_png, original, masked, method = shield(data)
        if demo_mode and source == "sample":
            model = demo_result(f"{kind}_{sample}", schema.__name__)
        else:
            with st.spinner("Gemini is reading the photo…"):
                model = extractor(masked_png, "image/png")
        return model, {"original": original, "masked": masked, "method": method}
    except GeminiError as err:
        if "quota" in str(err).lower():
            st.session_state[f"{kind}_error"] = (
                f"We couldn't read this photo right now: the reading service reached today's limit. "
                f"Press 'Use sample', or turn on Demo mode in Presenter settings.")
        else:
            st.session_state[f"{kind}_error"] = (
                f"We couldn't read this photo. Try a clearer photo, or press 'Use sample'.")
    except Exception as exc:
        log.warning("Reading %s failed: %s: %s", kind, type(exc).__name__, exc)
        st.session_state[f"{kind}_error"] = f"We couldn't read this photo. Try a clearer photo, or press 'Use sample'."
    return None


def masked_pair(original, masked, method: str) -> None:
    left, right = st.columns(2)
    left.image(original, caption="Your photo (stays on this computer)", width="stretch")
    right.image(masked, caption=f"Sent to Gemini: personal details hidden ({method})", width="stretch")


def result_anchor(kind: str) -> None:
    """'Your result' heading; the page scrolls to it right after a check."""
    show_html(f'<div id="ck-result-{kind}" class="ck-result-title">{t("your_result", lang)}</div>')
    nonce = st.session_state.pop(f"scroll_{kind}", None)
    if nonce:
        st.iframe(scroll_to_html(f"ck-result-{kind}", nonce), height=1)


# ---------------------------------------------------------------------------
# Loading the policy
# ---------------------------------------------------------------------------
def get_policy(choice: str, uploaded) -> PolicyExtract | None:
    """Policy from the demo cache, the sample PDF, or the family's upload."""
    try:
        if choice in DEMO_POLICIES:
            demo_name, pdf_name = DEMO_POLICIES[choice]
            try:
                return demo_result(demo_name, "PolicyExtract")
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
    except Exception as exc:
        log.warning("Policy not read: %s: %s", type(exc).__name__, exc)
        st.error("We couldn't read this policy file. Try another PDF, or choose a demo policy.")
    return None


# ---------------------------------------------------------------------------
# Page: header, hero, sidebar
# ---------------------------------------------------------------------------
show_html(PAGE_CSS)
inject_frame_css()

# One slim header row: logo + name | the question | language pills.
brand_col, title_col, lang_col = st.columns([2.2, 4.4, 3], vertical_alignment="center")
with brand_col:
    show_html(brand_html())
with title_col:
    show_html(title_html())
with lang_col, st.container(horizontal_alignment="right"):
    language_label = st.segmented_control("Language", list(LANGUAGES), default="English", key="lang",
                                          label_visibility="collapsed") or "English"
lang = LANGUAGES[language_label]

# Presenter toggles live at the bottom of the sidebar but are needed earlier: read them from state.
demo_mode = st.session_state.get("demo_mode", False)
show_seen = st.session_state.get("show_seen", True)

with st.sidebar:
    st.markdown("## Your policy")
    choice = st.selectbox("Which policy do you have?", [*DEMO_POLICIES, UPLOAD_POLICY], key="policy_choice",
                          on_change=clear_results)
    uploaded_policy = None
    if choice == UPLOAD_POLICY:
        uploaded_policy = st.file_uploader("Your policy document (PDF)", type=["pdf"])
        st.caption("The policy wording or prospectus from your insurer.")
    policy = get_policy(choice, uploaded_policy)

    si = DEFAULT_SI
    if policy is not None:
        si_key = f"si_{choice}"
        si = st.session_state.get(si_key, int(policy.sum_insured or DEFAULT_SI))
        policy = policy.model_copy(update={"sum_insured": float(si)})
        with st.container(border=True):
            st.markdown(f"**{policy.product_name or 'Your policy'}**")
            room_amt, room_cap, room_daily = limit_parts(policy)
            icu_amt, icu_cap, icu_daily = limit_parts(policy, "icu")
            show_html(summary_rows_html([
                ("Sum insured", format_inr(policy.sum_insured), ""),
                ("Room rent", per_day(room_amt, room_daily), room_cap),
                ("ICU", per_day(icu_amt, icu_daily), icu_cap),
                ("Co-pay", f"{policy.copay_percent:g}%", ""),
            ]))
            show_html(chip("read"))
        with st.expander("Change sum insured"):
            st.number_input("Sum insured (₹)", min_value=50000, step=50000, value=int(si), key=si_key)
            st.caption(f"= {format_inr(st.session_state.get(si_key, si))}")

    st.divider()
    with st.expander("Presenter settings"):
        st.toggle("Demo mode", value=False, key="demo_mode")
        st.caption("Uses saved Gemini results and voice for the samples, so it works without internet.")
        st.toggle("Show what Gemini sees", value=True, key="show_seen")
        st.caption("Shows each photo after personal details are hidden.")
        with st.expander("Last Gemini error"):
            gemini_error_slot = st.empty()   # filled at the very end, after this run's Gemini calls

if policy is None:
    show_html(note_html("Start here: choose your policy in the left panel."))
    st.stop()

demo_name = DEMO_POLICIES[choice][0] if choice in DEMO_POLICIES else None
sample = DEMO_SAMPLES.get(demo_name, "sri_varuna")
tab_guard, tab_bill, tab_xray = st.tabs(["Choose a room", "Check my bill", "My policy"])


# ---------------------------------------------------------------------------
# Before admission: which room keeps the claim whole?
# ---------------------------------------------------------------------------
with tab_guard:
    # One card, one row: price list | days | doctor/OT/nursing | medicines/tests, then the button.
    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([3, 1, 2, 2], gap="medium")
        with c1:
            src, data = source_step("tariff", "Room price list")
        days = c2.number_input("Days", min_value=1, max_value=60, value=DEFAULT_DAYS, step=1)
        c2.caption(f"= {int(days)} {'day' if days == 1 else 'days'}")
        est_linked = c3.number_input("Doctor, OT, nursing (₹)", min_value=0, step=1000, value=DEFAULT_LINKED)
        c3.caption(f"= {format_inr(est_linked)} · hospital estimate")
        est_meds = c4.number_input("Medicines, tests (₹)", min_value=0, step=1000, value=DEFAULT_MEDS)
        c4.caption(f"= {format_inr(est_meds)} · hospital estimate")

        tariff_sig = (choice, si, int(days), est_linked, est_meds)
        _, btn_col = st.columns([5, 2])
        btn_col.button("Check all rooms →", type="primary", width="stretch", key="check_tariff",
                       on_click=request_check, args=("tariff",))
        if st.session_state.pop("run_tariff", False):
            read = read_document("tariff", "tariff", src, data, TariffExtract, extract_tariff)
            if read is not None:
                model, images = read
                if model.room_options:
                    rows, items, totals = admission_scenario(policy, model, days, est_linked, est_meds)
                    st.session_state["tariff_result"] = {"sig": tariff_sig, "model": model, "rows": rows,
                                                         "items": items, "totals": totals, **images}
                    st.session_state["scroll_tariff"] = str(time.time())
                else:
                    st.session_state["tariff_error"] = ("We couldn't find room prices in this photo. "
                                                        "Try a clearer photo, or press 'Use sample'.")
        if st.session_state.get("tariff_error"):
            st.error(st.session_state["tariff_error"])

    res = st.session_state.get("tariff_result")
    if res is None:
        show_html(note_html("Your result will appear here after you press “Check all rooms →”."))
    elif res["sig"] != tariff_sig:
        show_html(note_html("You changed the details. Press “Check all rooms →” again to update your result."))
    else:
        result_anchor("tariff")
        rows = res["rows"]
        best, nxt, extra = next_room_cost(rows)
        show_html(stamp_html(best, nxt, extra, lang))
        show_html(chip("engine"))
        show_html(room_cards_html(rows, lang))
        if best.copay:
            st.caption(f"Co-pay of about {format_inr(best.copay)} applies whichever room you choose.")

        limit_text = (f"Your policy pays room rent up to {format_inr(best.eligible_rate)} a day. "
                      "A costlier room also makes the insurer cut doctor, operation and nursing charges."
                      if best.eligible_rate is not None else "Your policy has no room rent limit.")
        headline = f"Choose {best.category}" + (
            f". {nxt.category} would cost you {format_inr(extra)} more." if nxt else ".")
        explain_slot = st.empty()   # filled last, so the room cards never wait for Gemini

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
        if show_seen and res.get("original") is not None:
            with st.expander("See what Gemini sees (privacy)"):
                masked_pair(res["original"], res["masked"], res["method"])

        with explain_slot.container():
            with st.spinner("Gemini is writing the explanation…"):
                data_guard = get_explanation(res["items"], res["totals"], "admission")
            explanation_card(data_guard, headline, limit_text)


# ---------------------------------------------------------------------------
# During stay: what will be cut from this bill?
# ---------------------------------------------------------------------------
with tab_bill:
    # One card: the bill photo, then the Check button. The slower PII preview is drawn after
    # the button, so a click right after a policy change is never lost.
    bill_sig = (choice, si)
    with st.container(border=True):
        b1, b2 = st.columns([3, 5], gap="medium")
        with b1:
            bill_src, bill_data = source_step("bill", "Hospital bill")
        b2.markdown('<div class="ck-label">Privacy</div>', unsafe_allow_html=True)
        b2.caption("Name, phone, Aadhaar and ID numbers are blacked out on this computer before anything "
                   "is sent to Gemini.")
        _, btn_col = st.columns([5, 2])
        btn_col.button("Check this bill →", type="primary", width="stretch", key="check_bill",
                       on_click=request_check, args=("bill",))
        if st.session_state.pop("run_bill", False):
            read = read_document("bill", "bill", bill_src, bill_data, BillExtract, extract_bill)
            if read is not None:
                model, images = read
                result, items, totals = bill_scenario(policy, model)
                st.session_state["bill_result"] = {"sig": bill_sig, "model": model, "result": result,
                                                   "items": items, "totals": totals, **images}
                st.session_state["scroll_bill"] = str(time.time())
        if st.session_state.get("bill_error"):
            st.error(st.session_state["bill_error"])

    if show_seen and bill_src is not None:
        with st.expander("See what Gemini sees (privacy)"):
            try:
                _, original, masked, method = shield(bill_data)
                masked_pair(original, masked, method)
            except Exception:
                st.caption("This photo cannot be opened. Try another photo.")

    bill_res = st.session_state.get("bill_result")
    if bill_res is None:
        show_html(note_html("Your result will appear here after you press “Check this bill →”."))
    elif bill_res["sig"] != bill_sig:
        show_html(note_html("You changed the sum insured. Press “Check this bill →” again to update your result."))
    else:
        result_anchor("bill")
        bill: BillExtract = bill_res["model"]
        result = bill_res["result"]

        # Row 1: big money at risk | Gemini explanation + voice. Then stamp + item by item.
        # Then "Ask the billing desk" | "Documents" side by side.
        risk_col, explain_col = st.columns(2, gap="large")
        with risk_col:
            show_html(framed(bill_hero_html(result.total_at_risk, result.total_bill, result.payable, lang), DANGER))
        explain_slot = explain_col.empty()
        show_html(bill_stamp_html(result))
        show_html(chip("engine"))
        kept = exempt_items(policy, bill)
        kept_note = ("Your policy does not reduce this charge when the room costs more"
                     + (f"; the {policy.copay_percent:g}% co-pay still applies." if policy.copay_percent else "."))
        if result.findings or kept:
            show_html(receipt_html(result.findings, result.total_at_risk, kept, kept_note, lang))
        ask_col, docs_col = st.columns(2, gap="large")
        questions_slot = ask_col.empty()
        with docs_col.container(border=True):
            st.markdown(f"### {t('documents', lang)}")
            if bill.missing_documents:
                st.markdown("\n".join(f"- {d}" for d in bill.missing_documents))
            else:
                st.write("No missing documents listed on this bill.")
        with st.expander("Why? Show the policy clauses"):
            for f in result.findings:
                st.markdown(f"**{f.item}**: {format_inr(f.risk_amount)}")
                st.caption(f"Policy: {f.clause_text}" if f.clause_text else "Usual list of items insurers do not pay.")

        with explain_slot.container():
            with st.spinner("Gemini is writing the explanation…"):
                data_bill = get_explanation(bill_res["items"], bill_res["totals"], "bill")
            top = sorted(result.findings, key=lambda f: -f.risk_amount)[:3]
            explanation_card(data_bill,
                             f"{format_inr(result.total_at_risk)} of your {format_inr(result.total_bill)} bill may be cut.",
                             " ".join(f"{f.item}: {format_inr(f.risk_amount)}." for f in top),
                             show_questions=False)
        with questions_slot.container(border=True):
            st.markdown(f"### {t('ask_desk', lang)}")
            st.caption("Tick each one as you ask it.")
            questions = list(dict.fromkeys((data_bill or {}).get("questions_to_ask_billing_desk") or []))[:3]
            questions = questions or desk_questions(policy, result)
            for n, q in enumerate(questions):
                st.checkbox(q, key=f"ask_{choice}_{lang}_{n}")
            if not questions:
                st.write("Nothing to ask.")


# ---------------------------------------------------------------------------
# My policy, explained
# ---------------------------------------------------------------------------
with tab_xray:
    show_html(chip("read"))
    room_amt, room_cap, _ = limit_parts(policy)
    icu_amt, icu_cap, _ = limit_parts(policy, "icu")
    show_html(metric_cards_html([
        ("Sum insured", format_inr(policy.sum_insured), "Change it in the left panel"),
        ("Room rent", room_amt, room_cap),
        ("ICU", icu_amt, icu_cap),
        ("Co-pay", f"{policy.copay_percent:g}%", "of every claim" if policy.copay_percent else "No co-pay"),
    ]))

    with st.container(border=True):
        st.markdown("### Not cut by room deduction")
        st.caption("Paid in full even if you choose a costlier room.")
        exempt = [CATEGORY_WORDS.get(c, c) for c in policy.proportionate_deduction_exceptions]
        show_html(tags_html(exempt, "safe") if exempt else note_html("Nothing: every charge can be cut."))
        st.markdown("### Cut if the room costs more than the limit")
        show_html(tags_html([CATEGORY_WORDS.get(c, c) for c in sorted(linked_categories(policy))], "cut"))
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

# Presenter settings: the most recent Gemini problem (also printed in the terminal).
err = gemini_client.last_error()
gemini_error_slot.code(f"{err['time']}  {err['where']}\n{err['message']}" if err else "No Gemini errors so far.",
                       language=None, wrap_lines=True)
