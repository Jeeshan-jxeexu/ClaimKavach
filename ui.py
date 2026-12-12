"""ClaimKavach look: page styles and small HTML pieces built from engine results.

Design rules: cream paper (#FAF6EE), navy ink (#0F2A3D), saffron brand (#E8891C),
green = safe (#1A7F37), red = loss (#C62828), purple = AI (#6B4FBB). Fraunces for
headings and big rupee numbers, Inter for body (set in .streamlit/config.toml).

Every text that came from Gemini or a user is HTML-escaped before it goes into HTML.
"""

import html

from config import format_inr
from models import RoomCheck

NAVY, SAFFRON, GREEN, RED, PURPLE = "#0F2A3D", "#E8891C", "#1A7F37", "#C62828", "#6B4FBB"
SERIF = "Fraunces, Georgia, serif"

PAGE_CSS = f"""
<style>
/* Hide Streamlit chrome for a clean projector view */
#MainMenu, footer, .stAppDeployButton, [data-testid="stDecoration"] {{ display: none !important; }}
.block-container {{ padding-top: 1.2rem; max-width: 1400px; }}
/* Tabs: bold labels, saffron underline on the active tab */
.stTabs [data-baseweb="tab"] p {{ font-size: 1.1rem; font-weight: 600; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: {SAFFRON}; height: 4px; }}
/* Header */
.ck-header {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
             gap: 12px; padding: 4px 0 14px; border-bottom: 1px solid #E7DCC6; margin-bottom: 6px; }}
.ck-brand {{ display: flex; align-items: center; gap: 12px; font-family: {SERIF};
            font-size: 2rem; font-weight: 700; color: {NAVY}; }}
.ck-tagline {{ font-family: {SERIF}; font-style: italic; font-size: 1.15rem; color: #4A5A66; }}
/* Chips */
.ck-chip {{ display: inline-flex; align-items: center; gap: 6px; border-radius: 999px; padding: 3px 12px;
           font-size: .85rem; font-weight: 600; }}
.ck-chip.ai {{ background: #EFEAFB; color: {PURPLE}; border: 1px solid #D9CFF3; }}
.ck-chip.engine {{ background: {NAVY}; color: #fff; }}
.ck-chip.plain {{ background: #EFE7D6; color: #4A5A66; }}
/* Rubber-stamp verdict */
.ck-stamp {{ display: inline-block; transform: rotate(-1.5deg); margin: 10px 0 18px 6px; padding: 12px 24px;
            border: 4px double var(--ink); border-radius: 10px; color: var(--ink); background: var(--wash); }}
.ck-stamp .big {{ font-family: {SERIF}; font-size: 2rem; font-weight: 700; letter-spacing: 1.5px;
                 text-transform: uppercase; line-height: 1.15; }}
.ck-stamp .small {{ font-size: 1.1rem; font-weight: 600; color: {NAVY}; margin-top: 4px; }}
.ck-stamp .small b {{ color: {RED}; font-family: {SERIF}; font-size: 1.25rem; }}
/* Room cards */
.ck-rooms {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 14px;
            padding-top: 14px; margin-bottom: 10px; }}
.ck-room {{ position: relative; background: #fff; border: 1px solid #E7DCC6; border-radius: 16px;
           box-shadow: 0 2px 10px rgba(15,42,61,.06); }}
.ck-room.pick {{ border: 3px solid {SAFFRON}; transform: translateY(-8px);
                box-shadow: 0 12px 26px rgba(232,137,28,.22); }}
.ck-ribbon {{ font-size: .75rem; font-weight: 700; letter-spacing: 1.2px; text-transform: uppercase;
             color: #fff; padding: 5px 14px; border-radius: 13px 13px 0 0; }}
.ck-room .body {{ padding: 12px 14px 14px; }}
.ck-room .name {{ font-weight: 700; font-size: 1.02rem; line-height: 1.3; }}
.ck-room .rate {{ color: #4A5A66; font-size: .95rem; }}
.ck-room .amt {{ font-family: {SERIF}; font-size: 1.75rem; font-weight: 700; margin-top: 6px; line-height: 1.1;
                white-space: nowrap; }}
.ck-room .lose {{ font-size: .85rem; color: #4A5A66; }}
.ck-badge {{ position: absolute; top: -13px; right: 12px; background: {SAFFRON}; color: {NAVY};
            font-size: .78rem; font-weight: 700; padding: 3px 11px; border-radius: 999px; }}
/* Bill hero */
.ck-hero-label {{ font-size: 1rem; color: #4A5A66; }}
.ck-hero-num {{ font-family: {SERIF}; font-size: 3.4rem; font-weight: 700; color: {RED}; line-height: 1.05; }}
.ck-bar {{ height: 10px; background: #F1E9D8; border-radius: 999px; overflow: hidden; margin: 12px 0 8px; }}
.ck-bar > div {{ height: 100%; background: {RED}; border-radius: 999px; }}
.ck-hero-sub {{ font-size: 1.02rem; }}
.ck-hero-sub b {{ font-family: {SERIF}; font-size: 1.15rem; }}
</style>
"""

LOGO_SVG = (
    '<svg width="40" height="45" viewBox="0 0 48 54" role="img" aria-label="ClaimKavach shield logo">'
    f'<path d="M24 3 L43 10 V26 C43 38 35 47 24 51 C13 47 5 38 5 26 V10 Z" fill="none" stroke="{SAFFRON}" '
    'stroke-width="3.5" stroke-linejoin="round"/>'
    f'<path d="M17 18 H31 M17 24 H31 M23 18 C29 18 29 30 21 30 L30 39" fill="none" stroke="{NAVY}" '
    'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)


def header_html() -> str:
    return (f'<div class="ck-header"><div class="ck-brand">{LOGO_SVG}ClaimKavach</div>'
            f'<div class="ck-tagline">stops the claim cut at the admission desk</div></div>')


def chip(kind: str) -> str:
    """'ai' = Read/Written by Gemini, 'engine' = Calculated by our engine, 'plain' = no Gemini."""
    labels = {"ai": "✦ Written by Gemini", "read": "✦ Read by Gemini",
              "engine": "▦ Calculated by our engine", "plain": "Plain summary (Gemini unavailable)"}
    css = "ai" if kind in ("ai", "read") else kind
    return f'<span class="ck-chip {css}">{labels[kind]}</span>'


def stamp_html(best: RoomCheck, nxt: RoomCheck | None, extra: float) -> str:
    """Green 'SAFE CHOICE' stamp, or a saffron 'BEST AVAILABLE' one if every room loses money."""
    safe = best.total_at_risk == 0
    ink, wash = (GREEN, "rgba(26,127,55,.06)") if safe else ("#B5620A", "rgba(232,137,28,.08)")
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
    """One card per room, cheapest first; the recommended room is raised with a 'Kavach pick' badge."""
    cards = []
    for r in sorted(rows, key=lambda r: r.rate_per_day):
        safe = r.total_at_risk == 0
        ribbon_color, ribbon = (GREEN, "Covered") if safe else (RED, "Claim cut")
        badge = '<div class="ck-badge">Kavach pick</div>' if r.recommended else ""
        cards.append(
            f'<div class="ck-room{" pick" if r.recommended else ""}">{badge}'
            f'<div class="ck-ribbon" style="background:{ribbon_color}">{ribbon}</div>'
            f'<div class="body"><div class="name">{html.escape(r.category)}</div>'
            f'<div class="rate">{format_inr(r.rate_per_day)}/day</div>'
            f'<div class="amt" style="color:{GREEN if safe else RED}">{format_inr(r.total_at_risk)}</div>'
            f'<div class="lose">you lose</div></div></div>'
        )
    return f'<div class="ck-rooms">{"".join(cards)}</div>'


def bill_hero_html(total_at_risk: float, total_bill: float, payable: float) -> str:
    share = total_at_risk / total_bill if total_bill else 0.0
    return (f'<div class="ck-hero-label">Likely to be cut by the insurer</div>'
            f'<div class="ck-hero-num">{format_inr(total_at_risk)}</div>'
            f'<div class="ck-bar"><div style="width:{min(share, 1) * 100:.1f}%"></div></div>'
            f'<div class="ck-hero-sub">{share:.0%} of a <b>{format_inr(total_bill)}</b> bill · '
            f'insurer likely pays <b style="color:{GREEN}">{format_inr(payable)}</b></div>')
