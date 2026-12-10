"""Interactive RF analysis using the shared calculation engine."""

import math

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from modules.calculations.link_budget import (
    calculate_distance_sensitivity,
    calculate_fspl,
    calculate_received_power,
    evaluate_link_budget,
)
from modules.dashboard.charts import line_chart
from modules.dashboard.mission import Mission, RadioLink


def render_analysis(mission: Mission):
    st.header("📊 Link Budget Results")
    calculate = st.button("Calculate Link Budget")
    errors = mission.errors()
    if errors:
        st.session_state.pop("calculated_mission", None)
        for error in errors:
            st.error(error)
        return

    link = mission.link
    try:
        result = calculate_received_power(**link.budget_inputs())
    except (ValueError, OverflowError) as error:
        st.session_state.pop("calculated_mission", None)
        st.error(f"Calculation error: {error}")
        return

    if st.session_state.get("calculated_mission") != mission:
        st.session_state.pop("calculated_mission", None)
    if calculate:
        st.session_state.calculated_mission = mission
        st.success("Link budget calculated successfully!")

    show_results = st.session_state.get("calculated_mission") == mission
    for column, (label, key, unit) in zip(
        st.columns(3),
        [
            ("Free Space Path Loss (FSPL)", "fspl_db", "dB"),
            ("Received Power", "received_power_dbw", "dBW"),
            ("EIRP", "eirp_dbw", "dBW"),
        ],
    ):
        column.metric(label, f"{result[key]:.2f} {unit}" if show_results else "N/A")

    render_range_chart(link)
    render_waterfall(link, result)
    render_frequency_chart(link)
    render_performance(mission)


def render_range_chart(link: RadioLink):
    st.divider()
    title = "Received Power vs. Slant Range"
    st.header(title)
    maximum = st.number_input(
        "Maximum Slant Range (km)", 100.0, value=3000.0, step=100.0
    )
    if not math.isfinite(maximum * 1000) or maximum <= link.altitude:
        st.warning(
            "Maximum slant range must be finite and greater than satellite altitude."
        )
        return

    distances = np.linspace(link.altitude, maximum, 100)
    inputs = link.budget_inputs()
    try:
        powers = [
            calculate_received_power(**(inputs | {"slant_range_m": distance * 1000}))[
                "received_power_dbm"
            ]
            for distance in distances
        ]
    except (ValueError, OverflowError) as error:
        st.error(f"Range analysis error: {error}")
        return
    st.plotly_chart(
        line_chart(
            distances, powers, title, "Slant Range (km)", "Received Power (dBm)"
        ),
        width="stretch",
    )



def render_waterfall(link: RadioLink, result: dict[str, float]):

    st.divider()
    st.header("Link Budget Waterfall Chart")

    fspl = calculate_fspl(
        link.frequency * 1e9,
        link.slant_range * 1000
    )

    figure = go.Figure(
        go.Waterfall(
            measure=[
                "absolute",
                "relative",
                "relative",
                "relative",
                "relative",
                "relative",
                "relative",
                "total",
            ],
            x=[
                "Tx Power",
                "Tx Gain",
                "Tx Losses",
                "Pointing Loss",
                "Rx Gain",
                "FSPL",
                "Other Losses",
                "Received Power",
            ],
            y=[
                link.tx_power + 30,
                link.tx_gain,
                -link.tx_losses,
                -link.pointing_loss,
                link.rx_gain,
                -fspl,
                -link.losses,
                0
            ],
            textposition="outside",
            text=[
                f"{link.tx_power + 30:.2f}",
                f"{link.tx_gain:+.2f}",
                f"{-link.tx_losses:+.2f}",
                f"{-link.pointing_loss:+.2f}",
                f"{link.rx_gain:+.2f}",
                f"{-fspl:+.2f}",
                f"{-link.losses:+.2f}",
                f"{result['received_power_dbm']:.2f}",
            ],
        )
    )

    figure.update_layout(
        yaxis_title="Cumulative Power (dBm)",
        template="plotly_white"
    )

    st.plotly_chart(
        figure,
        width="stretch"
    )

    st.metric(
        "Final Received Power",
        f"{result['received_power_dbm']:.2f} dBm"
    )



def render_frequency_chart(link: RadioLink):
    st.divider()
    st.header("Frequency Sensitivity Analysis")
    low = st.number_input(
        "Minimum Frequency (GHz)", 0.001, 1000.0, 1.0, step=0.5, key="freq_min"
    )
    high = st.number_input(
        "Maximum Frequency (GHz)", 0.001, 1000.0, 10.0, step=0.5, key="freq_max"
    )
    if not (0 < low < high <= 1000):
        st.error("Maximum frequency must be greater than minimum frequency.")
        return

    frequencies = np.linspace(low, high, 100)
    distance = link.slant_range * 1000
    losses = [calculate_fspl(frequency * 1e9, distance) for frequency in frequencies]
    figure = line_chart(
        frequencies, losses, "FSPL vs. Frequency", "Frequency (GHz)", "FSPL (dB)"
    )
    if low <= link.frequency <= high:
        figure.add_scatter(
            x=[link.frequency],
            y=[calculate_fspl(link.frequency * 1e9, distance)],
            mode="markers",
            name="Current Operating Point",
        )
    else:
        st.info("The current operating frequency is outside the selected graph range.")
    st.plotly_chart(figure, width="stretch")


def render_performance(mission: Mission):
    st.divider()
    st.subheader("Receiver and Link Quality Settings")
    temperature, bandwidth, threshold = st.columns(3)
    system_temp = temperature.number_input(
        "System Noise Temperature (K)",
        1.0,
        value=290.0,
        step=10.0,
        key="system_noise_temperature",
    )
    bandwidth_mhz = bandwidth.number_input(
        "Receiver Noise Bandwidth (MHz)",
        0.001,
        value=1.0,
        step=0.1,
        key="receiver_noise_bandwidth",
    )
    required_eb_n0 = threshold.number_input(
        "Required Eb/N₀ (dB)", value=10.0, key="required_eb_n0"
    )

    inputs = mission.link.budget_inputs() | {
        "system_temp_k": system_temp,
        "bandwidth_hz": bandwidth_mhz * 1e6,
        "bit_rate_bps": mission.data_rate * 1e6,
        "required_eb_n0_db": required_eb_n0,
    }
    st.header("Communication Performance Metrics")
    try:
        result = evaluate_link_budget(**inputs)
    except (ValueError, OverflowError) as error:
        st.error(f"Communication performance error: {error}")
        return

    for column, (label, key, unit) in zip(
        [*st.columns(2), *st.columns(2)],
        [
            ("Thermal Noise Power", "noise_power_dbm", "dBm"),
            ("Carrier-to-Noise Density (C/N₀)", "c_n0_db_hz", "dB-Hz"),
            ("Energy per Bit to Noise Density (Eb/N₀)", "eb_n0_db", "dB"),
            ("Link Margin", "link_margin_db", "dB"),
        ],
    ):
        column.metric(label, f"{result[key]:.2f} {unit}")

    st.header("Link Status")
    margin = result["link_margin_db"]
    if result["is_link_closed"]:
        st.success(f"LINK AVAILABLE — Margin: {margin:.2f} dB")
    else:
        st.error(f"LINK BELOW THRESHOLD — Margin: {margin:.2f} dB")
    st.caption(
        "Theoretical link margin assumes the supplied gains, losses and receiver settings."
    )

    st.divider()
    title = "Link Margin vs. Slant Range"
    st.header(title)
    max_range = st.number_input(
        "Maximum Distance for Margin Analysis (km)",
        100.0,
        value=3000.0,
        step=100.0,
        key="margin_max_range",
    )
    if not math.isfinite(max_range * 1000) or max_range <= mission.link.slant_range:
        st.warning("Maximum distance must be finite and exceed current slant range.")
        return
    min_range = inputs.pop("slant_range_m")
    try:
        sensitivity = calculate_distance_sensitivity(
            **inputs,
            min_slant_range_m=min_range,
            max_slant_range_m=max_range * 1000,
            num_points=100,
        )
    except (ValueError, OverflowError) as error:
        st.error(f"Distance sensitivity error: {error}")
        return

    figure = line_chart(
        sensitivity["slant_ranges_km"],
        sensitivity["link_margins_db"],
        title,
        "Slant Range (km)",
        "Link Margin (dB)",
    )
    figure.add_hline(y=0, line_dash="dash", annotation_text="0 dB Threshold")
    st.plotly_chart(figure, width="stretch")
