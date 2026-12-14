
import math
from datetime import timedelta

import streamlit as st
import plotly.graph_objects as go

from modules.orbit import (
    parse_tle,
    track_satellite,
    analyze_doppler,
)


def render_doppler():

    st.header("📡 Doppler Analysis")

    st.write(
        "Analyze satellite-induced frequency shifts "
        "and receiver tuning requirements using "
        "orbital propagation and ground station tracking."
    )

    # ==========================================
    # SATELLITE AND GROUND STATION
    # ==========================================

    st.divider()
    st.subheader("Satellite and Ground Station")

    satellite_config = st.session_state.get(
        "shared_satellite_config"
    )

    if satellite_config is None:

        st.warning(
            "Select a satellite and enter valid TLE "
            "data in the Orbital Simulation tab."
        )

        return

    satellite_name = satellite_config["name"]

    st.write(
        "**Selected Satellite:**",
        satellite_name
    )

    st.write(
        "**Ground Station:**",
        st.session_state.get(
            "ground_station_name",
            "SatLink Ground Station"
        )
    )

    st.caption(
        "Satellite and ground station configuration "
        "are reused from the existing dashboard tabs."
    )

    # ==========================================
    # COMMUNICATION FREQUENCY CONFIGURATION
    # ==========================================

    st.divider()
    st.subheader("Communication Frequency Configuration")

    frequency_unit = st.selectbox(
        "Frequency Unit",
        ["Hz", "kHz", "MHz", "GHz"],
        index=3,
        key="doppler_frequency_unit"
    )

    unit_factors = {
        "Hz": 1.0,
        "kHz": 1e3,
        "MHz": 1e6,
        "GHz": 1e9
    }

    factor = unit_factors[frequency_unit]

    # Preserve physical frequencies when units change.
    if "doppler_uplink_hz" not in st.session_state:
        st.session_state["doppler_uplink_hz"] = 2.05e9

    if "doppler_downlink_hz" not in st.session_state:
        st.session_state["doppler_downlink_hz"] = 2.2e9

    def update_frequency(carrier):

        widget_key = (
            f"doppler_{carrier}_input_{frequency_unit}"
        )

        st.session_state[
            f"doppler_{carrier}_hz"
        ] = st.session_state[widget_key] * factor

    col1, col2 = st.columns(2)

    with col1:

        uplink_frequency = st.number_input(
            f"Uplink Frequency ({frequency_unit})",
            min_value=1.0 / factor,
            value=(
                st.session_state["doppler_uplink_hz"]
                / factor
            ),
            step=1e6 / factor,
            format="%.9f",
            key=f"doppler_uplink_input_{frequency_unit}",
            on_change=update_frequency,
            args=("uplink",)
        )

    with col2:

        downlink_frequency = st.number_input(
            f"Downlink Frequency ({frequency_unit})",
            min_value=1.0 / factor,
            value=(
                st.session_state["doppler_downlink_hz"]
                / factor
            ),
            step=1e6 / factor,
            format="%.9f",
            key=f"doppler_downlink_input_{frequency_unit}",
            on_change=update_frequency,
            args=("downlink",)
        )

    uplink_hz = uplink_frequency * factor
    downlink_hz = downlink_frequency * factor

    tolerance_khz = st.number_input(
        "Receiver Frequency Tolerance (± kHz)",
        min_value=0.0,
        max_value=1000000.0,
        value=25.0,
        step=1.0,
        key="doppler_receiver_tolerance"
    )

    tolerance_hz = tolerance_khz * 1000

    if not all(
        math.isfinite(value) and value > 0
        for value in (uplink_hz, downlink_hz)
    ):

        st.error(
            "Carrier frequencies must be finite "
            "and positive."
        )

        return

    if (
        not math.isfinite(tolerance_hz)
        or tolerance_hz < 0
    ):

        st.error(
            "Receiver tolerance must be finite "
            "and non-negative."
        )

        return

    summary_col1, summary_col2 = st.columns(2)

    summary_col1.metric(
        "Nominal Uplink Frequency",
        f"{uplink_hz / 1e9:.6f} GHz"
    )

    summary_col2.metric(
        "Nominal Downlink Frequency",
        f"{downlink_hz / 1e9:.6f} GHz"
    )

    st.caption(
        "Uplink and downlink carriers are analyzed "
        "independently using the same instantaneous "
        "relative range rate."
    )

    # ==========================================
    # SATELLITE PASS SELECTION
    # ==========================================

    st.divider()
    st.subheader("Satellite Pass Selection")

    prediction_result = st.session_state.get(
        "pass_prediction_result"
    )

    if prediction_result is None:

        st.info(
            "Run a prediction in the Pass Prediction "
            "tab to generate satellite contact windows."
        )

        return

    prediction = prediction_result["prediction"]

    windows = prediction.windows

    if not windows:

        st.info(
            "No predicted satellite passes are "
            "available for Doppler analysis."
        )

        return

    signature = prediction_result["signature"]

    tle = parse_tle(
        signature[1],
        signature[2]
    )

    station = signature[3]

    if st.session_state.get(
        "doppler_prediction_signature"
    ) != signature:

        st.session_state.pop(
            "doppler_selected_pass", None
        )

        st.session_state[
            "doppler_prediction_signature"
        ] = signature

    selected_pass_id = st.selectbox(
        "Select Satellite Pass",
        options=[
            window.pass_id
            for window in windows
        ],
        format_func=lambda pass_id: f"Pass {pass_id}",
        key="doppler_selected_pass"
    )

    selected_pass = next(
        window for window in windows
        if window.pass_id == selected_pass_id
    )

    st.write(
        "**Contact Start (UTC):**",
        selected_pass.start_utc.isoformat()
    )

    st.write(
        "**Contact End (UTC):**",
        selected_pass.end_utc.isoformat()
    )

    pass_col1, pass_col2 = st.columns(2)

    pass_col1.metric(
        "Doppler Pass Duration",
        f"{selected_pass.duration_seconds / 60:.2f} min"
    )

    pass_col2.metric(
        "Pass Peak Elevation",
        f"{selected_pass.max_elevation_deg:.2f}°"
    )

    if not selected_pass.is_complete:

        st.warning(
            "The selected pass is partial and "
            "clipped by the prediction interval."
        )

    # ==========================================
    # DOPPLER BACKEND INTEGRATION
    # ==========================================

    pass_duration = (
        selected_pass.end_utc
        - selected_pass.start_utc
    )

    analysis_step = timedelta(
        seconds=max(
            5,
            math.ceil(
                pass_duration.total_seconds() / 2000
            )
        )
    )

    try:

        with st.spinner(
            "Calculating satellite Doppler characteristics..."
        ):

            tracking_samples = track_satellite(
                tle,
                station,
                start_utc=selected_pass.start_utc,
                duration=pass_duration,
                time_step=analysis_step
            )

            doppler_analysis = analyze_doppler(
                tracking_samples,
                uplink_frequency_hz=uplink_hz,
                downlink_frequency_hz=downlink_hz,
                tolerance_hz=tolerance_hz
            )

    except (ValueError, OverflowError) as error:

        st.error(
            f"Doppler analysis failed: {error}"
        )

        return

    doppler_samples = doppler_analysis.samples

    valid_samples = [
        sample for sample in doppler_samples
        if sample.error_code == 0
        and sample.range_rate_m_s is not None
    ]

    if not valid_samples:

        st.error(
            "No valid Doppler measurements "
            "were generated."
        )

        return

    sample_col1, sample_col2 = st.columns(2)

    sample_col1.metric(
        "Valid Doppler Samples",
        len(valid_samples)
    )

    sample_col2.metric(
        "Unavailable Doppler Samples",
        len(doppler_samples) - len(valid_samples)
    )

    st.success(
        "Doppler analysis data is ready!"
    )

    st.caption(
        f"Analysis time step: "
        f"{analysis_step.total_seconds():.0f} seconds."
    )

    
    # ==========================================
    # RANGE RATE ANALYSIS
    # ==========================================

    st.divider()
    st.subheader("Range Rate Analysis")

    st.write(
        "Analyze the relative radial velocity "
        "between the satellite and ground station "
        "throughout the selected pass."
    )

    timestamps = [
        sample.timestamp_utc
        for sample in doppler_samples
    ]

    range_rates = [
        sample.range_rate_m_s / 1000
        if sample.error_code == 0
        and sample.range_rate_m_s is not None
        else None
        for sample in doppler_samples
    ]

    approaching_rates = [
        min(rate, 0.0) if rate is not None else None
        for rate in range_rates
    ]

    receding_rates = [
        max(rate, 0.0) if rate is not None else None
        for rate in range_rates
    ]

    range_rate_fig = go.Figure()

    # --------------------------------------
    # APPROACHING MOTION
    # --------------------------------------

    range_rate_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=approaching_rates,
            mode="lines",
            name="Approaching",
            line=dict(
                color="seagreen",
                width=2
            ),
            fill="tozeroy",
            fillcolor="rgba(46,139,87,0.15)",
            connectgaps=False,
            hoverinfo="skip"
        )
    )

    # --------------------------------------
    # RECEDING MOTION
    # --------------------------------------

    range_rate_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=receding_rates,
            mode="lines",
            name="Receding",
            line=dict(
                color="firebrick",
                width=2
            ),
            fill="tozeroy",
            fillcolor="rgba(178,34,34,0.15)",
            connectgaps=False,
            hoverinfo="skip"
        )
    )

    # --------------------------------------
    # ACTUAL RANGE RATE
    # --------------------------------------

    range_rate_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=range_rates,
            mode="lines",
            name="Relative Range Rate",
            line=dict(
                color="royalblue",
                width=2
            ),
            connectgaps=False,
            hovertemplate=(
                "Time: %{x}<br>"
                "Range Rate: %{y:.3f} km/s"
                "<extra></extra>"
            )
        )
    )

    # --------------------------------------
    # ZERO RANGE RATE REFERENCE
    # --------------------------------------

    range_rate_fig.add_hline(
        y=0,
        line_dash="dash",
        line_color="gray",
        annotation_text="Zero Range Rate"
    )

    # --------------------------------------
    # TIME OF CLOSEST APPROACH
    # --------------------------------------

    range_rate_fig.add_shape(
        type="line",
        x0=selected_pass.tca_utc,
        x1=selected_pass.tca_utc,
        y0=0,
        y1=1,
        xref="x",
        yref="paper",
        line=dict(
            color="orange",
            width=2,
            dash="dot"
        )
    )

    range_rate_fig.add_annotation(
        x=selected_pass.tca_utc,
        y=1,
        xref="x",
        yref="paper",
        text="Closest Approach (TCA)",
        showarrow=False,
        yshift=10
    )

    range_rate_fig.update_layout(
        title="Range Rate vs. Time",
        xaxis_title="Time (UTC)",
        yaxis_title="Relative Range Rate (km/s)",
        template="plotly_white",
        hovermode="x unified",
        height=450,
        legend=dict(
            orientation="h",
            y=-0.2
        )
    )

    st.plotly_chart(
        range_rate_fig,
        width="stretch",
        key="doppler_range_rate_chart"
    )

    # --------------------------------------
    # RANGE RATE SUMMARY
    # --------------------------------------

    valid_rates = [
        rate for rate in range_rates
        if rate is not None
    ]

    max_approaching = min(
        (rate for rate in valid_rates if rate < 0),
        default=None
    )

    max_receding = max(
        (rate for rate in valid_rates if rate > 0),
        default=None
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Maximum Approaching Rate",
        (
            f"{max_approaching:.3f} km/s"
            if max_approaching is not None
            else "N/A"
        )
    )

    col2.metric(
        "Maximum Receding Rate",
        (
            f"+{max_receding:.3f} km/s"
            if max_receding is not None
            else "N/A"
        )
    )

    col3.metric(
        "Maximum Absolute Range Rate",
        f"{max(abs(rate) for rate in valid_rates):.3f} km/s"
    )

    st.caption(
        "Negative range rate indicates approaching "
        "motion. Positive range rate indicates "
        "receding motion. Range rate is the "
        "station-relative radial velocity, not "
        "the satellite's total orbital velocity."
    )

    
    # ==========================================
    # DOPPLER SHIFT ANALYSIS
    # ==========================================

    st.divider()
    st.subheader("Doppler Shift Analysis")

    st.write(
        "Analyze uplink and downlink frequency "
        "shifts throughout the selected satellite pass."
    )

    uplink_shifts = [
        sample.uplink.shift_hz / 1000
        if sample.uplink is not None
        else None
        for sample in doppler_samples
    ]

    downlink_shifts = [
        sample.downlink.shift_hz / 1000
        if sample.downlink is not None
        else None
        for sample in doppler_samples
    ]

    doppler_fig = go.Figure()

    # --------------------------------------
    # RECEIVER TOLERANCE REGION
    # --------------------------------------

    doppler_fig.add_hrect(
        y0=-tolerance_khz,
        y1=tolerance_khz,
        fillcolor="green",
        opacity=0.08,
        line_width=0,
        layer="below"
    )

    # --------------------------------------
    # UPLINK DOPPLER SHIFT
    # --------------------------------------

    doppler_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=uplink_shifts,
            mode="lines",
            name=f"Uplink ({uplink_hz / 1e9:.3f} GHz)",
            line=dict(
                color="royalblue",
                width=2
            ),
            connectgaps=False,
            hovertemplate=(
                "Uplink Shift: %{y:.3f} kHz"
                "<extra></extra>"
            )
        )
    )

    # --------------------------------------
    # DOWNLINK DOPPLER SHIFT
    # --------------------------------------

    doppler_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=downlink_shifts,
            mode="lines",
            name=f"Downlink ({downlink_hz / 1e9:.3f} GHz)",
            line=dict(
                color="purple",
                width=2
            ),
            connectgaps=False,
            hovertemplate=(
                "Downlink Shift: %{y:.3f} kHz"
                "<extra></extra>"
            )
        )
    )

    # --------------------------------------
    # ZERO FREQUENCY SHIFT
    # --------------------------------------

    doppler_fig.add_hline(
        y=0,
        line_dash="dot",
        line_color="gray",
        annotation_text="Zero Doppler Shift"
    )

    # --------------------------------------
    # RECEIVER TOLERANCE LIMITS
    # --------------------------------------

    doppler_fig.add_hline(
        y=tolerance_khz,
        line_dash="dash",
        line_color="red",
        annotation_text=(
            f"+{tolerance_khz:.2f} kHz Tolerance"
        )
    )

    doppler_fig.add_hline(
        y=-tolerance_khz,
        line_dash="dash",
        line_color="red",
        annotation_text=(
            f"-{tolerance_khz:.2f} kHz Tolerance"
        )
    )

    # --------------------------------------
    # TIME OF CLOSEST APPROACH
    # --------------------------------------

    doppler_fig.add_shape(
        type="line",
        x0=selected_pass.tca_utc,
        x1=selected_pass.tca_utc,
        y0=0,
        y1=1,
        xref="x",
        yref="paper",
        line=dict(
            color="orange",
            width=2,
            dash="dot"
        )
    )

    doppler_fig.add_annotation(
        x=selected_pass.tca_utc,
        y=1,
        xref="x",
        yref="paper",
        text="Closest Approach (TCA)",
        showarrow=False,
        yshift=10
    )

    # --------------------------------------
    # GRAPH CONFIGURATION
    # --------------------------------------

    doppler_fig.update_layout(
        title="Uplink and Downlink Doppler Shift vs. Time",
        xaxis_title="Time (UTC)",
        yaxis_title="Doppler Shift (kHz)",
        template="plotly_white",
        hovermode="x unified",
        height=500,
        legend=dict(
            orientation="h",
            y=-0.2
        )
    )

    st.plotly_chart(
        doppler_fig,
        width="stretch",
        key="doppler_shift_chart"
    )

    # --------------------------------------
    # RECEIVER TOLERANCE ANALYSIS
    # --------------------------------------

    valid_uplink = [
        sample.uplink
        for sample in doppler_samples
        if sample.uplink is not None
    ]

    valid_downlink = [
        sample.downlink
        for sample in doppler_samples
        if sample.downlink is not None
    ]

    uplink_exceeded = sum(
        carrier.exceeds_tolerance is True
        for carrier in valid_uplink
    )

    downlink_exceeded = sum(
        carrier.exceeds_tolerance is True
        for carrier in valid_downlink
    )

    col1, col2 = st.columns(2)

    with col1:

        st.metric(
            "Uplink Samples Outside Tolerance",
            f"{uplink_exceeded}/{len(valid_uplink)}"
        )

        if not valid_uplink:

            st.info("Uplink data unavailable.")

        elif uplink_exceeded > 0:

            st.warning(
                "Uplink Doppler shift exceeds the "
                "configured receiver tolerance "
                "at some timestamps."
            )

        else:

            st.success(
                "All valid uplink samples are "
                "within receiver tolerance."
            )

    with col2:

        st.metric(
            "Downlink Samples Outside Tolerance",
            f"{downlink_exceeded}/{len(valid_downlink)}"
        )

        if not valid_downlink:

            st.info("Downlink data unavailable.")

        elif downlink_exceeded > 0:

            st.warning(
                "Downlink Doppler shift exceeds the "
                "configured receiver tolerance "
                "at some timestamps."
            )

        else:

            st.success(
                "All valid downlink samples are "
                "within receiver tolerance."
            )

    st.caption(
        "Positive Doppler shift indicates an increase "
        "in received frequency during approaching motion. "
        "Negative Doppler shift indicates a decrease "
        "during receding motion. The shaded region "
        "represents the configured frequency tolerance."
    )

    
    # ==========================================
    # DOPPLER COMPENSATION
    # ==========================================

    st.divider()
    st.subheader("Doppler Compensation")

    st.write(
        "Analyze the receiver tuning correction "
        "required to follow the predicted "
        "received carrier frequency."
    )

    compensation_carrier = st.radio(
        "Select Carrier for Compensation",
        ["Uplink", "Downlink"],
        index=1,
        horizontal=True,
        key="doppler_compensation_carrier"
    )

    carrier_field = compensation_carrier.lower()

    nominal_frequency = (
        uplink_hz
        if compensation_carrier == "Uplink"
        else downlink_hz
    )

    carrier_samples = [
        getattr(sample, carrier_field)
        for sample in doppler_samples
    ]

    received_frequencies = [
        carrier.received_frequency_hz / 1e6
        if carrier is not None
        else None
        for carrier in carrier_samples
    ]

    tuning_corrections = [
        carrier.tuning_correction_hz / 1000
        if carrier is not None
        else None
        for carrier in carrier_samples
    ]

    # ==========================================
    # GRAPH 1 - RECEIVED FREQUENCY
    # ==========================================

    received_fig = go.Figure()

    received_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=[nominal_frequency / 1e6] * len(timestamps),
            mode="lines",
            name="Nominal Frequency",
            line=dict(
                color="gray",
                dash="dash",
                width=2
            )
        )
    )

    received_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=received_frequencies,
            mode="lines",
            name="Predicted Received Frequency",
            line=dict(
                color="royalblue",
                width=2
            ),
            connectgaps=False,
            hovertemplate=(
                "Received Frequency: %{y:.6f} MHz"
                "<extra></extra>"
            )
        )
    )

    received_fig.update_layout(
        title=f"{compensation_carrier} Received Frequency vs. Time",
        xaxis_title="Time (UTC)",
        yaxis_title="Frequency (MHz)",
        template="plotly_white",
        hovermode="x unified",
        height=450
    )

    received_fig.update_yaxes(
        tickformat=".6f",
        exponentformat="none"
    )

    st.plotly_chart(
        received_fig,
        width="stretch",
        key="doppler_received_frequency_chart"
    )

    # ==========================================
    # GRAPH 2 - RECEIVER TUNING CORRECTION
    # ==========================================

    correction_fig = go.Figure()

    correction_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=tuning_corrections,
            mode="lines",
            name="Required Tuning Correction",
            line=dict(
                color="seagreen",
                width=2
            ),
            connectgaps=False,
            hovertemplate=(
                "Tuning Correction: %{y:+.3f} kHz"
                "<extra></extra>"
            )
        )
    )

    correction_fig.add_hrect(
        y0=-tolerance_khz,
        y1=tolerance_khz,
        fillcolor="green",
        opacity=0.08,
        line_width=0,
        layer="below"
    )

    correction_fig.add_hline(
        y=0,
        line_dash="dot",
        line_color="gray",
        annotation_text="Nominal Receiver Tuning"
    )

    correction_fig.add_hline(
        y=tolerance_khz,
        line_dash="dash",
        line_color="red",
        annotation_text="Upper Tolerance"
    )

    correction_fig.add_hline(
        y=-tolerance_khz,
        line_dash="dash",
        line_color="red",
        annotation_text="Lower Tolerance"
    )

    correction_fig.update_layout(
        title=f"{compensation_carrier} Receiver Tuning Correction",
        xaxis_title="Time (UTC)",
        yaxis_title="Tuning Correction (kHz)",
        template="plotly_white",
        hovermode="x unified",
        height=450
    )

    st.plotly_chart(
        correction_fig,
        width="stretch",
        key="doppler_tuning_correction_chart"
    )

    # ==========================================
    # TIMESTAMP SELECTION
    # ==========================================

    st.divider()
    st.subheader("Instantaneous Doppler Compensation")

    compensation_signature = (
        signature,
        selected_pass_id
    )

    if st.session_state.get(
        "doppler_compensation_signature"
    ) != compensation_signature:

        st.session_state.pop(
            "doppler_compensation_timestamp", None
        )

        st.session_state[
            "doppler_compensation_signature"
        ] = compensation_signature

    selected_index = st.select_slider(
        "Select Compensation Timestamp (UTC)",
        options=list(range(len(doppler_samples))),
        value=0,
        format_func=lambda index: (
            doppler_samples[index]
            .timestamp_utc.strftime(
                "%Y-%m-%d %H:%M:%S.%f UTC"
            )
        ),
        key="doppler_compensation_timestamp"
    )

    selected_doppler_sample = (
        doppler_samples[selected_index]
    )

    selected_carrier = getattr(
        selected_doppler_sample,
        carrier_field
    )

    # ==========================================
    # INSTANTANEOUS COMPENSATION METRICS
    # ==========================================

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Nominal Carrier Frequency",
        f"{nominal_frequency / 1e6:.6f} MHz"
    )

    if selected_carrier is None:

        col2.metric(
            "Predicted Received Frequency",
            "N/A"
        )

        col3.metric(
            "Required Receiver Tuning",
            "N/A"
        )

        st.warning(
            "Doppler measurements are unavailable "
            "at the selected timestamp."
        )

    else:

        col2.metric(
            "Predicted Received Frequency",
            f"{selected_carrier.received_frequency_hz / 1e6:.6f} MHz"
        )

        col3.metric(
            "Required Receiver Tuning",
            f"{selected_carrier.tuning_correction_hz / 1000:+.3f} kHz"
        )

        st.metric(
            "Predicted Receiver Setpoint",
            f"{selected_carrier.received_frequency_hz / 1e6:.6f} MHz"
        )

        if selected_carrier.exceeds_tolerance:

            st.warning(
                "The uncompensated frequency offset "
                "exceeds the configured receiver tolerance. "
                "Frequency tracking or compensation "
                "may be required."
            )

        else:

            st.success(
                "The predicted frequency offset "
                "is within the configured receiver tolerance."
            )

        if selected_carrier.tuning_correction_hz > 0:

            st.info(
                "Increase receiver tuning frequency "
                "to follow the approaching carrier."
            )

        elif selected_carrier.tuning_correction_hz < 0:

            st.info(
                "Decrease receiver tuning frequency "
                "to follow the receding carrier."
            )

        else:

            st.info(
                "No frequency correction is required "
                "under the current Doppler model."
            )

    st.caption(
        "Receiver tuning correction is the signed "
        "frequency offset added to nominal receiver "
        "tuning. This visualization predicts the "
        "required correction but does not control "
        "physical receiver hardware."
    )

    
    # ==========================================
    # DOPPLER STATISTICS
    # ==========================================

    st.divider()
    st.subheader("Doppler Statistics")

    st.write(
        "Evaluate maximum frequency shifts, "
        "radial velocity and frequency tracking "
        "requirements throughout the selected pass."
    )

    uplink_stats = doppler_analysis.uplink_statistics
    downlink_stats = doppler_analysis.downlink_statistics

    def format_shift(value):

        if value is None:
            return "N/A"

        return f"{value / 1000:+.3f} kHz"

    def format_absolute_shift(value):

        if value is None:
            return "N/A"

        return f"{value / 1000:.3f} kHz"

    def format_doppler_rate(value):

        if value is None:
            return "N/A"

        return f"{value:.3f} Hz/s"

    # ==========================================
    # UPLINK STATISTICS
    # ==========================================

    uplink_col, downlink_col = st.columns(2)

    with uplink_col:

        st.markdown("### Uplink Statistics")

        st.caption(
            f"Nominal frequency: "
            f"{uplink_hz / 1e9:.6f} GHz"
        )

        st.metric(
            "Maximum Positive Uplink Shift",
            format_shift(
                uplink_stats.max_positive_shift_hz
            )
        )

        st.metric(
            "Maximum Negative Uplink Shift",
            format_shift(
                uplink_stats.max_negative_shift_hz
            )
        )

        st.metric(
            "Maximum Absolute Uplink Shift",
            format_absolute_shift(
                uplink_stats.max_absolute_shift_hz
            )
        )

        st.metric(
            "Maximum Uplink Doppler Rate",
            format_doppler_rate(
                uplink_stats.max_absolute_doppler_rate_hz_s
            )
        )

    # ==========================================
    # DOWNLINK STATISTICS
    # ==========================================

    with downlink_col:

        st.markdown("### Downlink Statistics")

        st.caption(
            f"Nominal frequency: "
            f"{downlink_hz / 1e9:.6f} GHz"
        )

        st.metric(
            "Maximum Positive Downlink Shift",
            format_shift(
                downlink_stats.max_positive_shift_hz
            )
        )

        st.metric(
            "Maximum Negative Downlink Shift",
            format_shift(
                downlink_stats.max_negative_shift_hz
            )
        )

        st.metric(
            "Maximum Absolute Downlink Shift",
            format_absolute_shift(
                downlink_stats.max_absolute_shift_hz
            )
        )

        st.metric(
            "Maximum Downlink Doppler Rate",
            format_doppler_rate(
                downlink_stats.max_absolute_doppler_rate_hz_s
            )
        )

    # ==========================================
    # DOPPLER RATE ANALYSIS
    # ==========================================

    st.divider()
    st.subheader("Doppler Rate Analysis")

    uplink_doppler_rates = [
        sample.uplink.doppler_rate_hz_s
        if sample.uplink is not None
        else None
        for sample in doppler_samples
    ]

    downlink_doppler_rates = [
        sample.downlink.doppler_rate_hz_s
        if sample.downlink is not None
        else None
        for sample in doppler_samples
    ]

    rate_fig = go.Figure()

    rate_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=uplink_doppler_rates,
            mode="lines",
            name="Uplink Doppler Rate",
            line=dict(
                color="royalblue",
                width=2
            ),
            connectgaps=False,
            hovertemplate=(
                "Uplink Rate: %{y:.3f} Hz/s"
                "<extra></extra>"
            )
        )
    )

    rate_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=downlink_doppler_rates,
            mode="lines",
            name="Downlink Doppler Rate",
            line=dict(
                color="purple",
                width=2
            ),
            connectgaps=False,
            hovertemplate=(
                "Downlink Rate: %{y:.3f} Hz/s"
                "<extra></extra>"
            )
        )
    )

    rate_fig.add_hline(
        y=0,
        line_dash="dash",
        line_color="gray"
    )

    rate_fig.update_layout(
        title="Doppler Rate vs. Time",
        xaxis_title="Time (UTC)",
        yaxis_title="Doppler Rate (Hz/s)",
        template="plotly_white",
        hovermode="x unified",
        height=450
    )

    st.plotly_chart(
        rate_fig,
        width="stretch",
        key="doppler_rate_chart"
    )

    # ==========================================
    # RECEIVER TRACKING REQUIREMENTS
    # ==========================================

    st.divider()
    st.subheader("Receiver Tracking Requirements")

    for label, stats in [
        ("Uplink", uplink_stats),
        ("Downlink", downlink_stats)
    ]:

        if stats.max_absolute_shift_hz is None:

            st.info(
                f"{label} frequency data unavailable."
            )

        elif stats.max_absolute_shift_hz > tolerance_hz:

            st.warning(
                f"{label}: Maximum sampled Doppler shift "
                f"exceeds the configured receiver tolerance."
            )

        else:

            st.success(
                f"{label}: All valid sampled frequency "
                "offsets are within receiver tolerance."
            )

    st.caption(
        "Maximum absolute Doppler shift indicates "
        "the largest sampled tuning offset. "
        "Maximum absolute Doppler rate indicates "
        "the fastest sampled frequency change "
        "that the receiver may need to follow."
    )

    st.caption(
        "Statistics describe the sampled pass, "
        "not guaranteed continuous-time extrema. "
        "The model uses independent first-order "
        "uplink and downlink Doppler calculations."
    )
