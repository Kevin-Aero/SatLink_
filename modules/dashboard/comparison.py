"""Compare two independently configured links."""

import plotly.graph_objects as go
import streamlit as st

from modules.calculations.link_budget import calculate_received_power
from modules.dashboard.mission import RadioLink


def read_link(label: str, default: RadioLink) -> RadioLink:
    st.subheader(f"Mission {label}")
    key = label.lower()
    return RadioLink(
        altitude=st.number_input(
            f"Altitude {label} (km)",
            100.0,
            value=default.altitude,
            key=f"{key}_altitude",
        ),
        slant_range=st.number_input(
            f"Slant Range {label} (km)",
            0.0,
            value=default.slant_range,
            key=f"{key}_range",
        ),
        frequency=st.number_input(
            f"Frequency {label} (GHz)",
            0.0,
            value=default.frequency,
            key=f"{key}_frequency",
        ),
        tx_power=st.number_input(
            f"Tx Power {label} (dBW)", value=default.tx_power, key=f"{key}_power"
        ),
        tx_gain=st.number_input(
            f"Tx Gain {label} (dBi)", value=default.tx_gain, key=f"{key}_tx_gain"
        ),
        rx_gain=st.number_input(
            f"Rx Gain {label} (dBi)", value=default.rx_gain, key=f"{key}_rx_gain"
        ),
        losses=st.number_input(
            f"System Losses {label} (dB)",
            0.0,
            value=default.losses,
            key=f"{key}_losses",
        ),
    )


def render_comparison():
    st.header("Mission A vs. Mission B Comparison")
    left, right = st.columns(2)
    with left:
        first = read_link("A", RadioLink())
    with right:
        second = read_link(
            "B",
            RadioLink(
                altitude=800.0,
                slant_range=1000.0,
                frequency=5.0,
                tx_power=25.0,
                tx_gain=20.0,
                rx_gain=35.0,
                losses=3.0,
            ),
        )

    names = ["Mission A", "Mission B"]
    results = []
    for name, link in zip(names, (first, second)):
        errors = link.errors()
        if errors:
            for error in errors:
                st.error(f"{name}: {error}")
            continue
        try:
            results.append(calculate_received_power(**link.budget_inputs()))
        except (ValueError, OverflowError) as error:
            st.error(f"{name}: {error}")
    if len(results) != len(names):
        return

    st.divider()
    st.subheader("Mission Comparison Results")
    for column, name, result in zip(st.columns(2), names, results):
        column.markdown(f"### {name}")
        column.metric("FSPL", f"{result['fspl_db']:.2f} dB")
        column.metric("EIRP", f"{result['eirp_dbw']:.2f} dBW")
        column.metric("Received Power", f"{result['received_power_dbm']:.2f} dBm")

    for title, key, unit in [
        ("Received Power Comparison", "received_power_dbm", "Received Power (dBm)"),
        ("Free Space Path Loss Comparison", "fspl_db", "FSPL (dB)"),
    ]:
        values = [result[key] for result in results]
        figure = go.Figure(go.Bar(x=names, y=values, text=[f"{v:.2f}" for v in values]))
        figure.update_layout(title=title, yaxis_title=unit, template="plotly_white")
        st.plotly_chart(figure, width="stretch", key=key)
