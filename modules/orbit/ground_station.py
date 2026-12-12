"""Validated ground station inputs on the WGS84 ellipsoid."""

import math
from dataclasses import dataclass

from skyfield.api import wgs84
from skyfield.toposlib import GeographicPosition

_WGS84_POLAR_RADIUS_M = wgs84.radius.m * (1 - 1 / wgs84.inverse_flattening)


@dataclass(frozen=True, slots=True)
class GroundStation:
    """A WGS84 observer with an elevation mask in degrees."""

    name: str
    latitude_deg: float
    longitude_deg: float
    altitude_m: float = 0.0
    min_elevation_deg: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Ground station name must be non-empty.")
        if not -90 <= self.latitude_deg <= 90:
            raise ValueError("Geodetic latitude must be between -90 and 90 degrees.")
        if not -180 <= self.longitude_deg <= 180:
            raise ValueError("Longitude must be between -180 and 180 degrees.")
        if (
            not math.isfinite(self.altitude_m)
            or self.altitude_m <= -_WGS84_POLAR_RADIUS_M
        ):
            raise ValueError(
                "WGS84 ellipsoid altitude must be finite and above the Earth-centre limit."
            )
        if not 0 <= self.min_elevation_deg <= 90:
            raise ValueError("Minimum elevation must be between 0 and 90 degrees.")

    def to_skyfield(self) -> GeographicPosition:
        """Return the station's WGS84 position, including signed ellipsoid height."""
        return wgs84.latlon(
            self.latitude_deg, self.longitude_deg, elevation_m=self.altitude_m
        )
