
import streamlit as st
import plotly.graph_objects as go

from modules.orbit import (
    GroundStation,
    track_orbit_samples,
)
from skyfield.api import wgs84

from modules.orbit.orbit_propagator import (
    _geocentric_from_teme
)

def render_tracking():

    st.header("📡 Ground Station Tracking")

    st.write(
        "Analyze satellite visibility and tracking "
        "performance from a configured ground station."
    )

    # ==========================================
    # GROUND STATION CONFIGURATION
    # ==========================================

    st.divider()
    st.subheader("Ground Station Configuration")

    st.caption(
        "Ground station settings are reused from "
        "the Orbit & Ground Station tab."
    )

    station_name = st.session_state.get(
        "ground_station_name", "SatLink Ground Station"
    )

    latitude = st.session_state.get(
        "ground_latitude", 13.35
    )

    longitude = st.session_state.get(
        "ground_longitude", 74.79
    )

    altitude = st.session_state.get(
        "ground_station_altitude", 0.0
    )

    min_elevation = st.session_state.get(
        "minimum_elevation", 10.0
    )

    try:
        station = GroundStation(
            name=station_name,
            latitude_deg=latitude,
            longitude_deg=longitude,
            altitude_m=altitude,
            min_elevation_deg=min_elevation
        )

    except (ValueError, TypeError) as error:
        st.error(f"Invalid ground station: {error}")
        return

    st.markdown(f"### {station.name}")

    col1, col2 = st.columns(2)

    with col1:
        st.metric(
            "Station Latitude",
            f"{latitude:.4f}°"
        )

        st.metric(
            "Station Longitude",
            f"{longitude:.4f}°"
        )

    with col2:
        st.metric(
            "Station Altitude",
            f"{altitude:.2f} m"
        )

        st.metric(
            "Elevation Mask",
            f"{min_elevation:.2f}°"
        )

    # ==========================================
    # TRACKING CONTROLS
    # ==========================================

    st.divider()
    st.subheader("Tracking Controls")

    orbit_result = st.session_state.get(
        "orbit_simulation_result"
    )

    if orbit_result is None:
        st.info(
            "Run a satellite simulation in the "
            "Orbital Simulation tab first."
        )
        return

    orbit_samples = orbit_result["samples"]

    if not orbit_samples:
        st.warning("No orbital samples are available.")
        return

    satellite_name = orbit_result["signature"][0]

    st.write("**Selected Satellite:**", satellite_name)

    try:
        tracking_samples = track_orbit_samples(
            orbit_samples,
            station
        )

    except (ValueError, OverflowError) as error:
        st.error(f"Tracking calculation error: {error}")
        return

    if not tracking_samples:
        st.warning("No tracking samples were generated.")
        return

    sample_indices = list(
        range(len(tracking_samples))
    )

    tracking_signature = orbit_result["signature"]

    if st.session_state.get(
        "tracking_simulation_signature"
    ) != tracking_signature:

        st.session_state.pop(
            "tracking_timestamp_index", None
        )

        st.session_state[
            "tracking_simulation_signature"
        ] = tracking_signature

    selected_index = st.select_slider(
        "Select Simulation Timestamp (UTC)",
        options=sample_indices,
        value=0,
        format_func=lambda index: (
            tracking_samples[index]
            .timestamp_utc.strftime(
                "%Y-%m-%d %H:%M:%S.%f UTC"
            )
        ),
        key="tracking_timestamp_index"
    )

    selected_sample = tracking_samples[selected_index]

    selected_orbit_sample = orbit_samples[selected_index]

    st.write(
        "**Selected Timestamp:**",
        selected_sample.timestamp_utc.isoformat()
    )

    st.metric(
        "Available Tracking Samples",
        len(tracking_samples)
    )

    if selected_sample.error_code != 0:
        st.warning(
            "Tracking data is unavailable at "
            "the selected timestamp."
        )

    else:
        st.success("Tracking data is ready!")

    
    # ==========================================
    # CURRENT TRACKING METRICS
    # ==========================================

    st.divider()
    st.subheader("Current Tracking Metrics")

    st.caption(
        "Tracking measurements at the selected "
        "simulation timestamp."
    )

    if (
        selected_sample.error_code != 0
        or selected_orbit_sample.error_code != 0
    ):

        st.warning(
            "Tracking measurements are unavailable "
            "at the selected timestamp."
        )

        col1, col2, col3, col4 = st.columns(4)

        col1.metric("Current Elevation", "N/A")
        col2.metric("Current Azimuth", "N/A")
        col3.metric("Current Slant Range", "N/A")
        col4.metric("Satellite Altitude", "N/A")

        st.info("VISIBILITY STATUS UNAVAILABLE")

    else:

        # --------------------------------------
        # SATELLITE ALTITUDE ABOVE WGS84
        # --------------------------------------

        satellite_altitude = None

        try:

            geocentric = _geocentric_from_teme(
                [selected_orbit_sample.timestamp_utc],
                [selected_orbit_sample.position_teme_km],
                [selected_orbit_sample.velocity_teme_km_s]
            )

            satellite_altitude = float(
                wgs84.height_of(geocentric).km[0]
            )

        except (ValueError, TypeError, OverflowError) as error:

            st.warning(
                f"Satellite altitude unavailable: {error}"
            )

        # --------------------------------------
        # TRACKING METRIC CARDS
        # --------------------------------------

        col1, col2, col3, col4 = st.columns(4)

        with col1:

            st.metric(
                "Current Elevation",
                f"{selected_sample.elevation_deg:.2f}°"
            )

        with col2:

            st.metric(
                "Current Azimuth",
                f"{selected_sample.azimuth_deg:.2f}°"
            )

        with col3:

            st.metric(
                "Current Slant Range",
                f"{selected_sample.slant_range_km:.2f} km"
            )

        with col4:

            st.metric(
                "Satellite Altitude",
                (
                    f"{satellite_altitude:.2f} km"
                    if satellite_altitude is not None
                    else "N/A"
                )
            )

        # --------------------------------------
        # GEOMETRIC VISIBILITY STATUS
        # --------------------------------------

        st.subheader("Geometric Visibility Status")

        elevation_margin = (
            selected_sample.elevation_deg
            - station.min_elevation_deg
        )

        st.metric(
            "Elevation Margin",
            f"{elevation_margin:+.2f}°",
            help="Current elevation minus the "
                 "ground station elevation mask."
        )

        if selected_sample.is_visible:

            st.success(
                "SATELLITE VISIBLE — "
                "Above or at the minimum elevation mask."
            )

        elif selected_sample.elevation_deg < 0:

            st.error(
                "SATELLITE NOT VISIBLE — "
                "Below the geometric horizon."
            )

        else:

            st.warning(
                "SATELLITE BELOW ELEVATION MASK — "
                "Above the horizon but below the "
                "minimum tracking elevation."
            )

        st.caption(
            "Geometric visibility does not guarantee "
            "a successful communication link. "
            "Link margin, atmospheric losses, terrain "
            "and antenna performance must also be considered."
        )


    
    # ==========================================
    # SATELLITE VISIBILITY MAP
    # ==========================================

    st.divider()
    st.subheader("Satellite Visibility Map")

    st.write(
        "Visualize the satellite ground track "
        "relative to the configured ground station."
    )

    visibility_fig = go.Figure()

    # --------------------------------------
    # VISIBLE AND NON-VISIBLE TRACK SEGMENTS
    # --------------------------------------

    for visible, color, label in [
        (True, "green", "Above Elevation Mask"),
        (False, "gray", "Below Elevation Mask")
    ]:

        latitudes = []
        longitudes = []
        hover_text = []

        previous_longitude = None

        for orbit_sample, tracking_sample in zip(
            orbit_samples,
            tracking_samples
        ):

            valid = (
                orbit_sample.error_code == 0
                and tracking_sample.error_code == 0
                and orbit_sample.latitude_deg is not None
                and orbit_sample.longitude_deg is not None
                and tracking_sample.elevation_deg is not None
                and tracking_sample.is_visible == visible
            )

            if not valid:

                latitudes.append(None)
                longitudes.append(None)
                hover_text.append(None)

                previous_longitude = None
                continue

            latitude_value = orbit_sample.latitude_deg
            longitude_value = orbit_sample.longitude_deg

            # Prevent incorrect lines across the
            # international date line.
            if (
                previous_longitude is not None
                and abs(
                    longitude_value - previous_longitude
                ) > 180
            ):

                latitudes.append(None)
                longitudes.append(None)
                hover_text.append(None)

            latitudes.append(latitude_value)
            longitudes.append(longitude_value)

            hover_text.append(
                f"Time: "
                f"{tracking_sample.timestamp_utc.isoformat()}"
                f"<br>Latitude: {latitude_value:.3f}°"
                f"<br>Longitude: {longitude_value:.3f}°"
                f"<br>Elevation: "
                f"{tracking_sample.elevation_deg:.2f}°"
                f"<br>Slant Range: "
                f"{tracking_sample.slant_range_km:.2f} km"
            )

            previous_longitude = longitude_value

        visibility_fig.add_trace(
            go.Scattergeo(
                lat=latitudes,
                lon=longitudes,
                mode="lines+markers",
                name=label,
                line=dict(
                    color=color,
                    width=3
                ),
                marker=dict(
                    color=color,
                    size=4
                ),
                text=hover_text,
                hovertemplate="%{text}<extra></extra>",
                connectgaps=False
            )
        )

    # --------------------------------------
    # GROUND STATION MARKER
    # --------------------------------------

    visibility_fig.add_trace(
        go.Scattergeo(
            lat=[station.latitude_deg],
            lon=[station.longitude_deg],
            mode="markers",
            name="Ground Station",
            marker=dict(
                size=14,
                color="orange",
                symbol="diamond",
                line=dict(
                    color="black",
                    width=1
                )
            ),
            text=[station.name],
            hovertemplate=(
                "%{text}<br>"
                "Latitude: %{lat:.4f}°<br>"
                "Longitude: %{lon:.4f}°"
                "<extra></extra>"
            )
        )
    )

    # --------------------------------------
    # SELECTED SATELLITE POSITION
    # --------------------------------------

    if (
        selected_orbit_sample.error_code == 0
        and selected_orbit_sample.latitude_deg is not None
        and selected_orbit_sample.longitude_deg is not None
    ):

        visibility_fig.add_trace(
            go.Scattergeo(
                lat=[
                    selected_orbit_sample.latitude_deg
                ],
                lon=[
                    selected_orbit_sample.longitude_deg
                ],
                mode="markers",
                name="Selected Satellite Position",
                marker=dict(
                    size=13,
                    color="royalblue",
                    symbol="circle",
                    line=dict(
                        color="white",
                        width=2
                    )
                ),
                text=[
                    selected_orbit_sample
                    .timestamp_utc.isoformat()
                ],
                hovertemplate=(
                    "%{text}<br>"
                    "Latitude: %{lat:.3f}°<br>"
                    "Longitude: %{lon:.3f}°"
                    "<extra></extra>"
                )
            )
        )

    # --------------------------------------
    # MAP CONFIGURATION
    # --------------------------------------

    visibility_fig.update_geos(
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

    visibility_fig.update_layout(
        title=f"{satellite_name} — Ground Station Visibility",
        height=600,
        margin=dict(
            l=10,
            r=10,
            t=60,
            b=10
        ),
        legend=dict(
            orientation="h",
            y=-0.08
        )
    )

    st.plotly_chart(
        visibility_fig,
        width="stretch",
        key="tracking_visibility_map"
    )

    # --------------------------------------
    # VISIBILITY SUMMARY
    # --------------------------------------

    visible_count = sum(
        sample.error_code == 0
        and sample.is_visible is True
        for sample in tracking_samples
    )

    non_visible_count = sum(
        sample.error_code == 0
        and sample.is_visible is False
        for sample in tracking_samples
    )

    failed_count = sum(
        sample.error_code != 0
        for sample in tracking_samples
    )

    visible_col, hidden_col, failed_col = st.columns(3)

    visible_col.metric(
        "Visible Samples",
        visible_count
    )

    hidden_col.metric(
        "Non-Visible Samples",
        non_visible_count
    )

    failed_col.metric(
        "Failed Tracking Samples",
        failed_count
    )

    if visible_count == 0:

        st.info(
            "The satellite does not exceed the "
            "ground station's elevation mask at "
            "any sampled timestamp. Try a longer "
            "simulation or a different station location."
        )

    st.caption(
        "Visibility is based on geometric elevation "
        "at the sampled timestamps. Terrain, atmospheric "
        "refraction and communication link availability "
        "are not included."
    )

    
    # ==========================================
    # TIME-DEPENDENT TRACKING ANALYSIS
    # ==========================================

    st.divider()
    st.subheader("Time-Dependent Tracking Analysis")

    st.write(
        "Analyze how satellite elevation, azimuth "
        "and slant range change throughout the simulation."
    )

    timestamps = [
        sample.timestamp_utc
        for sample in tracking_samples
    ]

    elevations = [
        sample.elevation_deg
        if sample.error_code == 0 else None
        for sample in tracking_samples
    ]

    azimuths = [
        sample.azimuth_deg
        if sample.error_code == 0 else None
        for sample in tracking_samples
    ]

    slant_ranges = [
        sample.slant_range_km
        if sample.error_code == 0 else None
        for sample in tracking_samples
    ]

    # ==========================================
    # GRAPH 1 - ELEVATION VS TIME
    # ==========================================

    elevation_fig = go.Figure()

    elevation_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=elevations,
            mode="lines",
            name="Elevation",
            line=dict(color="royalblue", width=2),
            connectgaps=False
        )
    )

    elevation_fig.add_hline(
        y=station.min_elevation_deg,
        line_dash="dash",
        line_color="red",
        annotation_text="Minimum Elevation Mask"
    )

    elevation_fig.add_hline(
        y=0,
        line_dash="dot",
        line_color="gray",
        annotation_text="Geometric Horizon"
    )

    if selected_sample.error_code == 0:

        elevation_fig.add_trace(
            go.Scatter(
                x=[selected_sample.timestamp_utc],
                y=[selected_sample.elevation_deg],
                mode="markers",
                name="Selected Timestamp",
                marker=dict(
                    size=12,
                    color="orange"
                )
            )
        )

    elevation_fig.update_layout(
        title="Elevation vs. Time",
        xaxis_title="Time (UTC)",
        yaxis_title="Elevation (degrees)",
        template="plotly_white",
        hovermode="x unified"
    )

    st.plotly_chart(
        elevation_fig,
        width="stretch",
        key="tracking_elevation_chart"
    )

    # ==========================================
    # GRAPH 2 - AZIMUTH VS TIME
    # ==========================================

    azimuth_times = []
    azimuth_values = []

    previous_azimuth = None

    for timestamp, azimuth in zip(
        timestamps,
        azimuths
    ):

        if azimuth is None:

            azimuth_times.append(timestamp)
            azimuth_values.append(None)

            previous_azimuth = None
            continue

        # Avoid false lines across 0/360 degrees.
        if (
            previous_azimuth is not None
            and abs(azimuth - previous_azimuth) > 180
        ):

            azimuth_times.append(timestamp)
            azimuth_values.append(None)

        azimuth_times.append(timestamp)
        azimuth_values.append(azimuth)

        previous_azimuth = azimuth

    azimuth_fig = go.Figure()

    azimuth_fig.add_trace(
        go.Scatter(
            x=azimuth_times,
            y=azimuth_values,
            mode="lines",
            name="Azimuth",
            line=dict(color="purple", width=2),
            connectgaps=False
        )
    )

    if selected_sample.error_code == 0:

        azimuth_fig.add_trace(
            go.Scatter(
                x=[selected_sample.timestamp_utc],
                y=[selected_sample.azimuth_deg],
                mode="markers",
                name="Selected Timestamp",
                marker=dict(
                    size=12,
                    color="orange"
                )
            )
        )

    azimuth_fig.update_layout(
        title="Azimuth vs. Time",
        xaxis_title="Time (UTC)",
        yaxis_title="Azimuth (degrees)",
        yaxis=dict(
            range=[0, 360],
            dtick=90
        ),
        template="plotly_white",
        hovermode="x unified"
    )

    st.plotly_chart(
        azimuth_fig,
        width="stretch",
        key="tracking_azimuth_chart"
    )

    # ==========================================
    # GRAPH 3 - SLANT RANGE VS TIME
    # ==========================================

    range_fig = go.Figure()

    range_fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=slant_ranges,
            mode="lines",
            name="Slant Range",
            line=dict(color="green", width=2),
            connectgaps=False
        )
    )

    if selected_sample.error_code == 0:

        range_fig.add_trace(
            go.Scatter(
                x=[selected_sample.timestamp_utc],
                y=[selected_sample.slant_range_km],
                mode="markers",
                name="Selected Timestamp",
                marker=dict(
                    size=12,
                    color="orange"
                )
            )
        )

    range_fig.update_layout(
        title="Slant Range vs. Time",
        xaxis_title="Time (UTC)",
        yaxis_title="Slant Range (km)",
        template="plotly_white",
        hovermode="x unified"
    )

    st.plotly_chart(
        range_fig,
        width="stretch",
        key="tracking_range_chart"
    )

    st.caption(
        "Tracking measurements are calculated from "
        "the propagated satellite positions relative "
        "to the configured WGS84 ground station. "
        "Azimuth is measured clockwise from true north "
        "and is undefined directly above or below "
        "the observer."
    )

    
    # ==========================================
    # POLAR SKY PLOT
    # ==========================================

    st.divider()
    st.subheader("Polar Sky Plot")

    st.write(
        "Visualize the satellite's apparent path "
        "across the sky from the ground station."
    )

    sky_fig = go.Figure()

    # --------------------------------------
    # ABOVE-HORIZON SATELLITE PATH
    # --------------------------------------

    for visible, color, label in [
        (True, "green", "Above Elevation Mask"),
        (False, "gray", "Below Elevation Mask")
    ]:

        radial_values = []
        angular_values = []
        sky_hover = []

        for sample in tracking_samples:

            valid = (
                sample.error_code == 0
                and sample.elevation_deg is not None
                and sample.azimuth_deg is not None
                and sample.elevation_deg >= 0
                and sample.is_visible == visible
            )

            if not valid:

                radial_values.append(None)
                angular_values.append(None)
                sky_hover.append(None)

                continue

            radial_values.append(
                90 - sample.elevation_deg
            )

            angular_values.append(
                sample.azimuth_deg
            )

            sky_hover.append(
                f"Time: {sample.timestamp_utc.isoformat()}"
                f"<br>Azimuth: {sample.azimuth_deg:.2f}°"
                f"<br>Elevation: {sample.elevation_deg:.2f}°"
                f"<br>Slant Range: {sample.slant_range_km:.2f} km"
            )

        sky_fig.add_trace(
            go.Scatterpolar(
                r=radial_values,
                theta=angular_values,
                mode="lines+markers",
                name=label,
                line=dict(
                    color=color,
                    width=3
                ),
                marker=dict(size=4),
                text=sky_hover,
                hovertemplate="%{text}<extra></extra>",
                connectgaps=False
            )
        )

    # --------------------------------------
    # MINIMUM ELEVATION MASK
    # --------------------------------------

    mask_angles = list(range(361))

    mask_radius = [
        90 - station.min_elevation_deg
    ] * len(mask_angles)

    sky_fig.add_trace(
        go.Scatterpolar(
            r=mask_radius,
            theta=mask_angles,
            mode="lines",
            name="Minimum Elevation Mask",
            line=dict(
                color="red",
                dash="dash",
                width=2
            ),
            hoverinfo="skip"
        )
    )

    # --------------------------------------
    # SELECTED SATELLITE POSITION
    # --------------------------------------

    if (
        selected_sample.error_code == 0
        and selected_sample.elevation_deg is not None
        and selected_sample.azimuth_deg is not None
        and selected_sample.elevation_deg >= 0
    ):

        sky_fig.add_trace(
            go.Scatterpolar(
                r=[
                    90 - selected_sample.elevation_deg
                ],
                theta=[
                    selected_sample.azimuth_deg
                ],
                mode="markers",
                name="Selected Satellite Position",
                marker=dict(
                    size=14,
                    color="royalblue",
                    line=dict(
                        color="white",
                        width=2
                    )
                ),
                text=[
                    selected_sample.timestamp_utc.isoformat()
                ],
                hovertemplate=(
                    "%{text}<br>"
                    "Azimuth: %{theta:.2f}°"
                    "<extra></extra>"
                )
            )
        )

    # --------------------------------------
    # POLAR PLOT CONFIGURATION
    # --------------------------------------

    sky_fig.update_layout(
        title=f"{satellite_name} — Ground Station Sky Plot",
        height=600,
        template="plotly_white",

        polar=dict(

            radialaxis=dict(
                range=[0, 90],
                tickvals=[0, 15, 30, 45, 60, 75, 90],
                ticktext=[
                    "90°", "75°", "60°",
                    "45°", "30°", "15°", "0°"
                ]
            ),

            angularaxis=dict(
                rotation=90,
                direction="clockwise",
                tickvals=[
                    0, 45, 90, 135,
                    180, 225, 270, 315
                ],
                ticktext=[
                    "N", "NE", "E", "SE",
                    "S", "SW", "W", "NW"
                ]
            )
        ),

        legend=dict(
            orientation="h",
            y=-0.1
        )
    )

    st.plotly_chart(
        sky_fig,
        width="stretch",
        key="tracking_sky_plot"
    )

    if (
        selected_sample.error_code == 0
        and selected_sample.elevation_deg is not None
        and selected_sample.elevation_deg < 0
    ):

        st.info(
            "The satellite is below the geometric "
            "horizon at the selected timestamp."
        )

    above_horizon_count = sum(
        sample.error_code == 0
        and sample.elevation_deg is not None
        and sample.elevation_deg >= 0
        for sample in tracking_samples
    )

    if above_horizon_count == 0:

        st.info(
            "No above-horizon satellite positions "
            "occur during this simulation. "
            "Try a longer simulation duration."
        )

    st.caption(
        "The centre represents the zenith (90° elevation), "
        "and the outer circle represents the horizon "
        "(0° elevation). Azimuth is measured clockwise "
        "from true north. Below-horizon positions are omitted."
    )
