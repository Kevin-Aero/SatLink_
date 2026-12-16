"""Spherical-Earth slant range dashboard."""

import numpy as np
import streamlit as st

from modules.calculations.orbit_geometry import slant_range_at_elevation
from modules.dashboard.charts import line_chart


def render_orbit():
    st.header("Satellite Orbit Configuration")
    orbit_type = st.selectbox("Orbit Type", ["LEO", "MEO", "GEO"])
    altitude = st.number_input(
        "Satellite Orbit Altitude (km)",
        0.0,
        value=500.0,
        step=10.0,
        key="orbit_altitude",
    )
    inclination = st.number_input(
        "Orbital Inclination (degrees)", 0.0, 180.0, 45.0, step=1.0
    )
    eccentricity = st.number_input(
        "Orbital Eccentricity",
        0.0,
        0.999999,
        0.0,
        step=0.01,
        format="%.4f",
    )

    altitude_limits = {"LEO": (160, 2000), "MEO": (2000, 35786), "GEO": (35686, 35887)}
    low, high = altitude_limits[orbit_type]
    altitude_ok = (
        low <= altitude < high if orbit_type != "GEO" else abs(altitude - 35786) <= 100
    )
    geo_shape_ok = orbit_type != "GEO" or (inclination <= 0.1 and eccentricity <= 0.001)
    if not altitude_ok:
        if orbit_type == "GEO":
            st.warning("GEO altitude should be within 100 km of 35,786 km.")
        else:
            st.warning(
                f"{orbit_type} altitude must be at least {low:,} km and below {high:,} km."
            )
    if not geo_shape_ok:
        st.warning(
            "An ideal GEO orbit requires near-zero inclination and eccentricity."
        )
    if altitude_ok and geo_shape_ok:
        st.success("Orbit configuration validated successfully!")

    st.divider()
    st.header("Ground Station Configuration")
    name = st.text_input(
        "Ground Station Name",
        value="SatLink Ground Station",
        key="ground_station_name",
    )
    st.number_input(
        "Ground Station Latitude (degrees)",
        -90.0,
        90.0,
        13.35,
        step=0.01,
        key="ground_latitude",
    )
    st.number_input(
        "Ground Station Longitude (degrees)",
        -180.0,
        180.0,
        74.79,
        step=0.01,
        key="ground_longitude",
    )
    st.number_input(
        "Ground Station Altitude (m)",
        value=0.0,
        step=10.0,
        key="ground_station_altitude",
        help="Height in metres above the WGS84 ellipsoid."
    )
    min_elevation = st.number_input(
        "Minimum Elevation Angle (degrees)",
        0.0,
        90.0,
        10.0,
        step=1.0,
        key="minimum_elevation",
    )
    if not name.strip():
        st.error("Ground station name cannot be empty.")
    if not (altitude_ok and geo_shape_ok and name.strip() and 0 <= min_elevation <= 90):
        return

    st.divider()
    title = "Slant Range vs. Elevation Angle"
    st.header(title)
    angles = np.linspace(0, 90, 100)
    ranges = [slant_range_at_elevation(altitude, angle) for angle in angles]
    figure = line_chart(
        angles, ranges, title, "Elevation Angle (degrees)", "Slant Range (km)"
    )
    figure.add_vline(
        x=min_elevation, line_dash="dash", annotation_text="Minimum Elevation"
    )
    st.plotly_chart(figure, width="stretch")

    zenith, horizon, limit = st.columns(3)
    zenith.metric("Zenith Slant Range", f"{ranges[-1]:.2f} km")
    horizon.metric("Horizon Slant Range", f"{ranges[0]:.2f} km")
    limit.metric(
        "Slant Range at Minimum Elevation",
        f"{slant_range_at_elevation(altitude, min_elevation):.2f} km",
    )
    st.caption(
        "Spherical Earth, sea-level station, and fixed satellite altitude. "
        "The plot uses altitude and elevation. Station coordinates and orbit shape "
        "are inputs for future position and pass calculations."
    )
