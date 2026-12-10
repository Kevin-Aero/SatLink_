"""Mission inputs shared across the dashboard."""

import math
from dataclasses import dataclass

import streamlit as st
from modules.calculations.link_budget import (
    calculate_parabolic_gain,
    calculate_half_power_beamwidth,
    calculate_pointing_loss,
)



@dataclass(frozen=True)
class RadioLink:
    altitude: float = 500.0
    slant_range: float = 500.0
    frequency: float = 2.2
    tx_power: float = 20.0
    tx_gain: float = 15.0
    rx_gain: float = 30.0
    losses: float = 2.0
    tx_losses: float = 0.0
    pointing_loss: float = 0.0

    def errors(self) -> list[str]:
        errors = []

        if not 100 <= self.altitude <= 50000:
            errors.append(
                "Satellite altitude must be between 100 and 50,000 km."
            )

        if (
            not math.isfinite(self.slant_range * 1000)
            or self.slant_range < self.altitude
        ):
            errors.append(
                "Slant range must be finite and at least the satellite altitude."
            )

        if not 0 < self.frequency <= 1000:
            errors.append(
                "Frequency must be greater than 0 and at most 1000 GHz."
            )

        if not -300 <= self.tx_power <= 300:
            errors.append(
                "Transmitter power must be between -300 and 300 dBW."
            )

        if not all(
            math.isfinite(gain)
            for gain in (self.tx_gain, self.rx_gain)
        ):
            errors.append(
                "Antenna gains must be finite numbers."
            )

        if not math.isfinite(self.losses) or self.losses < 0:
            errors.append(
                "System losses must be finite and non-negative."
            )

        if not math.isfinite(self.tx_losses) or self.tx_losses < 0:
            errors.append(
                "Transmitter losses must be finite and non-negative."
            )

        if not math.isfinite(self.pointing_loss) or self.pointing_loss < 0:
            errors.append(
                "Pointing loss must be finite and non-negative."
            )

        return errors

    def budget_inputs(self) -> dict[str, float]:
        return {
            "tx_power_watts": 10 ** (self.tx_power / 10),
            "tx_antenna_gain_dbi": self.tx_gain,
            "rx_antenna_gain_dbi": self.rx_gain,
            "frequency_hz": self.frequency * 1e9,
            "slant_range_m": self.slant_range * 1000,
            "additional_losses_db": self.losses,
            "tx_losses_db": self.tx_losses,
            "pointing_loss_db": self.pointing_loss,
        }



@dataclass(frozen=True)
class Mission:
    name: str
    link: RadioLink
    data_rate: float

    def errors(self) -> list[str]:
        errors = self.link.errors()
        if not self.name.strip():
            errors.append("Mission name cannot be empty.")
        if not math.isfinite(self.data_rate * 1e6) or self.data_rate <= 0:
            errors.append("Data rate must be finite and greater than zero.")
        return errors



def read_mission() -> Mission:
    sidebar = st.sidebar
    sidebar.header("Mission Configuration")

    name = sidebar.text_input(
        "Mission Name", value="SatLink Demo"
    )

    gain_source = sidebar.radio(
        "Transmitter Antenna Gain Source",
        [
            "Manual Antenna Gain",
            "Calculated Parabolic Antenna Gain"
        ],
        index=0,
        key="antenna_gain_source"
    )

    altitude = sidebar.number_input(
        "Satellite Altitude (km)",
        0.0, value=500.0, step=10.0
    )

    slant_range = sidebar.number_input(
        "Satellite Slant Range (km)",
        0.0, value=500.0, step=10.0
    )

    frequency = sidebar.number_input(
        "Communication Frequency (GHz)",
        0.0, value=2.2, step=0.1
    )

    tx_power = sidebar.number_input(
        "Transmitter Power (dBW)",
        value=20.0, step=1.0
    )

    tx_losses = 0.0
    pointing_loss = 0.0

    if gain_source == "Manual Antenna Gain":

        tx_gain = sidebar.number_input(
            "Transmitter Antenna Gain (dBi)",
            value=15.0, step=1.0
        )

    else:

        diameter = st.session_state.get(
            "antenna_diameter", 1.0
        )

        efficiency = st.session_state.get(
            "antenna_efficiency", 65
        ) / 100

        pointing_error = st.session_state.get(
            "antenna_pointing_error", 0.5
        )

        tx_losses = st.session_state.get(
            "antenna_tx_losses", 1.0
        )

        try:
            tx_gain = calculate_parabolic_gain(
                diameter,
                frequency * 1e9,
                efficiency
            )

            beamwidth = calculate_half_power_beamwidth(
                diameter,
                frequency * 1e9
            )

            if pointing_error > beamwidth / 2:
                raise ValueError(
                    "Pointing error exceeds the supported "
                    "near-boresight region."
                )

            pointing_loss = calculate_pointing_loss(
                pointing_error,
                beamwidth
            )

            sidebar.metric(
                "Calculated Antenna Gain",
                f"{tx_gain:.2f} dBi"
            )

            sidebar.metric(
                "Antenna Pointing Loss",
                f"{pointing_loss:.2f} dB"
            )

            sidebar.caption(
                "Diameter, efficiency, pointing error and "
                "transmitter losses come from Antenna Analysis. "
                "Frequency and power use the mission settings."
            )

        except (ValueError, OverflowError) as error:
            sidebar.error(f"Antenna calculation error: {error}")
            tx_gain = float("nan")

    rx_gain = sidebar.number_input(
        "Receiver Antenna Gain (dBi)",
        value=30.0, step=1.0
    )

    losses = sidebar.number_input(
        "System Losses (dB)",
        0.0, value=2.0, step=0.5,
        help="Exclude separately calculated transmitter "
             "and pointing losses."
    )

    link = RadioLink(
        altitude=altitude,
        slant_range=slant_range,
        frequency=frequency,
        tx_power=tx_power,
        tx_gain=tx_gain,
        rx_gain=rx_gain,
        losses=losses,
        tx_losses=tx_losses,
        pointing_loss=pointing_loss,
    )

    data_rate = sidebar.number_input(
        "Data Rate (Mbps)",
        0.0, value=1.0, step=0.1
    )

    return Mission(name, link, data_rate)


def render_mission(mission: Mission):
    st.header("Mission Validation")
    if st.button("Validate Mission Configuration"):
        errors = mission.errors()
        if errors:
            for error in errors:
                st.error(error)
        else:
            st.success("Mission configuration validated successfully!")

    st.divider()
    st.header("🛰️ Mission Summary")
    link = mission.link
    values = {
        "Mission Name": mission.name,
        "Satellite Altitude": f"{link.altitude} km",
        "Satellite Slant Range": f"{link.slant_range} km",
        "Communication Frequency": f"{link.frequency} GHz",
        "Transmitter Power": f"{link.tx_power} dBW",
        "Transmitter Antenna Gain": f"{link.tx_gain} dBi",
        "Receiver Antenna Gain": f"{link.rx_gain} dBi",
        "System Losses": f"{link.losses} dB",
        "Transmitter Losses": f"{link.tx_losses:.2f} dB",
        "Antenna Pointing Loss": f"{link.pointing_loss:.2f} dB",
        "Data Rate": f"{mission.data_rate} Mbps",
    }
    for label, value in values.items():
        st.write(f"**{label}:** {value}")
