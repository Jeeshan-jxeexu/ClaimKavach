"""Voice Orb: a glowing glass orb that speaks the explanation aloud.

Tap the orb to play. While the voice plays, the orb pulses with the real loudness of
the speech (Web Audio analyser); if the browser blocks that, it falls back to a
CSS pulse. Pure HTML/CSS/JS embedded with st.iframe, so no Node build. Only our own caption
(HTML-escaped) and base64 audio go into the HTML - never Gemini or user text.
Colours follow the dark-emerald look: emerald core, mint glow.
"""

import base64
import html

import streamlit as st

ORB_TEMPLATE = """
<style>
  body {{ margin: 0; font-family: Inter, system-ui, sans-serif; background: transparent; }}
  .wrap {{ display: flex; align-items: center; gap: 22px; padding: 10px 6px; }}
  .orb-btn {{ position: relative; width: 132px; height: 132px; flex: none; border: 0; padding: 0;
             background: transparent; cursor: pointer; border-radius: 50%; }}
  .orb-btn:focus-visible {{ outline: 3px solid #52E5AB; outline-offset: 4px; }}
  .glow {{ position: absolute; inset: -18px; border-radius: 50%; filter: blur(22px); opacity: .55;
          background: radial-gradient(circle, #52E5AB 0%, #0E9F72 55%, transparent 72%);
          transition: opacity .2s; }}
  .orb {{ position: absolute; inset: 0; border-radius: 50%; overflow: hidden;
         background: radial-gradient(circle at 30% 25%, #ffffffcc 0 8%, transparent 22%),
                     radial-gradient(circle at 70% 75%, #52E5ABaa 0%, transparent 55%),
                     radial-gradient(circle at 35% 70%, #0E9F72 0%, transparent 60%),
                     radial-gradient(circle at 50% 50%, #0B3B2C, #040807 78%);
         box-shadow: inset 0 -10px 30px #04080799, inset 0 8px 24px #ffffff40, 0 10px 30px #0E9F7240;
         transform: scale(var(--s, 1)); transition: transform .08s linear; }}
  .swirl {{ position: absolute; inset: -30%;
           background: conic-gradient(from 0deg, transparent, #52E5AB55, transparent 30%, #A7F3D066, transparent 60%);
           animation: spin 9s linear infinite; mix-blend-mode: screen; }}
  .shine {{ position: absolute; top: 9%; left: 18%; width: 42%; height: 26%; border-radius: 50%;
           background: linear-gradient(#ffffffb0, #ffffff00); filter: blur(1px); }}
  .icon {{ position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; }}
  .idle .orb {{ animation: breathe 4s ease-in-out infinite; }}
  .speaking .glow {{ opacity: .95; }}
  .speaking .swirl {{ animation-duration: 2.5s; }}
  .speaking.fallback .orb {{ animation: talk .45s ease-in-out infinite alternate; }}
  @keyframes spin {{ to {{ transform: rotate(360deg); }} }}
  @keyframes breathe {{ 50% {{ transform: scale(1.04); }} }}
  @keyframes talk {{ from {{ transform: scale(1); }} to {{ transform: scale(1.12); }} }}
  .text {{ color: #E8F3EE; font-family: Geist, Inter, "Noto Sans Kannada", "Noto Sans Devanagari", "Nirmala UI", system-ui, sans-serif; }}
  .state {{ font-size: 13px; font-weight: 700; letter-spacing: 1.2px; text-transform: uppercase; color: #C4B5FD; }}
  .caption {{ font-size: 16px; line-height: 1.45; margin-top: 4px; }}
</style>
<div class="wrap">
  <button class="orb-btn idle" id="orbBtn" aria-label="Play the explanation aloud">
    <span class="glow"></span>
    <span class="orb"><span class="swirl"></span><span class="shine"></span></span>
    <span class="icon" id="icon"></span>
  </button>
  <div class="text">
    <div class="state" id="state">Tap the orb to listen</div>
    <div class="caption">{caption}</div>
  </div>
</div>
<audio id="voice" src="data:audio/mp3;base64,{audio_b64}" preload="auto"></audio>
<script>
  const btn = document.getElementById('orbBtn');
  const audio = document.getElementById('voice');
  const stateEl = document.getElementById('state');
  const icon = document.getElementById('icon');
  const PLAY = '<svg width="38" height="38" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z" fill="#fff" opacity=".9"/></svg>';
  const PAUSE = '<svg width="34" height="34" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h4v14H7zM13 5h4v14h-4z" fill="#fff" opacity=".9"/></svg>';
  icon.innerHTML = PLAY;
  let analyser = null, data = null;

  function setupAnalyser() {{
    if (analyser) return;
    try {{
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const src = ctx.createMediaElementSource(audio);
      analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      analyser.connect(ctx.destination);
      data = new Uint8Array(analyser.frequencyBinCount);
      ctx.resume();
    }} catch (e) {{
      btn.classList.add('fallback');   // no analyser: CSS pulse instead
    }}
  }}

  function tick() {{
    if (audio.paused) {{ btn.style.setProperty('--s', 1); return; }}
    if (analyser) {{
      analyser.getByteFrequencyData(data);
      let sum = 0; for (const v of data) sum += v;
      const level = Math.min(1, sum / data.length / 110);
      btn.querySelector('.orb').style.setProperty('--s', (1 + level * 0.22).toFixed(3));
    }}
    requestAnimationFrame(tick);
  }}

  btn.addEventListener('click', () => {{
    if (audio.paused) {{ setupAnalyser(); audio.play(); }} else {{ audio.pause(); }}
  }});
  audio.addEventListener('play', () => {{
    btn.classList.remove('idle'); btn.classList.add('speaking');
    stateEl.textContent = 'Speaking…'; icon.innerHTML = PAUSE;
    btn.setAttribute('aria-label', 'Pause the explanation');
    requestAnimationFrame(tick);
  }});
  function stop(label) {{
    btn.classList.remove('speaking'); btn.classList.add('idle');
    stateEl.textContent = label; icon.innerHTML = PLAY;
    btn.setAttribute('aria-label', 'Play the explanation aloud');
  }}
  audio.addEventListener('pause', () => stop('Paused · tap to continue'));
  audio.addEventListener('ended', () => stop('Tap the orb to listen again'));
</script>
"""


def orb_html(mp3: bytes, caption: str) -> str:
    """The orb's HTML with the voice embedded as a data URI."""
    return ORB_TEMPLATE.format(audio_b64=base64.b64encode(mp3).decode("ascii"), caption=html.escape(caption))


def render_voice_orb(mp3: bytes, caption: str = "ClaimKavach reads the explanation aloud") -> None:
    """Show the speaking orb in Streamlit."""
    st.iframe(orb_html(mp3, caption), height=165, alt="Voice orb: plays the explanation aloud")
