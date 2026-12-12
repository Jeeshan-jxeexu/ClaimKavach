"""ClaimKavach look: page styles and small HTML pieces built from engine results.

Look (approved): near-black green (#040807) with a slow emerald aurora, frosted glass,
mint (#52E5AB) = safe, rose (#FF6F6F) = loss, violet = AI, Geist type.
Accessibility: 18px base, nothing under 15px, light grey (#C9D6CF) for helper text,
48px+ targets, visible focus ring, and ✓ / ✗ text next to every colour.

Every text that came from Gemini or a user is HTML-escaped before it goes into HTML.
"""

import html

from config import format_inr
from models import BillCheck, Finding, LineItem, RoomCheck

BG, TEXT, SOFT = "#040807", "#E8F3EE", "#C9D6CF"
EMERALD, MINT, ROSE, ORANGE, VIOLET = "#0E9F72", "#52E5AB", "#FF6F6F", "#FF8A4C", "#C4B5FD"
GLASS = "rgba(255,255,255,.045)"
LINE = "rgba(255,255,255,.12)"

# Fine film grain (SVG noise) laid over the aurora.
_GRAIN = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'>"
          "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2'/></filter>"
          "<rect width='100%' height='100%' filter='url(%23n)' opacity='.55'/></svg>\")")

FONT_STACK = '"Geist", "Noto Sans Kannada", "Noto Sans Devanagari", "Nirmala UI", sans-serif'

# Result labels in the family's language (everything else on the page stays in plain English).
LABELS: dict[str, dict[str, str]] = {
    "safe_choice": {"en": "Safe choice", "kn": "ಸುರಕ್ಷಿತ ಆಯ್ಕೆ", "hi": "सुरक्षित विकल्प"},
    "best_available": {"en": "Best available", "kn": "ಲಭ್ಯವಿರುವ ಉತ್ತಮ ಆಯ್ಕೆ", "hi": "सबसे अच्छा विकल्प"},
    "costs_more": {"en": "{room} would cost you <b>{amount}</b> more",
                   "kn": "{room} ಆರಿಸಿದರೆ <b>{amount}</b> ಹೆಚ್ಚು ನಷ್ಟ",
                   "hi": "{room} लेने पर <b>{amount}</b> ज़्यादा नुकसान"},
    "you_lose": {"en": "You lose", "kn": "ನಿಮಗೆ ನಷ್ಟ", "hi": "आपका नुकसान"},
    "covered": {"en": "Covered", "kn": "ಕವರ್ ಆಗಿದೆ", "hi": "कवर है"},
    "claim_cut": {"en": "Claim cut", "kn": "ಕ್ಲೈಮ್ ಕಡಿತ", "hi": "क्लेम में कटौती"},
    "a_day": {"en": "a day", "kn": "ದಿನಕ್ಕೆ", "hi": "प्रति दिन"},
    "money_at_risk": {"en": "Money at risk: the insurer will likely cut",
                      "kn": "ಅಪಾಯದಲ್ಲಿರುವ ಹಣ: ವಿಮಾ ಕಂಪನಿ ಕಡಿತ ಮಾಡಬಹುದು",
                      "hi": "जोखिम में पैसा: बीमा कंपनी इतना काट सकती है"},
    "insurer_pays": {"en": "insurer likely pays", "kn": "ವಿಮಾ ಕಂಪನಿ ಬಹುಶಃ ಪಾವತಿಸುವುದು",
                     "hi": "बीमा कंपनी शायद देगी"},
    "of_bill": {"en": "of a", "kn": "ಒಟ್ಟು ಬಿಲ್", "hi": "कुल बिल"},
    "item_by_item": {"en": "Item by item", "kn": "ಪ್ರತಿ ಐಟಂ ವಿವರ", "hi": "हर मद का ब्योरा"},
    "not_cut": {"en": "Not cut — exempt under your policy", "kn": "ಕಡಿತವಿಲ್ಲ — ನಿಮ್ಮ ಪಾಲಿಸಿಯಲ್ಲಿ ವಿನಾಯಿತಿ ಇದೆ",
                "hi": "कटौती नहीं — आपकी पॉलिसी में छूट है"},
    "total_at_risk": {"en": "Total money at risk", "kn": "ಒಟ್ಟು ಅಪಾಯದಲ್ಲಿರುವ ಹಣ", "hi": "कुल जोखिम में पैसा"},
    "ask_desk": {"en": "Ask the billing desk", "kn": "ಬಿಲ್ಲಿಂಗ್ ಡೆಸ್ಕ್‌ನಲ್ಲಿ ಕೇಳಿ", "hi": "बिलिंग डेस्क से पूछें"},
    "documents": {"en": "Documents to collect", "kn": "ಪಡೆದುಕೊಳ್ಳಬೇಕಾದ ದಾಖಲೆಗಳು", "hi": "ये दस्तावेज़ ले लें"},
    "your_result": {"en": "Your result", "kn": "ನಿಮ್ಮ ಫಲಿತಾಂಶ", "hi": "आपका नतीजा"},
    "tap_to_listen": {"en": "Listen in English", "kn": "ಕನ್ನಡದಲ್ಲಿ ಕೇಳಿ", "hi": "हिंदी में सुनें"},
    # Page labels
    "tab_room": {"en": "Choose a room", "kn": "ಕೋಣೆ ಆಯ್ಕೆ", "hi": "कमरा चुनें"},
    "tab_bill": {"en": "Check my bill", "kn": "ನನ್ನ ಬಿಲ್ ಪರಿಶೀಲಿಸಿ", "hi": "मेरा बिल जाँचें"},
    "tab_policy": {"en": "My policy", "kn": "ನನ್ನ ಪಾಲಿಸಿ", "hi": "मेरी पॉलिसी"},
    "room_price_list": {"en": "Room price list", "kn": "ಕೋಣೆ ದರ ಪಟ್ಟಿ", "hi": "कमरों की रेट सूची"},
    "hospital_bill": {"en": "Hospital bill", "kn": "ಆಸ್ಪತ್ರೆ ಬಿಲ್", "hi": "अस्पताल का बिल"},
    "use_sample": {"en": "Use sample", "kn": "ಮಾದರಿ ಬಳಸಿ", "hi": "नमूना लें"},
    "upload": {"en": "Upload", "kn": "ಅಪ್‌ಲೋಡ್", "hi": "अपलोड करें"},
    "sample_or_upload": {"en": "Use the sample, or upload a clear phone photo.",
                         "kn": "ಮಾದರಿ ಬಳಸಿ, ಅಥವಾ ಸ್ಪಷ್ಟ ಫೋನ್ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
                         "hi": "नमूना लें, या फ़ोन से खींची साफ़ फ़ोटो अपलोड करें।"},
    "privacy": {"en": "Privacy", "kn": "ಗೌಪ್ಯತೆ", "hi": "गोपनीयता"},
    "privacy_text": {"en": "Name, phone, Aadhaar and ID numbers are blacked out on this computer before anything "
                           "is sent to Gemini.",
                     "kn": "Gemini ಗೆ ಏನನ್ನೂ ಕಳುಹಿಸುವ ಮೊದಲು ಹೆಸರು, ಫೋನ್, ಆಧಾರ್ ಮತ್ತು ಐಡಿ ಸಂಖ್ಯೆಗಳನ್ನು ಈ "
                           "ಕಂಪ್ಯೂಟರ್‌ನಲ್ಲೇ ಮರೆಮಾಡಲಾಗುತ್ತದೆ.",
                     "hi": "Gemini को कुछ भी भेजने से पहले नाम, फ़ोन, आधार और आईडी नंबर इसी कंप्यूटर पर "
                           "छिपा दिए जाते हैं।"},
    "see_privacy": {"en": "See what Gemini sees (privacy)", "kn": "Gemini ಗೆ ಏನು ಕಾಣುತ್ತದೆ ನೋಡಿ (ಗೌಪ್ಯತೆ)",
                    "hi": "देखें Gemini को क्या दिखता है (गोपनीयता)"},
    "check_rooms": {"en": "Check all rooms →", "kn": "ಎಲ್ಲಾ ಕೋಣೆಗಳನ್ನು ಪರಿಶೀಲಿಸಿ →", "hi": "सभी कमरे जाँचें →"},
    "check_bill": {"en": "Check this bill →", "kn": "ಈ ಬಿಲ್ ಪರಿಶೀಲಿಸಿ →", "hi": "यह बिल जाँचें →"},
    "days": {"en": "Days", "kn": "ದಿನಗಳು", "hi": "दिन"},
    "days_unit": {"en": "days", "kn": "ದಿನಗಳು", "hi": "दिन"},
    "doctor": {"en": "Doctor, OT, nursing (₹)", "kn": "ವೈದ್ಯರು, ಒಟಿ, ನರ್ಸಿಂಗ್ (₹)", "hi": "डॉक्टर, ओटी, नर्सिंग (₹)"},
    "meds": {"en": "Medicines, tests (₹)", "kn": "ಔಷಧಿ, ಪರೀಕ್ಷೆಗಳು (₹)", "hi": "दवाइयाँ, जाँचें (₹)"},
    "estimate": {"en": "hospital estimate", "kn": "ಆಸ್ಪತ್ರೆಯ ಅಂದಾಜು", "hi": "अस्पताल का अनुमान"},
    "wait_rooms": {"en": "Your result will appear here after you press “Check all rooms →”.",
                   "kn": "“ಎಲ್ಲಾ ಕೋಣೆಗಳನ್ನು ಪರಿಶೀಲಿಸಿ →” ಒತ್ತಿದ ನಂತರ ನಿಮ್ಮ ಫಲಿತಾಂಶ ಇಲ್ಲಿ ಕಾಣಿಸುತ್ತದೆ.",
                   "hi": "“सभी कमरे जाँचें →” दबाने के बाद आपका नतीजा यहाँ दिखेगा।"},
    "wait_bill": {"en": "Your result will appear here after you press “Check this bill →”.",
                  "kn": "“ಈ ಬಿಲ್ ಪರಿಶೀಲಿಸಿ →” ಒತ್ತಿದ ನಂತರ ನಿಮ್ಮ ಫಲಿತಾಂಶ ಇಲ್ಲಿ ಕಾಣಿಸುತ್ತದೆ.",
                  "hi": "“यह बिल जाँचें →” दबाने के बाद आपका नतीजा यहाँ दिखेगा।"},
    "inputs_changed": {"en": "Inputs changed — press Check again.", "kn": "ವಿವರಗಳು ಬದಲಾಗಿವೆ — ಮತ್ತೆ ಪರಿಶೀಲಿಸಿ ಒತ್ತಿ.",
                       "hi": "जानकारी बदल गई है — फिर से जाँचें दबाएँ।"},
    "tick": {"en": "Tick each one as you ask it.", "kn": "ಕೇಳಿದಂತೆ ಪ್ರತಿಯೊಂದನ್ನು ಟಿಕ್ ಮಾಡಿ.",
             "hi": "पूछते जाएँ और हर सवाल पर टिक करें।"},
    "no_docs": {"en": "No missing documents listed on this bill.", "kn": "ಈ ಬಿಲ್‌ನಲ್ಲಿ ಯಾವುದೇ ಬಾಕಿ ದಾಖಲೆಗಳಿಲ್ಲ.",
                "hi": "इस बिल में कोई बाकी दस्तावेज़ नहीं लिखा है।"},
    "sum_insured": {"en": "Sum insured", "kn": "ವಿಮಾ ಮೊತ್ತ", "hi": "बीमा राशि"},
    "room_rent": {"en": "Room rent", "kn": "ಕೋಣೆ ಬಾಡಿಗೆ", "hi": "कमरे का किराया"},
    "icu": {"en": "ICU", "kn": "ಐಸಿಯು", "hi": "आईसीयू"},
    "copay": {"en": "Co-pay", "kn": "ಸಹ-ಪಾವತಿ", "hi": "को-पे"},
    "change_si": {"en": "Change it in the left panel", "kn": "ಎಡ ಫಲಕದಲ್ಲಿ ಬದಲಾಯಿಸಿ", "hi": "बाएँ पैनल में बदलें"},
    "of_every_claim": {"en": "of every claim", "kn": "ಪ್ರತಿ ಕ್ಲೈಮ್‌ನಲ್ಲಿ", "hi": "हर क्लेम पर"},
    "no_copay": {"en": "No co-pay", "kn": "ಸಹ-ಪಾವತಿ ಇಲ್ಲ", "hi": "कोई को-पे नहीं"},
    "pct_si_day": {"en": "{p}% of sum insured a day", "kn": "ವಿಮಾ ಮೊತ್ತದ {p}% ದಿನಕ್ಕೆ",
                   "hi": "बीमा राशि का {p}% प्रति दिन"},
    "pct_si_capped": {"en": "{p}% of sum insured = {rate} a day, capped at {cap}",
                      "kn": "ವಿಮಾ ಮೊತ್ತದ {p}% = ದಿನಕ್ಕೆ {rate}, ಗರಿಷ್ಠ {cap}",
                      "hi": "बीमा राशि का {p}% = {rate} प्रति दिन, अधिकतम {cap}"},
    "fixed_day": {"en": "Fixed amount a day", "kn": "ದಿನಕ್ಕೆ ನಿಗದಿತ ಮೊತ್ತ", "hi": "प्रति दिन तय राशि"},
    "room_type": {"en": "Room type allowed", "kn": "ಅನುಮತಿಸಿದ ಕೋಣೆಯ ಪ್ರಕಾರ", "hi": "अनुमत कमरे का प्रकार"},
    "no_limit": {"en": "No limit", "kn": "ಮಿತಿ ಇಲ್ಲ", "hi": "कोई सीमा नहीं"},
    "any_room": {"en": "Any room is paid", "kn": "ಯಾವುದೇ ಕೋಣೆಗೆ ಪಾವತಿ", "hi": "कोई भी कमरा मान्य"},
    "not_cut_head": {"en": "Not cut by room deduction", "kn": "ಕೋಣೆ ಕಡಿತದಿಂದ ಕಡಿತವಾಗದವು",
                     "hi": "कमरे की कटौती से नहीं कटते"},
    "not_cut_help": {"en": "Paid in full even if you choose a costlier room.",
                     "kn": "ದುಬಾರಿ ಕೋಣೆ ಆರಿಸಿದರೂ ಪೂರ್ತಿ ಪಾವತಿ.", "hi": "महंगा कमरा लेने पर भी पूरा भुगतान।"},
    "cut_head": {"en": "Cut if the room costs more than the limit", "kn": "ಕೋಣೆ ಮಿತಿಗಿಂತ ದುಬಾರಿಯಾದರೆ ಕಡಿತ",
                 "hi": "कमरा सीमा से महंगा हो तो कटौती"},
    "waiting": {"en": "Waiting periods", "kn": "ಕಾಯುವ ಅವಧಿಗಳು", "hi": "प्रतीक्षा अवधि"},
    "sub_limits": {"en": "Limits for specific treatments", "kn": "ನಿರ್ದಿಷ್ಟ ಚಿಕಿತ್ಸೆಗಳ ಮಿತಿಗಳು",
                   "hi": "खास इलाज की सीमाएँ"},
    "policy_words": {"en": "The exact policy words", "kn": "ಪಾಲಿಸಿಯ ನಿಖರ ಪದಗಳು", "hi": "पॉलिसी के असली शब्द"},
    # Quick summary (our own words, built from engine numbers; used when Gemini has no answer)
    "qs_choose": {"en": "Choose {room}.", "kn": "{room} ಆಯ್ಕೆ ಮಾಡಿ.", "hi": "{room} चुनें।"},
    "qs_costs_more": {"en": "{room} would cost you {amount} more.",
                      "kn": "{room} ನಿಮಗೆ {amount} ಹೆಚ್ಚು ವೆಚ್ಚವಾಗುತ್ತದೆ.",
                      "hi": "{room} लेने पर आपको {amount} ज़्यादा देने पड़ेंगे।"},
    "qs_limit": {"en": "Your policy pays room rent up to {rate} a day. A costlier room also makes the insurer "
                       "cut doctor, operation and nursing charges.",
                 "kn": "ನಿಮ್ಮ ಪಾಲಿಸಿ ದಿನಕ್ಕೆ {rate} ವರೆಗೆ ಕೋಣೆ ಬಾಡಿಗೆ ಪಾವತಿಸುತ್ತದೆ. ಇದಕ್ಕಿಂತ ದುಬಾರಿ ಕೋಣೆ "
                       "ತೆಗೆದುಕೊಂಡರೆ ವೈದ್ಯರು, ಶಸ್ತ್ರಚಿಕಿತ್ಸೆ ಮತ್ತು ನರ್ಸಿಂಗ್ ಶುಲ್ಕಗಳಲ್ಲೂ ಕಡಿತವಾಗುತ್ತದೆ.",
                 "hi": "आपकी पॉलिसी कमरे का किराया {rate} प्रति दिन तक देती है। इससे महंगा कमरा लेने पर "
                       "डॉक्टर, ऑपरेशन और नर्सिंग के खर्च में भी कटौती होती है।"},
    "qs_no_limit": {"en": "Your policy has no room rent limit.", "kn": "ನಿಮ್ಮ ಪಾಲಿಸಿಯಲ್ಲಿ ಕೋಣೆ ಬಾಡಿಗೆಗೆ ಮಿತಿ ಇಲ್ಲ.",
                    "hi": "आपकी पॉलिसी में कमरे के किराए की कोई सीमा नहीं है।"},
    "qs_bill_head": {"en": "{risk} of your {total} bill may be cut.", "kn": "ನಿಮ್ಮ {total} ಬಿಲ್‌ನಲ್ಲಿ {risk} ಕಡಿತವಾಗಬಹುದು.",
                     "hi": "आपके {total} के बिल में से {risk} कट सकते हैं।"},
    "qs_biggest": {"en": "Biggest cuts:", "kn": "ದೊಡ್ಡ ಕಡಿತಗಳು:", "hi": "सबसे बड़ी कटौतियाँ:"},
    "qs_pays": {"en": "The insurer will likely pay {amount}.", "kn": "ವಿಮಾ ಕಂಪನಿ ಬಹುಶಃ {amount} ಪಾವತಿಸುತ್ತದೆ.",
                "hi": "बीमा कंपनी शायद {amount} देगी।"},
    # Shift-room savings + share with family
    "shift_save": {"en": "If you shift to a room within {rate} a day, you avoid {amount} of this cut.",
                   "kn": "ದಿನಕ್ಕೆ {rate} ಒಳಗಿನ ಕೋಣೆಗೆ ಬದಲಾಯಿಸಿದರೆ, ಈ ಕಡಿತದಲ್ಲಿ {amount} ಉಳಿಸಬಹುದು.",
                   "hi": "अगर आप {rate} प्रतिदिन तक के कमरे में शिफ्ट हों, तो इस कटौती में से {amount} बच जाएंगे।"},
    "share": {"en": "Share on WhatsApp", "kn": "ವಾಟ್ಸಾಪ್‌ನಲ್ಲಿ ಹಂಚಿಕೊಳ್ಳಿ", "hi": "व्हाट्सऐप पर शेयर करें"},
    "sh_title": {"en": "ClaimKavach result", "kn": "ClaimKavach ಫಲಿತಾಂಶ", "hi": "ClaimKavach नतीजा"},
    "sh_ask": {"en": "Ask:", "kn": "ಕೇಳಿ:", "hi": "पूछें:"},
    "sh_guidance": {"en": "Guidance only, not legal advice.", "kn": "ಮಾರ್ಗದರ್ಶನ ಮಾತ್ರ, ಕಾನೂನು ಸಲಹೆ ಅಲ್ಲ.",
                    "hi": "केवल मार्गदर्शन, कानूनी सलाह नहीं।"},
    "room_q1": {"en": "Is a room within {rate} a day free today?", "kn": "ಇಂದು ದಿನಕ್ಕೆ {rate} ಒಳಗಿನ ಕೋಣೆ ಖಾಲಿ ಇದೆಯೇ?",
                "hi": "क्या आज {rate} प्रतिदिन तक का कमरा खाली है?"},
    "room_q2": {"en": "Do doctor and OT charges change with the room type?",
                "kn": "ಕೋಣೆಯ ಪ್ರಕಾರದಿಂದ ವೈದ್ಯರು ಮತ್ತು OT ಶುಲ್ಕ ಬದಲಾಗುತ್ತದೆಯೇ?",
                "hi": "क्या कमरे के प्रकार से डॉक्टर और OT शुल्क बदलते हैं?"},
}


def t(key: str, lang: str = "en") -> str:
    """Translated label; falls back to English."""
    return LABELS[key].get(lang) or LABELS[key]["en"]


PAGE_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+Kannada:wght@400;500;600;700&family=Noto+Sans+Devanagari:wght@400;500;600;700&display=swap');
/* Kannada and Hindi letters fall back to Noto fonts everywhere, including the language pills.
   (The theme font option accepts one URL only, so the fallbacks are set here; icons keep their own font.) */
.stApp :is(p, span, div, label, button, input, textarea, li, h1, h2, h3, h4, summary, a, b, strong):not([data-testid="stIconMaterial"]):not([data-testid="stIconMaterial"] *) {{
  font-family: {FONT_STACK} !important; }}

/* ---- Animated aurora background (CSS only) ---- */
.stApp {{ background: {BG}; }}
.stApp::before {{
  content: ""; position: fixed; inset: -25%; z-index: 0; pointer-events: none;
  background:
    radial-gradient(38% 32% at 32% 38%, rgba(14,159,114,.55), transparent 70%),
    radial-gradient(30% 26% at 72% 26%, rgba(82,229,171,.22), transparent 70%),
    radial-gradient(42% 36% at 58% 78%, rgba(14,159,114,.38), transparent 72%),
    radial-gradient(26% 22% at 15% 80%, rgba(10,90,66,.45), transparent 70%);
  filter: blur(70px); animation: ck-aurora 26s ease-in-out infinite alternate;
}}
.stApp::after {{
  content: ""; position: fixed; inset: 0; z-index: 0; pointer-events: none;
  background-image: {_GRAIN}; opacity: .07; mix-blend-mode: overlay;
}}
@keyframes ck-aurora {{
  0%   {{ transform: translate(0, 0) rotate(0deg) scale(1); }}
  50%  {{ transform: translate(5%, -4%) rotate(10deg) scale(1.12); }}
  100% {{ transform: translate(-4%, 5%) rotate(-8deg) scale(1.05); }}
}}
@media (prefers-reduced-motion: reduce) {{ .stApp::before {{ animation: none; }} }}
/* Scrolling: the view is one screen tall; the main area and the sidebar each scroll on their own. */
[data-testid="stAppViewContainer"] {{ z-index: 1; background: transparent; height: 100vh; }}
[data-testid="stMain"] {{ overflow-y: auto; scrollbar-width: thin; scrollbar-color: rgba(255,255,255,.25) transparent; }}
[data-testid="stSidebarContent"] {{ height: 100vh; overflow-y: auto; scrollbar-width: thin;
  scrollbar-color: rgba(255,255,255,.25) transparent; }}
[data-testid="stMain"]::-webkit-scrollbar, [data-testid="stSidebarContent"]::-webkit-scrollbar {{ width: 8px; }}
[data-testid="stMain"]::-webkit-scrollbar-thumb, [data-testid="stSidebarContent"]::-webkit-scrollbar-thumb {{
  background: rgba(255,255,255,.25); border-radius: 4px; }}
[data-testid="stMain"]::-webkit-scrollbar-track, [data-testid="stSidebarContent"]::-webkit-scrollbar-track {{
  background: transparent; }}
[class*="st-key-ck_scroll"] {{ display: none !important; }}   /* the one-shot scroll script takes no space */
[data-testid="stHeader"] {{ z-index: 2; background: transparent; }}  /* keep it an overlay so it takes no space */
[data-testid="stSidebar"] {{ background: rgba(6,16,12,.78) !important; backdrop-filter: blur(18px);
                            border-right: 1px solid {LINE}; }}

/* ---- Page frame: one centred column, room at the bottom for the disclaimer ---- */
#MainMenu, footer, .stAppDeployButton, [data-testid="stDecoration"] {{ display: none !important; }}
.block-container, [data-testid="stMainBlockContainer"] {{ padding: 3.25rem 2rem 5rem !important; max-width: 1200px; }}
[data-testid="stHeaderActionElements"] {{ display: none !important; }}  /* no link icons next to headings */
/* Blocks that only inject CSS take no space (the CSS still applies). */
[data-testid="stElementContainer"]:has([data-testid="stMarkdownContainer"] > style:only-child) {{ display: none; }}
h1, h2, h3 {{ letter-spacing: -0.035em; }}

/* ---- Readability ---- */
[data-testid="stWidgetLabel"] p {{ font-size: 18px !important; font-weight: 600; color: {TEXT}; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ font-size: 16px !important; color: {SOFT} !important; }}
[data-testid="stFileUploaderDropzoneInstructions"] span,
[data-testid="stFileUploaderDropzoneInstructions"] small,
[data-testid="stFileUploaderDropzoneInstructions"] div {{ color: {SOFT} !important; font-size: 15px !important; }}
/* Compact upload control: one 52px pill, same height as the buttons beside it. */
[data-testid="stFileUploaderDropzone"] {{ min-height: 52px; padding: 0 4px !important; align-items: center;
  justify-content: center; border-radius: 999px !important; background: transparent !important;
  border: 1.5px solid rgba(232,243,238,.45) !important; }}
[data-testid="stFileUploaderDropzone"] button {{ min-height: 44px !important; width: 100%; border: 0 !important;
  background: transparent !important; }}
[data-testid="stFileUploaderDropzoneInstructions"] {{ display: none !important; }}
[data-testid="stAlertContainer"] p {{ color: #F4FBF8 !important; font-size: 17px; }}
[data-testid="stExpander"] summary p {{ font-size: 18px; font-weight: 600; }}
[data-testid="stMetricLabel"] p {{ font-size: 16px !important; color: {SOFT} !important; }}

/* ---- Big targets ---- */
button, [data-baseweb="input"], [data-baseweb="select"] > div {{ min-height: 52px; }}
[data-testid="stBaseButton-primary"] {{ background: {MINT} !important; color: {BG} !important; border: 0 !important;
  border-radius: 999px !important; min-height: 52px !important; }}
[data-testid="stBaseButton-primary"] p {{ color: {BG} !important; font-size: 20px !important; font-weight: 700; }}
[data-testid="stBaseButton-primary"]:hover {{ background: #7CF0C2 !important; }}
[data-testid="stBaseButton-secondary"] {{ border-radius: 999px !important; background: transparent !important;
  border: 1.5px solid rgba(232,243,238,.45) !important; min-height: 52px !important; }}
[data-testid="stBaseButton-secondary"]:hover {{ border-color: {MINT} !important; color: {MINT} !important; }}
[data-testid="stBaseLinkButton-secondary"] {{ min-height: 52px; border-radius: 999px !important; background: transparent !important;
  border: 1.5px solid rgba(232,243,238,.45) !important; font-size: 18px; font-weight: 600; }}
[data-testid="stBaseLinkButton-secondary"]:hover {{ border-color: {MINT} !important; color: {MINT} !important; }}
.ck-save {{ margin: 12px 0; padding: 16px 20px; border-radius: 14px; border: 1.5px solid {MINT};
  background: rgba(52,211,153,.10); color: {MINT}; font-size: 17px; font-weight: 600; line-height: 1.5; }}
[data-testid="stBaseButton-secondary"] p {{ font-size: 18px !important; font-weight: 600; }}
/* Language switch (segmented control). Streamlit 1.68 marks it with data-variant + aria-checked. */
button[data-variant="segmented_control"], [data-testid^="stBaseButton-segmented_control"] {{
  min-height: 48px !important; padding: 0 14px !important; }}
button[data-variant="segmented_control"] p, [data-testid^="stBaseButton-segmented_control"] p {{
  font-size: 18px !important; font-weight: 600; white-space: nowrap; }}
button[data-variant="segmented_control"][aria-checked="true"],
[data-testid="stBaseButton-segmented_controlActive"] {{ background: {MINT} !important; border-color: {MINT} !important; }}
button[data-variant="segmented_control"][aria-checked="true"] p,
[data-testid="stBaseButton-segmented_controlActive"] p {{ color: {BG} !important; }}
*:focus-visible {{ outline: 2px solid {MINT} !important; outline-offset: 2px; }}

/* ---- Tabs: big, plain words ---- */
/* Wrap instead of scrolling so all three tabs stay visible at 125% zoom. */
.stTabs [role="tablist"], .stTabs [data-baseweb="tab-list"] {{ gap: 4px 6px; flex-wrap: wrap; overflow: visible !important; }}
.stTabs [role="tab"], .stTabs [data-baseweb="tab"] {{ min-height: 52px; padding: 0 8px; display: flex; align-items: center; }}
.stTabs [role="tab"] p, .stTabs [data-baseweb="tab"] p {{ font-size: 20px !important; font-weight: 600; white-space: nowrap; }}
.stTabs [role="tab"][aria-selected="true"] {{ box-shadow: inset 0 -4px 0 {MINT}; }}
.stTabs [role="tab"][aria-selected="true"] p {{ color: {MINT} !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: {MINT}; height: 4px; }}

/* ---- Header pill and compact hero ---- */
.ck-pill {{ display: inline-flex; align-items: center; gap: 12px; padding: 8px 22px 8px 14px; border-radius: 999px;
           background: rgba(255,255,255,.06); border: 1px solid {LINE}; backdrop-filter: blur(14px); }}
.ck-pill .name {{ font-size: 1.25rem; font-weight: 600; letter-spacing: -0.03em; color: {TEXT}; }}
.ck-pill .sub {{ font-size: 16px; color: {SOFT}; white-space: nowrap; }}
.ck-pill .name {{ white-space: nowrap; }}
.ck-hero {{ text-align: center; padding: 6px 12px 12px; max-height: 160px; }}
.ck-hero h1 {{ font-size: clamp(28px, 3.2vw, 44px); font-weight: 500; line-height: 1.1;
              letter-spacing: -0.045em; color: #F4FBF8; margin: 0 auto; padding: 0; }}
.ck-hero h1 span {{ background: linear-gradient(90deg, #F4FBF8, {MINT}); -webkit-background-clip: text;
                   background-clip: text; color: transparent; }}
.ck-hero p {{ font-size: 17px; line-height: 1.5; color: {SOFT}; max-width: 640px; margin: 8px auto 0; }}

/* ---- Step headers ---- */
.ck-step {{ display: flex; align-items: center; gap: 14px; margin-bottom: 4px; }}
.ck-num {{ flex: none; width: 42px; height: 42px; border-radius: 50%; background: {MINT}; color: {BG};
          font-weight: 700; font-size: 20px; display: flex; align-items: center; justify-content: center; }}
.ck-step-title {{ font-size: 22px; font-weight: 600; letter-spacing: -0.02em; color: {TEXT}; }}
.ck-step-help {{ font-size: 16px; color: {SOFT}; margin: 4px 0 8px 56px; }}
.ck-ok {{ color: {MINT}; font-weight: 600; font-size: 17px; }}
.ck-note {{ border: 1px dashed rgba(255,255,255,.28); border-radius: 18px; padding: 28px 20px; text-align: center;
           color: {SOFT}; font-size: 18px; background: rgba(255,255,255,.03); margin: 8px 0 16px; }}
.ck-result-title {{ font-size: 28px; font-weight: 600; letter-spacing: -0.03em; color: {TEXT}; margin: 18px 0 4px; }}

/* ---- Chips ---- */
.ck-chip {{ display: inline-flex; align-items: center; gap: 6px; border-radius: 999px; padding: 4px 12px;
           font-size: 15px; font-weight: 600; }}
.ck-chip.ai {{ background: rgba(167,139,250,.14); color: {VIOLET}; border: 1px solid rgba(196,181,253,.28); }}
.ck-chip.engine {{ background: rgba(82,229,171,.12); color: {MINT}; border: 1px solid rgba(82,229,171,.28); }}
.ck-chip.plain {{ background: rgba(255,255,255,.06); color: {SOFT}; border: 1px solid {LINE}; }}
.ck-tag {{ display: inline-block; margin: 4px 6px 4px 0; padding: 8px 16px; border-radius: 999px; font-size: 17px;
          font-weight: 600; }}
.ck-tag.safe {{ background: rgba(82,229,171,.12); color: {MINT}; border: 1px solid rgba(82,229,171,.35); }}
.ck-tag.cut {{ background: rgba(255,111,111,.10); color: #FF9A9A; border: 1px solid rgba(255,111,111,.35); }}

/* ---- Verdict stamp ---- */
.ck-stamp {{ display: inline-block; transform: rotate(-1.5deg); margin: 8px 0 18px 6px; padding: 12px 24px;
            border: 2px solid var(--ink);
            box-shadow: inset 0 0 0 4px #06100C, inset 0 0 0 5px var(--ink), 0 0 40px var(--wash) !important; border-radius: 12px; color: var(--ink); background: var(--wash);
            box-shadow: 0 0 40px var(--wash); }}
.ck-stamp .big {{ font-size: 30px; font-weight: 600; letter-spacing: -0.02em; text-transform: uppercase; line-height: 1.15; }}
.ck-stamp .small {{ font-size: 18px; font-weight: 500; color: {TEXT}; margin-top: 4px; }}
.ck-stamp .small b {{ color: #FF9A9A; font-size: 20px; }}

/* ---- Room cards (frosted glass) ---- */
.ck-rooms {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 16px;
            padding-top: 14px; margin-bottom: 14px; }}
.ck-room {{ position: relative; background: {GLASS}; border: 1px solid {LINE}; border-radius: 18px;
           backdrop-filter: blur(12px); }}
.ck-room.pick {{ border: 2px solid {MINT}; transform: translateY(-8px);
                box-shadow: 0 0 0 1px rgba(82,229,171,.35), 0 14px 40px rgba(14,159,114,.35); }}
.ck-ribbon {{ font-size: 15px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase;
             padding: 6px 14px; border-radius: 17px 17px 0 0; }}
.ck-room .body {{ padding: 12px 14px 14px; }}
.ck-room .name {{ font-weight: 600; font-size: 18px; line-height: 1.3; color: {TEXT}; }}
.ck-room .rate {{ color: {SOFT}; font-size: 16px; }}
.ck-room .lose {{ font-size: 16px; font-weight: 600; margin-top: 8px; }}
.ck-room .amt {{ font-size: 30px; font-weight: 600; letter-spacing: -0.03em; line-height: 1.1; white-space: nowrap; }}
/* Kavach pick: a tag sitting fully above the card edge, so it never covers the "Covered" ribbon. */
.ck-rooms {{ padding-top: 40px !important; }}
.ck-badge {{ position: absolute; top: -32px; left: 50%; transform: translateX(-50%); white-space: nowrap;
            background: {MINT}; color: {BG}; font-size: 15px; font-weight: 700; padding: 4px 14px; border-radius: 999px; }}
.ck-room:not(.pick) {{ opacity: .8; }}

/* ---- Chosen photo: thumbnail and confirmation on one centred row ---- */
.ck-picked {{ display: flex; align-items: center; gap: 10px; margin: 8px 0 0; min-width: 0; }}
.ck-picked img {{ width: 40px; height: 40px; object-fit: cover; object-position: top; border-radius: 8px;
                 border: 1px solid {LINE}; flex: none; }}
.ck-picked .ck-ok {{ margin: 0; font-size: 16px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}

/* ---- Bill receipt: lines that are not cut ---- */
.ck-line.kept .top .amt {{ color: #0B5D41; }}

/* ---- Slim header row ---- */
.ck-pill {{ padding: 6px 18px 6px 12px !important; }}
.ck-title {{ font-size: 28px; font-weight: 600; letter-spacing: -0.03em; line-height: 1.15; color: #F4FBF8; }}
.ck-title span {{ color: {MINT}; }}
.ck-label {{ font-size: 18px; font-weight: 600; color: {TEXT}; margin-bottom: 8px; }}

/* ---- Explanation card text ---- */
.ck-exp-head {{ font-size: clamp(20px, 1.9vw, 26px); font-weight: 600; line-height: 1.3; color: #F4FBF8;
               letter-spacing: -0.01em; margin: 8px 0 6px; }}
.ck-exp-body {{ font-size: 17px; line-height: 1.6; color: {TEXT}; }}

/* ---- Policy metric cards: equal width, nothing cut off ---- */
.ck-metrics {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; margin: 4px 0 18px; }}
.ck-metric {{ background: {GLASS}; border: 1px solid {LINE}; border-radius: 16px; padding: 16px 18px; }}
.ck-metric .k {{ font-size: 16px; color: {SOFT}; }}
.ck-metric .v {{ font-size: clamp(22px, 2.3vw, 34px); font-weight: 600; letter-spacing: -0.03em; color: {TEXT};
                white-space: nowrap; margin: 4px 0 2px; }}
.ck-metric .c {{ font-size: 15px; color: {SOFT}; line-height: 1.35; }}

/* ---- Sidebar summary: label left, value right ---- */
.ck-rows .row {{ display: flex; justify-content: space-between; align-items: baseline; gap: 12px;
                padding: 8px 0; border-top: 1px solid {LINE}; }}
.ck-rows .k {{ font-size: 16px; color: {SOFT}; white-space: nowrap; }}
.ck-rows .v {{ font-size: 17px; font-weight: 600; color: {TEXT}; white-space: nowrap; text-align: right; }}
.ck-rows .c {{ font-size: 15px; color: {SOFT}; text-align: right; margin-top: -4px; padding-bottom: 6px; }}

/* ---- Bill: money-at-risk meter ---- */
.ck-hero-label {{ font-size: 18px; color: {SOFT}; }}
.ck-hero-num {{ font-size: 56px; font-weight: 600; letter-spacing: -0.045em; color: {ROSE}; line-height: 1.05; }}
.ck-bar {{ height: 12px; background: rgba(255,255,255,.10); border-radius: 999px; overflow: hidden; margin: 14px 0 8px; }}
.ck-bar > div {{ height: 100%; background: linear-gradient(90deg, {ORANGE}, {ROSE}); border-radius: 999px; }}
.ck-hero-sub {{ font-size: 18px; color: {SOFT}; }}
.ck-hero-sub b {{ color: {TEXT}; }}

/* ---- Bill: receipt of findings (light paper for strong contrast) ---- */
.ck-receipt {{ background: #F3F7F4; color: #0B1512; border-radius: 16px; padding: 18px 22px; margin: 6px 0 18px; }}
.ck-receipt h4 {{ margin: 0 0 8px; font-size: 20px; color: #0B1512; letter-spacing: -0.02em; }}
.ck-line {{ border-top: 1px dashed #B9C8C0; padding: 12px 0; }}
.ck-line .top {{ display: flex; justify-content: space-between; gap: 16px; font-size: 18px; font-weight: 600; }}
.ck-line .top .amt {{ color: #B42318; white-space: nowrap; }}
.ck-line .why {{ font-size: 16px; color: #33443D; margin-top: 4px; }}
.ck-line .fix {{ font-size: 16px; color: #0B5D41; font-weight: 600; margin-top: 4px; }}
.ck-total {{ border-top: 2px solid #0B1512; padding-top: 12px; display: flex; justify-content: space-between;
            font-size: 20px; font-weight: 700; }}
</style>
"""

LOGO_SVG = (
    '<svg width="30" height="34" viewBox="0 0 48 54" role="img" aria-label="ClaimKavach shield logo">'
    f'<path d="M24 3 L43 10 V26 C43 38 35 47 24 51 C13 47 5 38 5 26 V10 Z" fill="none" stroke="{MINT}" '
    'stroke-width="4" stroke-linejoin="round"/>'
    f'<path d="M17 18 H31 M17 24 H31 M23 18 C29 18 29 30 21 30 L30 39" fill="none" stroke="{TEXT}" '
    'stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)


def brand_html() -> str:
    return f'<div class="ck-pill">{LOGO_SVG}<span class="name">ClaimKavach</span></div>'


def title_html() -> str:
    """The one-line question beside the logo (a div, not a heading, so no anchor link)."""
    return '<div class="ck-title">Will the insurer <span>cut your claim?</span></div>'


def summary_rows_html(rows: list[tuple[str, str, str]]) -> str:
    """Sidebar policy summary: (label, value, small caption) rows."""
    out = []
    for label, value, caption in rows:
        out.append(f'<div class="row"><span class="k">{html.escape(label)}</span>'
                   f'<span class="v">{html.escape(value)}</span></div>')
        if caption:
            out.append(f'<div class="c">{html.escape(caption)}</div>')
    return f'<div class="ck-rows">{"".join(out)}</div>'


def metric_cards_html(cards: list[tuple[str, str, str]]) -> str:
    """Four equal cards: (label, big value, small caption)."""
    return '<div class="ck-metrics">' + "".join(
        f'<div class="ck-metric"><div class="k">{html.escape(k)}</div><div class="v">{html.escape(v)}</div>'
        f'<div class="c">{html.escape(c)}</div></div>' for k, v, c in cards) + "</div>"


def hero_html() -> str:
    return ('<div class="ck-hero"><h1>Will the insurer <span>cut your claim?</span></h1>'
            '<p>Take a photo of the hospital\'s room price list or bill. We show the money at risk, '
            'why, and what to ask, in your language.</p></div>')


def step_html(number: int, title: str, helper: str = "") -> str:
    help_line = f'<div class="ck-step-help">{helper}</div>' if helper else ""
    return (f'<div class="ck-step"><div class="ck-num" aria-hidden="true">{number}</div>'
            f'<div class="ck-step-title">Step {number} · {title}</div></div>{help_line}')


def note_html(text: str) -> str:
    return f'<div class="ck-note">{text}</div>'


def chip(kind: str) -> str:
    """'ai' = Written by Gemini, 'read' = Read by Gemini, 'engine' = our engine, 'plain' = no Gemini."""
    labels = {"ai": "Written by Gemini", "read": "Read by Gemini",
              "engine": "Calculated by our engine", "plain": "Quick summary"}
    css = "ai" if kind in ("ai", "read") else kind
    return f'<span class="ck-chip {css}">{labels[kind]}</span>'


def tags_html(words: list[str], kind: str) -> str:
    mark = "✓" if kind == "safe" else "✗"
    return "".join(f'<span class="ck-tag {kind}">{mark} {html.escape(w)}</span>' for w in words)


def stamp_html(best: RoomCheck, nxt: RoomCheck | None, extra: float, lang: str = "en") -> str:
    """Mint 'SAFE CHOICE' stamp, or an orange 'BEST AVAILABLE' one if every room loses money."""
    safe = best.total_at_risk == 0
    ink, wash = (MINT, "rgba(82,229,171,.07)") if safe else (ORANGE, "rgba(255,138,76,.08)")
    title = f"{'✓ ' + t('safe_choice', lang) if safe else '! ' + t('best_available', lang)}: {html.escape(best.category)}"
    if nxt is not None:
        line = t("costs_more", lang).format(room=html.escape(nxt.category), amount=format_inr(extra))
    else:
        line = "The lowest cut of every room on this list"
    if not safe:
        line += f" · this room still loses {format_inr(best.total_at_risk)}"
    return (f'<div class="ck-stamp" style="--ink:{ink};--wash:{wash}">'
            f'<div class="big">{title}</div><div class="small">{line}</div></div>')


def bill_stamp_html(result: BillCheck) -> str:
    if result.total_at_risk == 0:
        return (f'<div class="ck-stamp" style="--ink:{MINT};--wash:rgba(82,229,171,.07)">'
                '<div class="big">✓ Nothing should be cut</div>'
                '<div class="small">This bill looks fully payable under your policy</div></div>')
    biggest = max(result.findings, key=lambda f: f.risk_amount)
    return (f'<div class="ck-stamp" style="--ink:{ROSE};--wash:rgba(255,111,111,.07)">'
            f'<div class="big">✗ Insurer will cut {len(result.findings)} items</div>'
            f'<div class="small">Biggest: {html.escape(biggest.item)} <b>{format_inr(biggest.risk_amount)}</b>'
            ' · ask before you pay</div></div>')


def room_cards_html(rows: list[RoomCheck], lang: str = "en") -> str:
    """One glass card per room, cheapest first; never colour alone: ✓ covered / ✗ you lose."""
    cards = []
    for r in sorted(rows, key=lambda r: r.rate_per_day):
        safe = r.total_at_risk == 0
        ribbon_style = (f"background:rgba(82,229,171,.14);color:{MINT}" if safe
                        else f"background:rgba(255,111,111,.14);color:#FF9A9A")
        badge = '<div class="ck-badge">Kavach pick</div>' if r.recommended else ""
        result = (f'<div class="lose" style="color:{MINT}">✓ {t("covered", lang)}</div>'
                  f'<div class="amt" style="color:{MINT}">{format_inr(0)}</div>' if safe else
                  f'<div class="lose" style="color:#FF9A9A">✗ {t("you_lose", lang)}</div>'
                  f'<div class="amt" style="color:{ROSE}">{format_inr(r.total_at_risk)}</div>')
        cards.append(
            f'<div class="ck-room{" pick" if r.recommended else ""}">{badge}'
            f'<div class="ck-ribbon" style="{ribbon_style}">{t("covered" if safe else "claim_cut", lang)}</div>'
            f'<div class="body"><div class="name">{html.escape(r.category)}</div>'
            f'<div class="rate">{format_inr(r.rate_per_day)} {t("a_day", lang)}</div>{result}</div></div>'
        )
    return f'<div class="ck-rooms">{"".join(cards)}</div>'


def bill_hero_html(total_at_risk: float, total_bill: float, payable: float, lang: str = "en") -> str:
    share = total_at_risk / total_bill if total_bill else 0.0
    bill_words = (f'{share:.0%} of a <b>{format_inr(total_bill)}</b> bill' if lang == "en"
                  else f'{share:.0%} · {t("of_bill", lang)} <b>{format_inr(total_bill)}</b>')
    return (f'<div class="ck-hero-label">{t("money_at_risk", lang)}</div>'
            f'<div class="ck-hero-num">✗ {format_inr(total_at_risk)}</div>'
            f'<div class="ck-bar" role="img" aria-label="{share:.0%} of the bill is at risk">'
            f'<div style="width:{min(share, 1) * 100:.1f}%"></div></div>'
            f'<div class="ck-hero-sub">{bill_words} · '
            f'{t("insurer_pays", lang)} <b style="color:{MINT}">✓ {format_inr(payable)}</b></div>')


def receipt_html(findings: list[Finding], total_at_risk: float, kept: list[LineItem] | None = None,
                 kept_note: str = "", lang: str = "en") -> str:
    """Item-by-item receipt: what will be cut (biggest first), then what is not cut, then the total."""
    lines = "".join(
        f'<div class="ck-line"><div class="top"><span>{html.escape(f.item)}</span>'
        f'<span class="amt">✗ {format_inr(f.risk_amount)}</span></div>'
        f'<div class="why">{html.escape(f.reason)}</div>'
        f'<div class="fix">→ {html.escape(f.fix)}</div></div>'
        for f in sorted(findings, key=lambda f: -f.risk_amount)
    )
    lines += "".join(
        f'<div class="ck-line kept"><div class="top"><span>{html.escape(i.description)}</span>'
        f'<span class="amt">{format_inr(i.amount)}</span></div>'
        f'<div class="fix">✓ {t("not_cut", lang)}</div>'
        + (f'<div class="why">{html.escape(kept_note)}</div>' if kept_note else "") + '</div>'
        for i in (kept or [])
    )
    return (f'<div class="ck-receipt"><h4>{t("item_by_item", lang)}</h4>{lines}'
            f'<div class="ck-total"><span>{t("total_at_risk", lang)}</span><span>{format_inr(total_at_risk)}</span>'
            '</div></div>')


def picked_html(thumb_b64: str | None, text: str) -> str:
    """Thumbnail and '✓ Sample: …' confirmation, vertically centred on one row."""
    img = (f'<img src="data:image/png;base64,{thumb_b64}" alt="Preview of the chosen photo">'
           if thumb_b64 else "")
    return f'<div class="ck-picked">{img}<div class="ck-ok">✓ {html.escape(text)}</div></div>'


def scroll_to_html(anchor_id: str, nonce: str = "") -> str:
    """Script that scrolls the page to the result (runs in a same-origin iframe).

    `nonce` changes on every check, so the script runs again after each new click.
    """
    return (f"<!-- {nonce} --><script>setTimeout(function () {{"  # noqa: ISC003
            f"const el = window.parent.document.getElementById('{anchor_id}');"
            "if (el) el.scrollIntoView({behavior: 'smooth', block: 'start'});}, 350);</script>")


# ---------------------------------------------------------------------------
# Quick summary: our own words in en / kn / hi, built only from engine numbers
# ---------------------------------------------------------------------------
def quick_room_summary(best: RoomCheck, nxt: RoomCheck | None, extra: float, lang: str) -> tuple[str, str]:
    """(headline, body) for the room result when Gemini has no explanation."""
    head = t("qs_choose", lang).format(room=best.category)
    if nxt is not None:
        head += " " + t("qs_costs_more", lang).format(room=nxt.category, amount=format_inr(extra))
    body = (t("qs_limit", lang).format(rate=format_inr(best.eligible_rate)) if best.eligible_rate is not None
            else t("qs_no_limit", lang))
    return head, body


def quick_bill_summary(result: BillCheck, lang: str) -> tuple[str, str]:
    """(headline, body) for the bill result when Gemini has no explanation."""
    head = t("qs_bill_head", lang).format(risk=format_inr(result.total_at_risk), total=format_inr(result.total_bill))
    top = sorted(result.findings, key=lambda f: -f.risk_amount)[:3]
    body = " ".join([t("qs_biggest", lang)] + [f"{f.item}: {format_inr(f.risk_amount)}." for f in top]
                    + [t("qs_pays", lang).format(amount=format_inr(result.payable))]) if top else \
        t("qs_pays", lang).format(amount=format_inr(result.payable))
    return head, body


# ---------------------------------------------------------------------------
# Compact voice orb: 72px orb + label on one row, inside an 88px iframe
# ---------------------------------------------------------------------------
ORB_HEIGHT = 88


def orb_html(mp3_b64: str, label: str, token: str) -> str:
    """Self-contained player. `token` (language + text hash) changes the page, so a new
    language or text always loads a fresh audio source and stops the old one."""
    label = html.escape(label)
    return f"""<!-- {token} --><!DOCTYPE html><html><head><style>
body {{ margin: 0; background: transparent; overflow: hidden;
       font-family: Geist, "Noto Sans Kannada", "Noto Sans Devanagari", "Nirmala UI", system-ui, sans-serif; }}
.row {{ display: flex; align-items: center; gap: 14px; height: {ORB_HEIGHT}px; }}
button {{ width: 72px; height: 72px; border-radius: 50%; border: 0; cursor: pointer; flex: none; padding: 0;
         background: radial-gradient(circle at 35% 30%, #B8FFE0 0%, #52E5AB 35%, #0E9F72 70%, #06513A 100%);
         box-shadow: 0 0 22px rgba(82,229,171,.45); display: flex; align-items: center; justify-content: center; }}
button:focus-visible {{ outline: 2px solid #52E5AB; outline-offset: 3px; }}
button.playing {{ animation: pulse 1.2s ease-in-out infinite; }}
@keyframes pulse {{ 0%, 100% {{ transform: scale(1); box-shadow: 0 0 18px rgba(82,229,171,.4); }}
                    50% {{ transform: scale(1.07); box-shadow: 0 0 38px rgba(82,229,171,.8); }} }}
@media (prefers-reduced-motion: reduce) {{ button.playing {{ animation: none; }} }}
.icon {{ width: 0; height: 0; margin-left: 6px; border-left: 20px solid #040807;
        border-top: 12px solid transparent; border-bottom: 12px solid transparent; }}
.playing .icon {{ margin: 0; width: 6px; height: 22px; border: 0; border-left: 6px solid #040807;
                 border-right: 6px solid #040807; }}
.label {{ color: #E8F3EE; font-size: 17px; font-weight: 600; }}
</style></head><body><div class="row">
<button id="b" type="button" aria-label="{label}"><span class="icon"></span></button>
<span class="label">{label}</span></div>
<audio id="a" preload="auto" src="data:audio/mpeg;base64,{mp3_b64}"></audio>
<script>
const a = document.getElementById('a'), b = document.getElementById('b');
b.onclick = () => {{ if (a.paused) {{ a.play(); }} else {{ a.pause(); }} }};
a.onplay = () => b.classList.add('playing');
a.onpause = a.onended = () => b.classList.remove('playing');
window.addEventListener('pagehide', () => a.pause());
</script></body></html>"""


def savings_html(text: str) -> str:
    """Green card under the meter: what shifting to an eligible room would avoid."""
    return f'<div class="ck-save">✓ {html.escape(text)}</div>'


def share_url(head: str, questions: list[str], lang: str) -> str:
    """wa.me link with a short summary (max 5 lines) in the selected language.
    Only engine numbers, room names and questions: never names, phones, Aadhaar or policy numbers."""
    from urllib.parse import quote
    lines = [t("sh_title", lang), head] + [f"{t('sh_ask', lang)} {q}" for q in questions[:2]] + [t("sh_guidance", lang)]
    return "https://wa.me/?text=" + quote("\n".join(lines))