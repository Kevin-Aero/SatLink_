"""Satellite-to-ground distances for a spherical Earth and a sea-level station."""

import math

EARTH_RADIUS_KM = 6371.0


def _validate_altitude(altitude_km: float) -> None:
    if not math.isfinite(altitude_km) or altitude_km <= 0:
        raise ValueError("Satellite altitude must be positive and finite.")


def calculate_slant_range(altitude_km: float, separation_angle_deg: float) -> float:
    """Return slant range in km for a geocentric separation of 0 to 180 degrees."""
    _validate_altitude(altitude_km)
    if not 0 <= separation_angle_deg <= 180:
        raise ValueError("Separation angle must be between 0 and 180 degrees.")

    half_angle = math.radians(separation_angle_deg / 2)
    chord = 2 * math.sqrt(EARTH_RADIUS_KM) * math.sqrt(EARTH_RADIUS_KM + altitude_km)
    return math.hypot(altitude_km, chord * math.sin(half_angle))


def slant_range_at_elevation(altitude_km: float, elevation_deg: float) -> float:
    """Return slant range in km at a station elevation of 0 to 90 degrees."""
    _validate_altitude(altitude_km)
    if not 0 <= elevation_deg <= 90:
        raise ValueError("Elevation angle must be between 0 and 90 degrees.")

    vertical = EARTH_RADIUS_KM * math.sin(math.radians(elevation_deg))
    radial_span = 2 * EARTH_RADIUS_KM + altitude_km
    tangent = math.sqrt(altitude_km) * math.sqrt(radial_span)
    # Rationalize the difference of roots to retain precision at low altitudes.
    return altitude_km * (radial_span / (math.hypot(tangent, vertical) + vertical))
