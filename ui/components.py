"""Reusable Streamlit UI building blocks shared across pages/*.py.

Keeps visual presentation (score gauges, metric cards, verdict badges)
separate from the calculation logic in core/ and the page-level layout in
pages/.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

_VERDICT_STYLE = {
    "possible": ("success", "✅ Possible"),
    "borderline": ("warning", "⚠️ Borderline"),
    "too_expensive": ("error", "❌ Too expensive"),
}


def render_score_gauge(score: float) -> None:
    """0-100 Investment Score gauge."""
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=score,
            gauge={
                "axis": {"range": [0, 100]},
                "bar": {"color": "#1B4F72"},
                "steps": [
                    {"range": [0, 40], "color": "#F5B7B1"},
                    {"range": [40, 70], "color": "#F9E79F"},
                    {"range": [70, 100], "color": "#A9DFBF"},
                ],
            },
        )
    )
    fig.update_layout(height=250, margin=dict(l=20, r=20, t=20, b=20))
    st.plotly_chart(fig, use_container_width=True)


def render_score_breakdown(breakdown: dict[str, float]) -> None:
    """Transparent bar chart of the weighted score components."""
    fig = go.Figure(
        go.Bar(
            x=list(breakdown.values()),
            y=list(breakdown.keys()),
            orientation="h",
            marker_color="#1B4F72",
            text=[f"{v:.0f}" for v in breakdown.values()],
            textposition="outside",
        )
    )
    fig.update_layout(
        xaxis=dict(range=[0, 100], title="Score"),
        height=250,
        margin=dict(l=10, r=10, t=10, b=10),
    )
    st.plotly_chart(fig, use_container_width=True)


def render_verdict_badge(verdict: str) -> None:
    """Colored badge for "possible" / "borderline" / "too_expensive"."""
    style, label = _VERDICT_STYLE.get(verdict, ("info", verdict))
    getattr(st, style)(label)


def render_metric_row(metrics: dict[str, str], num_columns: int | None = None) -> None:
    """Row of st.metric() cards, e.g. cash flow, break-even rent, equity.

    num_columns lets a shorter row (e.g. 3 items) still split into the same
    column width as a fuller row above it (e.g. 4) instead of stretching
    into wider columns that visually misalign between rows — pass the
    other row's column count and any extra columns are just left empty."""
    columns = st.columns(num_columns or len(metrics))
    for column, (label, value) in zip(columns, metrics.items()):
        column.metric(label, value)


def render_explanation_block(text: str) -> None:
    """Single plain-language LLM explanation block, styled consistently."""
    st.info(text)
