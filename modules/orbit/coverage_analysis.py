"""Spherical Earth footprints from Earth-fixed satellite positions."""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise

import numpy as np
from skyfield.framelib import itrs

from modules.calculations.dynamic_link_budget import (
    LinkConfig,
    PointingModel,
    analyze_link_budget,
)
from modules.calculations.orbit_geometry import (
    EARTH_RADIUS_KM,
    slant_range_at_elevation,
)
from modules.orbit.orbit_propagator import OrbitSample, _geocentric_from_teme
from modules.orbit.satellite_tracking import TrackingSample

LonLat = tuple[float, float]


def coverage_radius_deg(altitude_km: float, minimum_elevation_deg: float) -> float:
    """Return the geocentric angular radius of a sea-level spherical footprint."""
    slant = slant_range_at_elevation(altitude_km, minimum_elevation_deg)
    if minimum_elevation_deg == 90:
        return 0.0
    elevation = math.radians(minimum_elevation_deg)
    return math.degrees(
        math.atan2(
            slant * math.cos(elevation), EARTH_RADIUS_KM + slant * math.sin(elevation)
        )
    )


def _unit_vector(latitude_deg, longitude_deg):
    lat, lon = np.radians([latitude_deg, longitude_deg])
    return np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])


def _clip_longitude(
    points: list[LonLat], boundary: float, *, keep_east: bool
) -> list[LonLat]:
    result = []
    first_lon, first_lat = points[-1]
    for lon, lat in points:
        first_inside = first_lon >= boundary if keep_east else first_lon <= boundary
        inside = lon >= boundary if keep_east else lon <= boundary
        if inside != first_inside:
            fraction = (boundary - first_lon) / (lon - first_lon)
            result.append((boundary, first_lat + fraction * (lat - first_lat)))
        if inside:
            result.append((lon, lat))
        first_lon, first_lat = lon, lat
    return result


@dataclass(frozen=True, slots=True)
class SphericalCap:
    latitude_deg: float
    longitude_deg: float
    radius_deg: float

    def __post_init__(self) -> None:
        if not -90 <= self.latitude_deg <= 90 or not -180 <= self.longitude_deg <= 180:
            raise ValueError("Footprint center must have valid latitude and longitude.")
        if not 0 <= self.radius_deg < 90:
            raise ValueError("Footprint angular radius must be in [0, 90) degrees.")

    @property
    def earth_fraction(self) -> float:
        return math.sin(math.radians(self.radius_deg) / 2) ** 2

    @property
    def earth_percent(self) -> float:
        return 100 * self.earth_fraction

    @property
    def area_km2(self) -> float:
        return 4 * math.pi * EARTH_RADIUS_KM**2 * self.earth_fraction

    def contains(self, latitude_deg: float, longitude_deg: float) -> bool:
        if not -90 <= latitude_deg <= 90 or not -180 <= longitude_deg <= 180:
            raise ValueError("Location must have valid latitude and longitude.")
        dot = _unit_vector(latitude_deg, longitude_deg) @ _unit_vector(
            self.latitude_deg, self.longitude_deg
        )
        return bool(dot >= math.cos(math.radians(self.radius_deg)) - 1e-15)

    def polygons(self, vertices: int = 180) -> tuple[tuple[LonLat, ...], ...]:
        """Return closed, counterclockwise longitude/latitude rings cut at ±180°."""
        if type(vertices) is not int or vertices < 12:
            raise ValueError("A footprint polygon needs at least 12 vertices.")
        if self.radius_deg == 0:
            return ()

        latitude, longitude, radius = map(
            math.radians, (self.latitude_deg, self.longitude_deg, self.radius_deg)
        )
        center = _unit_vector(self.latitude_deg, self.longitude_deg)
        east = np.array([-math.sin(longitude), math.cos(longitude), 0.0])
        north = np.cross(center, east)
        bearings = np.linspace(0, math.tau, vertices + 1)
        circle = math.cos(radius) * center[:, None] + math.sin(radius) * (
            north[:, None] * np.cos(bearings) + east[:, None] * np.sin(bearings)
        )
        lon = np.degrees(np.unwrap(np.arctan2(circle[1], circle[0])))
        lat = np.degrees(np.arctan2(circle[2], np.hypot(circle[0], circle[1])))
        points = list(zip(lon.tolist(), lat.tolist()))
        if abs(lon[-1] - lon[0]) > 180:
            pole = math.copysign(90.0, latitude)
            points.extend([(float(lon[-1]), pole), (float(lon[0]), pole)])
        else:
            points.pop()

        rings = []
        first_band = math.floor((min(p[0] for p in points) + 180) / 360)
        last_band = math.floor((max(p[0] for p in points) + 180) / 360)
        # Limit display bands to half the globe so polar closure can be plotted
        # without a horizontal jump all the way across a map.
        for band in range(first_band, last_band + 1):
            offset = 360 * band
            for west, east_boundary in ((offset - 180, offset), (offset, offset + 180)):
                clipped = _clip_longitude(points, west, keep_east=True)
                if not clipped:
                    continue
                clipped = _clip_longitude(clipped, east_boundary, keep_east=False)
                if len(clipped) < 3:
                    continue
                ring = [(x - offset, y) for x, y in clipped]
                ring.append(ring[0])
                area = math.fsum(
                    x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in pairwise(ring)
                )
                if area:
                    rings.append(tuple(ring if area > 0 else reversed(ring)))
        return tuple(rings)

    def to_geojson(self, vertices: int = 180) -> dict:
        """Return a GeoJSON MultiPolygon in longitude/latitude order."""
        return {
            "type": "MultiPolygon",
            "coordinates": [[list(ring)] for ring in self.polygons(vertices)],
        }


@dataclass(frozen=True, slots=True)
class CoverageLink:
    """Uniform fixed-loss link around the subsatellite point, at its configured bit rate."""

    link: LinkConfig
    required_margin_db: float = 0.0

    def __post_init__(self) -> None:
        if not math.isfinite(self.required_margin_db):
            raise ValueError("Coverage link margin must be finite.")
        link = self.link
        variable_pointing = any(
            isinstance(antenna.pointing, PointingModel)
            and callable(antenna.pointing.error_deg)
            for antenna in (link.tx_antenna, link.rx_antenna)
        )
        if (
            link.atmospheric_loss is not None
            or link.propagation_model is not None
            or callable(link.additional_losses_db)
            or variable_pointing
        ):
            raise ValueError(
                "Communication footprints require fixed losses and pointing."
            )


@dataclass(frozen=True, slots=True)
class CoverageFootprint:
    timestamp_utc: datetime
    altitude_km: float | None
    geometric: SphericalCap | None
    communication: SphericalCap | None
    communication_modeled: bool
    error_message: str | None = None


def calculate_coverage_footprint(
    timestamp_utc: datetime,
    latitude_deg: float,
    longitude_deg: float,
    altitude_km: float,
    minimum_elevation_deg: float = 0.0,
    *,
    communication: CoverageLink | None = None,
) -> CoverageFootprint:
    """Calculate geometric and optional link-limited footprints at one epoch."""
    if timestamp_utc.utcoffset() is None:
        raise ValueError("Footprint timestamp must be timezone-aware.")
    timestamp = timestamp_utc.astimezone(UTC)
    radius = coverage_radius_deg(altitude_km, minimum_elevation_deg)
    geometric = SphericalCap(latitude_deg, longitude_deg, radius)
    rf = None
    if communication is not None:
        link = communication.link
        observation = TrackingSample(timestamp, None, 0.0, 90.0, altitude_km, True, 0)
        budget = analyze_link_budget((observation,), uplink=link, downlink=link)
        evaluation = budget.samples[0].downlink
        if evaluation.metrics is None:
            raise ValueError(
                evaluation.error_message or "Could not evaluate the coverage link."
            )
        headroom = evaluation.metrics.link_margin_db - communication.required_margin_db
        if headroom >= 0:
            edge = slant_range_at_elevation(altitude_km, minimum_elevation_deg)
            edge_loss = 20 * (math.log10(edge) - math.log10(altitude_km))
            if headroom >= edge_loss:
                rf = geometric
            else:
                slant = altitude_km * 10 ** (headroom / 20)
                radial_span = math.sqrt(EARTH_RADIUS_KM) * math.sqrt(
                    EARTH_RADIUS_KM + altitude_km
                )
                transverse = math.sqrt(
                    max(0.0, (slant - altitude_km) / slant * (1 + altitude_km / slant))
                )
                angle = 2 * math.asin((slant / 2 / radial_span) * transverse)
                rf = SphericalCap(
                    latitude_deg, longitude_deg, min(radius, math.degrees(angle))
                )

    return CoverageFootprint(
        timestamp, altitude_km, geometric, rf, communication is not None
    )


def analyze_orbit_coverage(
    orbit: Iterable[OrbitSample],
    minimum_elevation_deg: float = 0.0,
    *,
    communication: CoverageLink | None = None,
) -> tuple[CoverageFootprint, ...]:
    """Batch-transform valid TEME states to Earth-fixed spherical subsatellite positions."""
    if not 0 <= minimum_elevation_deg <= 90:
        raise ValueError("Minimum elevation must be between 0 and 90 degrees.")
    samples = tuple(orbit)
    if any(s.timestamp_utc.utcoffset() is None for s in samples):
        raise ValueError("Footprint timestamps must be timezone-aware.")
    if any(a.timestamp_utc >= b.timestamp_utc for a, b in pairwise(samples)):
        raise ValueError("Footprint timestamps must increase strictly.")
    valid = [sample for sample in samples if not sample.error_code]
    positions = iter(())
    if valid:
        states = _geocentric_from_teme(
            [s.timestamp_utc for s in valid],
            [s.position_teme_km for s in valid],
            [s.velocity_teme_km_s for s in valid],
        )
        x, y, z = states.frame_xyz(itrs).km
        horizontal = np.hypot(x, y)
        positions = zip(
            np.degrees(np.arctan2(z, horizontal)),
            np.degrees(np.arctan2(y, x)),
            np.hypot(horizontal, z) - EARTH_RADIUS_KM,
        )

    result = []
    for sample in samples:
        timestamp = sample.timestamp_utc.astimezone(UTC)
        if sample.error_code:
            message = sample.error_message or f"Propagation error {sample.error_code}."
        else:
            lat, lon, altitude = map(float, next(positions))
            if altitude > 0:
                result.append(
                    calculate_coverage_footprint(
                        timestamp,
                        lat,
                        lon,
                        altitude,
                        minimum_elevation_deg,
                        communication=communication,
                    )
                )
                continue
            message = "Orbital radius is at or below the spherical Earth surface."
        result.append(
            CoverageFootprint(
                timestamp, None, None, None, communication is not None, message
            )
        )
    return tuple(result)
