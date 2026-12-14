import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import plotly.graph_objects as go
import streamlit as st

import config
from analysis.timeutil import fmt_duration
from dashboard import common as c
from intelligence.alert_explanation import explain_sleeping

c.setup("Sleeping cells")
r = c.load()
fmt = c.tz_fmt()
st.subheader("Sleeping-cell investigation")
st.caption("A cell is suspected when it reports full availability, carries zero traffic, and carried clearly more "
           "traffic at the same time of day yesterday. Naturally quiet hours and decommissioned cells are excluded. "
           "These are suspicions, not confirmed hardware failures.")
if not r.sleeping:
    st.success("No sleeping-cell suspects in this data.")
    st.stop()

c.kpi_row([("Suspects", len(r.sleeping), "", "warn"),
           ("High confidence", sum(s["confidence"] == "high" for s in r.sleeping), f"score >= {config.SLEEP_HIGH_CONFIDENCE}", "bad"),
           ("Still silent at end", sum(s["ongoing"] for s in r.sleeping), "", "bad"),
           ("Total silent time", fmt_duration(sum(s["suspicious_intervals"] for s in r.sleeping) * 5), "", "info")])
st.write("")
day = r.ds.intervals_per_day
for s in r.sleeping:
    col = {"high": c.RED, "medium": c.AMBER, "low": c.BLUE}[s["confidence"]]
    head = (f"{s['cell_id']}  |  suspicion {s['score']}  |  zero traffic {fmt_duration(s['suspicious_intervals'] * 5)}  |  "
            f"yesterday {s['traffic_yesterday_bytes'] / 1e9:.2f} GB  |  today {s['traffic_today_bytes'] / 1e9:.2f} GB  |  "
            f"availability {s['avail_pct']}%")
    with st.expander(head):
        st.markdown(f"{c.pill(s['confidence'].upper() + ' CONFIDENCE', col)}  site **{s['site_id']}**  |  "
                    f"{fmt(s['start_ts'])} to {fmt(s['end_ts'])}", unsafe_allow_html=True)
        al = explain_sleeping(s)
        st.write(al["explanation"])
        for e in al["evidence"]:
            st.markdown(f"- {e}")
        st.info("Suggested action: " + al["suggested_action"])
        parts = s["score_parts"]
        st.caption("Score breakdown: " + ", ".join(f"{k} {v:.1f}" for k, v in parts.items()))
        i = int(r.ds.cells.index[r.ds.cells.cell_id == s["cell_id"]][0])
        x = [fmt(r.ds.ts_of(day + k)) for k in range(day)]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=x, y=r.traffic_matrix[i, :day] / 1e6, name="Yesterday (day 1)", line=dict(color=c.MUTED, width=1.4)))
        fig.add_trace(go.Scatter(x=x, y=r.traffic_matrix[i, day:2 * day] / 1e6, name="Today (day 2)", line=dict(color=c.TEAL, width=1.6)))
        fig.add_vrect(x0=fmt(s["start_ts"]), x1=fmt(s["end_ts"]), fillcolor=c.AMBER, opacity=.2, line_width=0)
        fig.update_layout(title="Traffic (MB / 5 min) - day 1 shifted onto day 2's time axis")
        st.plotly_chart(c.style_fig(fig, 300), width='stretch', key=f"sl_{s['cell_id']}")
