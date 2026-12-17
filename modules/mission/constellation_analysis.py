"""Aggregate spherical geographic coverage and schedule a constellation's RF links."""

import math
from bisect import bisect_left
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
from itertools import pairwise

import numpy as np

from modules.calculations.orbit_geometry import EARTH_RADIUS_KM
from modules.mission.communication_windows import TimeInterval
from modules.mission.ground_station_network import GroundStationNetwork
from modules.mission.network_optimization import (
    HandoverPolicy,
    NetworkOptimization,
    optimize_ground_station_network,
    optimize_links,
    union_intervals,
)
from modules.orbit.coverage_analysis import (
    CoverageFootprint,
    CoverageLink,
    SphericalCap,
    _unit_vector,
    analyze_orbit_coverage,
)
from modules.orbit.multi_satellite import (
    MultiSatelliteAnalysis,
    SatelliteConfig,
    SimulationLimits,
    simulate_multi_satellite,
)

_EARTH_AREA_KM2 = 4 * math.pi * EARTH_RADIUS_KM**2
SatelliteLinkId = tuple[str, str]  # (satellite ID, station name)
_DEFAULT_POLICY = HandoverPolicy()
_DEFAULT_LIMITS = SimulationLimits()


@dataclass(frozen=True)
class GeographicGrid:
    """Equal-area cells spaced uniformly in sin(latitude) and longitude."""

    latitude_bands: int = 36
    longitude_bands: int = 72

    def __post_init__(self) -> None:
        if any(
            type(n) is not int or n <= 0
            for n in (self.latitude_bands, self.longitude_bands)
        ):
            raise ValueError("Geographic grid dimensions must be positive integers.")

    @property
    def cell_count(self) -> int:
        return self.latitude_bands * self.longitude_bands

    @property
    def latitude_edges_deg(self) -> np.ndarray:
        return np.degrees(np.arcsin(np.linspace(-1, 1, self.latitude_bands + 1)))

    @property
    def longitude_edges_deg(self) -> np.ndarray:
        return np.linspace(-180, 180, self.longitude_bands + 1)

    @cached_property
    def _centers(self) -> np.ndarray:
        z = (2 * (np.arange(self.latitude_bands) + 0.5) / self.latitude_bands - 1)[
            :, None
        ]
        lon = (
            math.tau * (np.arange(self.longitude_bands) + 0.5) / self.longitude_bands
            - math.pi
        )
        horizontal = np.sqrt(1 - z**2)
        return np.stack(
            (
                horizontal * np.cos(lon),
                horizontal * np.sin(lon),
                np.broadcast_to(z, (self.latitude_bands, self.longitude_bands)),
            ),
            axis=-1,
        )

    def coverage_counts(self, caps: Iterable[SphericalCap]) -> np.ndarray:
        """Count covering satellites at each cell center, ordered south to north."""
        counts = np.zeros((self.latitude_bands, self.longitude_bands), dtype=np.int32)
        for cap in caps:
            if cap.radius_deg > 0:
                axis = _unit_vector(cap.latitude_deg, cap.longitude_deg)
                dot = np.einsum("...j,j->...", self._centers, axis)
                counts += dot >= math.cos(math.radians(cap.radius_deg))
        return counts


@dataclass(frozen=True, slots=True)
class GeographicStatistics:
    union_percent: float
    overlap_percent: float
    uncovered_percent: float
    missing_satellites: int

    @property
    def union_km2(self) -> float:
        return self.union_percent * _EARTH_AREA_KM2 / 100

    @property
    def overlap_km2(self) -> float:
        return self.overlap_percent * _EARTH_AREA_KM2 / 100

    @property
    def uncovered_km2(self) -> float:
        return self.uncovered_percent * _EARTH_AREA_KM2 / 100


@dataclass(frozen=True, slots=True)
class GeographicSnapshot:
    timestamp_utc: datetime
    geometric: GeographicStatistics
    communication: GeographicStatistics | None


@dataclass(frozen=True, slots=True)
class GeographicMissionStatistics:
    peak_union_percent: float
    mean_union_percent: float
    ever_covered_percent: float


@dataclass(frozen=True, slots=True)
class CoverageLocation:
    name: str
    latitude_deg: float
    longitude_deg: float

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Coverage location name must be non-empty.")
        if not -90 <= self.latitude_deg <= 90 or not -180 <= self.longitude_deg <= 180:
            raise ValueError(
                "Coverage location coordinates are outside the valid ranges."
            )


@dataclass(frozen=True, slots=True)
class LocationVisibility:
    visible_at_samples: tuple[bool | None, ...]
    continuous_visibility: tuple[TimeInterval, ...]
    coverage_gaps: tuple[TimeInterval, ...]
    unobserved_intervals: tuple[TimeInterval, ...]
    revisit_intervals_seconds: tuple[float, ...]

    @property
    def covered_seconds(self) -> float:
        return math.fsum(
            interval.duration_seconds for interval in self.continuous_visibility
        )

    @property
    def maximum_gap_seconds(self) -> float:
        return max(
            (interval.duration_seconds for interval in self.coverage_gaps), default=0.0
        )


@dataclass(frozen=True, slots=True)
class LocationCoverage:
    location: CoverageLocation
    geometric: LocationVisibility
    individual: dict[str, LocationVisibility]
    communication: LocationVisibility | None


@dataclass(frozen=True, slots=True)
class ConstellationStation:
    geometric_intervals: tuple[TimeInterval, ...]
    communication: NetworkOptimization[str]


@dataclass(frozen=True, slots=True)
class ConstellationAnalysis:
    fleet: MultiSatelliteAnalysis
    grid: GeographicGrid
    footprints: dict[str, tuple[CoverageFootprint, ...]]
    geographic_snapshots: tuple[GeographicSnapshot, ...]
    geographic_mission: GeographicMissionStatistics
    communication_coverage_mission: GeographicMissionStatistics | None
    locations: dict[str, LocationCoverage]
    stations: dict[str, ConstellationStation]
    satellite_performance: dict[str, NetworkOptimization[str]]
    communication: NetworkOptimization[SatelliteLinkId]

    @property
    def contact_improvement_seconds(self) -> float:
        return self.communication.combined.usable_seconds - max(
            (
                item.combined.usable_seconds
                for item in self.satellite_performance.values()
            ),
            default=0.0,
        )

    @property
    def transfer_improvement_bits(self) -> float:
        return self.communication.combined.transferred.bits - max(
            (
                item.combined.transferred.bits
                for item in self.satellite_performance.values()
            ),
            default=0.0,
        )

    def coverage_grid_at(
        self, timestamp_utc: datetime, *, communication: bool = False
    ) -> np.ndarray:
        """Return a cell-count map at a simulation timestamp."""
        if timestamp_utc.utcoffset() is None:
            raise ValueError("Coverage grid timestamp must be timezone-aware.")
        timestamps = self.fleet.timestamps_utc
        index = bisect_left(timestamps, timestamp_utc)
        if index == len(timestamps) or timestamps[index] != timestamp_utc:
            raise ValueError("Choose a timestamp from the constellation timeline.")
        if communication and self.communication_coverage_mission is None:
            raise ValueError("No geographic communication models were configured.")
        return self.grid.coverage_counts(_caps(self.footprints, index, communication))


def _caps(footprints, index, communication):
    for track in footprints.values():
        row = track[index]
        cap = row.communication if communication else row.geometric
        if cap is not None:
            yield cap


def _statistics(counts: np.ndarray, missing: int) -> GeographicStatistics:
    cells = counts.size
    covered = np.count_nonzero(counts)
    return GeographicStatistics(
        100 * covered / cells,
        100 * np.count_nonzero(counts >= 2) / cells,
        100 * (cells - covered) / cells,
        missing,
    )


def _mission_geography(timestamps, fractions, ever_covered):
    duration = (timestamps[-1] - timestamps[0]).total_seconds()
    integrated = math.fsum(
        (end - start).total_seconds() * (a + b) / 2
        for (start, end), (a, b) in zip(pairwise(timestamps), pairwise(fractions))
    )
    return GeographicMissionStatistics(
        max(fractions),
        integrated / duration if duration else fractions[0],
        100 * np.count_nonzero(ever_covered) / ever_covered.size,
    )


def _geography(timestamps, footprints, rf_ids, grid):
    shape = (grid.latitude_bands, grid.longitude_bands)
    ever_geometric = np.zeros(shape, dtype=bool)
    ever_communication = np.zeros(shape, dtype=bool) if rf_ids else None
    snapshots = []
    for i, timestamp in enumerate(timestamps):
        counts = grid.coverage_counts(_caps(footprints, i, False))
        ever_geometric |= counts > 0
        geom = _statistics(
            counts, sum(track[i].geometric is None for track in footprints.values())
        )
        rf = None
        if ever_communication is not None:
            counts = grid.coverage_counts(_caps(footprints, i, True))
            ever_communication |= counts > 0
            rf = _statistics(
                counts, sum(footprints[key][i].geometric is None for key in rf_ids)
            )
        snapshots.append(GeographicSnapshot(timestamp, geom, rf))
    geometric = _mission_geography(
        timestamps,
        [row.geometric.union_percent for row in snapshots],
        ever_geometric,
    )
    communication = None
    if ever_communication is not None:
        communication = _mission_geography(
            timestamps,
            [row.communication.union_percent for row in snapshots],
            ever_communication,
        )
    return tuple(snapshots), geometric, communication


def _clearance(
    row: CoverageFootprint, location_axis: np.ndarray, communication: bool
) -> float | None:
    if row.geometric is None:
        return None
    cap = row.communication if communication else row.geometric
    if cap is None:
        return -math.inf
    axis = _unit_vector(cap.latitude_deg, cap.longitude_deg)
    separation = math.degrees(
        math.atan2(np.linalg.norm(np.cross(axis, location_axis)), axis @ location_axis)
    )
    return cap.radius_deg - separation


def _difference(
    intervals: tuple[TimeInterval, ...], removed: tuple[TimeInterval, ...]
) -> tuple[TimeInterval, ...]:
    """Subtract sorted, merged intervals in linear time."""
    output = []
    index = 0
    for interval in intervals:
        start, end = interval.start_utc, interval.end_utc
        while index < len(removed) and removed[index].end_utc <= start:
            index += 1
        while index < len(removed) and removed[index].start_utc < end:
            cut = removed[index]
            if start < cut.start_utc:
                output.append(TimeInterval(start, cut.start_utc))
            start = max(start, cut.end_utc)
            if start >= end:
                break
            index += 1
        if start < end:
            output.append(TimeInterval(start, end))
    return tuple(output)


def _location_visibility(
    timestamps: tuple[datetime, ...], tracks: Iterable[tuple[float | None, ...]]
) -> LocationVisibility:
    tracks = tuple(tracks)
    covered: list[TimeInterval] = []
    uncertain: list[TimeInterval] = []
    at_samples = []
    for observations in zip(*tracks, strict=True):
        if any(value is not None and value >= 0 for value in observations):
            at_samples.append(True)
        else:
            at_samples.append(None if None in observations else False)
    for track in tracks:
        for (start, end), (left, right) in zip(pairwise(timestamps), pairwise(track)):
            if left is None or right is None:
                uncertain.append(TimeInterval(start, end))
            elif left >= 0 and right >= 0:
                covered.append(TimeInterval(start, end))
            elif (left >= 0) != (right >= 0):
                fraction = (
                    left / (left - right)
                    if math.isfinite(left) and math.isfinite(right)
                    else 0.5
                )
                crossing = start + (end - start) * fraction
                covered.append(
                    TimeInterval(start, crossing)
                    if left >= 0
                    else TimeInterval(crossing, end)
                )

    visible = union_intervals(covered)
    unknown = _difference(union_intervals(uncertain), visible)
    all_time = (
        (TimeInterval(timestamps[0], timestamps[-1]),)
        if timestamps[-1] > timestamps[0]
        else ()
    )
    gaps = _difference(all_time, union_intervals([*visible, *unknown]))
    revisits = tuple(
        (right.start_utc - left.start_utc).total_seconds()
        for left, right in pairwise(visible)
    )
    return LocationVisibility(tuple(at_samples), visible, gaps, unknown, revisits)


def _locations(timestamps, locations, footprints, rf_ids):
    result = {}
    for location in locations:
        axis = _unit_vector(location.latitude_deg, location.longitude_deg)
        geometry = {
            key: tuple(_clearance(row, axis, False) for row in track)
            for key, track in footprints.items()
        }
        rf = None
        if rf_ids:
            rf = _location_visibility(
                timestamps,
                (
                    tuple(_clearance(row, axis, True) for row in footprints[key])
                    for key in rf_ids
                ),
            )
        result[location.name] = LocationCoverage(
            location,
            _location_visibility(timestamps, geometry.values()),
            {
                key: _location_visibility(timestamps, (track,))
                for key, track in geometry.items()
            },
            rf,
        )
    return result


def analyze_constellation(
    fleet: MultiSatelliteAnalysis,
    *,
    locations: Iterable[CoverageLocation] = (),
    minimum_elevation_deg: float = 0.0,
    coverage_links: Mapping[str, CoverageLink] | None = None,
    grid: GeographicGrid = GeographicGrid(),
    policy: HandoverPolicy = _DEFAULT_POLICY,
    max_grid_evaluations: int = 100_000_000,
) -> ConstellationAnalysis:
    """Combine existing satellite reports for geographic and communication analysis."""
    timestamps = fleet.timestamps_utc
    if not timestamps or not fleet.satellites:
        raise ValueError(
            "Constellation analysis requires a non-empty fleet and UTC timeline."
        )
    locations = tuple(locations)
    if len({location.name for location in locations}) != len(locations):
        raise ValueError("Coverage location names must be unique.")
    rf_models = dict(coverage_links or {})
    unknown = rf_models.keys() - fleet.satellites.keys()
    if unknown:
        raise ValueError(
            f"Coverage links reference unknown satellites: {sorted(unknown)}"
        )
    evaluations = (
        len(timestamps) * grid.cell_count * (len(fleet.satellites) + len(rf_models))
    )
    if type(max_grid_evaluations) is not int or max_grid_evaluations < 1:
        raise ValueError("Maximum grid evaluations must be a positive integer.")
    if evaluations > max_grid_evaluations:
        raise ValueError(
            f"Geographic analysis needs {evaluations} cell evaluations, exceeding the limit."
        )

    footprints = {
        key: analyze_orbit_coverage(
            report.orbit, minimum_elevation_deg, communication=rf_models.get(key)
        )
        for key, report in fleet.satellites.items()
    }
    if any(
        tuple(row.timestamp_utc for row in track) != timestamps
        for track in footprints.values()
    ):
        raise ValueError(
            "All footprint timelines must match the constellation timeline."
        )
    snapshots, geographic, communication_coverage = _geography(
        timestamps, footprints, rf_models, grid
    )

    stations = {}
    network_links = {}
    for name, all_links in fleet.stations.items():
        links = {key: link for key, link in all_links.items() if link is not None}
        stations[name] = ConstellationStation(
            union_intervals(
                [
                    contact
                    for link in links.values()
                    for contact in link.geometric_passes
                ]
            ),
            optimize_links(timestamps, links, policy),
        )
        network_links.update(((key, name), link) for key, link in links.items())
    individual = {
        key: optimize_ground_station_network(report.network, policy)
        if report.network is not None
        else optimize_links(timestamps, {}, policy)
        for key, report in fleet.satellites.items()
    }

    return ConstellationAnalysis(
        fleet,
        grid,
        footprints,
        snapshots,
        geographic,
        communication_coverage,
        _locations(timestamps, locations, footprints, rf_models),
        stations,
        individual,
        optimize_links(timestamps, network_links, policy),
    )


def simulate_constellation(
    satellites: Iterable[SatelliteConfig],
    network: GroundStationNetwork,
    start_utc: datetime,
    duration: timedelta,
    time_step: timedelta,
    *,
    limits: SimulationLimits = _DEFAULT_LIMITS,
    locations: Iterable[CoverageLocation] = (),
    minimum_elevation_deg: float = 0.0,
    coverage_links: Mapping[str, CoverageLink] | None = None,
    grid: GeographicGrid = GeographicGrid(),
    policy: HandoverPolicy = _DEFAULT_POLICY,
    max_grid_evaluations: int = 100_000_000,
) -> ConstellationAnalysis:
    fleet = simulate_multi_satellite(
        satellites, network, start_utc, duration, time_step, limits=limits
    )
    return analyze_constellation(
        fleet,
        locations=locations,
        minimum_elevation_deg=minimum_elevation_deg,
        coverage_links=coverage_links,
        grid=grid,
        policy=policy,
        max_grid_evaluations=max_grid_evaluations,
    )
