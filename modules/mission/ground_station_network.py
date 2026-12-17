"""Analyze one satellite from multiple independently configured stations."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from modules.calculations.dynamic_link_budget import (
    DynamicLinkBudget,
    LinkConfig,
    analyze_link_budget,
)
from modules.communications.throughput import ThroughputConfig
from modules.mission.communication_windows import (
    CommunicationDirection,
    CommunicationRequirements,
    TimeInterval,
    analyze_communication_windows,
)
from modules.mission.mission_performance import (
    MissionPerformance,
    analyze_configured_mission,
)
from modules.orbit.doppler import DopplerAnalysis, analyze_doppler
from modules.orbit.ground_station import GroundStation
from modules.orbit.orbit_propagator import OrbitSample, propagate_orbit
from modules.orbit.satellite_tracking import TrackingSample, track_orbit_samples
from modules.orbit.tle_parser import TLE


@dataclass(frozen=True, slots=True)
class StationLink:
    uplink: LinkConfig
    downlink: LinkConfig
    throughput: ThroughputConfig
    payload_direction: CommunicationDirection = CommunicationDirection.DOWNLINK
    requirements: CommunicationRequirements | None = None

    def __post_init__(self) -> None:
        direction = CommunicationDirection(self.payload_direction)
        object.__setattr__(self, "payload_direction", direction)
        if direction is CommunicationDirection.BIDIRECTIONAL:
            raise ValueError("Select uplink or downlink as the payload direction.")
        if (
            self.requirements is not None
            and direction not in self.requirements.required_directions
        ):
            raise ValueError(
                "Communication requirements must include the payload direction."
            )
        payload = getattr(self, direction.value)
        if (
            payload.modulation is not None
            and payload.modulation != self.throughput.modulation
        ):
            raise ValueError(
                "The payload link and throughput configuration must use the same modulation."
            )


@dataclass(frozen=True, slots=True)
class NetworkStation:
    station: GroundStation
    link: StationLink


@dataclass(frozen=True, slots=True)
class StationPass(TimeInterval):
    pass_id: int
    max_elevation_deg: float


@dataclass(frozen=True, slots=True)
class StationAnalysis:
    config: NetworkStation
    tracking: tuple[TrackingSample, ...]
    doppler: DopplerAnalysis
    link_budget: DynamicLinkBudget
    geometric_passes: tuple[StationPass, ...]
    performance: MissionPerformance


@dataclass(frozen=True, slots=True)
class GroundStationNetworkAnalysis:
    timestamps_utc: tuple[datetime, ...]
    stations: dict[str, StationAnalysis]


@dataclass(frozen=True, slots=True)
class GroundStationNetwork:
    """Use unique GroundStation names as stable station identifiers."""

    stations: tuple[NetworkStation, ...]

    def __post_init__(self) -> None:
        stations = tuple(self.stations)
        identifiers = {member.station.name for member in stations}
        if not stations or len(stations) != len(identifiers):
            raise ValueError("Provide one or more uniquely named network stations.")
        object.__setattr__(self, "stations", stations)

    def analyze(
        self, orbit_samples: Iterable[OrbitSample]
    ) -> GroundStationNetworkAnalysis:
        """Reuse the same propagated trajectory for every station."""
        samples = tuple(orbit_samples)
        if any(sample.timestamp_utc.utcoffset() is None for sample in samples):
            raise ValueError("Orbit timestamps must be timezone-aware.")
        orbit = tuple(
            sample
            if sample.timestamp_utc.tzinfo is UTC
            else replace(sample, timestamp_utc=sample.timestamp_utc.astimezone(UTC))
            for sample in samples
        )
        return GroundStationNetworkAnalysis(
            tuple(sample.timestamp_utc for sample in orbit),
            {
                member.station.name: _analyze_station(orbit, member)
                for member in self.stations
            },
        )

    def simulate(
        self, tle: TLE, start_utc: datetime, duration: timedelta, time_step: timedelta
    ) -> GroundStationNetworkAnalysis:
        return self.analyze(propagate_orbit(tle, start_utc, duration, time_step))


def _analyze_station(
    orbit: tuple[OrbitSample, ...], member: NetworkStation
) -> StationAnalysis:
    station, link = member.station, member.link
    tracking = tuple(track_orbit_samples(orbit, station))
    requirements = link.requirements
    doppler = analyze_doppler(
        tracking,
        uplink_frequency_hz=link.uplink.frequency_hz,
        downlink_frequency_hz=link.downlink.frequency_hz,
        tolerance_hz=requirements.doppler_tolerance_hz if requirements else None,
    )
    budget = analyze_link_budget(tracking, uplink=link.uplink, downlink=link.downlink)
    performance = analyze_configured_mission(
        budget,
        station,
        doppler.samples,
        uplink=link.uplink,
        downlink=link.downlink,
        throughput=link.throughput,
        payload_direction=link.payload_direction,
        requirements=requirements,
    )
    # A higher RF elevation threshold should not shorten the station's geometric pass.
    geometry = performance.availability.passes
    if (
        requirements is not None
        and requirements.minimum_elevation_deg > station.min_elevation_deg
    ):
        geometry = analyze_communication_windows(
            budget,
            CommunicationRequirements(minimum_elevation_deg=station.min_elevation_deg),
        ).passes

    geometric_passes = tuple(
        StationPass(
            contact.start_utc,
            contact.end_utc,
            contact.pass_id,
            contact.max_elevation_deg,
        )
        for contact in geometry
    )
    return StationAnalysis(
        member, tracking, doppler, budget, geometric_passes, performance
    )
