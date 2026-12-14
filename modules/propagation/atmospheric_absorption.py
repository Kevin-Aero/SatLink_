"""ITU-R P.676-12 gaseous attenuation for Earth-space paths."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import lru_cache
from math import isfinite, radians, sin
from typing import TYPE_CHECKING

from itur.models import itu676

from modules.propagation import UnsupportedPropagation

if TYPE_CHECKING:
    from modules.orbit.satellite_tracking import TrackingSample


@dataclass(frozen=True, slots=True)
class AtmosphericEnvironment:
    """Local station conditions (dry-air hPa, K, g/m³, and km above MSL)."""

    pressure_hpa: float = 1013.25
    temperature_k: float = 288.15
    water_vapor_density_g_m3: float = 7.5
    station_altitude_km: float = 0.0

    def __post_init__(self) -> None:
        if not 1 <= self.pressure_hpa <= 1100:
            raise ValueError("Dry-air pressure must be in [1, 1100] hPa.")
        if not 180 <= self.temperature_k <= 319:
            raise ValueError("Temperature must be in [180, 319] K.")
        if not 0 <= self.water_vapor_density_g_m3 <= 50:
            raise ValueError("Water vapor density must be in [0, 50] g/m³.")
        if not -0.5 <= self.station_altitude_km <= 10:
            raise ValueError("Station altitude must be in [-0.5, 10] km above MSL.")

    def slant_loss_db(self, sample: "TrackingSample", frequency_hz: float) -> float:
        """Dynamic link-budget callback using the sample's elevation."""
        return gaseous_attenuation(
            self, frequency_hz / 1e9, sample.elevation_deg
        ).slant_path_db


@dataclass(frozen=True, slots=True)
class GaseousAttenuation:
    oxygen_specific_db_per_km: float
    water_vapor_specific_db_per_km: float
    slant_path_db: float

    @property
    def total_specific_db_per_km(self) -> float:
        return self.oxygen_specific_db_per_km + self.water_vapor_specific_db_per_km


@lru_cache(maxsize=256)
def _zenith_and_specific(
    frequency_ghz: float, pressure_hpa: float, density_g_m3: float, temperature_k: float
) -> tuple[float, float, float]:
    state = (frequency_ghz, pressure_hpa, density_g_m3, temperature_k)
    oxygen = float(itu676.gamma0_exact(*state).value)
    vapor = float(itu676.gammaw_exact(*state).value)
    # ITU-Rpy 0.4.0 tags these Annex 2 kilometre values with metres.
    dry_height_km, vapor_height_km = itu676.slant_inclined_path_equivalent_height(*state)
    zenith = oxygen * float(dry_height_km.value) + vapor * float(vapor_height_km.value)
    if any(not isfinite(value) or value < 0 for value in (oxygen, vapor, zenith)):
        raise UnsupportedPropagation("P.676 produced an invalid attenuation.")
    return oxygen, vapor, zenith


def gaseous_attenuation(
    environment: AtmosphericEnvironment, frequency_ghz: float, elevation_deg: float | None
) -> GaseousAttenuation:
    """Return Annex 1 local specific losses and the Annex 2 approximate slant loss."""
    if not 1 <= frequency_ghz <= 350:
        raise UnsupportedPropagation("P.676 frequency must be in [1, 350] GHz.")
    if elevation_deg is None or not 5 <= elevation_deg <= 90:
        raise UnsupportedPropagation("P.676 elevation must be in [5, 90] degrees.")
    if itu676.get_version() != 12:
        raise RuntimeError("The gaseous model requires ITU-Rpy P.676-12.")

    oxygen, vapor, zenith = _zenith_and_specific(
        frequency_ghz,
        environment.pressure_hpa,
        environment.water_vapor_density_g_m3,
        environment.temperature_k,
    )
    return GaseousAttenuation(oxygen, vapor, zenith / sin(radians(elevation_deg)))


def sweep_frequency(
    environment: AtmosphericEnvironment, frequencies_ghz: Iterable[float], elevation_deg: float
) -> tuple[GaseousAttenuation, ...]:
    return tuple(
        gaseous_attenuation(environment, frequency, elevation_deg) for frequency in frequencies_ghz
    )


def sweep_elevation(
    environment: AtmosphericEnvironment, frequency_ghz: float, elevations_deg: Iterable[float]
) -> tuple[GaseousAttenuation, ...]:
    return tuple(
        gaseous_attenuation(environment, frequency_ghz, elevation) for elevation in elevations_deg
    )


def sweep_water_vapor_density(
    environment: AtmosphericEnvironment,
    frequency_ghz: float,
    elevation_deg: float,
    densities_g_m3: Iterable[float],
) -> tuple[GaseousAttenuation, ...]:
    return tuple(
        gaseous_attenuation(
            replace(environment, water_vapor_density_g_m3=density), frequency_ghz, elevation_deg
        )
        for density in densities_g_m3
    )


def sweep_pressure(
    environment: AtmosphericEnvironment,
    frequency_ghz: float,
    elevation_deg: float,
    pressures_hpa: Iterable[float],
) -> tuple[GaseousAttenuation, ...]:
    return tuple(
        gaseous_attenuation(
            replace(environment, pressure_hpa=pressure), frequency_ghz, elevation_deg
        )
        for pressure in pressures_hpa
    )
