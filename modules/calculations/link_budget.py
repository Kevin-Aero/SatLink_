"""Free-space RF link budget, receiver noise, and link quality calculations."""

import math

# Fundamental physical constants
SPEED_OF_LIGHT = 299792458.0  # m/s
BOLTZMANN_CONSTANT = 1.380649e-23  # J/K (W/(Hz*K))


def _finite(value: float, label: str) -> float:
    if not math.isfinite(value):
        raise ValueError(f"{label} must be finite.")
    return value


def _positive(value: float, label: str) -> float:
    if _finite(value, label) <= 0:
        raise ValueError(f"{label} must be greater than zero.")
    return value


def watts_to_dbw(power_watts: float) -> float:
    """Convert power in Watts to dBW."""
    return 10.0 * math.log10(_positive(power_watts, "Power"))


def watts_to_dbm(power_watts: float) -> float:
    """Convert power in Watts to dBm."""
    return dbw_to_dbm(watts_to_dbw(power_watts))


def dbw_to_dbm(power_dbw: float) -> float:
    """Convert power in dBW to dBm."""
    return _finite(power_dbw, "Power") + 30.0


def dbm_to_dbw(power_dbm: float) -> float:
    """Convert power in dBm to dBW."""
    return _finite(power_dbm, "Power") - 30.0


def calculate_fspl(frequency_hz: float, slant_range_m: float) -> float:
    """Calculate Free Space Path Loss (FSPL) in dB."""
    log_frequency = math.log10(_positive(frequency_hz, "Frequency"))
    log_range = math.log10(_positive(slant_range_m, "Slant range"))
    return 20.0 * (
        math.log10(4.0 * math.pi / SPEED_OF_LIGHT) + log_range + log_frequency
    )


def calculate_parabolic_gain(
    diameter_m: float, frequency_hz: float, efficiency: float
) -> float:
    """Return boresight dish gain in dBi for aperture efficiency in (0, 1]."""
    diameter = _positive(diameter_m, "Dish diameter")
    frequency = _positive(frequency_hz, "Frequency")
    if not 0 < efficiency <= 1:
        raise ValueError("Aperture efficiency must be a fraction in (0, 1].")

    log_aperture = (
        math.log10(math.pi / SPEED_OF_LIGHT)
        + math.log10(diameter)
        + math.log10(frequency)
    )
    return 10.0 * math.log10(efficiency) + 20.0 * log_aperture


def calculate_half_power_beamwidth(diameter_m: float, frequency_hz: float) -> float:
    """Estimate the full 3 dB dish beamwidth in degrees using 70λ/D."""
    diameter = _positive(diameter_m, "Dish diameter")
    frequency = _positive(frequency_hz, "Frequency")
    log_beamwidth = (
        math.log10(70.0 * SPEED_OF_LIGHT) - math.log10(frequency) - math.log10(diameter)
    )
    try:
        return _positive(10.0**log_beamwidth, "Half-power beamwidth")
    except OverflowError as error:
        raise ValueError("Half-power beamwidth must be finite.") from error


def calculate_pointing_loss(pointing_error_deg: float, beamwidth_deg: float) -> float:
    """Estimate positive pointing loss in dB near boresight using 12(error/HPBW)²."""
    beamwidth = _positive(beamwidth_deg, "Half-power beamwidth")
    if not 0 <= pointing_error_deg <= 180:
        raise ValueError("Pointing error must be between 0 and 180 degrees.")

    offset_ratio = pointing_error_deg / beamwidth
    return _finite(12.0 * offset_ratio * offset_ratio, "Pointing loss")


def calculate_effective_eirp(
    tx_power_dbw: float,
    tx_antenna_gain_dbi: float,
    tx_losses_db: float = 0.0,
    pointing_loss_db: float = 0.0,
) -> float:
    """Return transmitter power plus boresight gain minus both transmit losses."""
    power = _finite(tx_power_dbw, "Transmitter power")
    gain = _finite(tx_antenna_gain_dbi, "Transmitter antenna gain")
    if _finite(tx_losses_db, "Transmitter losses") < 0:
        raise ValueError("Transmitter losses cannot be negative.")
    if _finite(pointing_loss_db, "Pointing loss") < 0:
        raise ValueError("Pointing loss cannot be negative.")
    return _finite(power + gain - tx_losses_db - pointing_loss_db, "Effective EIRP")


def calculate_eirp(tx_power_watts: float, tx_antenna_gain_dbi: float) -> float:
    """Calculate Effective Isotropic Radiated Power (EIRP) in dBW."""
    return calculate_effective_eirp(watts_to_dbw(tx_power_watts), tx_antenna_gain_dbi)


def _received_power(
    tx_power_watts: float,
    tx_antenna_gain_dbi: float,
    rx_antenna_gain_dbi: float,
    frequency_hz: float,
    slant_range_m: float,
    additional_losses_db: float,
    *,
    tx_losses_db: float,
    pointing_loss_db: float,
) -> dict[str, float]:
    if _finite(additional_losses_db, "Additional losses") < 0:
        raise ValueError("Additional losses cannot be negative.")

    eirp_dbw = calculate_effective_eirp(
        watts_to_dbw(tx_power_watts),
        tx_antenna_gain_dbi,
        tx_losses_db,
        pointing_loss_db,
    )
    fspl_db = calculate_fspl(frequency_hz, slant_range_m)
    total_losses_db = _finite(fspl_db + additional_losses_db, "Total losses")
    rx_gain = _finite(rx_antenna_gain_dbi, "Receiver antenna gain")
    received_dbw = _finite(eirp_dbw + rx_gain - total_losses_db, "Received power")
    return {
        "eirp_dbw": eirp_dbw,
        "fspl_db": fspl_db,
        "total_losses_db": total_losses_db,
        "received_power_dbw": received_dbw,
        "received_power_dbm": dbw_to_dbm(received_dbw),
    }


def calculate_received_power(
    tx_power_watts: float,
    tx_antenna_gain_dbi: float,
    rx_antenna_gain_dbi: float,
    frequency_hz: float,
    slant_range_m: float,
    additional_losses_db: float = 0.0,
    *,
    tx_losses_db: float = 0.0,
    pointing_loss_db: float = 0.0,
) -> dict[str, float]:
    """Return the rounded link budget with transmit losses applied to EIRP.

    Total losses reports FSPL and additional path losses.
    """
    metrics = _received_power(
        tx_power_watts,
        tx_antenna_gain_dbi,
        rx_antenna_gain_dbi,
        frequency_hz,
        slant_range_m,
        additional_losses_db,
        tx_losses_db=tx_losses_db,
        pointing_loss_db=pointing_loss_db,
    )
    return {key: round(value, 2) for key, value in metrics.items()}


def _noise_density_dbw_hz(system_temp_k: float) -> float:
    return watts_to_dbw(BOLTZMANN_CONSTANT) + watts_to_dbw(system_temp_k)


def _thermal_noise(system_temp_k: float, bandwidth_hz: float) -> dict[str, float]:
    n0_dbw_hz = _noise_density_dbw_hz(system_temp_k)
    noise_dbw = n0_dbw_hz + watts_to_dbw(bandwidth_hz)
    noise_watts = _finite(10.0 ** (noise_dbw / 10.0), "Noise power")
    return {
        "noise_power_watts": noise_watts,
        "noise_power_dbm": dbw_to_dbm(noise_dbw),
        "noise_power_dbw": noise_dbw,
        "n0_dbw_hz": n0_dbw_hz,
    }


def calculate_thermal_noise(
    system_temp_k: float, bandwidth_hz: float
) -> dict[str, float]:
    """Calculate thermal noise power N = kTB."""
    noise = _thermal_noise(system_temp_k, bandwidth_hz)
    return {
        key: value if key == "noise_power_watts" else round(value, 2)
        for key, value in noise.items()
    }


def calculate_c_n0(received_power_dbw: float, system_temp_k: float) -> float:
    """Calculate carrier-to-noise density in dB-Hz."""
    carrier = _finite(received_power_dbw, "Received power")
    return _finite(carrier - _noise_density_dbw_hz(system_temp_k), "C/N0")


def calculate_eb_n0(c_n0_db_hz: float, bit_rate_bps: float) -> float:
    """Calculate energy per bit to noise density in dB."""
    c_n0 = _finite(c_n0_db_hz, "C/N0")
    bit_rate = _positive(bit_rate_bps, "Bit rate")
    return _finite(c_n0 - 10.0 * math.log10(bit_rate), "Eb/N0")


def calculate_link_margin(available_eb_n0_db: float, required_eb_n0_db: float) -> float:
    """Calculate available Eb/N0 minus required Eb/N0, in dB."""
    available = _finite(available_eb_n0_db, "Available Eb/N0")
    required = _finite(required_eb_n0_db, "Required Eb/N0")
    return _finite(available - required, "Link margin")


def calculate_link_metrics(
    tx_power_watts: float,
    tx_antenna_gain_dbi: float,
    rx_antenna_gain_dbi: float,
    frequency_hz: float,
    slant_range_m: float,
    system_temp_k: float,
    bandwidth_hz: float,
    bit_rate_bps: float,
    required_eb_n0_db: float,
    additional_losses_db: float = 0.0,
    *,
    tx_losses_db: float = 0.0,
    pointing_loss_db: float = 0.0,
) -> dict[str, float]:
    """Return unrounded one-way RF metrics using the shared static equations.

    The total_losses_db field contains free-space and additional path losses.
    The transmit cable and pointing losses are already applied to EIRP.
    """
    rx_summary = _received_power(
        tx_power_watts=tx_power_watts,
        tx_antenna_gain_dbi=tx_antenna_gain_dbi,
        rx_antenna_gain_dbi=rx_antenna_gain_dbi,
        frequency_hz=frequency_hz,
        slant_range_m=slant_range_m,
        additional_losses_db=additional_losses_db,
        tx_losses_db=tx_losses_db,
        pointing_loss_db=pointing_loss_db,
    )

    noise_summary = _thermal_noise(
        system_temp_k=system_temp_k,
        bandwidth_hz=bandwidth_hz,
    )

    c_n0 = calculate_c_n0(rx_summary["received_power_dbw"], system_temp_k)
    eb_n0 = calculate_eb_n0(c_n0, bit_rate_bps)
    margin = calculate_link_margin(eb_n0, required_eb_n0_db)

    return {
        **rx_summary,
        **noise_summary,
        "c_n_db": rx_summary["received_power_dbw"] - noise_summary["noise_power_dbw"],
        "c_n0_db_hz": c_n0,
        "eb_n0_db": eb_n0,
        "required_eb_n0_db": required_eb_n0_db,
        "link_margin_db": margin,
    }


def evaluate_link_budget(
    tx_power_watts: float,
    tx_antenna_gain_dbi: float,
    rx_antenna_gain_dbi: float,
    frequency_hz: float,
    slant_range_m: float,
    system_temp_k: float,
    bandwidth_hz: float,
    bit_rate_bps: float,
    required_eb_n0_db: float,
    additional_losses_db: float = 0.0,
    *,
    tx_losses_db: float = 0.0,
    pointing_loss_db: float = 0.0,
) -> dict[str, float | bool | str]:
    """Assess link performance using EIRP after transmitter and pointing losses."""
    metrics = calculate_link_metrics(
        tx_power_watts,
        tx_antenna_gain_dbi,
        rx_antenna_gain_dbi,
        frequency_hz,
        slant_range_m,
        system_temp_k,
        bandwidth_hz,
        bit_rate_bps,
        required_eb_n0_db,
        additional_losses_db,
        tx_losses_db=tx_losses_db,
        pointing_loss_db=pointing_loss_db,
    )
    is_link_closed = metrics["link_margin_db"] >= 0.0
    fields = (
        "eirp_dbw",
        "fspl_db",
        "received_power_dbw",
        "received_power_dbm",
        "noise_power_dbm",
        "c_n0_db_hz",
        "eb_n0_db",
        "required_eb_n0_db",
        "link_margin_db",
    )
    return {
        **{field: round(metrics[field], 2) for field in fields},
        "is_link_closed": is_link_closed,
        "link_status": "LINK CLOSED (PASS)" if is_link_closed else "LINK DEGRADED (FAIL)",
    }


def calculate_distance_sensitivity(
    tx_power_watts: float,
    tx_antenna_gain_dbi: float,
    rx_antenna_gain_dbi: float,
    frequency_hz: float,
    system_temp_k: float,
    bandwidth_hz: float,
    bit_rate_bps: float,
    required_eb_n0_db: float,
    min_slant_range_m: float,
    max_slant_range_m: float,
    num_points: int = 50,
    additional_losses_db: float = 0.0,
    *,
    tx_losses_db: float = 0.0,
    pointing_loss_db: float = 0.0,
) -> dict[str, list[float]]:
    """Evaluate received power and link margin across a range of slant distances."""
    _positive(min_slant_range_m, "Minimum slant range")
    _positive(max_slant_range_m, "Maximum slant range")
    if max_slant_range_m <= min_slant_range_m:
        raise ValueError("Invalid slant range bounds. Must be positive and max > min.")
    if not isinstance(num_points, int) or num_points < 2:
        raise ValueError("num_points must be an integer of at least 2.")

    step = (max_slant_range_m - min_slant_range_m) / (num_points - 1)
    ranges_km: list[float] = []
    received_powers_dbm: list[float] = []
    link_margins_db: list[float] = []

    for i in range(num_points):
        d_m = max_slant_range_m if i == num_points - 1 else min_slant_range_m + i * step
        res = evaluate_link_budget(
            tx_power_watts=tx_power_watts,
            tx_antenna_gain_dbi=tx_antenna_gain_dbi,
            rx_antenna_gain_dbi=rx_antenna_gain_dbi,
            frequency_hz=frequency_hz,
            slant_range_m=d_m,
            system_temp_k=system_temp_k,
            bandwidth_hz=bandwidth_hz,
            bit_rate_bps=bit_rate_bps,
            required_eb_n0_db=required_eb_n0_db,
            additional_losses_db=additional_losses_db,
            tx_losses_db=tx_losses_db,
            pointing_loss_db=pointing_loss_db,
        )
        ranges_km.append(round(d_m / 1000.0, 2))
        received_powers_dbm.append(res["received_power_dbm"])
        link_margins_db.append(res["link_margin_db"])

    return {
        "slant_ranges_km": ranges_km,
        "received_powers_dbm": received_powers_dbm,
        "link_margins_db": link_margins_db,
    }
