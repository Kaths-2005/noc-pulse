import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import config
from analysis.incidents import down_matrix
from dashboard import common as c

c.setup("Heatmap")
r = c.load()
ds, fmt = r.ds, c.tz_fmt()
st.subheader("48-hour cell status")

cells = ds.cells
f1, f2 = st.columns(2)
vendors = f1.multiselect("Vendor", sorted(cells.vendor.unique()))
only_issues = f2.checkbox("Only cells that had an outage or sleeping suspicion", value=False)

down = down_matrix(ds)
raw_down = ds.present & (ds.avail <= config.DOWN_AVAIL_SEC_MAX)
ts = ds.t0 + np.arange(ds.n_int) * config.INTERVAL_SEC
z = np.zeros(ds.present.shape)                       # 0 grey = missing
z[ds.present] = 1                                    # 1 green = available
z[raw_down] = 2                                      # 2 red = down
for i, dec in enumerate(cells.decommissioned_ts.to_numpy()):
    if dec == dec:
        z[i, (ts >= dec) & ~ds.present[i]] = 3       # 3 = decommissioned (no more data expected)
mask = np.ones(ds.n_cells, bool)
if vendors:
    mask &= cells.vendor.isin(vendors).to_numpy()
if only_issues:
    bad = {x["cell_id"] for x in r.cell_incidents} | {x["cell_id"] for x in r.sleeping}
    mask &= cells.cell_id.isin(bad).to_numpy()
idx = np.where(mask)[0]
labels = cells.cell_id.to_numpy()[idx]
xs = [fmt(t) for t in ts]
colors = [[0, "#4B5563"], [.25, "#4B5563"], [.25, "#1FB37A"], [.5, "#1FB37A"],
          [.5, c.RED], [.75, c.RED], [.75, "#7C5CFF"], [1, "#7C5CFF"]]
fig = go.Figure(go.Heatmap(z=z[idx], x=xs, y=labels, colorscale=colors, zmin=0, zmax=3, showscale=False,
                           hovertemplate="%{y}<br>%{x}<br>state=%{z} (0 missing, 1 up, 2 down, 3 decommissioned)<extra></extra>"))
fig.update_yaxes(autorange="reversed", type="category", tickfont=dict(size=7), showgrid=False)
fig.update_layout(title=f"{len(idx)} cells x {ds.n_int} intervals")
st.plotly_chart(c.style_fig(fig, 900 if len(idx) > 100 else max(300, 14 * len(idx) + 120)), width='stretch')
st.markdown(f'{c.pill("available", "#1FB37A")} {c.pill("down", c.RED)} {c.pill("missing data", "#9CA3AF")} '
            f'{c.pill("decommissioned", "#7C5CFF")}', unsafe_allow_html=True)

# ---- cell history
st.subheader("Cell history")
default = (r.sleeping[0]["cell_id"] if r.sleeping else cells.cell_id[0])
cell = st.selectbox("Cell", cells.cell_id.tolist(), index=int(cells.index[cells.cell_id == default][0]))
i = int(cells.index[cells.cell_id == cell][0])
info = cells.iloc[i]
hs = next(h for h in r.health if h["cell_id"] == cell)
st.caption(f"Site {info.site_id} | cluster {info.cluster} | {info.vendor} | {info.band_mhz} MHz | status {info.status} | "
           f"health {hs['score'] if hs['score'] is not None else 'n/a'}")
fig = make_subplots(rows=4, cols=1, shared_xaxes=True, vertical_spacing=.04,
                    subplot_titles=("Traffic (MB / 5 min)", "PRB utilisation (%)", "RRC connections", "Availability (s)"))
fig.add_trace(go.Scatter(x=xs, y=r.traffic_matrix[i] / 1e6, line=dict(color=c.TEAL, width=1.3)), 1, 1)
fig.add_trace(go.Scatter(x=xs, y=r.prb_pct[i], line=dict(color=c.BLUE, width=1.3)), 2, 1)
fig.add_trace(go.Scatter(x=xs, y=ds.rrc[i], line=dict(color=c.AMBER, width=1.3)), 3, 1)
fig.add_trace(go.Scatter(x=xs, y=ds.avail[i], line=dict(color=c.RED, width=1.3), mode="lines+markers", marker=dict(size=3)), 4, 1)
fig.update_layout(showlegend=False)
st.plotly_chart(c.style_fig(fig, 640), width='stretch')
