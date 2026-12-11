
import math
import streamlit as st
import numpy as np
import plotly.graph_objects as go

from modules.calculations.link_budget import (
    calculate_parabolic_gain,
    calculate_half_power_beamwidth,
    calculate_pointing_loss,
    calculate_effective_eirp,
)

def render_antenna():

    st.header("📡 Antenna Analysis")

    st.write(
        "Configure a parabolic dish antenna and "
        "analyze its communication performance."
    )

    col1, col2 = st.columns(2)

    with col1:
        diameter = st.number_input(
            "Antenna Diameter (m)",
            min_value=0.01,
            value=1.0,
            step=0.1,
            key="antenna_diameter"
        )

        frequency = st.number_input(
            "Operating Frequency (GHz)",
            min_value=0.001,
            value=2.2,
            step=0.1,
            key="antenna_frequency"
        )

        efficiency = st.slider(
            "Antenna Efficiency (%)",
            min_value=1,
            max_value=100,
            value=65,
            key="antenna_efficiency"
        )

    with col2:
        pointing_error = st.number_input(
            "Pointing Error (degrees)",
            min_value=0.0,
            max_value=180.0,
            value=0.5,
            step=0.1,
            key="antenna_pointing_error"
        )

        tx_power = st.number_input(
            "Transmitter Power (dBW)",
            value=20.0,
            step=1.0,
            key="antenna_tx_power"
        )

        tx_losses = st.number_input(
            "Transmitter Losses (dB)",
            min_value=0.0,
            value=1.0,
            step=0.1,
            key="antenna_tx_losses"
        )

    efficiency_fraction = efficiency / 100

    values = [
        diameter,
        frequency,
        efficiency_fraction,
        pointing_error,
        tx_power,
        tx_losses
    ]

    if not all(math.isfinite(v) for v in values):
        st.error("All antenna inputs must be finite.")
    else:
        st.success(
            "Antenna configuration validated successfully!"
        )

    
    # --------------------------------------
    # ANTENNA PERFORMANCE METRICS
    # --------------------------------------

    st.divider()
    st.subheader("Antenna Performance Metrics")

    try:
        if not all(math.isfinite(v) for v in values):
            raise ValueError("All antenna inputs must be finite.")

        frequency_hz = frequency * 1e9

        antenna_gain = calculate_parabolic_gain(
            diameter,
            frequency_hz,
            efficiency_fraction
        )

        beamwidth = calculate_half_power_beamwidth(
            diameter,
            frequency_hz
        )

        pointing_loss = calculate_pointing_loss(
            pointing_error,
            beamwidth
        )

        effective_eirp = calculate_effective_eirp(
            tx_power,
            antenna_gain,
            tx_losses,
            pointing_loss
        )

        gain_col, beamwidth_col = st.columns(2)
        pointing_col, eirp_col = st.columns(2)

        with gain_col:
            st.metric(
                "Antenna Gain",
                f"{antenna_gain:.2f} dBi"
            )

        with beamwidth_col:
            st.metric(
                "Half-Power Beamwidth",
                f"{beamwidth:.2f} degrees"
            )

        with pointing_col:
            st.metric(
                "Pointing Loss",
                f"{pointing_loss:.2f} dB"
            )

        with eirp_col:
            st.metric(
                "Effective EIRP",
                f"{effective_eirp:.2f} dBW"
            )

        st.caption(
            "Beamwidth and pointing loss are engineering "
            "approximations for a parabolic dish antenna. "
            "The pointing loss model is intended for "
            "small off-axis angles near boresight."
        )

    except (ValueError, OverflowError, ZeroDivisionError) as error:
        st.error(f"Antenna calculation error: {error}")


    # ==========================================
    # ANTENNA PERFORMANCE GRAPHS
    # ==========================================

    st.divider()
    st.header("📈 Antenna Performance Graphs")

    try:
        frequency_hz = frequency * 1e9

        diameters = np.linspace(
            diameter / 2,
            diameter * 3,
            100
        )

        # --------------------------------------
        # GRAPH 1 - ANTENNA GAIN VS DIAMETER
        # --------------------------------------

        gains = [
            calculate_parabolic_gain(
                float(d),
                frequency_hz,
                efficiency_fraction
            )
            for d in diameters
        ]

        gain_fig = go.Figure()

        gain_fig.add_trace(
            go.Scatter(
                x=diameters.tolist(),
                y=gains,
                mode="lines",
                name="Antenna Gain"
            )
        )

        gain_fig.add_trace(
            go.Scatter(
                x=[diameter],
                y=[calculate_parabolic_gain(
                    diameter,
                    frequency_hz,
                    efficiency_fraction
                )],
                mode="markers",
                marker=dict(size=12),
                name="Current Operating Point"
            )
        )

        gain_fig.update_layout(
            title="Antenna Gain vs. Dish Diameter",
            xaxis_title="Dish Diameter (m)",
            yaxis_title="Antenna Gain (dBi)",
            template="plotly_white"
        )

        st.plotly_chart(
            gain_fig,
            use_container_width=True
        )

        # --------------------------------------
        # GRAPH 2 - BEAMWIDTH VS DIAMETER
        # --------------------------------------

        beamwidths = [
            calculate_half_power_beamwidth(
                float(d),
                frequency_hz
            )
            for d in diameters
        ]

        current_beamwidth = calculate_half_power_beamwidth(
            diameter,
            frequency_hz
        )

        beamwidth_fig = go.Figure()

        beamwidth_fig.add_trace(
            go.Scatter(
                x=diameters.tolist(),
                y=beamwidths,
                mode="lines",
                name="Half-Power Beamwidth"
            )
        )

        beamwidth_fig.add_trace(
            go.Scatter(
                x=[diameter],
                y=[current_beamwidth],
                mode="markers",
                marker=dict(size=12),
                name="Current Operating Point"
            )
        )

        beamwidth_fig.update_layout(
            title="Beamwidth vs. Dish Diameter",
            xaxis_title="Dish Diameter (m)",
            yaxis_title="Half-Power Beamwidth (degrees)",
            template="plotly_white"
        )

        st.plotly_chart(
            beamwidth_fig,
            use_container_width=True
        )

        # --------------------------------------
        # GRAPH 3 - POINTING LOSS VS ERROR
        # --------------------------------------

        max_error = min(
            current_beamwidth / 2,
            180.0
        )

        pointing_errors = np.linspace(
            0,
            max_error,
            100
        )

        pointing_losses = [
            calculate_pointing_loss(
                float(error),
                current_beamwidth
            )
            for error in pointing_errors
        ]

        pointing_fig = go.Figure()

        pointing_fig.add_trace(
            go.Scatter(
                x=pointing_errors.tolist(),
                y=pointing_losses,
                mode="lines",
                name="Pointing Loss"
            )
        )

        if pointing_error <= max_error:
            pointing_fig.add_trace(
                go.Scatter(
                    x=[pointing_error],
                    y=[calculate_pointing_loss(
                        pointing_error,
                        current_beamwidth
                    )],
                    mode="markers",
                    marker=dict(size=12),
                    name="Current Operating Point"
                )
            )
        else:
            st.warning(
                "The selected pointing error is outside "
                "the near-boresight graph range."
            )

        pointing_fig.add_hline(
            y=3,
            line_dash="dash",
            line_color="red",
            annotation_text="3 dB Loss"
        )

        pointing_fig.update_layout(
            title="Pointing Loss vs. Pointing Error",
            xaxis_title="Pointing Error (degrees)",
            yaxis_title="Pointing Loss (dB)",
            template="plotly_white"
        )

        st.plotly_chart(
            pointing_fig,
            use_container_width=True
        )

        st.caption(
            "Pointing loss is modeled near boresight. "
            "The graph is limited to half the full "
            "half-power beamwidth. Sidelobes and "
            "wide-angle radiation patterns are not modeled."
        )

    except (ValueError, OverflowError, ZeroDivisionError) as error:
        st.error(f"Antenna graph error: {error}")
