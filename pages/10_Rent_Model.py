"""Phase 2 — Rent Regression Model.

Trains and evaluates the hedonic rent-per-sqm regression (phase2/rent_model)
on real Kleinanzeigen rental comps collected across 12 Bundesländer (5 of
them Berlin districts, to capture intra-city variation) — see
collect_training_data.py for how the dataset was built and model.py for
feature choices and the outlier-filtering method.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from phase2.rent_model.model import train

st.set_page_config(page_title="Rent Model — DealWise", page_icon="🏠", layout="wide")
st.title("Rent Regression Model")
st.caption("Hedonic rent-per-sqm regression, trained on real scraped comps — see the numbers, not just a prediction.")

st.warning(
    "R² here is modest (real, noisy scraped data — 290 rows, only Berlin has district-level "
    "location detail, everything else is one postal code per city). This is shown as-is, not "
    "inflated — see phase2/rent_model/model.py for exactly what went into it."
)

with st.spinner("Training on real Kleinanzeigen rental comps..."):
    result = train()

st.subheader("Model comparison")
col1, col2 = st.columns(2)
with col1:
    st.metric("Linear Regression R²", f"{result.linear_eval.r2:.3f}")
    st.metric("Linear Regression MAE", f"{result.linear_eval.mae:.2f} €/m²")
with col2:
    st.metric("Random Forest R²", f"{result.forest_eval.r2:.3f}")
    st.metric("Random Forest MAE", f"{result.forest_eval.mae:.2f} €/m²")

st.caption(
    f"Trained on {result.linear_eval.n_train} rows, tested on {result.linear_eval.n_test} held-out rows "
    f"(80/20 split). {result.n_removed_as_outliers} rows removed as IQR outliers on price/m² before fitting."
)

st.subheader("Predicted vs. actual (test set, Linear Regression)")
fig = go.Figure()
fig.add_trace(
    go.Scatter(
        x=result.test_actual, y=result.test_predicted_linear, mode="markers",
        marker=dict(color="#2a78d6", size=8), name="Test properties",
    )
)
diag_min = min(result.test_actual.min(), result.test_predicted_linear.min())
diag_max = max(result.test_actual.max(), result.test_predicted_linear.max())
fig.add_trace(
    go.Scatter(
        x=[diag_min, diag_max], y=[diag_min, diag_max], mode="lines",
        line=dict(color="#8a8985", dash="dash"), name="Perfect prediction",
    )
)
fig.update_layout(
    xaxis_title="Actual rent (€/m²)", yaxis_title="Predicted rent (€/m²)", height=450,
    legend=dict(orientation="h", yanchor="bottom", y=1.02),
)
st.plotly_chart(fig, use_container_width=True)

st.subheader("Linear model coefficients")
st.caption("How much each feature moves the predicted €/m² rate, holding the others fixed.")
st.table(
    [{"Feature": name, "Coefficient": f"{coef:+.3f}"} for name, coef in result.coefficients.items()]
)
