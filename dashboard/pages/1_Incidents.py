import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import plotly.express as px
import streamlit as st

from analysis.timeutil import fmt_duration
from dashboard import common as c

c.setup("Incidents")
r = c.load()
fmt = c.tz_fmt()
st.subheader("Incident monitoring")

rows = [{"Site": i["site_id"], "Affected cells": ", ".join(i["cells"]), "Cells": i["n_cells"],
         "Start": fmt(i["start_ts"]), "End": fmt(i["end_ts"]), "Duration": fmt_duration(i["duration_min"]),
         "Minutes": i["duration_min"], "Status": i["status"].capitalize(), "Ticket": i["ticket"] or "",
         "Severity": i["severity"], "Type": i["type"], "_s": i["start_ts"], "_e": i["end_ts"]} for i in r.incidents]
df = pd.DataFrame(rows)
if df.empty:
    st.success("No incidents detected.")
    st.stop()

f1, f2, f3, f4 = st.columns(4)
sites = f1.multiselect("Site", sorted(df.Site.unique()))
cells = f2.multiselect("Cell", sorted({x for i in r.incidents for x in i["cells"]}))
kinds = f3.multiselect("Incident type", ["Unplanned", "Planned", "full-site", "partial-site"],
                       help="Planned/Unplanned = maintenance classification; full-site = all 3 cells affected")
lo, hi = int(df._s.min()), int(df._e.max())
rng = f4.slider("Time range", lo, hi, (lo, hi), step=300, format=" ", label_visibility="visible")
f4.caption(f"{fmt(rng[0])}  to  {fmt(rng[1])}")

m = (df._s >= rng[0]) & (df._e <= rng[1])
if sites: m &= df.Site.isin(sites)
if cells: m &= df["Affected cells"].apply(lambda t: any(x in t.split(", ") for x in cells))
for k in kinds:
    m &= (df.Status == k) if k in ("Planned", "Unplanned") else (df.Type == k)
view = df[m]
c.kpi_row([("Shown", len(view), f"of {len(df)} incidents", "info"),
           ("Unplanned", int((view.Status == "Unplanned").sum()), "", "bad"),
           ("Planned", int((view.Status == "Planned").sum()), "inside approved windows", "neutral"),
           ("Total downtime", fmt_duration(int(view.Minutes.sum())), "sum of site incident durations", "warn")])
st.write("")
st.dataframe(view[["Site", "Affected cells", "Cells", "Start", "End", "Duration", "Status", "Ticket", "Severity", "Type"]],
             width='stretch', hide_index=True, height=360)

if not view.empty:
    g = view.copy()
    g["Start_dt"], g["End_dt"] = g.Start, g.End
    fig = px.timeline(g, x_start=pd.to_datetime(g.Start), x_end=pd.to_datetime(g.End), y="Site", color="Status",
                      color_discrete_map={"Unplanned": c.RED, "Planned": c.BLUE}, hover_data=["Affected cells", "Duration"])
    fig.update_yaxes(autorange="reversed")
    fig.update_layout(title="Incident timeline")
    st.plotly_chart(c.style_fig(fig, max(260, 28 * len(g) + 120)), width='stretch')

    st.markdown("##### Explain an incident")
    pick = st.selectbox("Incident", [f"{x.Site} | {x.Start} | {x.Status}" for x in view.itertuples()])
    site, start = pick.split(" | ")[0], pick.split(" | ")[1]
    hit = next(i for i in r.incidents if i["site_id"] == site and fmt(i["start_ts"]) == start)
    al = next((a for a in r.alerts if a["affected"] == site and a["detected_ts"] >= hit["start_ts"]
               and a["category"] in ("Unplanned outage", "Planned maintenance outage")), None)
    if al:
        st.markdown(f"{c.pill(al['severity'].upper(), c.SEVERITY_COLOR[al['severity']])} **{al['category']}**", unsafe_allow_html=True)
        st.write(al["explanation"])
        for e in al["evidence"]:
            st.markdown(f"- {e}")
        st.info("Suggested action: " + al["suggested_action"])
