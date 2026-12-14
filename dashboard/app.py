"""NOC PULSE - Overview + shift handover.   Run:  streamlit run dashboard/app.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from dashboard import common as c

c.setup("Overview")
r = c.load()
s = r.summary
fmt = c.tz_fmt()

st.caption(f"Period {fmt(r.ds.t0)} to {fmt(r.ds.ts_of(r.ds.n_int - 1))} ({st.session_state.get('tz', 'IST')})  |  "
           f"{s['total_cells']} cells  |  {r.pipeline_stats.get('unique_readings', 0):,} readings")

net = s["network_health_score"]
c.kpi_row([
    ("Total cells", s["total_cells"], f"{s['active_cells']} active / {s['decommissioned_cells']} decommissioned", "info"),
    ("Healthy cells", s["healthy_cells"], f"{s['attention_cells']} need attention / {s['critical_cells']} critical", "ok"),
    ("Down cells now", s["down_cells_now"], f"{s['cells_with_outage']} cells had an outage in the period",
     "bad" if s["down_cells_now"] else "ok"),
    ("Sleeping suspects", s["sleeping_suspects"], "suspicion only, not confirmed", "warn" if s["sleeping_suspects"] else "ok"),
])
st.write("")
c.kpi_row([
    ("Unplanned incidents", s["unplanned_incidents"], f"{s['planned_incidents']} planned (approved windows)",
     "bad" if s["unplanned_incidents"] else "ok"),
    ("Total traffic (GB)", f"{s['total_traffic_gb']:,.2f}", "downlink, all cells, 48 h", "info"),
    ("Avg PRB utilisation", f"{s['avg_prb_pct']:.2f}%", "vendor-normalised, empty values excluded", "info"),
    ("Network health", f"{net:.1f}" if net is not None else "n/a", "mean score of active cells",
     "ok" if net and net >= 80 else "warn"),
])

# ---- the "pulse": real network traffic with unplanned incident markers
st.write("")
per_step = np.nansum(r.traffic_matrix, axis=0) / 1e9
x = [fmt(r.ds.ts_of(i)) for i in range(r.ds.n_int)]
fig = go.Figure(go.Scatter(x=x, y=per_step, mode="lines", line=dict(color=c.TEAL, width=1.6), name="Network traffic (GB / 5 min)"))
for inc in r.incidents:
    if inc["status"] == "unplanned":
        fig.add_vrect(x0=fmt(inc["start_ts"]), x1=fmt(inc["end_ts"]), fillcolor=c.RED, opacity=.35, line_width=0)
fig.update_layout(title="Network pulse - traffic per 5 min (red bands = unplanned incidents)", showlegend=False)
st.plotly_chart(c.style_fig(fig, 250), width='stretch')

# ---- shift handover
h = r.handover
st.subheader("Shift handover")
a, b = st.columns(2)
with a:
    c.panel("What happened?", h["what_happened"])
    st.write("")
    c.panel("Which sites were affected?", h["sites_affected"])
    st.write("")
    c.panel("What remains unresolved?", h["unresolved"])
with b:
    c.panel("Which cells require investigation?", h["cells_to_investigate"])
    st.write("")
    c.panel("What should the next shift prioritise?", h["next_shift_priorities"])
    st.write("")
    c.activity_panel(6)

with st.expander(f"All alerts ({len(r.alerts)})"):
    for al in r.alerts[:60]:
        col = c.SEVERITY_COLOR[al["severity"]]
        st.markdown(f"{c.pill(al['severity'].upper(), col)} **{al['category']}** - {al['affected']}", unsafe_allow_html=True)
        st.caption(al["explanation"])
