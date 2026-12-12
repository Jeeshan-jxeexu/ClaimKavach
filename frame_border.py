"""Frame Border: a crisp, glowing border that frames the most important result.

A thin line whose two colours slowly travel around the box, a soft glow behind it
that gently swells, and a draw-in when it first appears. Pure CSS (no JavaScript),
so it works inside st.markdown. People who turn off motion get a still frame.
"""

import streamlit as st

FRAME_CSS = """
<style>
@property --ck-angle { syntax: '<angle>'; inherits: true; initial-value: 0deg; }
.ck-frame {
  position: relative; isolation: isolate; border-radius: 18px; padding: 2px; margin: 6px 0 14px;
  background: conic-gradient(from var(--ck-angle), var(--ck-c1), var(--ck-c2), var(--ck-c1));
  animation: ck-flow 7s linear infinite, ck-intro 1.1s ease-out both;
}
.ck-frame::before {
  content: ""; position: absolute; inset: -5px; border-radius: 22px; z-index: -1;
  background: conic-gradient(from var(--ck-angle), var(--ck-c1), var(--ck-c2), var(--ck-c1));
  filter: blur(14px); opacity: .40; animation: ck-swell 4.5s ease-in-out infinite;
}
.ck-frame-inner { background: var(--ck-bg); border-radius: 16px; padding: 18px 22px; }
@keyframes ck-flow { to { --ck-angle: 360deg; } }
@keyframes ck-swell { 50% { opacity: .70; } }
@keyframes ck-intro {
  from { opacity: 0; clip-path: inset(0 0 100% 0 round 18px); }
  to   { opacity: 1; clip-path: inset(-12px -12px -12px -12px round 18px); }
}
@media (prefers-reduced-motion: reduce) {
  .ck-frame, .ck-frame::before { animation: none; }
}
</style>
"""

# Colour pairs from the ClaimKavach tokens.
SAFE = ("#1A7F37", "#E8891C")     # green verdict, saffron accent
DANGER = ("#C62828", "#E8891C")   # red loss, saffron accent


def inject_frame_css() -> None:
    """Add the frame styles to the page (call once per run)."""
    st.markdown(FRAME_CSS, unsafe_allow_html=True)


def framed(inner_html: str, colors: tuple[str, str] = SAFE, background: str = "#FFFFFF") -> str:
    """Wrap our own HTML in a glowing frame. Only pass app-built HTML, never Gemini or user text."""
    c1, c2 = colors
    return (f'<div class="ck-frame" style="--ck-c1:{c1};--ck-c2:{c2};--ck-bg:{background}">'
            f'<div class="ck-frame-inner">{inner_html}</div></div>')
