from datetime import datetime, timedelta, UTC
import math
import streamlit as st

from modules.orbit import parse_tle, propagate_orbit
import plotly.graph_objects as go


# Historical ISS example TLE
ISS_LINE_1 = (
    "1 25544U 98067A   14020.93268519  "
    ".00009878  00000-0  18200-3 0  5082"
)

ISS_LINE_2 = (
    "2 25544  51.6498 109.4756 0003572  "
    "55.9686 274.8005 15.49815350868473"
)


def render_orbital_simulation():

    st.header("🛰️ Orbital Simulation")

    st.write(
        "Simulate satellite motion using Two-Line "
        "Element (TLE) data and visualize the "
        "satellite's ground track over time."
    )

    # ==========================================
    # SATELLITE CONFIGURATION
    # ==========================================

    st.divider()
    st.subheader("Satellite Configuration")

    satellite_source = st.selectbox(
        "Select Satellite",
        [
            "ISS (Historical Example)",
            "Custom Satellite (Manual TLE)"
        ],
        key="simulation_satellite_source"
    )

    if satellite_source == "ISS (Historical Example)":

        satellite_name = "International Space Station (ISS)"

        line1 = ISS_LINE_1
        line2 = ISS_LINE_2

        st.info(
            "This bundled ISS TLE is historical example "
            "data from January 2014. It is not intended "
            "for tracking the current ISS position."
        )

        st.code(
            line1 + "\n" + line2,
            language="text"
        )

    else:

        satellite_name = st.text_input(
            "Satellite Name",
            value="Custom Satellite",
            key="simulation_satellite_name"
        )

        line1 = st.text_area(
            "TLE Line 1",
            height=100,
            key="simulation_tle_line1"
        )

        line2 = st.text_area(
            "TLE Line 2",
            height=100,
            key="simulation_tle_line2"
        )

    # ==========================================
    # TLE VALIDATION
    # ==========================================

    tle = None

    if not satellite_name.strip():

        st.error("Satellite name cannot be empty.")

    elif not line1 or not line2:

        st.warning("Please enter both TLE lines.")

    else:

        try:

            tle = parse_tle(line1, line2)

            st.success(
                "TLE data validated successfully!"
            )

            col1, col2 = st.columns(2)

            with col1:
                st.metric(
                    "NORAD Catalogue Number",
                    tle.catalogue_number
                )

            with col2:
                st.metric(
                    "TLE Epoch (UTC)",
                    tle.epoch_utc.strftime(
                        "%Y-%m-%d %H:%M:%S"
                    )
                )

        except (ValueError, TypeError) as error:

            st.error(f"Invalid TLE: {error}")

    
    # Share validated satellite configuration
    # with the other dashboard tabs.

    if tle is not None:

        st.session_state["shared_satellite_config"] = {
            "name": satellite_name,
            "line1": tle.line1,
            "line2": tle.line2
        }

    else:

        st.session_state.pop(
            "shared_satellite_config", None
        )


    # ==========================================
    # SIMULATION CONTROLS
    # ==========================================

    st.divider()
    st.subheader("Simulation Controls")

    start_utc = None
    simulation_duration = None
    simulation_step = None
    simulation_ready = False

    if tle is None:

        st.warning(
            "Enter valid TLE data to configure the simulation."
        )

    else:

        epoch = tle.epoch_utc

        st.caption(
            "The default simulation start time is based "
            "on the selected TLE epoch."
        )

        date_col, time_col = st.columns(2)

        with date_col:

            start_date = st.date_input(
                "Simulation Start Date (UTC)",
                value=epoch.date(),
                key=f"simulation_date_{epoch.isoformat()}"
            )

        with time_col:

            start_time = st.time_input(
                "Simulation Start Time (UTC)",
                value=epoch.time().replace(microsecond=0),
                step=timedelta(seconds=60),
                key=f"simulation_time_{epoch.isoformat()}"
            )

        start_utc = datetime.combine(
            start_date,
            start_time,
            tzinfo=UTC
        )

        # --------------------------------------
        # SIMULATION DURATION
        # --------------------------------------

        duration_mode = st.radio(
            "Simulation Duration Mode",
            [
                "One Orbital Period",
                "Custom Duration"
            ],
            horizontal=True,
            key="simulation_duration_mode"
        )

        if duration_mode == "One Orbital Period":

            duration_minutes = tle.orbital_period_minutes

            st.metric(
                "Simulation Duration",
                f"{duration_minutes:.2f} minutes"
            )

        else:

            duration_minutes = st.number_input(
                "Simulation Duration (minutes)",
                min_value=1.0,
                max_value=1440.0,
                value=120.0,
                step=10.0,
                key="simulation_duration_minutes"
            )

        # --------------------------------------
        # TIME STEP
        # --------------------------------------

        time_step_seconds = st.select_slider(
            "Simulation Time Step (seconds)",
            options=[10, 30, 60, 120, 300, 600],
            value=60,
            key="simulation_time_step"
        )

        simulation_duration = timedelta(
            minutes=duration_minutes
        )

        simulation_step = timedelta(
            seconds=time_step_seconds
        )

        end_utc = start_utc + simulation_duration

        sample_count = math.ceil(
            simulation_duration.total_seconds()
            / time_step_seconds
        ) + 1

        # --------------------------------------
        # SIMULATION SUMMARY
        # --------------------------------------

        st.divider()
        st.subheader("Simulation Summary")

        summary_col1, summary_col2 = st.columns(2)

        with summary_col1:

            st.metric(
                "Simulation Duration",
                f"{duration_minutes / 60:.2f} hours"
            )

            st.metric(
                "Time Step",
                f"{time_step_seconds} seconds"
            )

        with summary_col2:

            st.metric(
                "Estimated Position Samples",
                sample_count
            )

            st.metric(
                "Simulation End (UTC)",
                end_utc.strftime("%Y-%m-%d %H:%M:%S")
            )

        epoch_difference = abs(
            (start_utc - epoch).total_seconds()
        ) / 86400

        if epoch_difference > 7:

            st.warning(
                "The simulation start time is more than "
                "7 days away from the TLE epoch. "
                "Orbital prediction accuracy may be reduced."
            )

        if duration_minutes > 1440:

            st.error(
                "Simulation duration cannot exceed 24 hours."
            )

        elif sample_count > 10000:

            st.error(
                "Too many simulation samples. "
                "Increase the time step."
            )

        else:

            simulation_ready = True

            st.success(
                "Simulation configuration is ready!"
            )


    
    # ==========================================
    # ORBITAL INFORMATION
    # ==========================================

    st.divider()
    st.subheader("Orbital Information")

    if tle is None:

        st.info(
            "Enter valid TLE data to display "
            "orbital information."
        )

    else:

        st.markdown(f"### {satellite_name}")

        col1, col2, col3 = st.columns(3)

        with col1:

            st.metric(
                "Orbital Inclination",
                f"{tle.inclination_deg:.4f}°",
                help="Angle between the orbital plane "
                     "and Earth's equatorial plane."
            )

            st.metric(
                "Eccentricity",
                f"{tle.eccentricity:.7f}",
                help="Describes the shape of the orbit."
            )

        with col2:

            st.metric(
                "Mean Motion",
                f"{tle.mean_motion_rev_per_day:.4f} rev/day"
            )

            st.metric(
                "Orbital Period",
                f"{tle.orbital_period_minutes:.2f} min"
            )

        with col3:

            st.metric(
                "RAAN",
                f"{tle.raan_deg:.4f}°",
                help="Right Ascension of the Ascending Node."
            )

            st.metric(
                "Argument of Perigee",
                f"{tle.argument_of_perigee_deg:.4f}°"
            )

        st.divider()

        extra_col1, extra_col2 = st.columns(2)

        with extra_col1:

            st.metric(
                "Mean Anomaly",
                f"{tle.mean_anomaly_deg:.4f}°"
            )

        with extra_col2:

            st.metric(
                "BSTAR Drag Term",
                f"{tle.bstar:.6e}"
            )

        st.write(
            "**TLE Epoch (UTC):**",
            tle.epoch_utc.strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        )

        st.caption(
            "Orbital parameters are mean elements "
            "extracted from the supplied TLE. "
            "They are not instantaneous osculating "
            "orbital elements."
        )


    
    # ==========================================
    # SATELLITE GROUND TRACK
    # ==========================================

    st.divider()
    st.subheader("Satellite Ground Track")

    st.write(
        "Visualize the satellite's propagated "
        "position over the Earth's surface."
    )

    if not simulation_ready:

        st.session_state.pop("orbit_simulation_result", None)

        st.warning(
            "Configure a valid simulation before "
            "generating the ground track."
        )

    else:

        simulation_signature = (
            satellite_name,
            tle.line1,
            tle.line2,
            start_utc,
            simulation_duration,
            simulation_step
        )

        saved_result = st.session_state.get(
            "orbit_simulation_result"
        )

        # Remove outdated simulation results
        if (
            saved_result is not None
            and saved_result["signature"] != simulation_signature
        ):
            st.session_state.pop(
                "orbit_simulation_result", None
            )

        run_simulation = st.button(
            "🚀 Run Orbital Simulation",
            key="run_orbital_simulation",
            type="primary"
        )

        if run_simulation:

            st.session_state.pop(
                "orbit_simulation_result", None
            )

            try:

                with st.spinner(
                    "Propagating satellite orbit..."
                ):

                    samples = propagate_orbit(
                        tle,
                        start_utc=start_utc,
                        duration=simulation_duration,
                        time_step=simulation_step
                    )

                st.session_state[
                    "orbit_simulation_result"
                ] = {
                    "signature": simulation_signature,
                    "samples": samples
                }

            except (ValueError, OverflowError) as error:

                st.error(
                    f"Orbital simulation error: {error}"
                )

        saved_result = st.session_state.get(
            "orbit_simulation_result"
        )

        if saved_result is not None:

            samples = saved_result["samples"]

            valid_samples = [
                sample for sample in samples
                if sample.error_code == 0
                and sample.latitude_deg is not None
                and sample.longitude_deg is not None
            ]

            failed_count = len(samples) - len(valid_samples)

            if failed_count:

                st.warning(
                    f"{failed_count} propagation samples failed."
                )

            if not valid_samples:

                st.error(
                    "No valid satellite positions were generated."
                )

            else:

                latitudes = []
                longitudes = []
                timestamps = []

                previous_longitude = None

                # Split the track at longitude crossings
                # and failed propagation samples.
                for sample in samples:

                    if (
                        sample.error_code != 0
                        or sample.latitude_deg is None
                        or sample.longitude_deg is None
                    ):

                        latitudes.append(None)
                        longitudes.append(None)
                        timestamps.append(None)

                        previous_longitude = None
                        continue

                    latitude = sample.latitude_deg
                    longitude = sample.longitude_deg

                    if (
                        previous_longitude is not None
                        and abs(
                            longitude - previous_longitude
                        ) > 180
                    ):

                        latitudes.append(None)
                        longitudes.append(None)
                        timestamps.append(None)

                    latitudes.append(latitude)
                    longitudes.append(longitude)

                    timestamps.append(
                        sample.timestamp_utc.strftime(
                            "%Y-%m-%d %H:%M:%S UTC"
                        )
                    )

                    previous_longitude = longitude

                # ----------------------------------
                # CREATE THE WORLD MAP
                # ----------------------------------

                ground_track = go.Figure()

                ground_track.add_trace(
                    go.Scattergeo(
                        lat=latitudes,
                        lon=longitudes,
                        mode="lines+markers",
                        name="Satellite Ground Track",
                        line=dict(
                            width=2,
                            color="royalblue"
                        ),
                        marker=dict(size=3),
                        text=timestamps,
                        connectgaps=False,
                        hovertemplate=(
                            "Latitude: %{lat:.3f}°<br>"
                            "Longitude: %{lon:.3f}°<br>"
                            "%{text}<extra></extra>"
                        )
                    )
                )

                # ----------------------------------
                # START AND END MARKERS
                # ----------------------------------

                start_sample = valid_samples[0]
                end_sample = valid_samples[-1]

                for sample, label, color in [
                    (
                        start_sample,
                        "First Valid Position",
                        "green"
                    ),
                    (
                        end_sample,
                        "Last Valid Position",
                        "red"
                    )
                ]:

                    ground_track.add_trace(
                        go.Scattergeo(
                            lat=[sample.latitude_deg],
                            lon=[sample.longitude_deg],
                            mode="markers",
                            name=label,
                            marker=dict(
                                size=12,
                                color=color
                            ),
                            text=[
                                sample.timestamp_utc.strftime(
                                    "%Y-%m-%d %H:%M:%S UTC"
                                )
                            ],
                            hovertemplate=(
                                "%{text}<br>"
                                "Latitude: %{lat:.3f}°<br>"
                                "Longitude: %{lon:.3f}°"
                                "<extra></extra>"
                            )
                        )
                    )

                ground_track.update_geos(
                    projection_type="equirectangular",
                    showland=True,
                    landcolor="rgb(225, 230, 220)",
                    showocean=True,
                    oceancolor="rgb(190, 220, 245)",
                    showcountries=True,
                    countrycolor="gray",
                    showcoastlines=True,
                    showlakes=True,
                    lataxis_showgrid=True,
                    lonaxis_showgrid=True
                )

                ground_track.update_layout(
                    title=f"{satellite_name} — Ground Track",
                    height=600,
                    margin=dict(
                        l=10, r=10, t=60, b=10
                    ),
                    legend=dict(
                        orientation="h",
                        y=-0.05
                    )
                )

                st.plotly_chart(
                    ground_track,
                    width="stretch",
                    key="orbital_ground_track"
                )

                # ----------------------------------
                # SIMULATION RESULTS
                # ----------------------------------

                st.subheader("Simulation Results")

                result_col1, result_col2, result_col3 = (
                    st.columns(3)
                )

                with result_col1:

                    st.metric(
                        "Valid Position Samples",
                        len(valid_samples)
                    )

                with result_col2:

                    st.metric(
                        "Failed Position Samples",
                        failed_count
                    )

                with result_col3:

                    st.metric(
                        "Approximate Orbital Revolutions",
                        f"{simulation_duration.total_seconds() / 60 / tle.orbital_period_minutes:.2f}"
                    )

                st.success(
                    "Orbital simulation completed."
                )

                st.caption(
                    "Ground track calculated using SGP4 "
                    "orbital propagation and WGS84 "
                    "geographic coordinates. Accuracy "
                    "depends on the supplied TLE and "
                    "simulation epoch."
                )

