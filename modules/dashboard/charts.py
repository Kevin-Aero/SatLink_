"""Shared Plotly chart configuration."""

import plotly.graph_objects as go


def line_chart(x, y, title, x_label, y_label):
    figure = go.Figure(go.Scatter(x=list(x), y=list(y), mode="lines", name=y_label))
    figure.update_layout(
        title=title,
        xaxis_title=x_label,
        yaxis_title=y_label,
        template="plotly_white",
        hovermode="x unified",
    )
    return figure
