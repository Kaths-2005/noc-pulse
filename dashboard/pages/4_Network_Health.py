import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import plotly.express as px
import streamlit as st

import config
from dashboard import common as c

c.setup("Network health")
r = c.load()
s = r.summary
st.subheader("Network health")
df = pd.DataFrame([h for h in r.health if h["score"] is not None])
net = s["network_health_score"]
c.kpi_row([("Overall health", f"{net:.1f}", "mean of active cells", "ok" if net >= 80 else "warn"),
           ("Healthy", s["healthy_cells"], f"score >= {config.HEALTH_HEALTHY_MIN}", "ok"),
           ("Need attention", s["attention_cells"], f"{config.HEALTH_ATTENTION_MIN} to {config.HEALTH_HEALTHY_MIN}", "warn"),
           ("Critical", s["critical_cells"], f"score < {config.HEALTH_ATTENTION_MIN}", "bad")])
with st.expander("How is the score calculated?"):
    w = config.HEALTH_WEIGHTS
    st.markdown(f"Each active cell starts at 100 and earns points from five components (weights in `config.py`): "
                f"**availability** {w['availability']} (share of reported time up; missing readings ignored), "
                f"**outages** {w['outages']} (fewer repeated outages), **sleeping** {w['sleeping']} (lowered by the "
                f"sleeping-cell suspicion score), **traffic** {w['traffic']} (share of intervals that carried traffic "
                f"yesterday but are silent today), **prb** {w['prb']} (only congestion is penalised). "
                "A naturally quiet cell is never penalised for low traffic.")

a, b = st.columns(2)
fig = px.histogram(df, x="score", nbins=25, color_discrete_sequence=[c.BLUE])
fig.update_layout(title="Score distribution", bargap=.05)
a.plotly_chart(c.style_fig(fig, 300), width='stretch')
v = df.groupby("vendor").score.agg(["mean", "min", "count"]).reset_index()
fig = px.bar(v, x="vendor", y="mean", text=v["mean"].round(1), color_discrete_sequence=[c.TEAL])
fig.update_layout(title="Vendor comparison (mean score)", yaxis_range=[0, 100])
b.plotly_chart(c.style_fig(fig, 300), width='stretch')

cols = ["cell_id", "site_id", "vendor", "score", "status", "availability_pct", "incidents"]
a, b = st.columns(2)
a.markdown("##### Lowest scoring cells")
a.dataframe(df.sort_values("score").head(15)[cols], hide_index=True, width='stretch')
b.markdown("##### Highest scoring cells")
b.dataframe(df.sort_values("score", ascending=False).head(15)[cols], hide_index=True, width='stretch')

st.markdown("##### Site comparison (lowest 20 sites by mean score)")
site = df.groupby("site_id").score.agg(["mean", "min"]).reset_index().sort_values("mean").head(20)
fig = px.bar(site, x="site_id", y="mean", color="mean", color_continuous_scale=[c.RED, c.AMBER, c.TEAL], range_color=[0, 100])
fig.update_layout(coloraxis_showscale=False)
st.plotly_chart(c.style_fig(fig, 320), width='stretch')

st.markdown("##### Inspect a cell's score")
cell = st.selectbox("Cell", df.sort_values("score").cell_id.tolist())
row = next(h for h in r.health if h["cell_id"] == cell)
comp = pd.DataFrame({"component": list(row["components"]), "points": list(row["components"].values()),
                     "max": [config.HEALTH_WEIGHTS[k] for k in row["components"]]})
st.dataframe(comp, hide_index=True, width='stretch')
