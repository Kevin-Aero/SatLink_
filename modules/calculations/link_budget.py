"""Free-space RF link budget calculations."""

import math

# Fundamental physical constants
SPEED_OF_LIGHT = 299792458.0  # m/s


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


def calculate_eirp(tx_power_watts: float, tx_antenna_gain_dbi: float) -> float:
    """Calculate Effective Isotropic Radiated Power (EIRP) in dBW."""
    gain = _finite(tx_antenna_gain_dbi, "Transmitter antenna gain")
    return _finite(watts_to_dbw(tx_power_watts) + gain, "EIRP")


def _received_power(
    tx_power_watts: float,
    tx_antenna_gain_dbi: float,
    rx_antenna_gain_dbi: float,
    frequency_hz: float,
    slant_range_m: float,
    additional_losses_db: float,
) -> dict[str, float]:
    if _finite(additional_losses_db, "Additional losses") < 0:
        raise ValueError("Additional losses cannot be negative.")

    eirp_dbw = calculate_eirp(tx_power_watts, tx_antenna_gain_dbi)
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
) -> dict[str, float]:
    """Return the link budget rounded to two decimal places."""
    metrics = _received_power(
        tx_power_watts,
        tx_antenna_gain_dbi,
        rx_antenna_gain_dbi,
        frequency_hz,
        slant_range_m,
        additional_losses_db,
    )
    return {key: round(value, 2) for key, value in metrics.items()}
