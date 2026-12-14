"""Shared look & feel + helpers for every dashboard page.

Pages contain NO business logic: they read the Results object from api.routes.get_results().
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import plotly.graph_objects as go
import streamlit as st

import config
from analysis.timeutil import ist_str, utc_str
from api.routes import get_results
from logging_config.logger import read_recent_activity

NAVY, PANEL, EDGE = "#0A1428", "#101C36", "#1E3358"
BLUE, TEAL, AMBER, RED = "#4C8DFF", "#19C3A6", "#F5A524", "#F0455A"
TEXT, MUTED = "#D7E2F5", "#7F93B5"
TONE = {"ok": TEAL, "warn": AMBER, "bad": RED, "info": BLUE, "neutral": MUTED}
SEVERITY_COLOR = {"critical": RED, "major": AMBER, "minor": BLUE, "info": MUTED}

CSS = f"""
<style>
.block-container {{padding-top: 1.2rem; max-width: 1500px;}}
header[data-testid="stHeader"] {{background: transparent;}}
h1,h2,h3 {{letter-spacing:.02em;}}
.np-brand {{display:flex; align-items:center; gap:14px; margin-bottom:6px;}}
.np-word {{font-family: ui-monospace, 'SF Mono', Menlo, Consolas, monospace; font-weight:700;
          font-size:1.55rem; letter-spacing:.18em; color:{TEXT};}}
.np-word b {{color:{TEAL};}}
.np-tag {{color:{MUTED}; font-size:.8rem; letter-spacing:.28em; text-transform:uppercase;}}
.np-chip {{margin-left:auto; border:1px solid {EDGE}; border-radius:4px; padding:3px 10px; color:{MUTED};
          font-family: ui-monospace, Menlo, Consolas, monospace; font-size:.78rem;}}
.np-chip span {{color:{BLUE};}}
.kpi {{background:{PANEL}; border:1px solid {EDGE}; border-top:3px solid var(--c); border-radius:4px;
      padding:12px 14px 10px; height:100%;}}
.kpi .l {{color:{MUTED}; font-size:.72rem; letter-spacing:.14em; text-transform:uppercase;}}
.kpi .v {{font-family: ui-monospace, 'SF Mono', Menlo, Consolas, monospace; font-size:1.9rem;
         font-weight:600; color:{TEXT}; line-height:1.25;}}
.kpi .s {{color:{MUTED}; font-size:.78rem;}}
.panel {{background:{PANEL}; border:1px solid {EDGE}; border-radius:4px; padding:12px 16px;}}
.panel h4 {{margin:0 0 6px; font-size:.78rem; letter-spacing:.16em; text-transform:uppercase; color:{BLUE};}}
.panel ul {{margin:0; padding-left:1.1rem;}} .panel li {{margin:2px 0; font-size:.9rem;}}
.pill {{display:inline-block; padding:1px 9px; border-radius:10px; font-size:.75rem; font-weight:600;
       border:1px solid var(--c); color:var(--c);}}
.logline {{font-family: ui-monospace, Menlo, Consolas, monospace; font-size:.74rem; color:{MUTED};
          white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}}
.logline.warn {{color:{AMBER};}} .logline.err {{color:{RED};}}
section[data-testid="stSidebar"] {{border-right:1px solid {EDGE};}}
</style>
"""

LOGO = f"""
<svg width="46" height="26" viewBox="0 0 46 26" xmlns="http://www.w3.org/2000/svg">
<polyline points="0,13 10,13 14,3 20,23 25,8 29,13 46,13" fill="none" stroke="{TEAL}" stroke-width="2.2"
 stroke-linejoin="round" stroke-linecap="round"/></svg>"""


def setup(title):
    st.set_page_config(page_title=f"NOC PULSE - {title}", page_icon="📡", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(
        f'<div class="np-brand">{LOGO}<div><div class="np-word">NOC <b>PULSE</b></div>'
        f'<div class="np-tag">Observe. Detect. Respond.</div></div>'
        f'<div class="np-chip">HANDOVER <span>{config.HANDOVER_REF}</span></div></div>',
        unsafe_allow_html=True)
    with st.sidebar:
        st.radio("Time zone", ["IST", "UTC"], key="tz", horizontal=True)
        st.caption("All timestamps below use the selected zone. Data is stored in UTC.")


def load():
    """Results object, or a friendly stop if nothing has been ingested yet."""
    if not config.DB_PATH.exists():
        st.error("No processed data yet. Run `python main.py ingest` first.")
        st.stop()
    return get_results()


def tz_fmt():
    return ist_str if st.session_state.get("tz", "IST") == "IST" else utc_str


def kpi(label, value, sub="", tone="info"):
    return (f'<div class="kpi" style="--c:{TONE[tone]}"><div class="l">{label}</div>'
            f'<div class="v">{value}</div><div class="s">{sub}&nbsp;</div></div>')


def kpi_row(cards):
    cols = st.columns(len(cards))
    for c, card in zip(cols, cards):
        c.markdown(kpi(*card), unsafe_allow_html=True)


def panel(title, items):
    lis = "".join(f"<li>{i}</li>" for i in items)
    st.markdown(f'<div class="panel"><h4>{title}</h4><ul>{lis}</ul></div>', unsafe_allow_html=True)


def pill(text, color):
    return f'<span class="pill" style="--c:{color}">{text}</span>'


def style_fig(fig, height=360):
    fig.update_layout(height=height, paper_bgcolor=NAVY, plot_bgcolor=PANEL, font=dict(color=TEXT, size=12),
                      margin=dict(l=10, r=10, t=36, b=10), legend=dict(orientation="h", y=1.12),
                      xaxis=dict(gridcolor=EDGE, zerolinecolor=EDGE), yaxis=dict(gridcolor=EDGE, zerolinecolor=EDGE))
    return fig


def score_color(score):
    if score is None:
        return MUTED
    return TEAL if score >= config.HEALTH_HEALTHY_MIN else AMBER if score >= config.HEALTH_ATTENTION_MIN else RED


def activity_panel(n=8):
    """Most recent processing / detection events, drawn as ONE html block."""
    lines = read_recent_activity(n)
    body = "".join(
        f'<div class="logline {"err" if "| ERROR" in l else "warn" if "| WARNING" in l else ""}">'
        f'{l.replace("<", "&lt;")}</div>' for l in reversed(lines)) or '<div class="logline">No log entries yet.</div>'
    st.markdown(f'<div class="panel"><h4>System activity</h4>{body}</div>', unsafe_allow_html=True)
