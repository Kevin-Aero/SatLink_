
import math
import streamlit as st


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

    gain_col, beamwidth_col = st.columns(2)
    pointing_col, eirp_col = st.columns(2)

    with gain_col:
        st.metric(
            "Antenna Gain",
            "N/A",
            help="Parabolic antenna gain in dBi."
        )

    with beamwidth_col:
        st.metric(
            "Half-Power Beamwidth",
            "N/A",
            help="Angular width of the main beam in degrees."
        )

    with pointing_col:
        st.metric(
            "Pointing Loss",
            "N/A",
            help="Signal loss due to antenna misalignment in dB."
        )

    with eirp_col:
        st.metric(
            "Effective EIRP",
            "N/A",
            help="Radiated power after transmitter and pointing losses in dBW."
        )

    st.info(
        "Antenna performance calculations are awaiting "
        "backend integration."
    )
