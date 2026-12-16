
import math
from datetime import UTC, datetime, timedelta

import streamlit as st
import pandas as pd
import plotly.graph_objects as go

from modules.orbit import (
    GroundStation,
    parse_tle,
    predict_passes,
)

from modules.orbit.pass_prediction import (
    PassPredictionError,
)
from modules.orbit import (
    propagate_orbit,
    track_orbit_samples,
)

from modules.dashboard.tracking_charts import (
    tracking_profile,
    pass_ground_track,
    pass_sky_plot,
)


def render_pass_prediction():

    st.header("🛰️ Satellite Pass Prediction")

    st.write(
        "Predict satellite visibility windows "
        "and analyze ground station contact "
        "opportunities over a selected time period."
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

        st.session_state.pop(
            "pass_prediction_result", None
        )

        st.warning(
            "Select a satellite and enter valid "
            "TLE data in the Orbital Simulation tab."
        )

        return

    satellite_name = satellite_config["name"]

    try:

        tle = parse_tle(
            satellite_config["line1"],
            satellite_config["line2"]
        )

        station = GroundStation(
            name=st.session_state.get(
                "ground_station_name",
                "SatLink Ground Station"
            ),
            latitude_deg=st.session_state.get(
                "ground_latitude", 13.35
            ),
            longitude_deg=st.session_state.get(
                "ground_longitude", 74.79
            ),
            altitude_m=st.session_state.get(
                "ground_station_altitude", 0.0
            ),
            min_elevation_deg=st.session_state.get(
                "minimum_elevation", 10.0
            )
        )

    except (ValueError, TypeError) as error:

        st.session_state.pop(
            "pass_prediction_result", None
        )

        st.error(f"Invalid configuration: {error}")
        return

    col1, col2 = st.columns(2)

    with col1:

        st.write("**Selected Satellite:**", satellite_name)

        st.write(
            "**NORAD Catalogue Number:**",
            tle.catalogue_number
        )

        st.write(
            "**TLE Epoch (UTC):**",
            tle.epoch_utc.isoformat()
        )

    with col2:

        st.write("**Ground Station:**", station.name)

        st.write(
            "**Latitude:**",
            f"{station.latitude_deg:.4f}°"
        )

        st.write(
            "**Longitude:**",
            f"{station.longitude_deg:.4f}°"
        )

        st.write(
            "**Station Altitude:**",
            f"{station.altitude_m:.2f} m"
        )

    st.caption(
        "Satellite and ground station settings are "
        "reused from the existing dashboard tabs."
    )

    # ==========================================
    # PASS PREDICTION CONTROLS
    # ==========================================

    st.divider()
    st.subheader("Pass Prediction Controls")

    date_col, time_col = st.columns(2)

    with date_col:

        prediction_date = st.date_input(
            "Prediction Start Date (UTC)",
            value=tle.epoch_utc.date(),
            key=f"prediction_date_{tle.epoch_utc.isoformat()}"
        )

    with time_col:

        prediction_time = st.time_input(
            "Prediction Start Time (UTC)",
            value=tle.epoch_utc.time().replace(
                microsecond=0
            ),
            step=timedelta(minutes=1),
            key=f"prediction_time_{tle.epoch_utc.isoformat()}"
        )

    start_utc = datetime.combine(
        prediction_date,
        prediction_time,
        tzinfo=UTC
    )

    duration_days = st.slider(
        "Prediction Duration (days)",
        min_value=1,
        max_value=7,
        value=1,
        key="prediction_duration_days"
    )

    st.metric(
        "Minimum Elevation Mask",
        f"{station.min_elevation_deg:.2f}°"
    )

    st.caption(
        "Change the minimum elevation mask in "
        "the Orbit & Ground Station tab."
    )

    resolution = st.select_slider(
        "Prediction Resolution (seconds)",
        options=[10, 15, 20, 30],
        value=30,
        key="prediction_resolution"
    )

    duration = timedelta(days=duration_days)

    time_step = timedelta(seconds=resolution)

    effective_step = min(
        resolution,
        30,
        tle.orbital_period_minutes * 60 / 120
    )

    estimated_samples = math.ceil(
        duration.total_seconds() / effective_step
    ) + 1

    end_utc = start_utc + duration

    # ==========================================
    # PREDICTION SUMMARY
    # ==========================================

    summary_col1, summary_col2 = st.columns(2)

    summary_col1.metric(
        "Prediction Duration",
        f"{duration_days * 24} hours"
    )

    summary_col2.metric(
        "Estimated Initial Samples",
        estimated_samples
    )

    st.write(
        "**Prediction End (UTC):**",
        end_utc.isoformat()
    )

    st.caption(
        f"Effective initial scan step: "
        f"{effective_step:.2f} seconds. "
        "The backend performs additional event "
        "refinement calculations."
    )

    if abs(
        (start_utc - tle.epoch_utc).total_seconds()
    ) > 7 * 86400 or abs(
        (end_utc - tle.epoch_utc).total_seconds()
    ) > 7 * 86400:

        st.warning(
            "Part of the prediction interval is more "
            "than seven days from the TLE epoch. "
            "Prediction accuracy may be reduced."
        )

    # ==========================================
    # RESULT INVALIDATION
    # ==========================================

    signature = (
        satellite_name,
        tle.line1,
        tle.line2,
        station,
        start_utc,
        duration,
        time_step
    )

    saved_result = st.session_state.get(
        "pass_prediction_result"
    )

    if (
        saved_result is not None
        and saved_result["signature"] != signature
    ):

        st.session_state.pop(
            "pass_prediction_result", None
        )

    # ==========================================
    # COMPUTATION LIMIT
    # ==========================================

    prediction_ready = estimated_samples <= 25000

    if not prediction_ready:

        st.session_state.pop(
            "pass_prediction_result", None
        )

        st.error(
            "Prediction exceeds the initial "
            "25,000-sample limit. Reduce the "
            "duration or increase the time step."
        )

    # ==========================================
    # RUN PASS PREDICTION
    # ==========================================

    run_prediction = st.button(
        "🚀 Run Pass Prediction",
        key="run_pass_prediction",
        type="primary",
        disabled=not prediction_ready
    )

    if run_prediction:

        st.session_state.pop(
            "pass_prediction_result", None
        )

        try:

            with st.spinner(
                "Predicting satellite contact windows..."
            ):

                prediction = predict_passes(
                    tle,
                    station,
                    start_utc=start_utc,
                    duration=duration,
                    time_step=time_step
                )

            st.session_state[
                "pass_prediction_result"
            ] = {
                "signature": signature,
                "prediction": prediction
            }

        except (
            PassPredictionError,
            ValueError,
            OverflowError
        ) as error:

            st.error(
                f"Pass prediction failed: {error}"
            )

    saved_result = st.session_state.get(
        "pass_prediction_result"
    )

    if saved_result is None:

        st.info(
            "Run the pass prediction to generate "
            "satellite contact windows."
        )

        return

    prediction = saved_result["prediction"]

    st.success(
        f"Prediction completed. "
        f"{len(prediction.windows)} contact windows found."
    )

    
    # ==========================================
    # SATELLITE PASS SCHEDULE
    # ==========================================

    st.divider()
    st.subheader("Satellite Pass Schedule")

    st.write(
        "Predicted geometric contact windows "
        "for the selected satellite and ground station."
    )

    windows = prediction.windows

    def format_utc(timestamp):

        if timestamp is None:
            return "Outside prediction interval"

        return timestamp.strftime(
            "%Y-%m-%d %H:%M:%S"
        )

    if not windows:

        st.info(
            "No satellite passes were detected above "
            "the configured elevation mask during "
            "the selected prediction interval."
        )

    else:

        schedule_records = []

        for window in windows:

            schedule_records.append({

                "Pass No.": window.pass_id,

                "AOS (UTC)": format_utc(
                    window.aos_utc
                ),

                "LOS (UTC)": format_utc(
                    window.los_utc
                ),

                "Maximum Elevation Time (UTC)": format_utc(
                    window.max_elevation_utc
                ),

                "Maximum Elevation (°)": round(
                    window.max_elevation_deg, 2
                ),

                "Contact Duration (min)": round(
                    window.duration_seconds / 60, 2
                ),

                "Minimum Slant Range (km)": round(
                    window.min_slant_range_km, 2
                ),

                "TCA (UTC)": format_utc(
                    window.tca_utc
                ),

                "Contact Start (UTC)": format_utc(
                    window.start_utc
                ),

                "Contact End (UTC)": format_utc(
                    window.end_utc
                ),

                "Pass Status": (
                    "Complete"
                    if window.is_complete
                    else "Partial"
                )
            })

        schedule_df = pd.DataFrame(
            schedule_records
        )

        st.dataframe(
            schedule_df,
            width="stretch",
            hide_index=True,
            column_config={

                "Pass No.": st.column_config.NumberColumn(
                    format="%d"
                ),

                "Maximum Elevation (°)": (
                    st.column_config.NumberColumn(
                        format="%.2f"
                    )
                ),

                "Contact Duration (min)": (
                    st.column_config.NumberColumn(
                        format="%.2f"
                    )
                ),

                "Minimum Slant Range (km)": (
                    st.column_config.NumberColumn(
                        format="%.2f"
                    )
                )
            }
        )

        # --------------------------------------
        # PASS SCHEDULE SUMMARY
        # --------------------------------------

        complete_count = sum(
            window.is_complete
            for window in windows
        )

        partial_count = (
            len(windows) - complete_count
        )

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Scheduled Passes",
            len(windows)
        )

        col2.metric(
            "Complete Passes",
            complete_count
        )

        col3.metric(
            "Partial Passes",
            partial_count
        )

        # --------------------------------------
        # EXPORT PASS SCHEDULE
        # --------------------------------------

        csv_data = schedule_df.to_csv(
            index=False
        ).encode("utf-8")

        st.download_button(
            label="Download Pass Schedule (CSV)",
            data=csv_data,
            file_name="satlink_pass_schedule.csv",
            mime="text/csv",
            key="download_pass_schedule"
        )

        if partial_count > 0:

            st.warning(
                "Some passes extend beyond the "
                "prediction interval. Their contact "
                "durations are clipped to the selected "
                "prediction start and end times."
            )

    st.caption(
        "AOS and LOS represent geometric crossings "
        "of the configured elevation mask. "
        "TCA represents the time of closest approach. "
        "Maximum elevation and minimum slant range "
        "are calculated independently."
    )

   
    # ==========================================
    # CONTACT WINDOW TIMELINE
    # ==========================================

    st.divider()
    st.subheader("Contact Window Timeline")

    st.write(
        "Visualize predicted satellite contact windows "
        "throughout the selected prediction interval."
    )

    timeline_fig = go.Figure()

    # --------------------------------------
    # FULL PREDICTION INTERVAL
    # --------------------------------------

    timeline_fig.add_trace(
        go.Bar(
            x=[duration.total_seconds() * 1000],
            y=["Ground Station Contact"],
            base=[start_utc.isoformat()],
            orientation="h",
            name="No Geometric Visibility",
            marker=dict(
                color="lightgray"
            ),
            width=0.45,
            hoverinfo="skip"
        )
    )

    # --------------------------------------
    # COMPLETE AND PARTIAL CONTACT WINDOWS
    # --------------------------------------

    for complete, color, label in [
        (True, "seagreen", "Complete Pass"),
        (False, "orange", "Partial Pass")
    ]:

        selected_windows = [
            window for window in windows
            if window.is_complete == complete
        ]

        if not selected_windows:
            continue

        timeline_fig.add_trace(
            go.Bar(
                x=[
                    window.duration_seconds * 1000
                    for window in selected_windows
                ],
                y=[
                    "Ground Station Contact"
                    for window in selected_windows
                ],
                base=[
                    window.start_utc.isoformat()
                    for window in selected_windows
                ],
                orientation="h",
                name=label,
                marker=dict(
                    color=color,
                    line=dict(
                        color=color,
                        width=1
                    )
                ),
                width=0.45,
                text=[
                    f"Pass {window.pass_id}"
                    for window in selected_windows
                ],
                textposition="none",
                customdata=[
                    [
                        window.pass_id,
                        window.start_utc.isoformat(),
                        window.end_utc.isoformat(),
                        window.duration_seconds / 60,
                        window.max_elevation_deg,
                        window.min_slant_range_km
                    ]
                    for window in selected_windows
                ],
                hovertemplate=(
                    "<b>Pass %{customdata[0]}</b><br>"
                    "Start: %{customdata[1]}<br>"
                    "End: %{customdata[2]}<br>"
                    "Duration: %{customdata[3]:.2f} min<br>"
                    "Maximum Elevation: "
                    "%{customdata[4]:.2f}°<br>"
                    "Minimum Slant Range: "
                    "%{customdata[5]:.2f} km"
                    "<extra></extra>"
                )
            )
        )

    # --------------------------------------
    # TIMELINE CONFIGURATION
    # --------------------------------------

    timeline_fig.update_layout(
        title=f"{satellite_name} — Contact Windows",
        barmode="overlay",
        template="plotly_white",
        height=350,
        dragmode="zoom",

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
            fixedrange=True
        ),

        legend=dict(
            orientation="h",
            y=1.15
        ),

        margin=dict(
            l=20,
            r=20,
            t=100,
            b=20
        )
    )

    st.plotly_chart(
        timeline_fig,
        width="stretch",
        key="pass_contact_timeline"
    )

    # --------------------------------------
    # CONTACT WINDOW SUMMARY
    # --------------------------------------

    total_contact_seconds = (
        prediction.statistics.total_contact_seconds
    )

    non_contact_seconds = max(
        0.0,
        duration.total_seconds() - total_contact_seconds
    )

    contact_col, gap_col = st.columns(2)

    contact_col.metric(
        "Total Contact Time",
        f"{total_contact_seconds / 60:.2f} min"
    )

    gap_col.metric(
        "Total Non-Contact Time",
        f"{non_contact_seconds / 3600:.2f} hours"
    )

    if not windows:

        st.info(
            "No contact windows occur during "
            "the selected prediction interval."
        )

    st.caption(
        "Green represents complete geometric passes. "
        "Orange represents partial passes clipped "
        "by prediction boundaries. Grey represents "
        "periods without geometric visibility."
    )

    
    # ==========================================
    # INDIVIDUAL PASS ANALYSIS
    # ==========================================

    st.divider()
    st.subheader("Individual Pass Analysis")

    if not windows:

        st.info(
            "No predicted passes are available "
            "for individual analysis."
        )

    else:

        selected_pass_id = st.selectbox(
            "Select Satellite Pass",
            options=[
                window.pass_id
                for window in windows
            ],
            format_func=lambda pass_id: (
                f"Pass {pass_id}"
            ),
            key="selected_prediction_pass"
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

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Pass Maximum Elevation",
            f"{selected_pass.max_elevation_deg:.2f}°"
        )

        col2.metric(
            "Pass Contact Duration",
            f"{selected_pass.duration_seconds / 60:.2f} min"
        )

        col3.metric(
            "Pass Minimum Slant Range",
            f"{selected_pass.min_slant_range_km:.2f} km"
        )

        if not selected_pass.is_complete:

            st.warning(
                "This is a partial pass clipped "
                "by the prediction interval."
            )

        pass_duration = (
            selected_pass.end_utc
            - selected_pass.start_utc
        )

        # Use a fine step while limiting the number
        # of samples for unusually long contacts.
        pass_step = timedelta(
            seconds=max(
                5,
                math.ceil(
                    pass_duration.total_seconds() / 2000
                )
            )
        )

        try:

            with st.spinner(
                "Generating individual pass profiles..."
            ):

                pass_orbit_samples = propagate_orbit(
                    tle,
                    start_utc=selected_pass.start_utc,
                    duration=pass_duration,
                    time_step=pass_step
                )

                pass_tracking_samples = track_orbit_samples(
                    pass_orbit_samples,
                    station
                )

            failed_samples = sum(
                sample.error_code != 0
                for sample in pass_tracking_samples
            )

            if failed_samples:

                st.warning(
                    f"{failed_samples} tracking samples "
                    "failed during pass analysis."
                )

            if any(
                sample.error_code == 0
                for sample in pass_tracking_samples
            ):

                elevation_fig = tracking_profile(
                    pass_tracking_samples,
                    "elevation_deg",
                    "Pass Elevation vs. Time",
                    "Elevation (degrees)",
                    mask=station.min_elevation_deg
                )

                azimuth_fig = tracking_profile(
                    pass_tracking_samples,
                    "azimuth_deg",
                    "Pass Azimuth vs. Time",
                    "Azimuth (degrees)"
                )

                range_fig = tracking_profile(
                    pass_tracking_samples,
                    "slant_range_km",
                    "Pass Slant Range vs. Time",
                    "Slant Range (km)"
                )

                st.plotly_chart(
                    elevation_fig,
                    width="stretch",
                    key="pass_elevation_profile"
                )

                st.plotly_chart(
                    azimuth_fig,
                    width="stretch",
                    key="pass_azimuth_profile"
                )

                st.plotly_chart(
                    range_fig,
                    width="stretch",
                    key="pass_range_profile"
                )

                st.plotly_chart(
                    pass_ground_track(
                        pass_orbit_samples,
                        station
                    ),
                    width="stretch",
                    key="individual_pass_ground_track"
                )

                st.plotly_chart(
                    pass_sky_plot(
                        pass_tracking_samples,
                        station
                    ),
                    width="stretch",
                    key="individual_pass_sky_plot"
                )

                st.caption(
                    f"Pass visualization time step: "
                    f"{pass_step.total_seconds():.0f} seconds. "
                    "Schedule metrics use the backend's "
                    "refined event calculations."
                )

            else:

                st.error(
                    "No valid tracking measurements "
                    "were generated for this pass."
                )

        except (ValueError, OverflowError) as error:

            st.error(
                f"Individual pass analysis failed: {error}"
            )

   
    # ==========================================
    # MISSION AVAILABILITY STATISTICS
    # ==========================================

    st.divider()
    st.subheader("Mission Availability Statistics")

    st.write(
        "Evaluate the total geometric contact "
        "opportunities throughout the prediction period."
    )

    stats = prediction.statistics

    # --------------------------------------
    # CONTACT STATISTICS
    # --------------------------------------

    col1, col2, col3 = st.columns(3)

    with col1:

        st.metric(
            "Total Predicted Passes",
            stats.window_count
        )

        st.metric(
            "Cumulative Contact Duration",
            f"{stats.total_contact_seconds / 60:.2f} min"
        )

    with col2:

        st.metric(
            "Average Pass Duration",
            (
                f"{stats.average_duration_seconds / 60:.2f} min"
                if stats.average_duration_seconds is not None
                else "N/A"
            )
        )

        st.metric(
            "Longest Pass Duration",
            (
                f"{stats.longest_duration_seconds / 60:.2f} min"
                if stats.longest_duration_seconds is not None
                else "N/A"
            )
        )

    with col3:

        st.metric(
            "Maximum Observed Elevation",
            f"{stats.max_observed_elevation_deg:.2f}°"
        )

        st.metric(
            "Geometric Availability",
            f"{stats.visibility_percent:.2f}%"
        )

    # --------------------------------------
    # ADDITIONAL PASS INFORMATION
    # --------------------------------------

    st.divider()

    extra_col1, extra_col2 = st.columns(2)

    with extra_col1:

        st.metric(
            "Shortest Pass Duration",
            (
                f"{stats.shortest_duration_seconds / 60:.2f} min"
                if stats.shortest_duration_seconds is not None
                else "N/A"
            )
        )

    with extra_col2:

        st.metric(
            "Longest Pass ID",
            (
                f"Pass {stats.longest_pass_id}"
                if stats.longest_pass_id is not None
                else "N/A"
            )
        )

    # --------------------------------------
    # GEOMETRIC AVAILABILITY CHART
    # --------------------------------------

    contact_seconds = stats.total_contact_seconds

    total_seconds = duration.total_seconds()

    non_contact_seconds = max(
        0.0,
        total_seconds - contact_seconds
    )

    availability_fig = go.Figure(
        go.Pie(
            labels=[
                "Geometric Contact",
                "No Geometric Contact"
            ],
            values=[
                contact_seconds,
                non_contact_seconds
            ],
            hole=0.65,
            marker=dict(
                colors=[
                    "seagreen",
                    "lightgray"
                ]
            ),
            customdata=[
                contact_seconds / 60,
                non_contact_seconds / 60
            ],
            hovertemplate=(
                "%{label}<br>"
                "Duration: %{customdata:.2f} min<br>"
                "Percentage: %{percent}"
                "<extra></extra>"
            ),
            textinfo="percent"
        )
    )

    availability_fig.update_layout(
        title="Geometric Contact Availability",
        height=400,
        annotations=[
            dict(
                text=f"{stats.visibility_percent:.2f}%",
                x=0.5,
                y=0.5,
                font=dict(size=26),
                showarrow=False
            )
        ],
        legend=dict(
            orientation="h",
            y=-0.1
        )
    )

    st.plotly_chart(
        availability_fig,
        width="stretch",
        key="mission_geometric_availability"
    )

    if stats.window_count == 0:

        st.info(
            "No geometric contact opportunities "
            "were detected during the prediction interval."
        )

    st.caption(
        "Availability represents the percentage of "
        "prediction time during which the satellite "
        "meets the ground station's elevation mask. "
        "Partial passes contribute only their contact "
        "duration within the prediction interval."
    )

    st.warning(
        "Geometric availability does not guarantee "
        "communication availability. Actual radio "
        "contact also depends on received power, "
        "link margin, antenna performance and "
        "propagation losses."
    )

