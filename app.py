
import streamlit as st

from modules.dashboard.analysis import render_analysis
from modules.dashboard.comparison import render_comparison
from modules.dashboard.mission import read_mission, render_mission
from modules.dashboard.orbit import render_orbit
from modules.dashboard.antenna import render_antenna
from modules.dashboard.orbital_simulation import (
    render_orbital_simulation
)
from modules.dashboard.tracking import render_tracking
from modules.dashboard.pass_prediction import (
    render_pass_prediction
)
from modules.dashboard.doppler import render_doppler
from modules.dashboard.dynamic_link_budget import (
    render_dynamic_link_budget
)
from modules.dashboard.mission_timeline import (
    render_mission_timeline
)


def main():

    st.set_page_config(
        page_title="SatLink",
        page_icon="🛰️",
        layout="wide"
    )

    st.title("🛰️ SatLink")

    st.subheader(
        "Satellite Communication Link Budget "
        "and Mission Analysis"
    )

    (
        mission_tab,
        analysis_tab,
        comparison_tab,
        orbit_tab,
        antenna_tab,
        simulation_tab,
        tracking_tab,
        prediction_tab,
        doppler_tab,
        dynamic_link_tab,
        timeline_tab
    ) = st.tabs([
        "🛰️ Mission Configuration",
        "📊 Link Budget Analysis",
        "⚖️ Mission Comparison",
        "🌍 Orbit & Ground Station",
        "📡 Antenna Analysis",
        "🛰️ Orbital Simulation",
        "📡 Ground Station Tracking",
        "🛰️ Pass Prediction",
        "📡 Doppler Analysis",
        "📡 Dynamic Link Budget",
        "🛰️ Mission Timeline"
    ])

    with antenna_tab:
        render_antenna()

    mission = read_mission()

    with mission_tab:
        render_mission(mission)

    with analysis_tab:
        render_analysis(mission)

    with comparison_tab:
        render_comparison()

    with orbit_tab:
        render_orbit()

    with simulation_tab:
        render_orbital_simulation()

    with tracking_tab:
        render_tracking()

    with prediction_tab:
        render_pass_prediction()

    with doppler_tab:
        render_doppler()

    with dynamic_link_tab:
        render_dynamic_link_budget()

    with timeline_tab:
        render_mission_timeline()


if __name__ == "__main__":
    main()
