"""Rent History & Forecast for the current listing.

Combines Berlin's real Mietspiegel rent history (phase2/rent_history) with
this specific listing's current rent estimate (the same estimate Step 3
uses via scraping/rent_comps.py), then extrapolates forward with Holt's
linear trend method — reused as-is from phase2/rate_forecast, already used
for the mortgage rate forecast (pages/4_Interest_Rate_Forecast.py). See
phase2/rent_history/historical.py for why this only covers Berlin so far.
"""

from __future__ import annotations

from datetime import date

import plotly.graph_objects as go
import streamlit as st

from config.settings import AVG_RENT_PER_SQM_BY_BUNDESLAND
from phase2.rate_forecast.forecasting import fit_holt, forecast
from phase2.rent_history.historical import ROOM_COUNT_SQM_RANGE, get_berlin_history
from phase2.rent_model.model import train as train_rent_model
from phase2.rent_model.region_clustering import cluster_regions
from scraping.rent_comps import estimate_rent
from utils.formatting import format_currency
from utils.session_state import get_object_check

_ROOM_COLORS = {"1 room": "#2a78d6", "2 rooms": "#3fa66e", "3 rooms": "#c0562e"}

st.set_page_config(page_title="Rent History — DealWise", page_icon="🏠", layout="wide")
st.title("4 — Rent History & Forecast")
st.caption("How rent for this specific listing has developed, and a statistical trend extrapolation forward.")

object_check = get_object_check()
if object_check is None:
    st.warning("Complete Step 2 — Object Check first.")
    st.page_link("pages/2_Object_Check.py", label="← Go to Object Check")
    st.stop()

listing = object_check.listing

with st.spinner("Estimating current rent for this listing..."):
    current_rent, current_source = estimate_rent(listing)

st.metric("Estimated rent for this listing today", f"{format_currency(current_rent or 0)}/month")
st.caption(f"Based on {current_source}.")

with st.expander("Model diagnostics — how the underlying rent model was trained (technical)"):
    st.caption(
        "Hedonic rent-per-sqm regression, trained on real scraped Kleinanzeigen comps — one of the "
        "fallback tiers behind the estimate above (see scraping/rent_comps.py's tier order)."
    )
    st.warning(
        "R² here is modest (real, noisy scraped data — 290 rows, only Berlin has district-level "
        "location detail, everything else is one postal code per city). Shown as-is, not inflated — "
        "see phase2/rent_model/model.py for exactly what went into it."
    )
    with st.spinner("Training on real Kleinanzeigen rental comps..."):
        rent_model_result = train_rent_model()

    diag_col1, diag_col2, diag_col3 = st.columns(3)
    with diag_col1:
        st.metric("Linear Regression R²", f"{rent_model_result.linear_eval.r2:.3f}")
        st.metric("Linear Regression MAE", f"{rent_model_result.linear_eval.mae:.2f} €/m²")
    with diag_col2:
        st.metric("Random Forest R²", f"{rent_model_result.forest_eval.r2:.3f}")
        st.metric("Random Forest MAE", f"{rent_model_result.forest_eval.mae:.2f} €/m²")
    with diag_col3:
        st.metric("Voting (Forest + XGBoost) R²", f"{rent_model_result.voting_eval.r2:.3f}")
        st.metric("Voting (Forest + XGBoost) MAE", f"{rent_model_result.voting_eval.mae:.2f} €/m²")
    st.caption(
        f"Trained on {rent_model_result.linear_eval.n_train} rows, tested on {rent_model_result.linear_eval.n_test} "
        f"held-out rows (80/20 split). {rent_model_result.n_removed_as_outliers} rows removed as IQR "
        f"outliers on price/m² before fitting. **{rent_model_result.best_eval.model_name}** currently has the "
        "best test-set R² and is the one actually used for predictions (see best_eval)."
    )

    diag_fig = go.Figure()
    diag_fig.add_trace(go.Scatter(
        x=rent_model_result.test_actual, y=rent_model_result.test_predicted_linear, mode="markers",
        marker=dict(color="#2a78d6", size=8), name="Test properties",
    ))
    diag_min = min(rent_model_result.test_actual.min(), rent_model_result.test_predicted_linear.min())
    diag_max = max(rent_model_result.test_actual.max(), rent_model_result.test_predicted_linear.max())
    diag_fig.add_trace(go.Scatter(
        x=[diag_min, diag_max], y=[diag_min, diag_max], mode="lines",
        line=dict(color="#8a8985", dash="dash"), name="Perfect prediction",
    ))
    diag_fig.update_layout(
        xaxis_title="Actual rent (€/m²)", yaxis_title="Predicted rent (€/m²)", height=400,
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    st.plotly_chart(diag_fig, use_container_width=True)

    st.caption("Linear model coefficients — how much each feature moves the predicted €/m² rate, holding the others fixed.")
    st.table(
        [{"Feature": name, "Coefficient": f"{coef:+.3f}"} for name, coef in rent_model_result.coefficients.items()]
    )

    st.caption(
        "Random Forest feature importance — shown as the interpretable member of the Voting "
        "ensemble (XGBoost's own importances tell the same story; Random Forest's are easier to "
        "read). Location and size dominate; balcony/kitchen barely register — the model currently "
        "has very little information about the unit itself, only where it is and how big."
    )
    _importances = sorted(
        zip(rent_model_result.coefficients.keys(), rent_model_result.forest_model.feature_importances_),
        key=lambda x: -x[1],
    )
    st.table([{"Feature": name, "Importance": f"{imp:.1%}"} for name, imp in _importances])

with st.expander("Regional rent clusters — unsupervised learning (technical)"):
    st.caption(
        "K-means groups the collected postal codes by rent characteristics alone (price/m², typical "
        "unit size, age-mix, balcony rate) — not by geography or Bundesland. This is descriptive "
        "(which regions behave alike), not predictive — it doesn't feed the rent estimate above."
    )
    with st.spinner("Clustering collected regions..."):
        cluster_result = cluster_regions()
    if cluster_result.silhouette < 0.25:
        st.warning(
            f"Silhouette score is only {cluster_result.silhouette:.2f} — the {cluster_result.k} clusters found "
            "are real but not sharply separated. German rent variation is dominated by Bundesland-level "
            "differences already captured elsewhere in this app; shown as-is, not inflated."
        )
    else:
        st.caption(f"{cluster_result.k} clusters, silhouette score {cluster_result.silhouette:.2f}.")
    st.table([
        {
            "Cluster": c.cluster_id,
            "Locations": c.n_locations,
            "Listings": c.n_listings,
            "Avg €/m²": f"{c.avg_price_per_sqm:.2f}",
            "Avg size (m²)": f"{c.avg_area_sqm:.0f}",
            "% Altbau": f"{c.pct_altbau:.0%}",
            "% Balcony": f"{c.pct_balcony:.0%}",
            "Top Bundesländer": ", ".join(c.top_bundeslaender),
        }
        for c in cluster_result.clusters
    ])

if (listing.bundesland or "").strip().lower() != "berlin":
    st.info(
        "A sourced, multi-decade rent history currently only exists for Berlin (the Senate's own "
        f"Mietspiegel) — no equivalent free series exists yet for {listing.bundesland or 'this Bundesland'}. "
        "Showing the current estimate above only."
    )
    st.stop()

if not listing.living_area_sqm:
    st.info("Living area is unknown for this listing, so the history below can't be scaled to €/month — showing only the current estimate above.")
    st.stop()

st.warning(
    "The bands below use Berlin's **Mietspiegelmiete** only for its *shape* — how fast rent has grown "
    "year to year — not its absolute level, which is a blended average across *all* existing tenancies "
    "(including old, Mietpreisbremse-capped contracts) and sits well below real asking rents today. "
    "Every band is rescaled so its 2026 point matches today's real average asking rent in Berlin "
    f"({AVG_RENT_PER_SQM_BY_BUNDESLAND['Berlin']:.2f} €/m²), then carries that same historical growth "
    "shape backward and forward from there."
)

history = get_berlin_history()
years = [p.year for p in history]
eur_per_sqm = [p.eur_per_sqm for p in history]
today_year = date.today().year

years_ahead = st.slider("Years to forecast", min_value=1, max_value=30, value=10)

fit = fit_holt(eur_per_sqm)
fc_values = forecast(fit, years_ahead)
future_years = [years[-1] + h for h in range(1, years_ahead + 1)]

# Rescale the Mietspiegel series so its last point matches today's real
# new-tenancy average (not the Mietspiegel's own, much lower, blended
# level) — only the relative growth shape is used, not the absolute
# level, which is the whole reason the bands looked unrealistically low.
today_market_rate = AVG_RENT_PER_SQM_BY_BUNDESLAND["Berlin"]
rescale = today_market_rate / eur_per_sqm[-1]
real_hist_eur_per_sqm = [v * rescale for v in eur_per_sqm]
real_fc_eur_per_sqm = [v * rescale for v in fc_values]
all_years = [*years, *future_years]
all_real_eur_per_sqm = [*real_hist_eur_per_sqm, *real_fc_eur_per_sqm]

fig = go.Figure()
for label, (min_sqm, max_sqm) in ROOM_COUNT_SQM_RANGE.items():
    color = _ROOM_COLORS[label]
    band_min = [v * min_sqm for v in all_real_eur_per_sqm]
    band_max = [v * max_sqm for v in all_real_eur_per_sqm]
    fig.add_trace(go.Scatter(
        x=[*all_years, *all_years[::-1]], y=[*band_max, *band_min[::-1]],
        fill="toself", fillcolor=color, opacity=0.14, line=dict(color=color, width=1),
        name=label, hoverinfo="skip",
    ))
    fig.add_trace(go.Scatter(
        x=years, y=[v * (min_sqm + max_sqm) / 2 for v in real_hist_eur_per_sqm], mode="lines",
        line=dict(color=color, width=1.5), showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=[years[-1], *future_years],
        y=[real_hist_eur_per_sqm[-1] * (min_sqm + max_sqm) / 2, *[v * (min_sqm + max_sqm) / 2 for v in real_fc_eur_per_sqm]],
        mode="lines", line=dict(color=color, width=1.5, dash="dash"), showlegend=False,
    ))
if current_rent:
    fig.add_trace(go.Scatter(
        x=[today_year], y=[current_rent],
        mode="markers", marker=dict(size=11, color="#d03b3b", symbol="star"),
        name="This listing, today (new-tenancy estimate)",
    ))
fig.update_layout(
    yaxis_title="€/month", xaxis_title="Year", height=480,
    legend=dict(orientation="h", yanchor="bottom", y=1.02),
)
st.plotly_chart(fig, use_container_width=True)
st.caption(
    "Solid = historical (Mietspiegel). Dashed = Holt forecast. Band width = the real 1-std living-area "
    f"range for that room count (Destatis Mikrozensus 2022), not a statistical confidence interval. "
    f"Fitted on {len(history)} Mietspiegel data points ({years[0]}-{years[-1]}, ~2 years apart) — see "
    "pages/4_Interest_Rate_Forecast.py for the same Holt's-method backtest on mortgage rates. With this few points "
    "and no macro inputs (interest rates, wages, construction supply), treat this as a trend "
    "extrapolation, not a prediction."
)
