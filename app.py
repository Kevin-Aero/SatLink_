import streamlit as st

from modules.dashboard.analysis import render_analysis
from modules.dashboard.comparison import render_comparison
from modules.dashboard.mission import read_mission, render_mission
from modules.dashboard.orbit import render_orbit


def main():
    st.set_page_config(page_title="SatLink", page_icon="🛰️", layout="wide")
    st.title("🛰️ SatLink")
    st.subheader("Satellite Communication Link Budget and Mission Analysis")

    mission = read_mission()
    mission_tab, analysis_tab, comparison_tab, orbit_tab = st.tabs(
        [
            "🛰️ Mission Configuration",
            "📊 Link Budget Analysis",
            "⚖️ Mission Comparison",
            "🌍 Orbit & Ground Station",
        ]
    )

    with mission_tab:
        render_mission(mission)
    with analysis_tab:
        render_analysis(mission)
    with comparison_tab:
        render_comparison()
    with orbit_tab:
        render_orbit()


if __name__ == "__main__":
    main()
