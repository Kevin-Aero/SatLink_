
import math
from datetime import timedelta

import streamlit as st
import plotly.graph_objects as go
import pandas as pd

from modules.orbit import (
    parse_tle,
    track_satellite,
)

from modules.calculations.dynamic_link_budget import (
    AntennaConfig,
    LinkConfig,
    analyze_link_budget,
)


# ==========================================
# REUSABLE LINK CONFIGURATION
# ==========================================

def render_link_configuration(direction):

    prefix = f"dynamic_{direction.lower()}"

    is_uplink = direction == "Uplink"

    st.markdown(f"### {direction} Configuration")

    st.caption(
        "Ground Station → Satellite"
        if is_uplink
        else "Satellite → Ground Station"
    )

    # --------------------------------------
    # TRANSMITTER PARAMETERS
    # --------------------------------------

    st.markdown("**Transmitter Parameters**")

    tx_power = st.number_input(
        "Transmitter Power (W)",
        min_value=0.001,
        max_value=1000000.0,
        value=20.0 if is_uplink else 5.0,
        step=1.0,
        key=f"{prefix}_tx_power"
    )

    default_frequency = st.session_state.get(
        f"doppler_{direction.lower()}_hz",
        2.05e9 if is_uplink else 2.2e9
    ) / 1e9

    frequency = st.number_input(
        "Carrier Frequency (GHz)",
        min_value=0.000000001,
        value=float(default_frequency),
        step=0.1,
        format="%.9f",
        key=f"{prefix}_frequency"
    )

    tx_gain = st.number_input(
        "Transmitter Antenna Gain (dBi)",
        value=30.0 if is_uplink else 15.0,
        step=1.0,
        key=f"{prefix}_tx_gain"
    )

    tx_cable_loss = st.number_input(
        "Transmitter Cable Loss (dB)",
        min_value=0.0,
        value=1.0,
        step=0.1,
        key=f"{prefix}_tx_cable_loss"
    )

    tx_pointing_loss = st.number_input(
        "Transmitter Pointing Loss (dB)",
        min_value=0.0,
        value=0.0,
        step=0.1,
        key=f"{prefix}_tx_pointing_loss"
    )

    # --------------------------------------
    # RECEIVER PARAMETERS
    # --------------------------------------

    st.markdown("**Receiver Parameters**")

    rx_gain = st.number_input(
        "Receiver Antenna Gain (dBi)",
        value=15.0 if is_uplink else 30.0,
        step=1.0,
        key=f"{prefix}_rx_gain"
    )

    rx_cable_loss = st.number_input(
        "Receiver Cable Loss (dB)",
        min_value=0.0,
        value=1.0,
        step=0.1,
        key=f"{prefix}_rx_cable_loss"
    )

    rx_pointing_loss = st.number_input(
        "Receiver Pointing Loss (dB)",
        min_value=0.0,
        value=0.0,
        step=0.1,
        key=f"{prefix}_rx_pointing_loss"
    )

    system_temperature = st.number_input(
        "System Noise Temperature (K)",
        min_value=1.0,
        value=500.0 if is_uplink else 290.0,
        step=10.0,
        key=f"{prefix}_temperature"
    )

    bandwidth = st.number_input(
        "Noise Bandwidth (MHz)",
        min_value=0.000001,
        value=1.0,
        step=0.1,
        format="%.6f",
        key=f"{prefix}_bandwidth"
    )

    # --------------------------------------
    # COMMUNICATION PARAMETERS
    # --------------------------------------

    st.markdown("**Communication Parameters**")

    data_rate = st.number_input(
        "Data Rate (Mbps)",
        min_value=0.000001,
        value=1.0,
        step=0.1,
        format="%.6f",
        key=f"{prefix}_data_rate"
    )

    required_eb_n0 = st.number_input(
        "Required Eb/N₀ (dB)",
        value=10.0,
        step=0.5,
        key=f"{prefix}_required_eb_n0"
    )

    additional_losses = st.number_input(
        "Additional System Losses (dB)",
        min_value=0.0,
        value=2.0,
        step=0.1,
        key=f"{prefix}_additional_losses"
    )

    # --------------------------------------
    # BUILD BACKEND CONFIGURATION
    # --------------------------------------

    return LinkConfig(
        tx_power_watts=tx_power,
        frequency_hz=frequency * 1e9,

        tx_antenna=AntennaConfig(
            gain=tx_gain,
            cable_loss_db=tx_cable_loss,
            pointing=tx_pointing_loss
        ),

        rx_antenna=AntennaConfig(
            gain=rx_gain,
            cable_loss_db=rx_cable_loss,
            pointing=rx_pointing_loss
        ),

        system_temp_k=system_temperature,
        bandwidth_hz=bandwidth * 1e6,
        bit_rate_bps=data_rate * 1e6,
        required_eb_n0_db=required_eb_n0,
        additional_losses_db=additional_losses
    )


# ==========================================
# MAIN DYNAMIC LINK BUDGET DASHBOARD
# ==========================================

def render_dynamic_link_budget():
    st.session_state.pop("shared_dynamic_link_config", None)

    st.header("📡 Dynamic Link Budget")

    st.write(
        "Analyze time-dependent satellite communication "
        "performance using propagated orbital geometry "
        "and ground station tracking data."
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
            "Select a satellite with valid TLE data "
            "in the Orbital Simulation tab."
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
        "Satellite and ground station geometry "
        "are reused from the existing dashboard tabs."
    )

    # ==========================================
    # UPLINK AND DOWNLINK CONFIGURATION
    # ==========================================

    st.divider()
    st.subheader("Uplink and Downlink Configuration")

    st.write(
        "Configure independent communication "
        "parameters for both link directions."
    )

    uplink_config = None
    downlink_config = None

    uplink_col, downlink_col = st.columns(2)

    with uplink_col:

        try:

            uplink_config = render_link_configuration(
                "Uplink"
            )

        except (ValueError, TypeError, OverflowError) as error:

            st.error(
                f"Invalid uplink configuration: {error}"
            )

    with downlink_col:

        try:

            downlink_config = render_link_configuration(
                "Downlink"
            )

        except (ValueError, TypeError, OverflowError) as error:

            st.error(
                f"Invalid downlink configuration: {error}"
            )

    if uplink_config is None or downlink_config is None:
        return
    # Share validated RF configurations
    # with the Mission Timeline dashboard.

    st.session_state["shared_dynamic_link_config"] = {
        "uplink": uplink_config,
        "downlink": downlink_config
    }
    st.success(
        "Uplink and downlink configurations are valid."
    )

    st.caption(
        "Each direction uses independent RF parameters. "
        "The initial carrier frequencies inherit the "
        "Doppler configuration when available. "
        "Atmospheric attenuation is not yet modeled."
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
            "tab before performing dynamic link analysis."
        )

        return

    prediction = prediction_result["prediction"]

    windows = prediction.windows

    if not windows:

        st.info(
            "No predicted satellite passes are "
            "available for dynamic link analysis."
        )

        return

    signature = prediction_result["signature"]

    tle = parse_tle(
        signature[1],
        signature[2]
    )

    station = signature[3]

    if st.session_state.get(
        "dynamic_prediction_signature"
    ) != signature:

        st.session_state.pop(
            "dynamic_selected_pass", None
        )

        st.session_state[
            "dynamic_prediction_signature"
        ] = signature

    selected_pass_id = st.selectbox(
        "Select Satellite Pass",
        options=[
            window.pass_id
            for window in windows
        ],
        format_func=lambda pass_id: f"Pass {pass_id}",
        key="dynamic_selected_pass"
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

    col1, col2 = st.columns(2)

    col1.metric(
        "Dynamic Link Pass Duration",
        f"{selected_pass.duration_seconds / 60:.2f} min"
    )

    col2.metric(
        "Dynamic Link Peak Elevation",
        f"{selected_pass.max_elevation_deg:.2f}°"
    )

    if not selected_pass.is_complete:

        st.warning(
            "The selected pass is partial and "
            "clipped by the prediction interval."
        )

    # ==========================================
    # DYNAMIC LINK BUDGET BACKEND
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
            "Calculating dynamic communication performance..."
        ):

            tracking_samples = track_satellite(
                tle,
                station,
                start_utc=selected_pass.start_utc,
                duration=pass_duration,
                time_step=analysis_step
            )

            dynamic_result = analyze_link_budget(
                tracking_samples,
                uplink=uplink_config,
                downlink=downlink_config
            )

    except (ValueError, TypeError, OverflowError) as error:

        st.error(
            f"Dynamic link budget failed: {error}"
        )

        return

    link_samples = dynamic_result.samples

    valid_link_samples = [
        sample for sample in link_samples
        if sample.uplink.metrics is not None
        and sample.downlink.metrics is not None
    ]

    if not valid_link_samples:

        st.error(
            "No valid dynamic link measurements "
            "were generated."
        )

        return

    sample_col1, sample_col2 = st.columns(2)

    sample_col1.metric(
        "Valid Dynamic Link Samples",
        len(valid_link_samples)
    )

    sample_col2.metric(
        "Unavailable Dynamic Link Samples",
        len(link_samples) - len(valid_link_samples)
    )

    st.success(
        "Dynamic link budget data is ready!"
    )

    st.caption(
        f"Analysis time step: "
        f"{analysis_step.total_seconds():.0f} seconds. "
        "Slant range is calculated from propagated "
        "satellite geometry."
    )

    
    # ==========================================
    # RECEIVED POWER AND PATH LOSS ANALYSIS
    # ==========================================

    st.divider()
    st.subheader("Received Power and Path Loss Analysis")

    st.write(
        "Analyze how changing satellite distance "
        "affects communication performance "
        "throughout the selected pass."
    )

    timestamps = [
        sample.timestamp_utc
        for sample in link_samples
    ]

    slant_ranges = [
        sample.slant_range_m / 1000
        if sample.slant_range_m is not None
        else None
        for sample in link_samples
    ]

    # --------------------------------------
    # REUSABLE METRIC EXTRACTION
    # --------------------------------------

    def extract_metric(direction, field):

        return [
            getattr(
                getattr(sample, direction).metrics,
                field
            )
            if getattr(sample, direction).metrics
            is not None
            else None
            for sample in link_samples
        ]

    # --------------------------------------
    # REUSABLE TIME-SERIES GRAPH
    # --------------------------------------

    def create_link_chart(
        field,
        title,
        unit,
        threshold=None
    ):

        fig = go.Figure()

        for direction, color in [
            ("uplink", "royalblue"),
            ("downlink", "purple")
        ]:

            fig.add_trace(
                go.Scatter(
                    x=timestamps,
                    y=extract_metric(direction, field),
                    mode="lines",
                    name=direction.capitalize(),
                    line=dict(
                        color=color,
                        width=2
                    ),
                    connectgaps=False,
                    hovertemplate=(
                        "%{y:.3f} "
                        + unit
                        + "<extra></extra>"
                    )
                )
            )

        if threshold is not None:

            fig.add_hline(
                y=threshold,
                line_dash="dash",
                line_color="red",
                annotation_text="Required Threshold"
            )

        fig.add_shape(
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

        fig.add_annotation(
            x=selected_pass.tca_utc,
            y=1,
            xref="x",
            yref="paper",
            text="Closest Approach (TCA)",
            showarrow=False,
            yshift=10
        )

        fig.update_layout(
            title=title,
            xaxis_title="Time (UTC)",
            yaxis_title=unit,
            template="plotly_white",
            hovermode="x unified",
            height=450,
            legend=dict(
                orientation="h",
                y=-0.2
            )
        )

        return fig

    # ==========================================
    # GRAPH 1 - SLANT RANGE VS TIME
    # ==========================================

    slant_range_fig = go.Figure()

    slant_range_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=slant_ranges,
            mode="lines",
            name="Propagated Slant Range",
            line=dict(
                color="seagreen",
                width=2
            ),
            connectgaps=False,
            hovertemplate=(
                "Slant Range: %{y:.3f} km"
                "<extra></extra>"
            )
        )
    )

    slant_range_fig.add_shape(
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

    slant_range_fig.update_layout(
        title="Dynamic Slant Range vs. Time",
        xaxis_title="Time (UTC)",
        yaxis_title="Slant Range (km)",
        template="plotly_white",
        hovermode="x unified",
        height=450
    )

    st.plotly_chart(
        slant_range_fig,
        width="stretch",
        key="dynamic_slant_range_chart"
    )

    # ==========================================
    # GRAPH 2 - FREE SPACE PATH LOSS
    # ==========================================

    fspl_fig = create_link_chart(
        field="fspl_db",
        title="Dynamic Free-Space Path Loss vs. Time",
        unit="dB"
    )

    st.plotly_chart(
        fspl_fig,
        width="stretch",
        key="dynamic_fspl_chart"
    )

    # ==========================================
    # GRAPH 3 - RECEIVED POWER
    # ==========================================

    power_unit = st.radio(
        "Received Power Unit",
        ["dBm", "dBW"],
        horizontal=True,
        key="dynamic_received_power_unit"
    )

    power_field = (
        "received_power_dbm"
        if power_unit == "dBm"
        else "received_power_dbw"
    )

    received_power_fig = create_link_chart(
        field=power_field,
        title="Dynamic Received Power vs. Time",
        unit=power_unit
    )

    st.plotly_chart(
        received_power_fig,
        width="stretch",
        key="dynamic_received_power_chart"
    )

    # ==========================================
    # PATH LOSS AND POWER SUMMARY
    # ==========================================

    valid_ranges = [
        value for value in slant_ranges
        if value is not None
    ]

    uplink_fspl = [
        value
        for value in extract_metric("uplink", "fspl_db")
        if value is not None
    ]

    downlink_fspl = [
        value
        for value in extract_metric("downlink", "fspl_db")
        if value is not None
    ]

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Minimum Sampled Slant Range",
        f"{min(valid_ranges):.2f} km"
        if valid_ranges else "N/A"
    )

    col2.metric(
        "Minimum Uplink FSPL",
        f"{min(uplink_fspl):.2f} dB"
        if uplink_fspl else "N/A"
    )

    col3.metric(
        "Minimum Downlink FSPL",
        f"{min(downlink_fspl):.2f} dB"
        if downlink_fspl else "N/A"
    )

    st.caption(
        "Both communication directions share the "
        "same propagated slant range. Differences "
        "in carrier frequency produce different "
        "free-space path losses."
    )

    st.caption(
        "RF measurements outside the geometric "
        "visibility mask are diagnostic only and "
        "do not represent available communication."
    )

    
    # ==========================================
    # DYNAMIC COMMUNICATION QUALITY
    # ==========================================

    st.divider()
    st.subheader("Dynamic Communication Quality")

    st.write(
        "Evaluate communication quality throughout "
        "the selected satellite pass using "
        "time-dependent link budget calculations."
    )

    # ==========================================
    # GRAPH 1 - C/N0 VS TIME
    # ==========================================

    cn0_fig = create_link_chart(
        field="c_n0_db_hz",
        title="Dynamic C/N₀ vs. Time",
        unit="dB-Hz"
    )

    st.plotly_chart(
        cn0_fig,
        width="stretch",
        key="dynamic_cn0_chart"
    )

    st.caption(
        "Carrier-to-noise density ratio measures "
        "received carrier power relative to "
        "receiver noise spectral density."
    )

    # ==========================================
    # GRAPH 2 - C/N VS TIME
    # ==========================================

    cn_fig = create_link_chart(
        field="c_n_db",
        title="Dynamic C/N vs. Time",
        unit="dB"
    )

    st.plotly_chart(
        cn_fig,
        width="stretch",
        key="dynamic_cn_chart"
    )

    st.caption(
        "Carrier-to-noise ratio accounts for "
        "the configured receiver noise bandwidth."
    )

    # ==========================================
    # GRAPH 3 - EB/N0 VS TIME
    # ==========================================

    ebn0_fig = create_link_chart(
        field="eb_n0_db",
        title="Dynamic Eb/N₀ vs. Time",
        unit="dB"
    )

    ebn0_fig.add_hline(
        y=uplink_config.required_eb_n0_db,
        line_dash="dash",
        line_color="royalblue",
        annotation_text="Required Uplink Eb/N₀",
        annotation_position="top left"
    )

    ebn0_fig.add_hline(
        y=downlink_config.required_eb_n0_db,
        line_dash="dot",
        line_color="purple",
        annotation_text="Required Downlink Eb/N₀",
        annotation_position="bottom right"
    )

    st.plotly_chart(
        ebn0_fig,
        width="stretch",
        key="dynamic_ebn0_chart"
    )

    st.caption(
        "Eb/N₀ measures received energy per bit "
        "relative to noise spectral density. "
        "Each communication direction has its "
        "own required Eb/N₀ threshold."
    )

    # ==========================================
    # GRAPH 4 - LINK MARGIN VS TIME
    # ==========================================

    margin_fig = create_link_chart(
        field="link_margin_db",
        title="Dynamic Link Margin vs. Time",
        unit="dB",
        threshold=0
    )

    # Shade positive link margin region.
    margin_values = [
        value
        for direction in ("uplink", "downlink")
        for value in extract_metric(
            direction, "link_margin_db"
        )
        if value is not None
    ]

    if margin_values and max(margin_values) > 0:

        margin_fig.add_hrect(
            y0=0,
            y1=max(margin_values) + 2,
            fillcolor="green",
            opacity=0.07,
            line_width=0,
            layer="below"
        )

    if margin_values and min(margin_values) < 0:

        margin_fig.add_hrect(
            y0=min(margin_values) - 2,
            y1=0,
            fillcolor="red",
            opacity=0.07,
            line_width=0,
            layer="below"
        )

    st.plotly_chart(
        margin_fig,
        width="stretch",
        key="dynamic_link_margin_chart"
    )

    st.caption(
        "A non-negative link margin satisfies "
        "the configured Eb/N₀ requirement. "
        "A negative margin indicates insufficient "
        "communication performance."
    )

    # ==========================================
    # COMMUNICATION QUALITY SUMMARY
    # ==========================================

    st.divider()
    st.subheader("Communication Quality Summary")

    uplink_col, downlink_col = st.columns(2)

    for column, direction in [
        (uplink_col, "uplink"),
        (downlink_col, "downlink")
    ]:

        with column:

            st.markdown(
                f"### {direction.capitalize()} Quality"
            )

            visible_metrics = [
                getattr(sample, direction).metrics
                for sample in link_samples
                if sample.is_visible is True
                and getattr(sample, direction).metrics
                is not None
            ]

            if not visible_metrics:

                st.info(
                    "No valid geometrically visible "
                    "samples are available."
                )

                continue

            minimum_cn0 = min(
                item.c_n0_db_hz
                for item in visible_metrics
            )

            minimum_cn = min(
                item.c_n_db
                for item in visible_metrics
            )

            minimum_ebn0 = min(
                item.eb_n0_db
                for item in visible_metrics
            )

            minimum_margin = min(
                item.link_margin_db
                for item in visible_metrics
            )

            st.metric(
                f"Minimum {direction.capitalize()} C/N₀",
                f"{minimum_cn0:.2f} dB-Hz"
            )

            st.metric(
                f"Minimum {direction.capitalize()} C/N",
                f"{minimum_cn:.2f} dB"
            )

            st.metric(
                f"Minimum {direction.capitalize()} Eb/N₀",
                f"{minimum_ebn0:.2f} dB"
            )

            st.metric(
                f"Worst Sampled {direction.capitalize()} Margin",
                f"{minimum_margin:+.2f} dB"
            )

            if minimum_margin >= 0:

                st.success(
                    "All valid visible samples "
                    "satisfy the required link margin."
                )

            else:

                st.warning(
                    "Some visible samples have "
                    "insufficient link margin."
                )

    st.caption(
        "Communication quality summaries include "
        "only valid geometrically visible samples. "
        "Reported extrema are based on sampled "
        "measurements rather than continuous-time limits."
    )
    
    # ==========================================
    # INSTANTANEOUS LINK BUDGET INSPECTION
    # ==========================================

    st.divider()
    st.subheader("Instantaneous Link Budget Inspection")

    st.write(
        "Inspect the complete uplink and downlink "
        "link budgets at a selected simulation timestamp."
    )

    # --------------------------------------
    # TIMESTAMP SELECTION
    # --------------------------------------

    inspection_signature = (
        signature,
        selected_pass_id
    )

    if st.session_state.get(
        "dynamic_inspection_signature"
    ) != inspection_signature:

        st.session_state.pop(
            "dynamic_timestamp_index", None
        )

        st.session_state[
            "dynamic_inspection_signature"
        ] = inspection_signature

    selected_index = st.select_slider(
        "Select Link Budget Timestamp (UTC)",
        options=list(range(len(link_samples))),
        value=0,
        format_func=lambda index: (
            link_samples[index]
            .timestamp_utc.strftime(
                "%Y-%m-%d %H:%M:%S.%f UTC"
            )
        ),
        key="dynamic_timestamp_index"
    )

    selected_sample = link_samples[selected_index]

    st.write(
        "**Selected Timestamp (UTC):**",
        selected_sample.timestamp_utc.isoformat()
    )

    # --------------------------------------
    # SATELLITE GEOMETRY
    # --------------------------------------

    geometry_col1, geometry_col2, geometry_col3 = (
        st.columns(3)
    )

    geometry_col1.metric(
        "Instantaneous Slant Range",
        (
            f"{selected_sample.slant_range_m / 1000:.3f} km"
            if selected_sample.slant_range_m is not None
            else "N/A"
        )
    )

    geometry_col2.metric(
        "Instantaneous Elevation",
        (
            f"{selected_sample.elevation_deg:.2f}°"
            if selected_sample.elevation_deg is not None
            else "N/A"
        )
    )

    geometry_col3.metric(
        "Geometric Visibility",
        (
            "Visible"
            if selected_sample.is_visible is True
            else "Not Visible"
            if selected_sample.is_visible is False
            else "Unavailable"
        )
    )

    # --------------------------------------
    # VALIDATE SELECTED SAMPLE
    # --------------------------------------

    if (
        selected_sample.uplink.metrics is None
        or selected_sample.downlink.metrics is None
    ):

        st.warning(
            "Link budget measurements are unavailable "
            "at the selected timestamp."
        )

    else:

        up = selected_sample.uplink
        down = selected_sample.downlink

        up_metrics = up.metrics
        down_metrics = down.metrics

        # ==================================
        # COMPLETE LINK BUDGET TABLE
        # ==================================

        st.subheader("Detailed Link Budget")

        def format_value(value, unit):

            if value is None:
                return "N/A"

            return f"{value:.3f} {unit}"

        rows = []

        def add_row(parameter, uplink, downlink, unit):

            rows.append({
                "Parameter": parameter,
                "Uplink": format_value(uplink, unit),
                "Downlink": format_value(downlink, unit)
            })

        # Transmitter configuration

        add_row(
            "Transmitter Power",
            uplink_config.tx_power_watts,
            downlink_config.tx_power_watts,
            "W"
        )

        add_row(
            "Transmitter Power",
            10 * math.log10(
                uplink_config.tx_power_watts
            ),
            10 * math.log10(
                downlink_config.tx_power_watts
            ),
            "dBW"
        )

        add_row(
            "Carrier Frequency",
            uplink_config.frequency_hz / 1e9,
            downlink_config.frequency_hz / 1e9,
            "GHz"
        )

        add_row(
            "Transmitter Antenna Gain",
            up.tx_gain_dbi,
            down.tx_gain_dbi,
            "dBi"
        )

        add_row(
            "Receiver Antenna Gain",
            up.rx_gain_dbi,
            down.rx_gain_dbi,
            "dBi"
        )

        # Individual losses

        add_row(
            "Transmitter Cable Loss",
            up.losses.tx_cable_db,
            down.losses.tx_cable_db,
            "dB"
        )

        add_row(
            "Transmitter Pointing Loss",
            up.losses.tx_fixed_pointing_db
            + up.losses.tx_modeled_pointing_db,
            down.losses.tx_fixed_pointing_db
            + down.losses.tx_modeled_pointing_db,
            "dB"
        )

        add_row(
            "Receiver Cable Loss",
            up.losses.rx_cable_db,
            down.losses.rx_cable_db,
            "dB"
        )

        add_row(
            "Receiver Pointing Loss",
            up.losses.rx_fixed_pointing_db
            + up.losses.rx_modeled_pointing_db,
            down.losses.rx_fixed_pointing_db
            + down.losses.rx_modeled_pointing_db,
            "dB"
        )

        add_row(
            "Additional System Losses",
            up.losses.additional_db,
            down.losses.additional_db,
            "dB"
        )

        add_row(
            "Atmospheric Loss",
            up.losses.atmospheric_db,
            down.losses.atmospheric_db,
            "dB"
        )

        # Propagation and received power

        add_row(
            "Effective EIRP",
            up_metrics.eirp_dbw,
            down_metrics.eirp_dbw,
            "dBW"
        )

        add_row(
            "Free-Space Path Loss",
            up_metrics.fspl_db,
            down_metrics.fspl_db,
            "dB"
        )

        add_row(
            "Total System Losses",
            up_metrics.total_system_losses_db,
            down_metrics.total_system_losses_db,
            "dB"
        )

        add_row(
            "Received Power",
            up_metrics.received_power_dbw,
            down_metrics.received_power_dbw,
            "dBW"
        )

        add_row(
            "Received Power",
            up_metrics.received_power_dbm,
            down_metrics.received_power_dbm,
            "dBm"
        )

        # Receiver noise parameters

        add_row(
            "System Noise Temperature",
            uplink_config.system_temp_k,
            downlink_config.system_temp_k,
            "K"
        )

        add_row(
            "Noise Bandwidth",
            uplink_config.bandwidth_hz / 1e6,
            downlink_config.bandwidth_hz / 1e6,
            "MHz"
        )

        add_row(
            "Thermal Noise Power",
            up_metrics.noise_power_dbw,
            down_metrics.noise_power_dbw,
            "dBW"
        )

        add_row(
            "Thermal Noise Power",
            up_metrics.noise_power_dbm,
            down_metrics.noise_power_dbm,
            "dBm"
        )

        # Communication quality

        add_row(
            "C/N₀",
            up_metrics.c_n0_db_hz,
            down_metrics.c_n0_db_hz,
            "dB-Hz"
        )

        add_row(
            "C/N",
            up_metrics.c_n_db,
            down_metrics.c_n_db,
            "dB"
        )

        add_row(
            "Data Rate",
            uplink_config.bit_rate_bps / 1e6,
            downlink_config.bit_rate_bps / 1e6,
            "Mbps"
        )

        add_row(
            "Available Eb/N₀",
            up_metrics.eb_n0_db,
            down_metrics.eb_n0_db,
            "dB"
        )

        add_row(
            "Required Eb/N₀",
            uplink_config.required_eb_n0_db,
            downlink_config.required_eb_n0_db,
            "dB"
        )

        add_row(
            "Link Margin",
            up_metrics.link_margin_db,
            down_metrics.link_margin_db,
            "dB"
        )

        budget_df = pd.DataFrame(rows)

        st.dataframe(
            budget_df,
            width="stretch",
            hide_index=True
        )

        # ==================================
        # INSTANTANEOUS LINK STATUS
        # ==================================

        st.subheader("Instantaneous Communication Status")

        up_col, down_col = st.columns(2)

        for column, label, result in [
            (up_col, "Uplink", up),
            (down_col, "Downlink", down)
        ]:

            with column:

                st.markdown(f"### {label}")

                st.metric(
                    f"Instantaneous {label} Received Power",
                    f"{result.metrics.received_power_dbm:.2f} dBm"
                )

                st.metric(
                    f"Instantaneous {label} Link Margin",
                    f"{result.metrics.link_margin_db:+.2f} dB"
                )

                if result.status == "available":

                    st.success(
                        f"{label.upper()} AVAILABLE"
                    )

                elif result.status == "insufficient_margin":

                    st.error(
                        f"{label.upper()} — "
                        "INSUFFICIENT LINK MARGIN"
                    )

                elif result.status == "below_horizon":

                    st.warning(
                        f"{label.upper()} — "
                        "BELOW GEOMETRIC HORIZON"
                    )

                elif result.status == "below_elevation_mask":

                    st.warning(
                        f"{label.upper()} — "
                        "BELOW ELEVATION MASK"
                    )

                else:

                    st.info(
                        f"{label.upper()} — DATA UNAVAILABLE"
                    )

        # ==================================
        # EXPORT INSTANTANEOUS LINK BUDGET
        # ==================================

        export_df = budget_df.copy()

        export_df.insert(
            0,
            "Timestamp (UTC)",
            selected_sample.timestamp_utc.isoformat()
        )

        export_df.insert(
            1,
            "Satellite",
            satellite_name
        )

        export_df.insert(
            2,
            "Ground Station",
            station.name
        )

        st.download_button(
            label="Download Instantaneous Link Budget (CSV)",
            data=export_df.to_csv(
                index=False
            ).encode("utf-8"),
            file_name="satlink_instantaneous_link_budget.csv",
            mime="text/csv",
            key="download_dynamic_link_budget"
        )

    st.caption(
        "All measurements correspond to the selected "
        "propagated timestamp. Link availability requires "
        "both geometric visibility and sufficient "
        "link margin under the current RF model."
    )

    
    # ==========================================
    # PASS-LEVEL PERFORMANCE STATISTICS
    # ==========================================

    st.divider()
    st.subheader("Pass-Level Performance Statistics")

    st.write(
        "Evaluate communication performance "
        "throughout the geometrically visible "
        "portions of the selected satellite pass."
    )

    pass_statistics = dynamic_result.passes

    if not pass_statistics:

        st.info(
            "No valid geometrically visible "
            "intervals are available for analysis."
        )

    else:

        # --------------------------------------
        # GEOMETRIC CONTACT DURATION
        # --------------------------------------

        visible_duration = sum(
            (
                item.end_utc - item.start_utc
            ).total_seconds()
            for item in pass_statistics
        )

        visible_sample_count = sum(
            item.sample_count
            for item in pass_statistics
        )

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Predicted Contact Duration",
            f"{pass_duration.total_seconds() / 60:.2f} min"
        )

        col2.metric(
            "Sampled Visible Duration",
            f"{visible_duration / 60:.2f} min"
        )

        col3.metric(
            "Valid Visible Link Samples",
            visible_sample_count
        )

        # --------------------------------------
        # DIRECTIONAL PERFORMANCE STATISTICS
        # --------------------------------------

        availability_records = []

        uplink_col, downlink_col = st.columns(2)

        for column, direction in [
            (uplink_col, "uplink"),
            (downlink_col, "downlink")
        ]:

            label = direction.capitalize()

            direction_stats = [
                getattr(item, direction)
                for item in pass_statistics
            ]

            power_stats = [
                item.metrics["received_power_dbm"]
                for item in direction_stats
            ]

            margin_stats = [
                item.metrics["link_margin_db"]
                for item in direction_stats
            ]

            minimum_power = min(
                item.minimum
                for item in power_stats
            )

            maximum_power = max(
                item.maximum
                for item in power_stats
            )

            average_power = sum(
                stats.average * contact.sample_count
                for stats, contact in zip(
                    power_stats,
                    pass_statistics
                )
            ) / visible_sample_count

            worst_margin = min(
                item.minimum
                for item in margin_stats
            )

            best_margin = max(
                item.maximum
                for item in margin_stats
            )

            available_duration = sum(
                item.available_duration_seconds
                for item in direction_stats
            )

            unavailable_duration = max(
                0.0,
                visible_duration - available_duration
            )

            availability_percent = (
                available_duration
                / visible_duration * 100
                if visible_duration > 0
                else None
            )

            with column:

                st.markdown(
                    f"### {label} Performance"
                )

                st.metric(
                    f"Minimum {label} Received Power",
                    f"{minimum_power:.2f} dBm"
                )

                st.metric(
                    f"Maximum {label} Received Power",
                    f"{maximum_power:.2f} dBm"
                )

                st.metric(
                    f"Average {label} Received Power",
                    f"{average_power:.2f} dBm"
                )

                st.metric(
                    f"Worst-Case {label} Link Margin",
                    f"{worst_margin:+.2f} dB"
                )

                st.metric(
                    f"Best-Case {label} Link Margin",
                    f"{best_margin:+.2f} dB"
                )

                st.metric(
                    f"{label} Available Duration",
                    f"{available_duration / 60:.2f} min"
                )

                st.metric(
                    f"{label} Link Availability",
                    (
                        f"{availability_percent:.2f}%"
                        if availability_percent is not None
                        else "N/A"
                    )
                )

                if availability_percent is None:

                    st.info(
                        "Insufficient sampled duration "
                        "to estimate time availability."
                    )

                elif worst_margin >= 0:

                    st.success(
                        "All valid visible samples "
                        "satisfy the required link margin."
                    )

                elif best_margin < 0:

                    st.error(
                        "No valid visible samples "
                        "satisfy the required link margin."
                    )

                else:

                    st.warning(
                        "The required link margin is "
                        "satisfied during only part "
                        "of the sampled visible interval."
                    )

            availability_records.append({
                "Direction": label,
                "Available Duration": available_duration,
                "Unavailable Duration": unavailable_duration,
                "Availability Percent": availability_percent
            })

        # ==========================================
        # COMMUNICATION AVAILABILITY COMPARISON
        # ==========================================

        st.divider()
        st.subheader("Communication Availability Comparison")

        if visible_duration > 0:

            availability_fig = go.Figure()

            availability_fig.add_trace(
                go.Bar(
                    x=[
                        item["Direction"]
                        for item in availability_records
                    ],
                    y=[
                        item["Availability Percent"]
                        for item in availability_records
                    ],
                    name="Sufficient Link Margin",
                    marker_color="seagreen",
                    text=[
                        f'{item["Availability Percent"]:.2f}%'
                        for item in availability_records
                    ],
                    textposition="inside"
                )
            )

            availability_fig.add_trace(
                go.Bar(
                    x=[
                        item["Direction"]
                        for item in availability_records
                    ],
                    y=[
                        100 - item["Availability Percent"]
                        for item in availability_records
                    ],
                    name="Insufficient Link Margin",
                    marker_color="firebrick",
                    textposition="none"
                )
            )

            availability_fig.update_layout(
                title="Link Availability During Visible Time",
                barmode="stack",
                yaxis=dict(
                    title="Percentage of Visible Time (%)",
                    range=[0, 100]
                ),
                template="plotly_white",
                height=450,
                legend=dict(
                    orientation="h",
                    y=-0.15
                )
            )

            st.plotly_chart(
                availability_fig,
                width="stretch",
                key="dynamic_link_availability_chart"
            )

        else:

            st.info(
                "Availability comparison requires "
                "a positive sampled visible duration."
            )

        # ==========================================
        # PERFORMANCE SUMMARY TABLE
        # ==========================================

        st.subheader("Pass Performance Summary")

        summary_records = []

        for item in availability_records:

            percentage = item["Availability Percent"]

            summary_records.append({
                "Direction": item["Direction"],

                "Visible Duration (min)": round(
                    visible_duration / 60, 3
                ),

                "Available Duration (min)": round(
                    item["Available Duration"] / 60, 3
                ),

                "Insufficient Margin Duration (min)": round(
                    item["Unavailable Duration"] / 60, 3
                ),

                "Link Availability (%)": (
                    round(percentage, 3)
                    if percentage is not None
                    else None
                )
            })

        performance_df = pd.DataFrame(
            summary_records
        )

        st.dataframe(
            performance_df,
            width="stretch",
            hide_index=True
        )

        st.download_button(
            label="Download Pass Performance Summary (CSV)",
            data=performance_df.to_csv(
                index=False
            ).encode("utf-8"),
            file_name="satlink_pass_performance.csv",
            mime="text/csv",
            key="download_dynamic_pass_performance"
        )

        st.caption(
            "Availability is estimated using actual "
            "sample spacing and linear interpolation "
            "of link margin between adjacent valid "
            "visible observations."
        )

        st.caption(
            "Average received power is the arithmetic "
            "mean of sampled dBm values, not the "
            "linear average power converted to dBm."
        )

        st.warning(
            "These statistics describe modeled RF "
            "availability during sampled geometric "
            "contact. Atmospheric attenuation, "
            "interference, Doppler-related receiver "
            "losses and hardware limitations are "
            "not currently included."
        )
