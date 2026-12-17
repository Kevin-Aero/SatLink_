
import math

import streamlit as st
import plotly.graph_objects as go
import pandas as pd

from modules.orbit import parse_tle

from modules.mission.communication_windows import (
    CommunicationDirection,
    CommunicationRequirements,
    LimitingFactor,
    simulate_communication_windows,
    PassRanking,
    rank_passes,
)


# ==========================================
# COMMUNICATION STATUS CLASSIFICATION
# ==========================================

def classify_interval(factors):

    factors = set(factors)

    if any(
        factor.value.startswith("invalid_")
        for factor in factors
    ):
        return "Unavailable Data"

    if LimitingFactor.BELOW_ELEVATION_MASK in factors:
        return "Below Elevation Mask"

    margin_failed = any(
        factor.value.startswith("insufficient_")
        for factor in factors
    )

    doppler_failed = any(
        factor.value.startswith("excessive_")
        for factor in factors
    )

    if margin_failed and doppler_failed:
        return "Multiple Constraints"

    if margin_failed:
        return "Insufficient Link Margin"

    if doppler_failed:
        return "Doppler Limitation"

    if not factors:
        return "Usable Communication"

    return "Other Limitation"


def format_factors(factors):

    if not factors:
        return "None"

    return ", ".join(
        factor.value.replace("_", " ").title()
        for factor in factors
    )


# ==========================================
# MAIN MISSION TIMELINE DASHBOARD
# ==========================================

def render_mission_timeline():

    st.header("🛰️ Mission Timeline")

    st.write(
        "Analyze satellite communication opportunities "
        "by combining orbital visibility, dynamic link "
        "budgets and Doppler frequency constraints."
    )

    # ==========================================
    # SATELLITE AND GROUND STATION
    # ==========================================

    st.divider()
    st.subheader("Satellite and Ground Station")

    satellite_config = st.session_state.get(
        "shared_satellite_config"
    )

    prediction_result = st.session_state.get(
        "pass_prediction_result"
    )

    rf_config = st.session_state.get(
        "shared_dynamic_link_config"
    )

    if (
        satellite_config is None
        or prediction_result is None
        or rf_config is None
    ):

        st.session_state.pop(
            "mission_timeline_result", None
        )

        st.info(
            "Configure a valid satellite, run a pass "
            "prediction and configure the Dynamic "
            "Link Budget before running mission analysis."
        )

        return

    prediction_signature = (
        prediction_result["signature"]
    )

    satellite_name = prediction_signature[0]

    tle = parse_tle(
        prediction_signature[1],
        prediction_signature[2]
    )

    station = prediction_signature[3]

    start_utc = prediction_signature[4]
    duration = prediction_signature[5]
    time_step = prediction_signature[6]

    end_utc = start_utc + duration

    uplink_config = rf_config["uplink"]
    downlink_config = rf_config["downlink"]

    col1, col2 = st.columns(2)

    with col1:

        st.write(
            "**Selected Satellite:**",
            satellite_name
        )

        st.write(
            "**Ground Station:**",
            station.name
        )

    with col2:

        st.write(
            "**Latitude:**",
            f"{station.latitude_deg:.4f}°"
        )

        st.write(
            "**Longitude:**",
            f"{station.longitude_deg:.4f}°"
        )

    # ==========================================
    # MISSION ANALYSIS CONFIGURATION
    # ==========================================

    st.divider()
    st.subheader("Mission Analysis Configuration")

    st.write(
        "**Mission Start (UTC):**",
        start_utc.isoformat()
    )

    st.write(
        "**Mission End (UTC):**",
        end_utc.isoformat()
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Mission Duration",
        f"{duration.total_seconds() / 3600:.2f} hours"
    )

    col2.metric(
        "Mission Time Step",
        f"{time_step.total_seconds():.0f} s"
    )

    estimated_samples = math.ceil(
        duration.total_seconds()
        / time_step.total_seconds()
    ) + 1

    col3.metric(
        "Estimated Mission Samples",
        estimated_samples
    )

    st.caption(
        "The mission interval is reused from "
        "the Pass Prediction tab."
    )

    # --------------------------------------
    # SHARED RF CONFIGURATION
    # --------------------------------------

    with st.expander("Current RF Configuration"):

        rf_df = pd.DataFrame([
            {
                "Parameter": "Transmitter Power (W)",
                "Uplink": uplink_config.tx_power_watts,
                "Downlink": downlink_config.tx_power_watts
            },
            {
                "Parameter": "Carrier Frequency (GHz)",
                "Uplink": uplink_config.frequency_hz / 1e9,
                "Downlink": downlink_config.frequency_hz / 1e9
            },
            {
                "Parameter": "Data Rate (Mbps)",
                "Uplink": uplink_config.bit_rate_bps / 1e6,
                "Downlink": downlink_config.bit_rate_bps / 1e6
            },
            {
                "Parameter": "Required Eb/N₀ (dB)",
                "Uplink": uplink_config.required_eb_n0_db,
                "Downlink": downlink_config.required_eb_n0_db
            }
        ])

        st.dataframe(
            rf_df,
            width="stretch",
            hide_index=True
        )

        st.caption(
            "Edit these parameters in the "
            "Dynamic Link Budget tab."
        )

    
    # ==========================================
    # COMMUNICATION CONSTRAINTS
    # ==========================================

    st.divider()
    st.subheader("Communication Constraints")

    st.write(
        "Configure the minimum requirements "
        "for usable satellite communication."
    )

    col1, col2 = st.columns(2)

    with col1:

        minimum_elevation = st.number_input(
            "Mission Minimum Elevation (°)",
            min_value=0.0,
            max_value=90.0,
            value=float(station.min_elevation_deg),
            step=1.0,
            key="mission_minimum_elevation"
        )

        minimum_margin = st.number_input(
            "Minimum Required Link Margin (dB)",
            min_value=0.0,
            max_value=100.0,
            value=0.0,
            step=0.5,
            key="mission_required_margin"
        )

        st.caption(
            "Additional margin required above "
            "the configured Eb/N₀ requirement."
        )

    with col2:

        direction_options = {
            "Uplink Only": CommunicationDirection.UPLINK,
            "Downlink Only": CommunicationDirection.DOWNLINK,
            "Bidirectional": CommunicationDirection.BIDIRECTIONAL
        }

        direction_label = st.selectbox(
            "Required Communication Direction",
            options=list(direction_options.keys()),
            index=2,
            key="mission_communication_direction"
        )

        enable_doppler = st.checkbox(
            "Enable Doppler Constraint",
            value=True,
            key="mission_enable_doppler"
        )

        tolerance_khz = st.number_input(
            "Mission Receiver Tolerance (± kHz)",
            min_value=0.0,
            max_value=1000000.0,
            value=float(
                st.session_state.get(
                    "doppler_receiver_tolerance",
                    25.0
                )
            ),
            step=1.0,
            disabled=not enable_doppler,
            key="mission_doppler_tolerance"
        )

    # ==========================================
    # VALIDATE COMMUNICATION REQUIREMENTS
    # ==========================================

    try:

        requirements = CommunicationRequirements(
            minimum_elevation_deg=minimum_elevation,
            required_margin_db=minimum_margin,
            doppler_tolerance_hz=(
                tolerance_khz * 1000
                if enable_doppler
                else None
            ),
            direction=direction_options[
                direction_label
            ]
        )

    except (ValueError, TypeError, OverflowError) as error:

        st.session_state.pop(
            "mission_timeline_result", None
        )

        st.error(
            f"Invalid communication constraints: {error}"
        )

        return

    # ==========================================
    # ACTIVE CONSTRAINT SUMMARY
    # ==========================================

    st.subheader("Active Communication Requirements")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Mission Elevation Mask",
        f"{requirements.minimum_elevation_deg:.2f}°"
    )

    col2.metric(
        "Required Minimum Margin",
        f"{requirements.required_margin_db:.2f} dB"
    )

    col3.metric(
        "Mission Doppler Tolerance",
        (
            f"±{requirements.doppler_tolerance_hz / 1000:.2f} kHz"
            if requirements.doppler_tolerance_hz is not None
            else "Disabled"
        )
    )

    col4.metric(
        "Communication Direction",
        direction_label
    )

    # ==========================================
    # EFFECTIVE EB/N0 REQUIREMENTS
    # ==========================================

    requirement_records = []

    for direction in requirements.required_directions:

        config = (
            uplink_config
            if direction == "uplink"
            else downlink_config
        )

        requirement_records.append({

            "Direction": direction.capitalize(),

            "Configured Eb/N₀ (dB)": (
                config.required_eb_n0_db
            ),

            "Additional Margin (dB)": (
                requirements.required_margin_db
            ),

            "Effective Minimum Eb/N₀ (dB)": (
                config.required_eb_n0_db
                + requirements.required_margin_db
            )
        })

    st.dataframe(
        pd.DataFrame(requirement_records),
        width="stretch",
        hide_index=True
    )

    if (
        requirements.minimum_elevation_deg
        != station.min_elevation_deg
    ):

        st.info(
            "The mission elevation mask differs "
            "from the ground station tracking mask. "
            "Mission availability uses the mission mask."
        )

    if not enable_doppler:

        st.warning(
            "Doppler constraints are disabled. "
            "Usable communication windows will "
            "be determined using geometric visibility "
            "and required link margins only."
        )

    elif tolerance_khz == 0:

        st.warning(
            "Zero receiver tolerance requires "
            "zero uncompensated Doppler shift. "
            "This may result in no positive-duration "
            "usable communication windows."
        )

    if (
        requirements.direction
        == CommunicationDirection.BIDIRECTIONAL
    ):

        st.caption(
            "Both uplink and downlink must satisfy "
            "all enabled communication constraints "
            "simultaneously."
        )

    else:

        st.caption(
            f"Only the {direction_label.lower()} "
            "communication requirements determine "
            "mission feasibility."
        )

    st.caption(
        "Changing any active communication constraint "
        "invalidates previous mission analysis results. "
        "Click Run Mission Analysis to recalculate."
    )

    # ==========================================
    # RESULT INVALIDATION
    # ==========================================

    mission_signature = (
        prediction_signature,
        uplink_config,
        downlink_config,
        requirements
    )

    saved_result = st.session_state.get(
        "mission_timeline_result"
    )

    if (
        saved_result is not None
        and saved_result["signature"] != mission_signature
    ):

        st.session_state.pop(
            "mission_timeline_result", None
        )

    # ==========================================
    # COMPUTATION LIMIT
    # ==========================================

    mission_ready = estimated_samples <= 25000

    if not mission_ready:

        st.session_state.pop(
            "mission_timeline_result", None
        )

        st.error(
            "Mission analysis exceeds the "
            "25,000-sample limit. Reduce the "
            "prediction duration or increase "
            "the time step."
        )

    # ==========================================
    # RUN MISSION ANALYSIS
    # ==========================================

    if st.button(
        "🚀 Run Mission Analysis",
        key="run_mission_timeline",
        type="primary",
        disabled=not mission_ready
    ):

        st.session_state.pop(
            "mission_timeline_result", None
        )

        try:

            with st.spinner(
                "Analyzing mission communication windows..."
            ):

                report = simulate_communication_windows(
                    tle,
                    station,
                    start_utc,
                    duration,
                    time_step,
                    uplink=uplink_config,
                    downlink=downlink_config,
                    requirements=requirements
                )

            st.session_state[
                "mission_timeline_result"
            ] = {
                "signature": mission_signature,
                "report": report
            }

        except (
            ValueError,
            TypeError,
            OverflowError
        ) as error:

            st.error(
                f"Mission analysis failed: {error}"
            )

    saved_result = st.session_state.get(
        "mission_timeline_result"
    )

    if saved_result is None:

        st.info(
            "Run Mission Analysis to generate "
            "the communication status timeline."
        )

        return

    report = saved_result["report"]

    st.success(
        "Mission communication analysis completed!"
    )

    # ==========================================
    # COMMUNICATION STATUS TIMELINE
    # ==========================================

    st.divider()
    st.subheader("Communication Status Timeline")

    st.write(
        "Compare geometric visibility with "
        "usable communication throughout "
        "the mission interval."
    )

    status_colors = {
        "Below Elevation Mask": "lightgray",
        "Insufficient Link Margin": "firebrick",
        "Doppler Limitation": "orange",
        "Multiple Constraints": "purple",
        "Usable Communication": "seagreen",
        "Unavailable Data": "dimgray",
        "Other Limitation": "brown"
    }

    timeline_records = []

    # --------------------------------------
    # USABLE COMMUNICATION WINDOWS
    # --------------------------------------

    for window in report.windows:

        timeline_records.append({
            "start": window.start_utc,
            "end": window.end_utc,
            "duration": window.duration_seconds,
            "pass_id": window.pass_id,
            "status": "Usable Communication",
            "factors": "None"
        })

    # --------------------------------------
    # UNAVAILABLE COMMUNICATION INTERVALS
    # --------------------------------------

    for interval in report.unavailable_intervals:

        timeline_records.append({
            "start": interval.start_utc,
            "end": interval.end_utc,
            "duration": interval.duration_seconds,
            "pass_id": interval.pass_id,
            "status": classify_interval(
                interval.limiting_factors
            ),
            "factors": format_factors(
                interval.limiting_factors
            )
        })

    timeline_records.sort(
        key=lambda item: item["start"]
    )

    timeline_fig = go.Figure()

    # --------------------------------------
    # GEOMETRIC VISIBILITY ROW
    # --------------------------------------

    timeline_fig.add_trace(
        go.Bar(
            x=[duration.total_seconds() * 1000],
            y=["Geometric Visibility"],
            base=[start_utc.isoformat()],
            orientation="h",
            marker_color="lightgray",
            name="No Confirmed Visibility",
            width=0.45,
            hoverinfo="skip"
        )
    )

    if report.passes:

        timeline_fig.add_trace(
            go.Bar(
                x=[
                    item.duration_seconds * 1000
                    for item in report.passes
                ],
                y=[
                    "Geometric Visibility"
                    for item in report.passes
                ],
                base=[
                    item.start_utc.isoformat()
                    for item in report.passes
                ],
                orientation="h",
                marker_color="royalblue",
                name="Geometrically Visible",
                width=0.45,
                customdata=[
                    [
                        item.pass_id,
                        item.start_utc.isoformat(),
                        item.end_utc.isoformat()
                    ]
                    for item in report.passes
                ],
                hovertemplate=(
                    "<b>Mission Pass %{customdata[0]}</b><br>"
                    "Start: %{customdata[1]}<br>"
                    "End: %{customdata[2]}"
                    "<extra></extra>"
                )
            )
        )

    # --------------------------------------
    # COMMUNICATION STATUS ROW
    # --------------------------------------

    for status, color in status_colors.items():

        intervals = [
            item for item in timeline_records
            if item["status"] == status
        ]

        if not intervals:
            continue

        timeline_fig.add_trace(
            go.Bar(
                x=[
                    item["duration"] * 1000
                    for item in intervals
                ],
                y=[
                    "Communication Status"
                    for item in intervals
                ],
                base=[
                    item["start"].isoformat()
                    for item in intervals
                ],
                orientation="h",
                name=status,
                marker_color=color,
                width=0.45,
                customdata=[
                    [
                        item["start"].isoformat(),
                        item["end"].isoformat(),
                        item["duration"] / 60,
                        (
                            str(item["pass_id"])
                            if item["pass_id"] is not None
                            else "Outside pass"
                        ),
                        item["factors"]
                    ]
                    for item in intervals
                ],
                hovertemplate=(
                    f"<b>{status}</b><br>"
                    "Start: %{customdata[0]}<br>"
                    "End: %{customdata[1]}<br>"
                    "Duration: %{customdata[2]:.3f} min<br>"
                    "Mission Pass: %{customdata[3]}<br>"
                    "Limiting Factors: %{customdata[4]}"
                    "<extra></extra>"
                )
            )
        )

    timeline_fig.update_layout(
        title="Mission Communication Status Timeline",
        barmode="overlay",
        template="plotly_white",
        height=450,

        xaxis=dict(
            type="date",
            title="Time (UTC)",
            range=[
                start_utc.isoformat(),
                end_utc.isoformat()
            ],
            rangeslider=dict(
                visible=True
            )
        ),

        yaxis=dict(
            title="",
            fixedrange=True,
            categoryorder="array",
            categoryarray=[
                "Communication Status",
                "Geometric Visibility"
            ]
        ),

        legend=dict(
            orientation="h",
            y=1.2
        ),

        margin=dict(
            t=140,
            b=30
        )
    )

    st.plotly_chart(
        timeline_fig,
        width="stretch",
        key="mission_communication_timeline"
    )

    # --------------------------------------
    # STATUS LEGEND
    # --------------------------------------

    st.caption(
        "All simultaneous limiting factors are "
        "retained in the timeline hover information. "
        "Invalid measurements are classified separately "
        "from known communication failures."
    )

    if not report.windows:

        st.warning(
            "No usable communication windows "
            "satisfy all enabled constraints."
        )

   
    # ==========================================
    # USABLE CONTACT SCHEDULE
    # ==========================================

    st.divider()
    st.subheader("Usable Contact Schedule")

    st.write(
        "Review communication windows satisfying "
        "all enabled geometric, RF and Doppler "
        "constraints."
    )

    # --------------------------------------
    # INDEX ADJACENT OUTAGE INTERVALS
    # --------------------------------------

    outages_by_start = {
        interval.start_utc: interval
        for interval in report.unavailable_intervals
    }

    outages_by_end = {
        interval.end_utc: interval
        for interval in report.unavailable_intervals
    }

    def boundary_conditions(window, at_start):

        if at_start:

            if window.partial_start:
                return "Mission Start Boundary"

            interval = outages_by_end.get(
                window.start_utc
            )

        else:

            if window.partial_end:
                return "Mission End Boundary"

            interval = outages_by_start.get(
                window.end_utc
            )

        if interval is None:
            return "Not Identified"

        return format_factors(
            interval.limiting_factors
        )

    # --------------------------------------
    # USABLE CONTACT WINDOWS
    # --------------------------------------

    if not report.windows:

        st.info(
            "No usable contact windows were found "
            "under the current communication constraints."
        )

        st.caption(
            "Review the communication status timeline "
            "to identify the limiting conditions."
        )

    else:

        schedule_records = []

        for window_id, window in enumerate(
            report.windows, start=1
        ):

            if window.partial_start and window.partial_end:
                window_status = "Partial Start and End"

            elif window.partial_start:
                window_status = "Partial Start"

            elif window.partial_end:
                window_status = "Partial End"

            else:
                window_status = "Complete"

            schedule_records.append({

                "Window No.": window_id,

                "Mission Pass": window.pass_id,

                "Communication Start (UTC)": (
                    window.start_utc.isoformat()
                ),

                "Communication End (UTC)": (
                    window.end_utc.isoformat()
                ),

                "Usable Duration (min)": round(
                    window.duration_seconds / 60, 3
                ),

                "Minimum Link Margin (dB)": round(
                    window.worst_case_margin_db, 3
                ),

                "Preceding Limiting Conditions": (
                    boundary_conditions(window, True)
                ),

                "Following Limiting Conditions": (
                    boundary_conditions(window, False)
                ),

                "Window Status": window_status
            })

        schedule_df = pd.DataFrame(
            schedule_records
        )

        st.dataframe(
            schedule_df,
            width="stretch",
            hide_index=True,
            column_config={

                "Window No.": (
                    st.column_config.NumberColumn(
                        format="%d"
                    )
                ),

                "Mission Pass": (
                    st.column_config.NumberColumn(
                        format="%d"
                    )
                ),

                "Usable Duration (min)": (
                    st.column_config.NumberColumn(
                        format="%.3f"
                    )
                ),

                "Minimum Link Margin (dB)": (
                    st.column_config.NumberColumn(
                        format="%.3f"
                    )
                )
            }
        )

        # --------------------------------------
        # CONTACT SCHEDULE SUMMARY
        # --------------------------------------

        partial_count = sum(
            window.partial_start or window.partial_end
            for window in report.windows
        )

        complete_count = (
            len(report.windows) - partial_count
        )

        usable_pass_count = len({
            window.pass_id
            for window in report.windows
        })

        col1, col2, col3, col4 = st.columns(4)

        col1.metric(
            "Usable Contact Windows",
            len(report.windows)
        )

        col2.metric(
            "Passes with Usable Contact",
            usable_pass_count
        )

        col3.metric(
            "Complete Contact Windows",
            complete_count
        )

        col4.metric(
            "Partial Contact Windows",
            partial_count
        )

        # --------------------------------------
        # EXPORT USABLE CONTACT SCHEDULE
        # --------------------------------------

        st.download_button(
            label="Download Usable Contact Schedule (CSV)",
            data=schedule_df.to_csv(
                index=False
            ).encode("utf-8"),
            file_name="satlink_usable_contact_schedule.csv",
            mime="text/csv",
            key="download_mission_contact_schedule"
        )

        if partial_count > 0:

            st.warning(
                "Some usable communication windows "
                "are clipped by the mission analysis "
                "start or end boundary."
            )

    # ==========================================
    # COMMUNICATION OUTAGE SCHEDULE
    # ==========================================

    st.divider()
    st.subheader("Communication Outage Schedule")

    visible_outages = [
        interval
        for interval in report.unavailable_intervals
        if interval.pass_id is not None
    ]

    if not visible_outages:

        st.info(
            "No communication outages were identified "
            "within the confirmed geometric passes."
        )

    else:

        outage_records = []

        for outage_id, interval in enumerate(
            visible_outages, start=1
        ):

            outage_records.append({

                "Outage No.": outage_id,

                "Mission Pass": interval.pass_id,

                "Outage Start (UTC)": (
                    interval.start_utc.isoformat()
                ),

                "Outage End (UTC)": (
                    interval.end_utc.isoformat()
                ),

                "Outage Duration (min)": round(
                    interval.duration_seconds / 60, 3
                ),

                "Primary Status": classify_interval(
                    interval.limiting_factors
                ),

                "All Limiting Factors": format_factors(
                    interval.limiting_factors
                )
            })

        outage_df = pd.DataFrame(
            outage_records
        )

        with st.expander(
            "View Communication Outages During Visible Passes"
        ):

            st.dataframe(
                outage_df,
                width="stretch",
                hide_index=True
            )

            st.download_button(
                label="Download Communication Outages (CSV)",
                data=outage_df.to_csv(
                    index=False
                ).encode("utf-8"),
                file_name="satlink_communication_outages.csv",
                mime="text/csv",
                key="download_mission_outages"
            )

        st.metric(
            "Communication Outage Intervals",
            len(visible_outages)
        )

    st.caption(
        "Usable windows satisfy all enabled "
        "communication constraints. Preceding and "
        "following limiting conditions describe "
        "adjacent unavailable intervals, not failures "
        "inside a usable window."
    )

    st.caption(
        "Mission pass IDs are generated by the "
        "communication availability engine and may "
        "differ from the refined pass prediction IDs."
    )

    
    # ==========================================
    # MISSION AVAILABILITY DASHBOARD
    # ==========================================

    st.divider()
    st.subheader("Mission Availability Dashboard")

    st.write(
        "Compare geometric satellite visibility "
        "with usable communication opportunities "
        "throughout the mission interval."
    )

    stats = report.statistics

    total_seconds = stats.simulation_duration_seconds
    visible_seconds = stats.geometric_visibility_seconds
    usable_seconds = stats.usable_communication_seconds

    non_visible_seconds = max(
        0.0,
        total_seconds - visible_seconds
    )

    unusable_visible_seconds = max(
        0.0,
        visible_seconds - usable_seconds
    )

    # ==========================================
    # MISSION DURATION METRICS
    # ==========================================

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Total Mission Duration",
        f"{total_seconds / 3600:.2f} hours"
    )

    col2.metric(
        "Geometric Visibility Duration",
        f"{visible_seconds / 60:.2f} min"
    )

    col3.metric(
        "Usable Communication Duration",
        f"{usable_seconds / 60:.2f} min"
    )

    # ==========================================
    # AVAILABILITY PERCENTAGES
    # ==========================================

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Mission Geometric Availability",
        f"{stats.geometric_availability_percent:.2f}%"
    )

    col2.metric(
        "Mission Communication Availability",
        f"{stats.communication_availability_percent:.2f}%"
    )

    col3.metric(
        "Usable Geometric Contact",
        f"{stats.usable_geometric_contact_percent:.2f}%"
    )

    # ==========================================
    # CONTACT WINDOW STATISTICS
    # ==========================================

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Total Mission Passes",
        len(report.passes)
    )

    col2.metric(
        "Average Usable Window",
        (
            f"{stats.average_window_seconds / 60:.2f} min"
            if stats.average_window_seconds is not None
            else "N/A"
        )
    )

    col3.metric(
        "Longest Usable Window",
        (
            f"{stats.longest_window_seconds / 60:.2f} min"
            if stats.longest_window_seconds is not None
            else "N/A"
        )
    )

    # ==========================================
    # GRAPH 1 - MISSION TIME DISTRIBUTION
    # ==========================================

    st.divider()
    st.subheader("Mission Time Distribution")

    if total_seconds > 0:

        mission_fig = go.Figure(
            go.Pie(
                labels=[
                    "Usable Communication",
                    "Visible but Unusable",
                    "No Confirmed Geometric Visibility"
                ],
                values=[
                    usable_seconds,
                    unusable_visible_seconds,
                    non_visible_seconds
                ],
                hole=0.60,
                marker=dict(
                    colors=[
                        "seagreen",
                        "firebrick",
                        "lightgray"
                    ]
                ),
                customdata=[
                    usable_seconds / 60,
                    unusable_visible_seconds / 60,
                    non_visible_seconds / 60
                ],
                hovertemplate=(
                    "%{label}<br>"
                    "Duration: %{customdata:.2f} min<br>"
                    "Percentage: %{percent}"
                    "<extra></extra>"
                ),
                textinfo="percent",
                sort=False
            )
        )

        mission_fig.update_layout(
            title="Mission Time Distribution",
            height=450,
            annotations=[
                dict(
                    text=(
                        f"{stats.communication_availability_percent:.2f}%"
                        "<br>Usable"
                    ),
                    x=0.5,
                    y=0.5,
                    showarrow=False,
                    font=dict(size=20)
                )
            ],
            legend=dict(
                orientation="h",
                y=-0.15
            )
        )

        st.plotly_chart(
            mission_fig,
            width="stretch",
            key="mission_time_distribution_chart"
        )

    else:

        st.info(
            "A positive mission duration is required "
            "to calculate mission availability."
        )

    # ==========================================
    # GRAPH 2 - AVAILABILITY COMPARISON
    # ==========================================

    availability_fig = go.Figure()

    availability_fig.add_trace(
        go.Bar(
            x=[
                "Geometric Availability",
                "Communication Availability"
            ],
            y=[
                stats.geometric_availability_percent,
                stats.communication_availability_percent
            ],
            marker_color=[
                "royalblue",
                "seagreen"
            ],
            text=[
                f"{stats.geometric_availability_percent:.2f}%",
                f"{stats.communication_availability_percent:.2f}%"
            ],
            textposition="auto",
            hovertemplate=(
                "%{x}: %{y:.2f}%"
                "<extra></extra>"
            )
        )
    )

    availability_fig.update_layout(
        title="Mission Availability Comparison",
        yaxis_title="Percentage of Total Mission Time (%)",
        template="plotly_white",
        height=400,
        showlegend=False
    )

    availability_fig.update_yaxes(
        rangemode="tozero"
    )

    st.plotly_chart(
        availability_fig,
        width="stretch",
        key="mission_availability_comparison_chart"
    )

    # ==========================================
    # GRAPH 3 - VISIBLE CONTACT UTILIZATION
    # ==========================================

    st.divider()
    st.subheader("Geometric Contact Utilization")

    if visible_seconds > 0:

        utilization_fig = go.Figure(
            go.Pie(
                labels=[
                    "Usable Contact",
                    "Unusable Contact"
                ],
                values=[
                    usable_seconds,
                    unusable_visible_seconds
                ],
                hole=0.65,
                marker=dict(
                    colors=[
                        "seagreen",
                        "firebrick"
                    ]
                ),
                textinfo="percent"
            )
        )

        utilization_fig.update_layout(
            title="Utilization of Geometric Contact Time",
            height=400,
            annotations=[
                dict(
                    text=(
                        f"{stats.usable_geometric_contact_percent:.2f}%"
                    ),
                    x=0.5,
                    y=0.5,
                    font=dict(size=26),
                    showarrow=False
                )
            ]
        )

        st.plotly_chart(
            utilization_fig,
            width="stretch",
            key="mission_contact_utilization_chart"
        )

    else:

        st.info(
            "No confirmed geometric contact time "
            "is available for utilization analysis."
        )

    # ==========================================
    # COMMUNICATION OUTAGE BREAKDOWN
    # ==========================================

    st.divider()
    st.subheader("Communication Outage Breakdown")

    outage_durations = {}

    for interval in report.unavailable_intervals:

        # Include only outages within confirmed
        # geometric passes.

        if interval.pass_id is None:
            continue

        status = classify_interval(
            interval.limiting_factors
        )

        outage_durations[status] = (
            outage_durations.get(status, 0.0)
            + interval.duration_seconds
        )

    if outage_durations:

        outage_fig = go.Figure()

        outage_fig.add_trace(
            go.Bar(
                x=[
                    seconds / 60
                    for seconds in outage_durations.values()
                ],
                y=list(outage_durations.keys()),
                orientation="h",
                marker_color=[
                    status_colors.get(status, "gray")
                    for status in outage_durations
                ],
                text=[
                    f"{seconds / 60:.2f} min"
                    for seconds in outage_durations.values()
                ],
                textposition="auto",
                hovertemplate=(
                    "%{y}<br>"
                    "Duration: %{x:.3f} min"
                    "<extra></extra>"
                )
            )
        )

        outage_fig.update_layout(
            title="Communication Outages During Visible Passes",
            xaxis_title="Outage Duration (min)",
            yaxis_title="Limiting Condition",
            template="plotly_white",
            height=400,
            showlegend=False
        )

        st.plotly_chart(
            outage_fig,
            width="stretch",
            key="mission_outage_breakdown_chart"
        )

    else:

        st.info(
            "No communication outages were identified "
            "within confirmed geometric passes."
        )

    
    # ==========================================
    # MISSION DURATION METRICS
    # ==========================================

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Total Mission Duration",
        f"{total_seconds / 3600:.2f} hours"
    )

    col2.metric(
        "Geometric Visibility Duration",
        f"{visible_seconds / 60:.2f} min"
    )

    col3.metric(
        "Usable Communication Duration",
        f"{usable_seconds / 60:.2f} min"
    )

    # ==========================================
    # AVAILABILITY PERCENTAGES
    # ==========================================

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Mission Geometric Availability",
        f"{stats.geometric_availability_percent:.2f}%"
    )

    col2.metric(
        "Mission Communication Availability",
        f"{stats.communication_availability_percent:.2f}%"
    )

    col3.metric(
        "Usable Geometric Contact",
        f"{stats.usable_geometric_contact_percent:.2f}%"
    )

    # ==========================================
    # CONTACT WINDOW STATISTICS
    # ==========================================

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Total Mission Passes",
        len(report.passes)
    )

    col2.metric(
        "Average Usable Window",
        (
            f"{stats.average_window_seconds / 60:.2f} min"
            if stats.average_window_seconds is not None
            else "N/A"
        )
    )

    col3.metric(
        "Longest Usable Window",
        (
            f"{stats.longest_window_seconds / 60:.2f} min"
            if stats.longest_window_seconds is not None
            else "N/A"
        )
    )

    # ==========================================
    # PASS RANKING
    # ==========================================

    st.divider()
    st.subheader("Pass Ranking")

    st.write(
        "Identify the most suitable satellite passes "
        "for communication based on mission "
        "performance requirements."
    )

    if not report.passes:

        st.info(
            "No geometric passes are available "
            "for ranking."
        )

    else:

        # --------------------------------------
        # RANKING CONFIGURATION
        # --------------------------------------

        ranking_options = {
            "Usable Communication Duration": (
                PassRanking.USABLE_DURATION
            ),
            "Worst-Case Link Margin": (
                PassRanking.WORST_CASE_MARGIN
            ),
            "Maximum Elevation": (
                PassRanking.MAX_ELEVATION
            ),
            "Geometric Contact Duration": (
                PassRanking.TOTAL_CONTACT_DURATION
            )
        }

        col1, col2 = st.columns(2)

        with col1:

            ranking_label = st.selectbox(
                "Rank Passes By",
                options=list(ranking_options.keys()),
                key="mission_pass_ranking"
            )

        with col2:

            usable_only = st.checkbox(
                "Show Only Passes with Usable Communication",
                value=False,
                key="mission_usable_passes_only"
            )

        candidate_passes = [
            contact
            for contact in report.passes
            if not usable_only
            or contact.usable_duration_seconds > 0
        ]

        ranked_passes = rank_passes(
            candidate_passes,
            ranking_options[ranking_label]
        )

        if not ranked_passes:

            st.info(
                "No passes satisfy the selected "
                "ranking filter."
            )

        else:

            # ==================================
            # RANKED PASS TABLE
            # ==================================

            ranking_records = []

            for rank, contact in enumerate(
                ranked_passes, start=1
            ):

                utilization = (
                    contact.usable_duration_seconds
                    / contact.duration_seconds * 100
                    if contact.duration_seconds > 0
                    else 0.0
                )

                ranking_records.append({

                    "Rank": rank,

                    "Mission Pass": contact.pass_id,

                    "Start (UTC)": (
                        contact.start_utc.isoformat()
                    ),

                    "End (UTC)": (
                        contact.end_utc.isoformat()
                    ),

                    "Geometric Duration (min)": round(
                        contact.duration_seconds / 60, 3
                    ),

                    "Usable Duration (min)": round(
                        contact.usable_duration_seconds / 60,
                        3
                    ),

                    "Contact Utilization (%)": round(
                        utilization, 3
                    ),

                    "Maximum Elevation (°)": round(
                        contact.max_elevation_deg, 3
                    ),

                    "Worst-Case Margin (dB)": (
                        round(
                            contact.worst_case_margin_db, 3
                        )
                        if contact.worst_case_margin_db
                        is not None
                        else None
                    ),

                    "Usable Windows": len(
                        contact.windows
                    )
                })

            ranking_df = pd.DataFrame(
                ranking_records
            )

            st.dataframe(
                ranking_df,
                width="stretch",
                hide_index=True
            )

            # ==================================
            # HIGHEST RANKED PASS
            # ==================================

            best_pass = ranked_passes[0]

            st.divider()
            st.subheader("Highest Ranked Pass")

            col1, col2, col3, col4 = st.columns(4)

            col1.metric(
                "Highest Ranked Mission Pass",
                f"Pass {best_pass.pass_id}"
            )

            col2.metric(
                "Ranked Pass Usable Duration",
                (
                    f"{best_pass.usable_duration_seconds / 60:.2f} min"
                )
            )

            col3.metric(
                "Ranked Pass Maximum Elevation",
                f"{best_pass.max_elevation_deg:.2f}°"
            )

            col4.metric(
                "Ranked Pass Worst-Case Margin",
                (
                    f"{best_pass.worst_case_margin_db:+.2f} dB"
                    if best_pass.worst_case_margin_db
                    is not None
                    else "N/A"
                )
            )

            st.write(
                "**Pass Start (UTC):**",
                best_pass.start_utc.isoformat()
            )

            st.write(
                "**Pass End (UTC):**",
                best_pass.end_utc.isoformat()
            )

            if best_pass.usable_duration_seconds <= 0:

                st.warning(
                    "The highest ranked pass has no "
                    "usable communication time under "
                    "the current constraints."
                )

            else:

                st.success(
                    f"Pass {best_pass.pass_id} ranks "
                    f"highest according to {ranking_label}."
                )

            # ==================================
            # PASS DURATION COMPARISON
            # ==================================

            st.divider()
            st.subheader("Ranked Pass Comparison")

            pass_labels = [
                f"Pass {contact.pass_id}"
                for contact in ranked_passes
            ]

            geometric_durations = [
                contact.duration_seconds / 60
                for contact in ranked_passes
            ]

            usable_durations = [
                contact.usable_duration_seconds / 60
                for contact in ranked_passes
            ]

            ranking_fig = go.Figure()

            ranking_fig.add_trace(
                go.Bar(
                    x=pass_labels,
                    y=geometric_durations,
                    name="Geometric Contact",
                    marker_color="royalblue",
                    hovertemplate=(
                        "%{x}<br>"
                        "Geometric Contact: %{y:.3f} min"
                        "<extra></extra>"
                    )
                )
            )

            ranking_fig.add_trace(
                go.Bar(
                    x=pass_labels,
                    y=usable_durations,
                    name="Usable Communication",
                    marker_color="seagreen",
                    hovertemplate=(
                        "%{x}<br>"
                        "Usable Communication: %{y:.3f} min"
                        "<extra></extra>"
                    )
                )
            )

            ranking_fig.update_layout(
                title="Ranked Satellite Pass Comparison",
                xaxis_title="Mission Pass (Ranked Order)",
                yaxis_title="Duration (min)",
                barmode="group",
                template="plotly_white",
                height=450,
                legend=dict(
                    orientation="h",
                    y=-0.2
                )
            )

            ranking_fig.update_xaxes(
                categoryorder="array",
                categoryarray=pass_labels
            )

            st.plotly_chart(
                ranking_fig,
                width="stretch",
                key="mission_ranked_pass_chart"
            )

            # ==================================
            # RANKING SCORE VISUALIZATION
            # ==================================

            score_attributes = {
                PassRanking.USABLE_DURATION: (
                    "usable_duration_seconds",
                    "min",
                    60
                ),
                PassRanking.WORST_CASE_MARGIN: (
                    "worst_case_margin_db",
                    "dB",
                    1
                ),
                PassRanking.MAX_ELEVATION: (
                    "max_elevation_deg",
                    "degrees",
                    1
                ),
                PassRanking.TOTAL_CONTACT_DURATION: (
                    "duration_seconds",
                    "min",
                    60
                )
            }

            attribute, unit, divisor = score_attributes[
                ranking_options[ranking_label]
            ]

            scores = []

            for contact in ranked_passes:

                value = getattr(contact, attribute)

                scores.append(
                    value / divisor
                    if value is not None
                    else None
                )

            score_fig = go.Figure(
                go.Bar(
                    x=scores,
                    y=pass_labels,
                    orientation="h",
                    marker_color=[
                        "seagreen" if i == 0
                        else "royalblue"
                        for i in range(len(ranked_passes))
                    ],
                    text=[
                        f"{value:.2f} {unit}"
                        if value is not None
                        else "N/A"
                        for value in scores
                    ],
                    textposition="auto"
                )
            )

            score_fig.update_layout(
                title=f"Pass Ranking by {ranking_label}",
                xaxis_title=f"Ranking Score ({unit})",
                yaxis_title="Mission Pass",
                template="plotly_white",
                height=max(
                    400,
                    min(1000, len(ranked_passes) * 35 + 100)
                ),
                showlegend=False
            )

            score_fig.update_yaxes(
                categoryorder="array",
                categoryarray=pass_labels,
                autorange="reversed"
            )

            st.plotly_chart(
                score_fig,
                width="stretch",
                key="mission_pass_ranking_score_chart"
            )

            # ==================================
            # EXPORT PASS RANKING
            # ==================================

            st.download_button(
                label="Download Pass Ranking (CSV)",
                data=ranking_df.to_csv(
                    index=False
                ).encode("utf-8"),
                file_name="satlink_pass_ranking.csv",
                mime="text/csv",
                key="download_mission_pass_ranking"
            )

    st.caption(
        "Passes are ranked in descending order "
        "using the selected criterion. Missing "
        "margin values rank last. Ties are resolved "
        "chronologically and then by mission pass ID."
    )

    st.caption(
        "Worst-case link margin is evaluated "
        "across the required communication directions "
        "within usable communication windows."
    )

    st.caption(
        "Ranking changes only the presentation "
        "of existing mission results and does not "
        "require orbital propagation to be repeated."
    )
