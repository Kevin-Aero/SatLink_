"""ITU-R P.838-3 specific loss and P.618-13 Earth-space rain attenuation."""

from dataclasses import dataclass
from functools import lru_cache
from math import atan2, cos, degrees, exp, expm1, isfinite, log, radians, sin, sqrt

from itur.models import itu837, itu838, itu839

from modules.propagation import UnsupportedPropagation


def _validate_rate(rate_mm_h: float) -> None:
    if not 0 <= rate_mm_h <= 1000:
        raise ValueError("Rain rate must be in [0, 1000] mm/h.")


def _validate_tilt(tilt_deg: float) -> None:
    if not -90 <= tilt_deg <= 90:
        raise ValueError("Polarization tilt must be in [-90, 90] degrees.")


def _validate_heights(station_altitude_km: float, rain_height_km: float | None) -> None:
    if not -0.5 <= station_altitude_km <= 10:
        raise ValueError("Station altitude must be in [-0.5, 10] km above MSL.")
    if rain_height_km is not None and not 0 <= rain_height_km <= 15:
        raise ValueError("Rain height must be in [0, 15] km above MSL.")


def _validate_slant(frequency_ghz: float, elevation_deg: float, max_ghz: float) -> None:
    if not 1 <= frequency_ghz <= max_ghz:
        raise UnsupportedPropagation(f"Rain model frequency must be in [1, {max_ghz:g}] GHz.")
    if not 0 < elevation_deg <= 90:
        raise UnsupportedPropagation("Rain path elevation must be in (0, 90] degrees.")


def rain_specific_attenuation(
    frequency_ghz: float, rain_rate_mm_h: float, elevation_deg: float, tilt_deg: float = 45
) -> float:
    """Specific attenuation in dB/km. Circular polarization uses 45° tilt."""
    if not 1 <= frequency_ghz <= 1000:
        raise UnsupportedPropagation("P.838 frequency must be in [1, 1000] GHz.")
    if not 0 <= elevation_deg <= 90:
        raise UnsupportedPropagation("P.838 elevation must be in [0, 90] degrees.")
    _validate_rate(rain_rate_mm_h)
    _validate_tilt(tilt_deg)
    if rain_rate_mm_h == 0:
        return 0.0
    if itu838.get_version() != 3:
        raise RuntimeError("The rain model requires ITU-Rpy P.838-3.")
    k, alpha = itu838.rain_specific_attenuation_coefficients(
        frequency_ghz, elevation_deg, tilt_deg
    )
    return float(k * rain_rate_mm_h**alpha)


def _rain_path_km(height_difference_km: float, elevation_deg: float) -> float:
    sine = sin(radians(elevation_deg))
    if elevation_deg >= 5:
        return height_difference_km / sine
    # P.618 low-elevation geometry with an effective Earth radius of 8500 km.
    return 2 * height_difference_km / (sqrt(sine**2 + 2 * height_difference_km / 8500) + sine)


@dataclass(frozen=True, slots=True)
class DeterministicRain:
    """Uniform local rain from the station to rain height, both in km above MSL."""

    rain_rate_mm_h: float
    rain_height_km: float
    station_altitude_km: float = 0
    tilt_deg: float = 45

    def __post_init__(self) -> None:
        _validate_rate(self.rain_rate_mm_h)
        _validate_heights(self.station_altitude_km, self.rain_height_km)
        _validate_tilt(self.tilt_deg)

    def attenuation_db(self, frequency_ghz: float, elevation_deg: float) -> float:
        _validate_slant(frequency_ghz, elevation_deg, 1000)
        depth = self.rain_height_km - self.station_altitude_km
        if depth <= 0 or self.rain_rate_mm_h == 0:
            return 0.0
        specific = rain_specific_attenuation(
            frequency_ghz, self.rain_rate_mm_h, elevation_deg, self.tilt_deg
        )
        return specific * _rain_path_km(depth, elevation_deg)


@lru_cache(maxsize=256)
def _mapped_rain_height_km(latitude_deg: float, longitude_deg: float) -> float:
    return float(itu839.rain_height(latitude_deg, longitude_deg).value)


@lru_cache(maxsize=256)
def _mapped_rain_rate_mm_h(latitude_deg: float, longitude_deg: float) -> float:
    return float(itu837.rainfall_rate(latitude_deg, longitude_deg, 0.01).value)


@dataclass(frozen=True, slots=True)
class StatisticalRain:
    """P.618 long-term attenuation exceeded for a percentage of an average year."""

    latitude_deg: float
    longitude_deg: float
    station_altitude_km: float = 0
    tilt_deg: float = 45
    exceedance_percent: float = 0.01
    rain_height_km: float | None = None
    rain_rate_001_mm_h: float | None = None

    def __post_init__(self) -> None:
        if not -90 <= self.latitude_deg <= 90 or not -180 <= self.longitude_deg <= 180:
            raise ValueError("Latitude and longitude must be in [-90, 90] and [-180, 180] degrees.")
        if not 0.001 <= self.exceedance_percent <= 5:
            raise ValueError("P.618 exceedance must be in [0.001, 5] percent.")
        _validate_heights(self.station_altitude_km, self.rain_height_km)
        _validate_tilt(self.tilt_deg)
        if self.rain_rate_001_mm_h is not None:
            _validate_rate(self.rain_rate_001_mm_h)

    def attenuation_db(self, frequency_ghz: float, elevation_deg: float) -> float:
        _validate_slant(frequency_ghz, elevation_deg, 55)
        coordinates = (self.latitude_deg, self.longitude_deg)
        height = self.rain_height_km
        rate = self.rain_rate_001_mm_h
        if height is None:
            if itu839.get_version() != 4:
                raise RuntimeError("Mapped rain height requires ITU-Rpy P.839-4.")
            height = _mapped_rain_height_km(*coordinates)
        depth = height - self.station_altitude_km
        if depth <= 0:
            return 0.0
        if rate is None:
            if itu837.get_version() != 7:
                raise RuntimeError("Mapped rain rate requires ITU-Rpy P.837-7.")
            rate = _mapped_rain_rate_mm_h(*coordinates)
        if rate == 0:
            return 0.0

        specific = rain_specific_attenuation(frequency_ghz, rate, elevation_deg, self.tilt_deg)
        slant = _rain_path_km(depth, elevation_deg)
        sine = sin(radians(elevation_deg))
        cosine = cos(radians(elevation_deg))
        horizontal = slant * cosine
        horizontal_reduction = 1 / (
            1 + 0.78 * sqrt(horizontal * specific / frequency_ghz)
            + 0.38 * expm1(-2 * horizontal)
        )
        adjusted_horizontal = horizontal * horizontal_reduction
        if degrees(atan2(depth, adjusted_horizontal)) > elevation_deg:
            reduced_slant = slant * horizontal_reduction
        else:
            reduced_slant = depth / sine
        latitude = abs(self.latitude_deg)
        xi = max(36 - latitude, 0)
        vertical_reduction = 1 / (
            1 + sqrt(sine) * (
                -31 * expm1(-elevation_deg / (1 + xi))
                * sqrt(reduced_slant * specific) / frequency_ghz**2 - 0.45
            )
        )
        attenuation_001 = specific * reduced_slant * vertical_reduction
        if attenuation_001 == 0:
            return 0.0

        p = self.exceedance_percent
        beta = 0.0
        if p < 1 and latitude < 36:
            beta = -0.005 * (latitude - 36)
            if elevation_deg <= 25:
                beta += 1.8 - 4.25 * sine
        exponent = 0.655 + 0.033 * log(p) - 0.045 * log(attenuation_001) - beta * (1 - p) * sine
        attenuation = attenuation_001 * (p / 0.01) ** -exponent
        if not isfinite(attenuation) or attenuation < 0:
            raise UnsupportedPropagation("P.618 produced an invalid attenuation.")
        return attenuation
