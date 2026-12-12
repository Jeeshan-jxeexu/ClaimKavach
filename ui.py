"""ClaimKavach look: page styles and small HTML pieces built from engine results.

Look: near-black green (#040807) with a slow emerald aurora behind everything, frosted
glass panels, mint (#52E5AB) for safe, rose (#FF6F6F) for loss, violet for AI.
Geist for all type (set in .streamlit/config.toml), headings with tight tracking.

Every text that came from Gemini or a user is HTML-escaped before it goes into HTML.
"""

import html

from config import format_inr
from models import RoomCheck

BG, TEXT, MUTED = "#040807", "#E8F3EE", "#9DB5AB"
EMERALD, MINT, ROSE, ORANGE, VIOLET = "#0E9F72", "#52E5AB", "#FF6F6F", "#FF8A4C", "#C4B5FD"
GLASS = "rgba(255,255,255,.045)"
LINE = "rgba(255,255,255,.10)"

# Fine film grain (SVG noise) laid over the aurora.
_GRAIN = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'>"
          "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2'/></filter>"
          "<rect width='100%' height='100%' filter='url(%23n)' opacity='.55'/></svg>\")")

PAGE_CSS = f"""
<style>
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
[data-testid="stAppViewContainer"], [data-testid="stHeader"] {{ position: relative; z-index: 1; background: transparent; }}
[data-testid="stSidebar"] {{ background: rgba(6,16,12,.72) !important; backdrop-filter: blur(18px);
                            border-right: 1px solid {LINE}; }}

/* ---- Chrome and spacing ---- */
#MainMenu, footer, .stAppDeployButton, [data-testid="stDecoration"] {{ display: none !important; }}
.block-container {{ padding-top: 1rem; max-width: 1360px; }}
h1, h2, h3 {{ letter-spacing: -0.035em; }}

/* ---- Buttons: white pill for the main action, glass pill otherwise ---- */
[data-testid="stBaseButton-primary"] {{ background: #FFFFFF !important; color: {BG} !important; border: 0 !important;
  border-radius: 999px !important; font-weight: 600; min-height: 48px; }}
[data-testid="stBaseButton-primary"]:hover {{ background: #DDF7EC !important; }}
[data-testid="stBaseButton-primary"] p {{ color: {BG} !important; }}
[data-testid="stBaseButton-secondary"] {{ border-radius: 999px !important; background: {GLASS} !important; }}

/* ---- Tabs ---- */
.stTabs [data-baseweb="tab-list"] {{ gap: 6px; }}
.stTabs [data-baseweb="tab"] p {{ font-size: 1.05rem; font-weight: 500; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: {MINT}; height: 3px; }}

/* ---- Header pills ---- */
.ck-nav {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }}
.ck-pill {{ display: inline-flex; align-items: center; gap: 12px; padding: 10px 22px 10px 16px; border-radius: 999px;
           background: rgba(255,255,255,.06); border: 1px solid {LINE}; backdrop-filter: blur(14px); }}
.ck-pill .name {{ font-size: 1.25rem; font-weight: 600; letter-spacing: -0.03em; color: {TEXT}; }}
.ck-pill .sub {{ font-size: .95rem; color: {MUTED}; }}
/* ---- Hero ---- */
.ck-hero {{ text-align: center; padding: 34px 12px 18px; }}
.ck-hero h1 {{ font-size: clamp(2.1rem, 4.6vw, 3.7rem); font-weight: 500; line-height: 1.08;
              letter-spacing: -0.045em; color: #F4FBF8; margin: 0 auto; max-width: 920px; padding: 0; }}
.ck-hero h1 span {{ background: linear-gradient(90deg, #F4FBF8, {MINT}); -webkit-background-clip: text;
                   background-clip: text; color: transparent; }}
.ck-hero p {{ font-size: 1.08rem; line-height: 1.6; color: #C9DBD3; max-width: 620px; margin: 16px auto 0; }}

/* ---- Chips ---- */
.ck-chip {{ display: inline-flex; align-items: center; gap: 6px; border-radius: 999px; padding: 3px 12px;
           font-size: .82rem; font-weight: 600; }}
.ck-chip.ai {{ background: rgba(167,139,250,.14); color: {VIOLET}; border: 1px solid rgba(196,181,253,.28); }}
.ck-chip.engine {{ background: rgba(82,229,171,.12); color: {MINT}; border: 1px solid rgba(82,229,171,.28); }}
.ck-chip.plain {{ background: rgba(255,255,255,.06); color: {MUTED}; border: 1px solid {LINE}; }}

/* ---- Verdict stamp ---- */
.ck-stamp {{ display: inline-block; transform: rotate(-1.5deg); margin: 8px 0 18px 6px; padding: 12px 24px;
            border: 3px double var(--ink); border-radius: 12px; color: var(--ink); background: var(--wash);
            box-shadow: 0 0 40px var(--wash); }}
.ck-stamp .big {{ font-size: 1.9rem; font-weight: 600; letter-spacing: -0.02em; text-transform: uppercase; line-height: 1.15; }}
.ck-stamp .small {{ font-size: 1.05rem; font-weight: 500; color: {TEXT}; margin-top: 4px; }}
.ck-stamp .small b {{ color: {ROSE}; font-size: 1.2rem; }}

/* ---- Room cards (frosted glass) ---- */
.ck-rooms {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 14px;
            padding-top: 14px; margin-bottom: 10px; }}
.ck-room {{ position: relative; background: {GLASS}; border: 1px solid {LINE}; border-radius: 18px;
           backdrop-filter: blur(12px); }}
.ck-room.pick {{ border: 1px solid {MINT}; transform: translateY(-8px);
                box-shadow: 0 0 0 1px rgba(82,229,171,.35), 0 14px 40px rgba(14,159,114,.35); }}
.ck-ribbon {{ font-size: .72rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase;
             padding: 6px 14px; border-radius: 17px 17px 0 0; }}
.ck-room .body {{ padding: 12px 14px 14px; }}
.ck-room .name {{ font-weight: 600; font-size: 1rem; line-height: 1.3; color: {TEXT}; }}
.ck-room .rate {{ color: {MUTED}; font-size: .92rem; }}
.ck-room .amt {{ font-size: 1.75rem; font-weight: 600; letter-spacing: -0.03em; margin-top: 6px; line-height: 1.1;
                white-space: nowrap; }}
.ck-room .lose {{ font-size: .82rem; color: {MUTED}; }}
.ck-badge {{ position: absolute; top: -13px; right: 12px; background: {MINT}; color: {BG};
            font-size: .75rem; font-weight: 700; padding: 3px 11px; border-radius: 999px; }}

/* ---- Bill hero ---- */
.ck-hero-label {{ font-size: 1rem; color: {MUTED}; }}
.ck-hero-num {{ font-size: 3.4rem; font-weight: 600; letter-spacing: -0.045em; color: {ROSE}; line-height: 1.05; }}
.ck-bar {{ height: 8px; background: rgba(255,255,255,.08); border-radius: 999px; overflow: hidden; margin: 14px 0 8px; }}
.ck-bar > div {{ height: 100%; background: linear-gradient(90deg, {ORANGE}, {ROSE}); border-radius: 999px; }}
.ck-hero-sub {{ font-size: 1rem; color: #C9DBD3; }}
.ck-hero-sub b {{ color: {TEXT}; font-size: 1.1rem; }}
</style>
"""

LOGO_SVG = (
    '<svg width="30" height="34" viewBox="0 0 48 54" role="img" aria-label="ClaimKavach shield logo">'
    f'<path d="M24 3 L43 10 V26 C43 38 35 47 24 51 C13 47 5 38 5 26 V10 Z" fill="none" stroke="{MINT}" '
    'stroke-width="4" stroke-linejoin="round"/>'
    f'<path d="M17 18 H31 M17 24 H31 M23 18 C29 18 29 30 21 30 L30 39" fill="none" stroke="{TEXT}" '
    'stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)


def header_html() -> str:
    """Frosted pill nav and a short hero."""
    return (
        f'<div class="ck-nav"><div class="ck-pill">{LOGO_SVG}<span class="name">ClaimKavach</span>'
        f'<span class="sub">Health-claim shield</span></div>'
        f'<div class="ck-pill"><span class="sub">Stops the claim cut at the admission desk</span></div></div>'
        '<div class="ck-hero"><h1>Will your insurer <span>cut this claim?</span></h1>'
        '<p>Photograph a room tariff or a hospital bill. Gemini reads it, our engine does the maths, '
        'and every rupee links back to its policy clause.</p></div>'
    )


def chip(kind: str) -> str:
    """'ai' = Written by Gemini, 'read' = Read by Gemini, 'engine' = our engine, 'plain' = no Gemini."""
    labels = {"ai": "✦ Written by Gemini", "read": "✦ Read by Gemini",
              "engine": "▦ Calculated by our engine", "plain": "Plain summary (Gemini unavailable)"}
    css = "ai" if kind in ("ai", "read") else kind
    return f'<span class="ck-chip {css}">{labels[kind]}</span>'


def stamp_html(best: RoomCheck, nxt: RoomCheck | None, extra: float) -> str:
    """Mint 'SAFE CHOICE' stamp, or an orange 'BEST AVAILABLE' one if every room loses money."""
    safe = best.total_at_risk == 0
    ink, wash = (MINT, "rgba(82,229,171,.07)") if safe else (ORANGE, "rgba(255,138,76,.08)")
    title = f"{'Safe choice' if safe else 'Best available'}: {html.escape(best.category)}"
    if nxt is not None:
        line = f"{html.escape(nxt.category)} would cost you <b>{format_inr(extra)}</b> more"
    else:
        line = "The lowest cut of every room on this tariff"
    if not safe:
        line += f" · this room still loses {format_inr(best.total_at_risk)}"
    return (f'<div class="ck-stamp" style="--ink:{ink};--wash:{wash}">'
            f'<div class="big">{title}</div><div class="small">{line}</div></div>')


def room_cards_html(rows: list[RoomCheck]) -> str:
    """One glass card per room, cheapest first; the recommended room glows with a 'Kavach pick' badge."""
    cards = []
    for r in sorted(rows, key=lambda r: r.rate_per_day):
        safe = r.total_at_risk == 0
        ribbon_style = (f"background:rgba(82,229,171,.14);color:{MINT}" if safe
                        else f"background:rgba(255,111,111,.14);color:{ROSE}")
        badge = '<div class="ck-badge">Kavach pick</div>' if r.recommended else ""
        cards.append(
            f'<div class="ck-room{" pick" if r.recommended else ""}">{badge}'
            f'<div class="ck-ribbon" style="{ribbon_style}">{"Covered" if safe else "Claim cut"}</div>'
            f'<div class="body"><div class="name">{html.escape(r.category)}</div>'
            f'<div class="rate">{format_inr(r.rate_per_day)}/day</div>'
            f'<div class="amt" style="color:{MINT if safe else ROSE}">{format_inr(r.total_at_risk)}</div>'
            f'<div class="lose">you lose</div></div></div>'
        )
    return f'<div class="ck-rooms">{"".join(cards)}</div>'


def bill_hero_html(total_at_risk: float, total_bill: float, payable: float) -> str:
    share = total_at_risk / total_bill if total_bill else 0.0
    return (f'<div class="ck-hero-label">Likely to be cut by the insurer</div>'
            f'<div class="ck-hero-num">{format_inr(total_at_risk)}</div>'
            f'<div class="ck-bar"><div style="width:{min(share, 1) * 100:.1f}%"></div></div>'
            f'<div class="ck-hero-sub">{share:.0%} of a <b>{format_inr(total_bill)}</b> bill · '
            f'insurer likely pays <b style="color:{MINT}">{format_inr(payable)}</b></div>')
