import math

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from modules.calculations.link_budget import calculate_fspl, calculate_received_power
from modules.dashboard.comparison import render_comparison
from modules.dashboard.mission import read_mission, render_mission


st.set_page_config(page_title="SatLink", page_icon="🛰️", layout="wide")
st.title("🛰️ SatLink")
st.subheader("Satellite Communication Link Budget and Mission Analysis")

mission = read_mission()
mission_tab, analysis_tab, comparison_tab = st.tabs(
    [
        "🛰️ Mission Configuration",
        "📊 Link Budget Analysis",
        "⚖️ Mission Comparison",
    ]
)

with mission_tab:
    render_mission(mission)


with analysis_tab:
    mission_name, data_rate = mission.name, mission.data_rate
    link = mission.link
    altitude, slant_range, frequency = link.altitude, link.slant_range, link.frequency
    tx_power, tx_gain, rx_gain = link.tx_power, link.tx_gain, link.rx_gain
    system_losses = link.losses
    st.divider()

    st.header("📊 Link Budget Results")

    # Store results between Streamlit reruns
    if "link_results" not in st.session_state:
        st.session_state.link_results = None

    if "last_inputs" not in st.session_state:
        st.session_state.last_inputs = None

    current_inputs = (
        mission_name,
        altitude,
        slant_range,
        frequency,
        tx_power,
        tx_gain,
        rx_gain,
        system_losses,
        data_rate
    )

    # Clear outdated results when inputs change
    if st.session_state.last_inputs != current_inputs:
        st.session_state.link_results = None

    if st.button("Calculate Link Budget"):

        errors = mission.errors()

        if errors:
            st.session_state.link_results = None

            for error in errors:
                st.error(error)

        else:
            try:
                # Convert GHz to Hz
                frequency_hz = frequency * 1e9

                # Convert km to metres
                slant_range_m = slant_range * 1000

                # Convert dBW to Watts
                tx_power_watts = 10 ** (tx_power / 10)

                # Call Kevin's calculation engine
                results = calculate_received_power(
                    tx_power_watts=tx_power_watts,
                    tx_antenna_gain_dbi=tx_gain,
                    rx_antenna_gain_dbi=rx_gain,
                    frequency_hz=frequency_hz,
                    slant_range_m=slant_range_m,
                    additional_losses_db=system_losses
                )

                st.session_state.link_results = results
                st.session_state.last_inputs = current_inputs

                st.success(
                    "Link budget calculated successfully!"
                )

            except (ValueError, OverflowError) as error:
                st.session_state.link_results = None
                st.error(f"Calculation error: {error}")

    # Display results
    results = st.session_state.link_results

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric(
            "Free Space Path Loss (FSPL)",
            f"{results['fspl_db']:.2f} dB"
            if results is not None else "N/A"
        )

    with col2:
        st.metric(
            "Received Power",
            f"{results['received_power_dbw']:.2f} dBW"
            if results is not None else "N/A"
        )

    with col3:
        st.metric(
            "EIRP",
            f"{results['eirp_dbw']:.2f} dBW"
            if results is not None else "N/A"
        )

    if results is None:
        st.info(
            "Enter valid mission parameters and click "
            "Calculate Link Budget to view results."
        )


    # -----------------------------------
    # RECEIVED POWER VS SLANT RANGE GRAPH
    # -----------------------------------

    st.divider()

    st.header("📈 Received Power vs. Slant Range")

    st.write(
        "This graph shows how received signal power "
        "changes with satellite-to-ground distance."
    )

    max_range = st.number_input(
        "Maximum Slant Range (km)",
        min_value=100.0,
        value=3000.0,
        step=100.0
    )

    errors = mission.errors()

    if errors:
        st.warning(
            "Please correct the mission inputs "
            "before generating the graph."
        )

    elif max_range <= altitude:
        st.warning(
            "Maximum slant range must be greater "
            "than satellite altitude."
        )

    else:
        # Generate 100 slant range values
        distances = np.linspace(
            max(altitude, 1.0),
            max_range,
            100
        )

        received_powers = []

        # Calculate received power at each distance
        for distance in distances:

            result = calculate_received_power(
                tx_power_watts=10 ** (tx_power / 10),
                tx_antenna_gain_dbi=tx_gain,
                rx_antenna_gain_dbi=rx_gain,
                frequency_hz=frequency * 1e9,
                slant_range_m=distance * 1000,
                additional_losses_db=system_losses
            )

            received_powers.append(
                result["received_power_dbm"]
            )

        # Create Plotly line graph
        fig = go.Figure()

        fig.add_trace(
            go.Scatter(
                x=distances,
                y=received_powers,
                mode="lines",
                name="Received Power",
                line=dict(width=3)
            )
        )

        fig.update_layout(
            title="Received Power vs. Slant Range",
            xaxis_title="Slant Range (km)",
            yaxis_title="Received Power (dBm)",
            hovermode="x unified",
            template="plotly_white"
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

    # -----------------------------------
    # LINK BUDGET WATERFALL CHART
    # -----------------------------------

    st.divider()

    st.header("📊 Link Budget Waterfall Chart")

    st.write(
        "This chart shows how transmitter power, "
        "antenna gains, and propagation losses "
        "contribute to the final received power."
    )

    errors = mission.errors()

    if errors:
        st.warning(
            "Please enter valid mission parameters "
            "to generate the waterfall chart."
        )

    else:
        try:
            # Calculate using Kevin's backend
            result = calculate_received_power(
                tx_power_watts=10 ** (tx_power / 10),
                tx_antenna_gain_dbi=tx_gain,
                rx_antenna_gain_dbi=rx_gain,
                frequency_hz=frequency * 1e9,
                slant_range_m=slant_range * 1000,
                additional_losses_db=system_losses
            )

            # Convert transmitter power from dBW to dBm
            tx_power_dbm = tx_power + 30

            # Create Plotly waterfall
            waterfall = go.Figure(
                go.Waterfall(
                    name="Link Budget",
                    orientation="v",
                    measure=[
                        "absolute",
                        "relative",
                        "relative",
                        "relative",
                        "relative",
                        "total"
                    ],
                    x=[
                        "Tx Power",
                        "Tx Gain",
                        "Rx Gain",
                        "FSPL",
                        "Other Losses",
                        "Received Power"
                    ],
                    y=[
                        tx_power_dbm,
                        tx_gain,
                        rx_gain,
                        -result["fspl_db"],
                        -system_losses,
                        0
                    ],
                    connector={"line": {"color": "gray"}},
                    textposition="outside",
                    text=[
                        f"{tx_power_dbm:.2f}",
                        f"+{tx_gain:.2f}",
                        f"+{rx_gain:.2f}",
                        f"-{result['fspl_db']:.2f}",
                        f"-{system_losses:.2f}",
                        f"{result['received_power_dbm']:.2f}"
                    ]
                )
            )

            waterfall.update_layout(
                title="Satellite Communication Link Budget",
                xaxis_title="Link Budget Components",
                yaxis_title="Cumulative Power (dBm)",
                template="plotly_white",
                showlegend=False,
                height=550
            )

            st.plotly_chart(
                waterfall,
                use_container_width=True
            )

            # Verify waterfall result
            waterfall_total = (
                tx_power_dbm
                + tx_gain
                + rx_gain
                - result["fspl_db"]
                - system_losses
            )

            difference = abs(
                waterfall_total - result["received_power_dbm"]
            )

            if difference <= 0.02:
                st.success(
                    "Waterfall chart matches the "
                    "backend received power calculation."
                )
            else:
                st.warning(
                    "Waterfall total differs from "
                    "the backend calculation."
                )

            st.metric(
                "Final Received Power",
                f"{result['received_power_dbm']:.2f} dBm"
            )

        except (ValueError, OverflowError) as error:
            st.error(f"Waterfall calculation error: {error}")


    # --------------------------------------
    # FREQUENCY SENSITIVITY ANALYSIS
    # --------------------------------------

    st.divider()
    st.header("📡 Frequency Sensitivity Analysis")

    st.write(
        "Analyze how free-space path loss changes "
        "with frequency at a fixed satellite slant range."
    )

    freq_min = st.number_input(
        "Minimum Frequency (GHz)",
        min_value=0.001,
        value=1.0,
        step=0.5,
        key="freq_min"
    )

    freq_max = st.number_input(
        "Maximum Frequency (GHz)",
        min_value=0.001,
        value=10.0,
        step=0.5,
        key="freq_max"
    )

    if freq_min >= freq_max:
        st.error(
            "Maximum frequency must be greater "
            "than minimum frequency."
        )

    elif not math.isfinite(slant_range) or slant_range <= 0:
        st.error("Slant range must be greater than zero.")

    else:
        frequencies = np.linspace(
            freq_min,
            freq_max,
            100
        )

        fspl_values = [
            calculate_fspl(
                frequency_hz=float(f) * 1e9,
                slant_range_m=slant_range * 1000
            )
            for f in frequencies
        ]

        fig_frequency = go.Figure()

        fig_frequency.add_trace(
            go.Scatter(
                x=frequencies,
                y=fspl_values,
                mode="lines",
                name="FSPL"
            )
        )

        # Current operating point
        if math.isfinite(frequency) and frequency > 0:
            current_fspl = calculate_fspl(
                frequency_hz=frequency * 1e9,
                slant_range_m=slant_range * 1000
            )

            fig_frequency.add_trace(
                go.Scatter(
                    x=[frequency],
                    y=[current_fspl],
                    mode="markers",
                    marker=dict(size=12),
                    name="Current Operating Point"
                )
            )

        fig_frequency.update_layout(
            title="FSPL vs. Frequency",
            xaxis_title="Frequency (GHz)",
            yaxis_title="Free Space Path Loss (dB)",
            template="plotly_white",
            hovermode="x unified"
        )

        st.plotly_chart(
            fig_frequency,
            use_container_width=True
        )

        if not (freq_min <= frequency <= freq_max):
            st.info(
                "The current operating frequency is outside "
                "the selected graph range."
            )


    # --------------------------------------
    # COMMUNICATION PERFORMANCE METRICS
    # --------------------------------------

    st.divider()

    st.header("📡 Communication Performance Metrics")

    st.write(
        "Receiver noise and link quality metrics "
        "will be calculated using the communication "
        "performance backend."
    )

    noise_col, cn0_col = st.columns(2)
    ebn0_col, margin_col = st.columns(2)

    with noise_col:
        st.metric(
            "Thermal Noise Power",
            "N/A",
            help="Receiver thermal noise power in dBm."
        )

    with cn0_col:
        st.metric(
            "Carrier-to-Noise Density (C/N₀)",
            "N/A",
            help="Carrier power relative to noise spectral density."
        )

    with ebn0_col:
        st.metric(
            "Energy per Bit to Noise Density (Eb/N₀)",
            "N/A",
            help="Signal energy per bit relative to noise density."
        )

    with margin_col:
        st.metric(
            "Link Margin",
            "N/A",
            help="Available Eb/N₀ minus required Eb/N₀."
        )

    st.info(
        "Communication performance calculations are "
        "awaiting backend integration."
    )

    # --------------------------------------
    # LINK STATUS INDICATOR
    # --------------------------------------

    st.divider()

    st.header("📶 Link Status")

    # Replace None with the actual calculated margin
    # when Kevin's backend is integrated.
    link_margin_db = None

    if link_margin_db is None:
        st.info(
            "LINK STATUS UNAVAILABLE — "
            "Link margin calculation is pending."
        )

    elif link_margin_db >= 0:
        st.success(
            "LINK AVAILABLE — "
            "Theoretical link margin is non-negative."
        )

    else:
        st.error(
            "LINK BELOW THRESHOLD — "
            "Theoretical link margin is negative."
        )

    st.caption(
        "This is a simplified theoretical link assessment, "
        "not a guarantee of real-world communication availability."
    )

    # --------------------------------------
    # LINK MARGIN VS DISTANCE
    # --------------------------------------

    st.divider()

    st.header("📉 Link Margin vs. Slant Range")

    st.write(
        "This graph will show how communication "
        "link margin changes with satellite distance."
    )

    st.info(
        "Link margin graph awaiting backend integration. "
        "No calculated margin values are available yet."
    )

    st.caption(
        "The completed graph will include a horizontal "
        "0 dB threshold separating positive and negative margins."
    )

with comparison_tab:
    render_comparison()
