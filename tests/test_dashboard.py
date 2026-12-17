import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest


@pytest.fixture
def dashboard():
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=20).run()
    assert not app.exception
    return app


def metric(app, label):
    return next(item.value for item in app.metric if item.label == label)


def test_default_tabs_and_charts(dashboard):
    assert not dashboard.error
    assert len(dashboard.tabs) == 11
    assert dashboard.tabs[10].label == "🛰️ Mission Timeline"
    assert dashboard.tabs[9].label == "📡 Dynamic Link Budget"
    assert dashboard.tabs[8].label == "📡 Doppler Analysis"
    assert dashboard.tabs[7].label == "🛰️ Pass Prediction"
    assert dashboard.tabs[6].label == "📡 Ground Station Tracking"
    assert dashboard.tabs[5].label == "🛰️ Orbital Simulation"
    assert dashboard.tabs[4].label == "📡 Antenna Analysis"
    assert metric(dashboard, "Antenna Gain").endswith(" dBi")
    assert metric(dashboard, "Half-Power Beamwidth").endswith(" degrees")
    assert metric(dashboard, "Pointing Loss").endswith(" dB")
    assert metric(dashboard, "Effective EIRP").endswith(" dBW")
    assert metric(dashboard, "EIRP") == "N/A"
    assert metric(dashboard, "Thermal Noise Power") == "-113.98 dBm"
    assert metric(dashboard, "Link Margin") == "43.70 dB"
    assert metric(dashboard, "Zenith Slant Range") == "500.00 km"

    specs = [json.loads(chart.proto.spec) for chart in dashboard.get("plotly_chart")]
    assert len(specs) == 10

    (
        power,
        waterfall,
        frequency,
        margin,
        comparison,
        fspl,
        orbit,
        gain,
        beamwidth,
        pointing
    ) = specs
    assert power["data"][0]["y"][0] == pytest.approx(-60.28, abs=0.01)
    assert sum(waterfall["data"][0]["y"]) == pytest.approx(-60.28, abs=0.01)
    assert frequency["data"][1]["x"] == [2.2]
    assert margin["layout"]["shapes"][0]["y0"] == 0
    assert (
        comparison["data"][0]["x"] == fspl["data"][0]["x"] == ["Mission A", "Mission B"]
    )
    assert orbit["layout"]["shapes"][0]["x0"] == 10


def test_validated_calculation_clears_stale_results(dashboard):
    dashboard.button[0].click().run()
    assert any(
        "Mission configuration validated" in item.value for item in dashboard.success
    )

    dashboard.button[1].click().run()
    assert metric(dashboard, "Free Space Path Loss (FSPL)") == "153.28 dB"
    assert metric(dashboard, "EIRP") == "35.00 dBW"

    dashboard.sidebar.number_input[2].set_value(4.4).run()
    assert metric(dashboard, "EIRP") == "N/A"
    dashboard.button[1].click().run()
    assert metric(dashboard, "Free Space Path Loss (FSPL)") == "159.30 dB"
    assert not dashboard.exception



def test_invalid_mission_does_not_produce_link_quality(dashboard):

    slant_range_input = next(
        item
        for item in dashboard.sidebar.number_input
        if item.label == "Satellite Slant Range (km)"
    )

    slant_range_input.set_value(400.0).run()

    print("SIDEBAR INPUTS:")
    for item in dashboard.sidebar.number_input:
        print(item.label, item.value)

    print("ERROR MESSAGES:")
    for item in dashboard.error:
        print(item.value)

    print("WARNING MESSAGES:")
    for item in dashboard.warning:
        print(item.value)

    assert any(
        "Slant range must be finite and at least" in item.value
        for item in dashboard.error
    )

    assert all(
        item.label != "Link Margin"
        for item in dashboard.metric
    )

    assert not dashboard.exception


def test_invalid_comparison_keeps_main_analysis_available(dashboard):
    dashboard.number_input(key="a_frequency").set_value(0.0).run()
    assert any("Mission A: Frequency" in item.value for item in dashboard.error)
    assert metric(dashboard, "Thermal Noise Power") == "-113.98 dBm"
    assert len(dashboard.get("plotly_chart")) == 8
    assert not dashboard.exception


def test_sensitivity_bounds_and_link_status(dashboard):
    dashboard.number_input(key="freq_min").set_value(11.0)
    dashboard.number_input(key="margin_max_range").set_value(500.0)
    dashboard.number_input(key="required_eb_n0").set_value(60.0)
    dashboard.run()
    assert any("Maximum frequency" in item.value for item in dashboard.error)
    assert any("LINK BELOW THRESHOLD" in item.value for item in dashboard.error)
    assert any("Maximum distance" in item.value for item in dashboard.warning)
    assert not dashboard.exception


def test_geo_validation_and_minimum_elevation(dashboard):
    dashboard.selectbox[0].set_value("GEO").run()
    assert any("GEO altitude" in item.value for item in dashboard.warning)
    assert any("near-zero inclination" in item.value for item in dashboard.warning)
    dashboard.number_input(key="orbit_altitude").set_value(35786.0)
    next(
        item
        for item in dashboard.number_input
        if item.label == "Orbital Inclination (degrees)"
    ).set_value(0.0)
    dashboard.number_input(key="minimum_elevation").set_value(90.0)
    dashboard.run()
    assert metric(dashboard, "Slant Range at Minimum Elevation") == "35786.00 km"
    assert not dashboard.exception


def test_calculated_antenna_gain_integration(dashboard):
    manual_margin = float(
        metric(dashboard, "Link Margin").split()[0]
    )

    dashboard.radio(
        key="antenna_gain_source"
    ).set_value(
        "Calculated Parabolic Antenna Gain"
    ).run()

    calculated_margin = float(
        metric(dashboard, "Link Margin").split()[0]
    )

    assert calculated_margin > manual_margin
    assert not dashboard.exception


def test_diameter_affects_link_margin(dashboard):
    dashboard.radio(
        key="antenna_gain_source"
    ).set_value(
        "Calculated Parabolic Antenna Gain"
    ).run()

    initial_margin = float(
        metric(dashboard, "Link Margin").split()[0]
    )

    dashboard.number_input(
        key="antenna_diameter"
    ).set_value(2.0).run()

    updated_margin = float(
        metric(dashboard, "Link Margin").split()[0]
    )

    assert updated_margin > initial_margin
    assert not dashboard.exception


def test_pointing_error_affects_link_margin(dashboard):
    dashboard.radio(
        key="antenna_gain_source"
    ).set_value(
        "Calculated Parabolic Antenna Gain"
    ).run()

    initial_margin = float(
        metric(dashboard, "Link Margin").split()[0]
    )

    dashboard.number_input(
        key="antenna_pointing_error"
    ).set_value(2.0).run()

    updated_margin = float(
        metric(dashboard, "Link Margin").split()[0]
    )

    assert updated_margin < initial_margin
    assert not dashboard.exception


def test_manual_gain_mode_restored(dashboard):
    original_margin = metric(dashboard, "Link Margin")

    selector = dashboard.radio(
        key="antenna_gain_source"
    )

    selector.set_value(
        "Calculated Parabolic Antenna Gain"
    ).run()

    dashboard.radio(
        key="antenna_gain_source"
    ).set_value(
        "Manual Antenna Gain"
    ).run()

    assert metric(
        dashboard, "Link Margin"
    ) == original_margin

    assert not dashboard.exception


def test_default_orbital_information(dashboard):
    assert metric(
        dashboard, "Orbital Inclination"
    ) == "51.6498°"

    assert metric(
        dashboard, "Eccentricity"
    ) == "0.0003572"

    assert metric(
        dashboard, "Orbital Period"
    ) == "92.91 min"

    assert not dashboard.exception


def test_orbital_simulation_ground_track(dashboard):
    dashboard.button(
        key="run_orbital_simulation"
    ).click().run()

    assert metric(
        dashboard, "Valid Position Samples"
    ) == "94"

    assert metric(
        dashboard, "Failed Position Samples"
    ) == "0"

    assert len(
        dashboard.get("plotly_chart")
    ) == 16

    assert not dashboard.exception


def test_invalid_custom_tle(dashboard):
    dashboard.selectbox(
        key="simulation_satellite_source"
    ).set_value(
        "Custom Satellite (Manual TLE)"
    ).run()

    dashboard.text_area(
        key="simulation_tle_line1"
    ).set_value("Invalid TLE")

    dashboard.text_area(
        key="simulation_tle_line2"
    ).set_value("Invalid TLE")

    dashboard.run()

    assert any(
        "Invalid TLE" in item.value
        for item in dashboard.error
    )

    assert not any(
        button.key == "run_orbital_simulation"
        for button in dashboard.button
    )

    assert not dashboard.exception


def test_simulation_duration_controls(dashboard):
    dashboard.radio(
        key="simulation_duration_mode"
    ).set_value("Custom Duration").run()

    dashboard.number_input(
        key="simulation_duration_minutes"
    ).set_value(120.0)

    dashboard.select_slider(
        key="simulation_time_step"
    ).set_value(60)

    dashboard.run()

    assert metric(
        dashboard, "Estimated Position Samples"
    ) == "121"

    assert not dashboard.exception


def test_simulation_clears_stale_results(dashboard):
    dashboard.button(
        key="run_orbital_simulation"
    ).click().run()

    assert len(
        dashboard.get("plotly_chart")
    ) == 16

    dashboard.select_slider(
        key="simulation_time_step"
    ).set_value(120).run()

    assert len(
        dashboard.get("plotly_chart")
    ) == 10

    assert not dashboard.exception


def test_ground_track_longitude_crossings(dashboard):
    dashboard.button(
        key="run_orbital_simulation"
    ).click().run()

    specs = [
        json.loads(chart.proto.spec)
        for chart in dashboard.get("plotly_chart")
    ]

    ground_track = next(
        spec for spec in specs
        if spec["data"][0]["type"] == "scattergeo"
    )

    track = ground_track["data"][0]

    assert track["connectgaps"] is False
    assert len(ground_track["data"]) == 3

    longitudes = track["lon"]

    for previous, current in zip(
        longitudes, longitudes[1:]
    ):
        if previous is not None and current is not None:
            assert abs(current - previous) <= 180

    assert not dashboard.exception

def test_pass_prediction_default_controls(dashboard):

    assert dashboard.slider(
        key="prediction_duration_days"
    ).value == 1

    assert dashboard.select_slider(
        key="prediction_resolution"
    ).value == 30

    assert metric(
        dashboard, "Estimated Initial Samples"
    ) == "2881"

    assert not dashboard.exception


def test_prediction_sample_limit(dashboard):

    dashboard.slider(
        key="prediction_duration_days"
    ).set_value(7)

    dashboard.select_slider(
        key="prediction_resolution"
    ).set_value(10)

    dashboard.run()

    assert dashboard.button(
        key="run_pass_prediction"
    ).disabled

    assert any(
        "25,000-sample limit" in item.value
        for item in dashboard.error
    )

    assert not dashboard.exception


def test_pass_prediction_results(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    total_passes = int(
        metric(dashboard, "Total Predicted Passes")
    )

    assert total_passes > 0

    assert int(
        metric(dashboard, "Scheduled Passes")
    ) == total_passes

    availability = float(
        metric(
            dashboard, "Geometric Availability"
        ).replace("%", "")
    )

    assert 0 <= availability <= 100

    assert not dashboard.exception


def test_pass_prediction_graphs(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    specs = [
        json.loads(chart.proto.spec)
        for chart in dashboard.get("plotly_chart")
    ]

    titles = [
        spec.get("layout", {})
        .get("title", {})
        .get("text", "")
        for spec in specs
    ]

    assert "Pass Elevation vs. Time" in titles
    assert "Pass Azimuth vs. Time" in titles
    assert "Pass Slant Range vs. Time" in titles
    assert "Individual Pass Ground Track" in titles
    assert "Individual Pass Polar Sky Plot" in titles
    assert "Geometric Contact Availability" in titles

    assert any(
        "Contact Windows" in title
        for title in titles
    )

    assert not dashboard.exception


def test_no_pass_prediction(dashboard):

    dashboard.number_input(
        key="minimum_elevation"
    ).set_value(90.0).run()

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    assert metric(
        dashboard, "Total Predicted Passes"
    ) == "0"

    assert metric(
        dashboard, "Geometric Availability"
    ) == "0.00%"

    assert metric(
        dashboard, "Average Pass Duration"
    ) == "N/A"

    assert metric(
        dashboard, "Cumulative Contact Duration"
    ) == "0.00 min"

    assert not dashboard.exception


def test_prediction_clears_stale_results(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    assert any(
        item.label == "Total Predicted Passes"
        for item in dashboard.metric
    )

    dashboard.slider(
        key="prediction_duration_days"
    ).set_value(2).run()

    assert not any(
        item.label == "Total Predicted Passes"
        for item in dashboard.metric
    )

    assert not dashboard.exception


def test_invalid_tle_prevents_prediction(dashboard):

    dashboard.selectbox(
        key="simulation_satellite_source"
    ).set_value(
        "Custom Satellite (Manual TLE)"
    ).run()

    dashboard.text_area(
        key="simulation_tle_line1"
    ).set_value("Invalid TLE")

    dashboard.text_area(
        key="simulation_tle_line2"
    ).set_value("Invalid TLE")

    dashboard.run()

    assert not any(
        button.key == "run_pass_prediction"
        for button in dashboard.button
    )

    assert not dashboard.exception

def test_doppler_default_frequency_controls(dashboard):

    assert dashboard.selectbox(
        key="doppler_frequency_unit"
    ).value == "GHz"

    assert metric(
        dashboard, "Nominal Uplink Frequency"
    ) == "2.050000 GHz"

    assert metric(
        dashboard, "Nominal Downlink Frequency"
    ) == "2.200000 GHz"

    assert dashboard.number_input(
        key="doppler_receiver_tolerance"
    ).value == 25.0

    assert not dashboard.exception


def test_doppler_frequency_unit_conversion(dashboard):

    dashboard.selectbox(
        key="doppler_frequency_unit"
    ).set_value("MHz").run()

    assert dashboard.number_input(
        key="doppler_uplink_input_MHz"
    ).value == 2050.0

    assert dashboard.number_input(
        key="doppler_downlink_input_MHz"
    ).value == 2200.0

    assert metric(
        dashboard, "Nominal Downlink Frequency"
    ) == "2.200000 GHz"

    assert not dashboard.exception


def test_doppler_requires_prediction(dashboard):

    assert not any(
        item.key == "doppler_selected_pass"
        for item in dashboard.selectbox
    )

    assert any(
        "Run a prediction in the Pass Prediction"
        in item.value
        for item in dashboard.info
    )

    assert not dashboard.exception


def test_doppler_analysis_results(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    assert int(
        metric(dashboard, "Valid Doppler Samples")
    ) > 0

    assert metric(
        dashboard, "Maximum Absolute Range Rate"
    ).endswith(" km/s")

    assert metric(
        dashboard, "Maximum Absolute Uplink Shift"
    ).endswith(" kHz")

    assert metric(
        dashboard, "Maximum Absolute Downlink Shift"
    ).endswith(" kHz")

    assert not dashboard.exception


def test_doppler_frequency_scaling(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    initial_shift = float(
        metric(
            dashboard,
            "Maximum Absolute Downlink Shift"
        ).split()[0]
    )

    initial_range_rate = metric(
        dashboard, "Maximum Absolute Range Rate"
    )

    dashboard.number_input(
        key="doppler_downlink_input_GHz"
    ).set_value(4.4).run(timeout=120)

    updated_shift = float(
        metric(
            dashboard,
            "Maximum Absolute Downlink Shift"
        ).split()[0]
    )

    assert updated_shift == pytest.approx(
        2 * initial_shift, abs=0.003
    )

    assert metric(
        dashboard, "Maximum Absolute Range Rate"
    ) == initial_range_rate

    assert not dashboard.exception


def test_doppler_sign_conventions(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    specs = [
        json.loads(chart.proto.spec)
        for chart in dashboard.get("plotly_chart")
    ]

    range_spec = next(
        spec for spec in specs
        if spec.get("layout", {})
        .get("title", {})
        .get("text") == "Range Rate vs. Time"
    )

    shift_spec = next(
        spec for spec in specs
        if spec.get("layout", {})
        .get("title", {})
        .get("text") ==
        "Uplink and Downlink Doppler Shift vs. Time"
    )

    rates = next(
        trace["y"]
        for trace in range_spec["data"]
        if trace["name"] == "Relative Range Rate"
    )

    shifts = shift_spec["data"][1]["y"]

    assert len(rates) == len(shifts)

    for rate, shift in zip(rates, shifts):

        if rate is None or shift is None:
            continue

        expected_shift = (
            -rate * 1000 * 2.2e9
            / 299792458 / 1000
        )

        assert shift == pytest.approx(
            expected_shift, abs=0.000001
        )

    assert not dashboard.exception


def test_doppler_compensation_consistency(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    nominal = float(
        metric(
            dashboard,
            "Nominal Carrier Frequency"
        ).split()[0]
    )

    received = float(
        metric(
            dashboard,
            "Predicted Received Frequency"
        ).split()[0]
    )

    correction = float(
        metric(
            dashboard,
            "Required Receiver Tuning"
        ).split()[0]
    )

    assert received == pytest.approx(
        nominal + correction / 1000,
        abs=0.000002
    )

    assert not dashboard.exception


def test_doppler_graphs(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    specs = [
        json.loads(chart.proto.spec)
        for chart in dashboard.get("plotly_chart")
    ]

    titles = [
        spec.get("layout", {})
        .get("title", {})
        .get("text", "")
        for spec in specs
    ]

    assert "Range Rate vs. Time" in titles

    assert (
        "Uplink and Downlink Doppler Shift vs. Time"
        in titles
    )

    assert (
        "Downlink Received Frequency vs. Time"
        in titles
    )

    assert (
        "Downlink Receiver Tuning Correction"
        in titles
    )

    assert "Doppler Rate vs. Time" in titles

    assert not dashboard.exception


def test_doppler_no_passes(dashboard):

    dashboard.number_input(
        key="minimum_elevation"
    ).set_value(90.0).run()

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    assert any(
        "available for Doppler analysis"
        in item.value
        for item in dashboard.info
    )

    assert not any(
        item.label == "Maximum Absolute Downlink Shift"
        for item in dashboard.metric
    )

    assert not dashboard.exception


def test_doppler_clears_stale_results(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    assert any(
        item.label == "Valid Doppler Samples"
        for item in dashboard.metric
    )

    dashboard.slider(
        key="prediction_duration_days"
    ).set_value(2).run()

    assert not any(
        item.label == "Valid Doppler Samples"
        for item in dashboard.metric
    )

    assert not dashboard.exception

def test_dynamic_link_default_configuration(dashboard):

    assert dashboard.number_input(
        key="dynamic_uplink_tx_power"
    ).value == 20.0

    assert dashboard.number_input(
        key="dynamic_downlink_tx_power"
    ).value == 5.0

    assert dashboard.number_input(
        key="dynamic_uplink_frequency"
    ).value == pytest.approx(2.05)

    assert dashboard.number_input(
        key="dynamic_downlink_frequency"
    ).value == pytest.approx(2.2)

    assert not dashboard.exception


def test_dynamic_link_requires_prediction(dashboard):

    assert not any(
        item.key == "dynamic_selected_pass"
        for item in dashboard.selectbox
    )

    assert any(
        "before performing dynamic link analysis"
        in item.value
        for item in dashboard.info
    )

    assert not dashboard.exception


def test_dynamic_link_results(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    assert int(
        metric(dashboard, "Valid Dynamic Link Samples")
    ) > 0

    assert metric(
        dashboard, "Instantaneous Slant Range"
    ).endswith(" km")

    assert metric(
        dashboard, "Instantaneous Uplink Received Power"
    ).endswith(" dBm")

    assert metric(
        dashboard, "Instantaneous Downlink Link Margin"
    ).endswith(" dB")

    assert not dashboard.exception


def test_dynamic_link_power_scaling(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    initial_uplink = float(
        metric(
            dashboard,
            "Instantaneous Uplink Received Power"
        ).split()[0]
    )

    initial_downlink = metric(
        dashboard,
        "Instantaneous Downlink Received Power"
    )

    dashboard.number_input(
        key="dynamic_uplink_tx_power"
    ).set_value(40.0).run(timeout=120)

    updated_uplink = float(
        metric(
            dashboard,
            "Instantaneous Uplink Received Power"
        ).split()[0]
    )

    assert updated_uplink - initial_uplink == pytest.approx(
        3.0103, abs=0.02
    )

    assert metric(
        dashboard,
        "Instantaneous Downlink Received Power"
    ) == initial_downlink

    assert not dashboard.exception


def test_dynamic_link_frequency_scaling(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    initial_fspl = float(
        metric(
            dashboard,
            "Minimum Downlink FSPL"
        ).split()[0]
    )

    initial_range = metric(
        dashboard,
        "Minimum Sampled Slant Range"
    )

    dashboard.number_input(
        key="dynamic_downlink_frequency"
    ).set_value(4.4).run(timeout=120)

    updated_fspl = float(
        metric(
            dashboard,
            "Minimum Downlink FSPL"
        ).split()[0]
    )

    assert updated_fspl - initial_fspl == pytest.approx(
        6.0206, abs=0.02
    )

    assert metric(
        dashboard,
        "Minimum Sampled Slant Range"
    ) == initial_range

    assert not dashboard.exception


def test_dynamic_link_data_rate_scaling(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    initial_margin = float(
        metric(
            dashboard,
            "Instantaneous Downlink Link Margin"
        ).split()[0]
    )

    dashboard.number_input(
        key="dynamic_downlink_data_rate"
    ).set_value(2.0).run(timeout=120)

    updated_margin = float(
        metric(
            dashboard,
            "Instantaneous Downlink Link Margin"
        ).split()[0]
    )

    assert updated_margin - initial_margin == pytest.approx(
        -3.0103, abs=0.02
    )

    assert not dashboard.exception


def test_dynamic_link_timestamp_selection(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    initial_range = metric(
        dashboard,
        "Instantaneous Slant Range"
    )

    slider = dashboard.select_slider(
        key="dynamic_timestamp_index"
    )

    assert len(slider.options) > 1

    slider.set_value(
        len(slider.options) // 2
    ).run(timeout=120)

    updated_range = metric(
        dashboard,
        "Instantaneous Slant Range"
    )

    assert initial_range != updated_range

    assert not dashboard.exception


def test_dynamic_link_graphs(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    specs = [
        json.loads(chart.proto.spec)
        for chart in dashboard.get("plotly_chart")
    ]

    titles = [
        spec.get("layout", {})
        .get("title", {})
        .get("text", "")
        for spec in specs
    ]

    expected_titles = [
        "Dynamic Slant Range vs. Time",
        "Dynamic Free-Space Path Loss vs. Time",
        "Dynamic Received Power vs. Time",
        "Dynamic C/N₀ vs. Time",
        "Dynamic C/N vs. Time",
        "Dynamic Eb/N₀ vs. Time",
        "Dynamic Link Margin vs. Time",
        "Link Availability During Visible Time"
    ]

    for title in expected_titles:
        assert title in titles

    assert not dashboard.exception


def test_dynamic_link_availability(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    for direction in ("Uplink", "Downlink"):

        availability = float(
            metric(
                dashboard,
                f"{direction} Link Availability"
            ).replace("%", "")
        )

        assert 0 <= availability <= 100

        minimum_power = float(
            metric(
                dashboard,
                f"Minimum {direction} Received Power"
            ).split()[0]
        )

        maximum_power = float(
            metric(
                dashboard,
                f"Maximum {direction} Received Power"
            ).split()[0]
        )

        assert minimum_power <= maximum_power

    assert not dashboard.exception


def test_dynamic_link_no_passes(dashboard):

    dashboard.number_input(
        key="minimum_elevation"
    ).set_value(90.0).run()

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    assert any(
        "available for dynamic link analysis"
        in item.value
        for item in dashboard.info
    )

    assert not any(
        item.label == "Valid Dynamic Link Samples"
        for item in dashboard.metric
    )

    assert not dashboard.exception


def test_dynamic_link_clears_stale_results(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    assert any(
        item.label == "Valid Dynamic Link Samples"
        for item in dashboard.metric
    )

    dashboard.slider(
        key="prediction_duration_days"
    ).set_value(2).run()

    assert not any(
        item.label == "Valid Dynamic Link Samples"
        for item in dashboard.metric
    )

    assert not dashboard.exception

def test_dynamic_static_link_budget_agreement(dashboard):

    from modules.calculations.link_budget import (
        calculate_link_metrics
    )

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    slant_range_km = float(
        metric(
            dashboard,
            "Instantaneous Slant Range"
        ).split()[0]
    )

    static_result = calculate_link_metrics(
        tx_power_watts=5.0,
        tx_antenna_gain_dbi=15.0,
        rx_antenna_gain_dbi=30.0,
        frequency_hz=2.2e9,
        slant_range_m=slant_range_km * 1000,
        system_temp_k=290.0,
        bandwidth_hz=1e6,
        bit_rate_bps=1e6,
        required_eb_n0_db=10.0,
        additional_losses_db=3.0,
        tx_losses_db=1.0,
        pointing_loss_db=0.0
    )

    dynamic_power = float(
        metric(
            dashboard,
            "Instantaneous Downlink Received Power"
        ).split()[0]
    )

    dynamic_margin = float(
        metric(
            dashboard,
            "Instantaneous Downlink Link Margin"
        ).split()[0]
    )

    assert dynamic_power == pytest.approx(
        static_result["received_power_dbm"],
        abs=0.02
    )

    assert dynamic_margin == pytest.approx(
        static_result["link_margin_db"],
        abs=0.02
    )

    assert not dashboard.exception

def run_mission_for_test(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    dashboard.button(
        key="run_mission_timeline"
    ).click().run(timeout=120)

    assert not dashboard.exception

    return dashboard.session_state[
        "mission_timeline_result"
    ]["report"]


def test_mission_timeline_requires_prediction(dashboard):

    assert any(
        "before running mission analysis" in item.value
        for item in dashboard.info
    )

    assert not any(
        item.key == "run_mission_timeline"
        for item in dashboard.button
    )

    assert not dashboard.exception


def test_mission_default_constraints(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    assert dashboard.number_input(
        key="mission_required_margin"
    ).value == 0.0

    assert dashboard.checkbox(
        key="mission_enable_doppler"
    ).value is True

    assert dashboard.selectbox(
        key="mission_communication_direction"
    ).value == "Bidirectional"

    assert not dashboard.exception


def test_mission_availability_results(dashboard):

    report = run_mission_for_test(dashboard)

    stats = report.statistics

    assert stats.simulation_duration_seconds > 0

    assert (
        0 <= stats.usable_communication_seconds
        <= stats.geometric_visibility_seconds
        <= stats.simulation_duration_seconds
    )

    assert (
        0 <= stats.communication_availability_percent
        <= stats.geometric_availability_percent
        <= 100
    )

    assert 0 <= stats.usable_geometric_contact_percent <= 100

    assert not dashboard.exception


def test_mission_availability_consistency(dashboard):

    report = run_mission_for_test(dashboard)

    stats = report.statistics

    usable_duration = sum(
        window.duration_seconds
        for window in report.windows
    )

    geometric_duration = sum(
        contact.duration_seconds
        for contact in report.passes
    )

    outage_duration = sum(
        interval.duration_seconds
        for interval in report.unavailable_intervals
    )

    assert usable_duration == pytest.approx(
        stats.usable_communication_seconds,
        abs=0.00001
    )

    assert geometric_duration == pytest.approx(
        stats.geometric_visibility_seconds,
        abs=0.00001
    )

    assert usable_duration + outage_duration == pytest.approx(
        stats.simulation_duration_seconds,
        abs=0.00001
    )


def test_mission_contact_schedule(dashboard):

    report = run_mission_for_test(dashboard)

    passes = {
        contact.pass_id: contact
        for contact in report.passes
    }

    for window in report.windows:

        contact = passes[window.pass_id]

        assert window.duration_seconds > 0

        assert (
            contact.start_utc
            <= window.start_utc
            < window.end_utc
            <= contact.end_utc
        )

        assert window.worst_case_margin_db >= -0.00001

    assert not dashboard.exception


def test_mission_empty_usable_windows(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    dashboard.number_input(
        key="mission_required_margin"
    ).set_value(100.0).run()

    dashboard.button(
        key="run_mission_timeline"
    ).click().run(timeout=120)

    report = dashboard.session_state[
        "mission_timeline_result"
    ]["report"]

    assert len(report.windows) == 0

    assert report.statistics.usable_communication_seconds == 0

    assert metric(
        dashboard,
        "Mission Communication Availability"
    ) == "0.00%"

    assert not dashboard.exception


def test_mission_no_geometric_contact(dashboard):

    dashboard.button(
        key="run_pass_prediction"
    ).click().run(timeout=120)

    dashboard.number_input(
        key="mission_minimum_elevation"
    ).set_value(90.0).run()

    dashboard.button(
        key="run_mission_timeline"
    ).click().run(timeout=120)

    report = dashboard.session_state[
        "mission_timeline_result"
    ]["report"]

    assert len(report.passes) == 0

    assert len(report.windows) == 0

    assert metric(
        dashboard,
        "Mission Geometric Availability"
    ) == "0.00%"

    assert not dashboard.exception


def test_mission_margin_constraint(dashboard):

    initial_report = run_mission_for_test(dashboard)

    initial_duration = (
        initial_report.statistics.usable_communication_seconds
    )

    dashboard.number_input(
        key="mission_required_margin"
    ).set_value(10.0).run()

    dashboard.button(
        key="run_mission_timeline"
    ).click().run(timeout=120)

    updated_report = dashboard.session_state[
        "mission_timeline_result"
    ]["report"]

    assert (
        updated_report.statistics.usable_communication_seconds
        <= initial_duration + 0.00001
    )

    assert not dashboard.exception


def test_mission_disable_doppler(dashboard):

    initial_report = run_mission_for_test(dashboard)

    initial_duration = (
        initial_report.statistics.usable_communication_seconds
    )

    dashboard.checkbox(
        key="mission_enable_doppler"
    ).set_value(False).run()

    assert dashboard.number_input(
        key="mission_doppler_tolerance"
    ).disabled

    dashboard.button(
        key="run_mission_timeline"
    ).click().run(timeout=120)

    updated_report = dashboard.session_state[
        "mission_timeline_result"
    ]["report"]

    assert (
        updated_report.statistics.usable_communication_seconds
        >= initial_duration - 0.00001
    )

    assert not dashboard.exception


def test_mission_communication_direction(dashboard):

    initial_report = run_mission_for_test(dashboard)

    initial_duration = (
        initial_report.statistics.usable_communication_seconds
    )

    dashboard.selectbox(
        key="mission_communication_direction"
    ).set_value("Downlink Only").run()

    dashboard.button(
        key="run_mission_timeline"
    ).click().run(timeout=120)

    updated_report = dashboard.session_state[
        "mission_timeline_result"
    ]["report"]

    assert (
        updated_report.statistics.usable_communication_seconds
        >= initial_duration - 0.00001
    )

    assert not dashboard.exception


def test_mission_stale_result_invalidation(dashboard):

    run_mission_for_test(dashboard)

    dashboard.number_input(
        key="mission_required_margin"
    ).set_value(5.0).run()

    assert not any(
        item.label == "Total Mission Duration"
        for item in dashboard.metric
    )

    assert not dashboard.exception


def test_mission_pass_ranking(dashboard):

    from modules.mission.communication_windows import (
        PassRanking,
        rank_passes,
    )

    report = run_mission_for_test(dashboard)

    assert report.passes

    dashboard.selectbox(
        key="mission_pass_ranking"
    ).set_value("Maximum Elevation").run()

    ranked = rank_passes(
        report.passes,
        PassRanking.MAX_ELEVATION
    )

    assert metric(
        dashboard,
        "Highest Ranked Mission Pass"
    ) == f"Pass {ranked[0].pass_id}"

    assert not dashboard.exception


def test_mission_graphs(dashboard):

    report = run_mission_for_test(dashboard)

    specs = [
        json.loads(chart.proto.spec)
        for chart in dashboard.get("plotly_chart")
    ]

    titles = [
        spec.get("layout", {})
        .get("title", {})
        .get("text", "")
        for spec in specs
    ]

    assert "Mission Communication Status Timeline" in titles

    assert "Mission Time Distribution" in titles

    assert "Mission Availability Comparison" in titles

    if report.passes:

        assert (
            "Utilization of Geometric Contact Time"
            in titles
        )

        assert "Ranked Satellite Pass Comparison" in titles

    assert not dashboard.exception

def test_mission_overlapping_constraints():

    from modules.dashboard.mission_timeline import (
        classify_interval,
        format_factors,
    )

    from modules.mission.communication_windows import (
        LimitingFactor,
    )

    factors = (
        LimitingFactor.INSUFFICIENT_UPLINK_MARGIN,
        LimitingFactor.EXCESSIVE_DOWNLINK_DOPPLER,
    )

    assert classify_interval(factors) == "Multiple Constraints"

    description = format_factors(factors)

    assert "Insufficient Uplink Margin" in description

    assert "Excessive Downlink Doppler" in description


def test_mission_invalid_data_classification():

    from modules.dashboard.mission_timeline import (
        classify_interval,
    )

    from modules.mission.communication_windows import (
        LimitingFactor,
    )

    assert classify_interval(
        (LimitingFactor.INVALID_PROPAGATION,)
    ) == "Unavailable Data"

    assert classify_interval(
        (LimitingFactor.BELOW_ELEVATION_MASK,)
    ) == "Below Elevation Mask"

    assert classify_interval(()) == "Usable Communication"


def test_mission_partial_window_boundaries(dashboard):

    report = run_mission_for_test(dashboard)

    start = report.samples[0].timestamp_utc
    end = report.samples[-1].timestamp_utc

    for window in report.windows:

        assert window.partial_start == (
            window.start_utc == start
        )

        assert window.partial_end == (
            window.end_utc == end
        )
