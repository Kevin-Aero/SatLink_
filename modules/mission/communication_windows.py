"""Estimate usable communication time from sampled geometry and RF data."""

import math
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from itertools import groupby, pairwise

from modules.calculations.dynamic_link_budget import (
    DynamicLinkBudget,
    LinkBudgetSample,
    LinkConfig,
    LinkStatus,
    analyze_link_budget,
)
from modules.orbit.doppler import DopplerSample, analyze_doppler
from modules.orbit.ground_station import GroundStation
from modules.orbit.satellite_tracking import track_satellite
from modules.orbit.tle_parser import TLE


class CommunicationDirection(StrEnum):
    UPLINK = "uplink"
    DOWNLINK = "downlink"
    BIDIRECTIONAL = "bidirectional"


class LimitingFactor(StrEnum):
    INVALID_PROPAGATION = "invalid_propagation"
    BELOW_ELEVATION_MASK = "below_elevation_mask"
    INVALID_UPLINK_BUDGET = "invalid_uplink_budget"
    INVALID_DOWNLINK_BUDGET = "invalid_downlink_budget"
    INSUFFICIENT_UPLINK_MARGIN = "insufficient_uplink_margin"
    INSUFFICIENT_DOWNLINK_MARGIN = "insufficient_downlink_margin"
    INVALID_UPLINK_EB_N0 = "invalid_uplink_eb_n0"
    INVALID_DOWNLINK_EB_N0 = "invalid_downlink_eb_n0"
    INSUFFICIENT_UPLINK_EB_N0 = "insufficient_uplink_eb_n0"
    INSUFFICIENT_DOWNLINK_EB_N0 = "insufficient_downlink_eb_n0"
    INVALID_UPLINK_DOPPLER = "invalid_uplink_doppler"
    INVALID_DOWNLINK_DOPPLER = "invalid_downlink_doppler"
    EXCESSIVE_UPLINK_DOPPLER = "excessive_uplink_doppler"
    EXCESSIVE_DOWNLINK_DOPPLER = "excessive_downlink_doppler"


class ConstraintStatus(StrEnum):
    MET = "met"
    NOT_MET = "not_met"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class CommunicationRequirements:
    minimum_elevation_deg: float = 0.0
    required_margin_db: float = 0.0
    doppler_tolerance_hz: float | None = None
    direction: CommunicationDirection = CommunicationDirection.BIDIRECTIONAL

    def __post_init__(self) -> None:
        if not 0 <= self.minimum_elevation_deg <= 90:
            raise ValueError("Minimum elevation must be between 0 and 90 degrees.")
        if not math.isfinite(self.required_margin_db):
            raise ValueError("Required link margin must be finite.")
        if self.doppler_tolerance_hz is not None and (
            not math.isfinite(self.doppler_tolerance_hz)
            or self.doppler_tolerance_hz < 0
        ):
            raise ValueError("Doppler tolerance must be finite and non-negative.")
        object.__setattr__(self, "direction", CommunicationDirection(self.direction))

    @property
    def required_directions(self) -> tuple[str, ...]:
        if self.direction == CommunicationDirection.BIDIRECTIONAL:
            return ("uplink", "downlink")
        return (self.direction.value,)


@dataclass(frozen=True, slots=True)
class ConstraintAssessment:
    constraint: LimitingFactor
    status: ConstraintStatus
    limiting_factor: LimitingFactor | None


@dataclass(frozen=True, slots=True)
class SampleAssessment:
    timestamp_utc: datetime
    constraints: tuple[ConstraintAssessment, ...]

    @property
    def limiting_factors(self) -> tuple[LimitingFactor, ...]:
        return tuple(
            check.limiting_factor
            for check in self.constraints
            if check.limiting_factor is not None
        )

    @property
    def feasible(self) -> bool:
        return not self.limiting_factors


@dataclass(frozen=True, slots=True)
class TimeInterval:
    start_utc: datetime
    end_utc: datetime

    @property
    def duration_seconds(self) -> float:
        return (self.end_utc - self.start_utc).total_seconds()


@dataclass(frozen=True, slots=True)
class CommunicationWindow(TimeInterval):
    pass_id: int
    worst_case_margin_db: float
    partial_start: bool
    partial_end: bool


@dataclass(frozen=True, slots=True)
class UnavailableInterval(TimeInterval):
    pass_id: int | None
    limiting_factors: tuple[LimitingFactor, ...]


@dataclass(frozen=True, slots=True)
class GeometricPass(TimeInterval):
    pass_id: int
    max_elevation_deg: float
    windows: tuple[CommunicationWindow, ...]

    @property
    def usable_duration_seconds(self) -> float:
        return _total_duration(self.windows)

    @property
    def worst_case_margin_db(self) -> float | None:
        return min(
            (window.worst_case_margin_db for window in self.windows), default=None
        )


@dataclass(frozen=True, slots=True)
class AvailabilityStatistics:
    simulation_duration_seconds: float
    geometric_visibility_seconds: float
    usable_communication_seconds: float
    geometric_availability_percent: float
    communication_availability_percent: float
    usable_geometric_contact_percent: float
    average_window_seconds: float | None
    longest_window_seconds: float | None


@dataclass(frozen=True, slots=True)
class CommunicationAvailability:
    samples: tuple[SampleAssessment, ...]
    passes: tuple[GeometricPass, ...]
    windows: tuple[CommunicationWindow, ...]
    unavailable_intervals: tuple[UnavailableInterval, ...]
    statistics: AvailabilityStatistics


class PassRanking(StrEnum):
    USABLE_DURATION = "usable_duration"
    WORST_CASE_MARGIN = "worst_case_margin"
    MAX_ELEVATION = "max_elevation"
    TOTAL_CONTACT_DURATION = "total_contact_duration"


def rank_passes(
    passes: Iterable[GeometricPass], by: PassRanking = PassRanking.USABLE_DURATION
) -> tuple[GeometricPass, ...]:
    """Rank descending, with missing margins last and chronological ties."""

    def score(contact: GeometricPass) -> tuple[float, datetime, int]:
        value = getattr(contact, attribute)
        return (
            -value if value is not None else math.inf,
            contact.start_utc,
            contact.pass_id,
        )

    attribute = {
        PassRanking.USABLE_DURATION: "usable_duration_seconds",
        PassRanking.WORST_CASE_MARGIN: "worst_case_margin_db",
        PassRanking.MAX_ELEVATION: "max_elevation_deg",
        PassRanking.TOTAL_CONTACT_DURATION: "duration_seconds",
    }[PassRanking(by)]
    return tuple(sorted(passes, key=score))


@dataclass(frozen=True, slots=True)
class _Threshold:
    failure: LimitingFactor
    missing: LimitingFactor
    minimum: float
    maximum: float = math.inf

    def assess(self, value: float | None) -> ConstraintAssessment:
        if value is None:
            return ConstraintAssessment(
                self.failure, ConstraintStatus.UNKNOWN, self.missing
            )
        if not self.minimum <= value <= self.maximum:
            return ConstraintAssessment(
                self.failure, ConstraintStatus.NOT_MET, self.failure
            )
        return ConstraintAssessment(self.failure, ConstraintStatus.MET, None)

    def crossings(self, left: float, right: float) -> Iterator[float]:
        for threshold in (self.minimum, self.maximum):
            if min(left, right) < threshold < max(left, right):
                distance_left = abs(threshold - left)
                distance_right = abs(right - threshold)
                if math.isinf(distance_left) or math.isinf(distance_right):
                    distance_left = abs(threshold / 2 - left / 2)
                    distance_right = abs(right / 2 - threshold / 2)
                scale = max(distance_left, distance_right)
                yield (distance_left / scale) / (
                    distance_left / scale + distance_right / scale
                )


def _thresholds(
    requirements: CommunicationRequirements, minimum_eb_n0_db: Mapping[str, float]
) -> Iterator[_Threshold]:
    yield _Threshold(
        LimitingFactor.BELOW_ELEVATION_MASK,
        LimitingFactor.INVALID_PROPAGATION,
        requirements.minimum_elevation_deg,
    )
    for direction in requirements.required_directions:
        yield _Threshold(
            LimitingFactor(f"insufficient_{direction}_margin"),
            LimitingFactor(f"invalid_{direction}_budget"),
            requirements.required_margin_db,
        )
    tolerance = requirements.doppler_tolerance_hz
    if tolerance is not None:
        for direction in requirements.required_directions:
            yield _Threshold(
                LimitingFactor(f"excessive_{direction}_doppler"),
                LimitingFactor(f"invalid_{direction}_doppler"),
                -tolerance,
                tolerance,
            )
    for direction, minimum in minimum_eb_n0_db.items():
        yield _Threshold(
            LimitingFactor(f"insufficient_{direction}_eb_n0"),
            LimitingFactor(f"invalid_{direction}_eb_n0"),
            minimum,
        )


def _utc(timestamp: datetime) -> datetime:
    if timestamp.utcoffset() is None:
        raise ValueError("Observation timestamps must be timezone-aware.")
    return timestamp.astimezone(UTC)


def _finite(value: float | None) -> float | None:
    return value if value is not None and math.isfinite(value) else None


def _values(
    sample: LinkBudgetSample,
    doppler: DopplerSample | None,
    requirements: CommunicationRequirements,
    minimum_eb_n0_db: Mapping[str, float],
) -> Iterator[float | None]:
    elevation = _finite(sample.elevation_deg)
    distance = _finite(sample.slant_range_m)
    valid_geometry = (
        sample.error_code == 0
        and elevation is not None
        and -90 <= elevation <= 90
        and distance is not None
        and distance > 0
    )
    yield elevation if valid_geometry else None

    def link_metric(direction: str, metric: str) -> float | None:
        budget = getattr(sample, direction)
        if valid_geometry and budget.status != LinkStatus.INVALID and budget.metrics is not None:
            return _finite(getattr(budget.metrics, metric))
        return None

    for direction in requirements.required_directions:
        yield link_metric(direction, "link_margin_db")
    if requirements.doppler_tolerance_hz is not None:
        for direction in requirements.required_directions:
            carrier = (
                getattr(doppler, direction)
                if doppler and doppler.error_code == 0
                else None
            )
            yield _finite(carrier.shift_hz) if carrier is not None else None
    for direction in minimum_eb_n0_db:
        yield link_metric(direction, "eb_n0_db")


@dataclass(frozen=True, slots=True)
class _Segment(TimeInterval):
    visible: bool
    factors: tuple[LimitingFactor, ...]
    max_elevation_deg: float | None
    worst_case_margin_db: float | None


def _interpolate(endpoints: tuple[float, float], fraction: float) -> float:
    left, right = endpoints
    if left == right:
        return left
    return (1 - fraction) * left + fraction * right


def _segments(
    timestamps: tuple[datetime, ...],
    observations: tuple[tuple[float | None, ...], ...],
    thresholds: tuple[_Threshold, ...],
    direction_count: int,
) -> Iterator[_Segment]:
    for (start, left), (end, right) in pairwise(zip(timestamps, observations)):
        endpoints = tuple(
            (a, b) if a is not None and b is not None else None
            for a, b in zip(left, right)
        )
        cuts = {0.0, 1.0}
        for threshold, values in zip(thresholds, endpoints):
            if values is not None:
                cuts.update(threshold.crossings(*values))

        duration = end - start
        for first, last in pairwise(sorted(cuts)):
            segment_start = start + duration * first
            segment_end = start + duration * last
            if segment_start == segment_end:
                continue
            middle = (first + last) / 2
            checks = tuple(
                threshold.assess(
                    _interpolate(values, middle) if values is not None else None
                )
                for threshold, values in zip(thresholds, endpoints)
            )
            visible = checks[0].status == ConstraintStatus.MET
            factors = tuple(
                check.limiting_factor
                for check in checks
                if check.limiting_factor is not None
            )
            elevation = endpoints[0]
            peak = (
                max(_interpolate(elevation, first), _interpolate(elevation, last))
                if visible and elevation is not None
                else None
            )
            worst_margin = (
                min(
                    _interpolate(values, boundary)
                    for values in endpoints[1 : 1 + direction_count]
                    if values is not None
                    for boundary in (first, last)
                )
                if not factors
                else None
            )
            yield _Segment(
                segment_start, segment_end, visible, factors, peak, worst_margin
            )


def _total_duration(intervals: Iterable[TimeInterval]) -> float:
    return sum(
        (interval.end_utc - interval.start_utc for interval in intervals), timedelta()
    ).total_seconds()


def _percentage(numerator: float, denominator: float) -> float:
    return 100 * (numerator / denominator) if denominator else 0.0


def analyze_communication_windows(
    link_budget: DynamicLinkBudget,
    requirements: CommunicationRequirements = CommunicationRequirements(),
    *,
    doppler_samples: Iterable[DopplerSample] = (),
    minimum_eb_n0_db: Mapping[str, float] | None = None,
) -> CommunicationAvailability:
    """Derive usable intervals with optional absolute Eb/N0 floors by direction."""
    eb_n0_floors = dict(minimum_eb_n0_db or {})
    for direction, minimum in eb_n0_floors.items():
        if direction not in requirements.required_directions or not math.isfinite(minimum):
            raise ValueError("Eb/N0 floors must be finite and refer to required directions.")
    timestamps = tuple(_utc(sample.timestamp_utc) for sample in link_budget.samples)
    if any(left >= right for left, right in pairwise(timestamps)):
        raise ValueError("Link budget timestamps must increase strictly.")
    doppler_by_time: dict[datetime, DopplerSample] = {}
    if requirements.doppler_tolerance_hz is not None:
        for sample in doppler_samples:
            timestamp = _utc(sample.timestamp_utc)
            if timestamp in doppler_by_time:
                raise ValueError("Doppler timestamps must be unique.")
            doppler_by_time[timestamp] = sample

    observations = tuple(
        tuple(_values(sample, doppler_by_time.get(timestamp), requirements, eb_n0_floors))
        for timestamp, sample in zip(timestamps, link_budget.samples)
    )
    thresholds = tuple(_thresholds(requirements, eb_n0_floors))
    assessments = tuple(
        SampleAssessment(
            timestamp,
            tuple(
                threshold.assess(value) for threshold, value in zip(thresholds, values)
            ),
        )
        for timestamp, values in zip(timestamps, observations)
    )
    segments = _segments(
        timestamps, observations, thresholds, len(requirements.required_directions)
    )
    passes = []
    unavailable = []
    for visible, interval in groupby(segments, key=lambda segment: segment.visible):
        geometry = list(interval)
        pass_id = len(passes) + 1 if visible else None
        pass_windows = []
        for factors, run in groupby(geometry, key=lambda segment: segment.factors):
            parts = list(run)
            start, end = parts[0].start_utc, parts[-1].end_utc
            if factors:
                unavailable.append(UnavailableInterval(start, end, pass_id, factors))
            else:
                pass_windows.append(
                    CommunicationWindow(
                        start,
                        end,
                        pass_id,
                        min(
                            part.worst_case_margin_db
                            for part in parts
                            if part.worst_case_margin_db is not None
                        ),
                        start == timestamps[0],
                        end == timestamps[-1],
                    )
                )
        if pass_id is not None:
            passes.append(
                GeometricPass(
                    geometry[0].start_utc,
                    geometry[-1].end_utc,
                    pass_id,
                    max(
                        segment.max_elevation_deg
                        for segment in geometry
                        if segment.max_elevation_deg is not None
                    ),
                    tuple(pass_windows),
                )
            )

    windows = tuple(window for contact in passes for window in contact.windows)
    simulation = (timestamps[-1] - timestamps[0]).total_seconds() if timestamps else 0.0
    geometric = _total_duration(passes)
    usable = _total_duration(windows)
    statistics = AvailabilityStatistics(
        simulation,
        geometric,
        usable,
        _percentage(geometric, simulation),
        _percentage(usable, simulation),
        _percentage(usable, geometric),
        usable / len(windows) if windows else None,
        max((window.duration_seconds for window in windows), default=None),
    )
    return CommunicationAvailability(
        assessments, tuple(passes), windows, tuple(unavailable), statistics
    )


def simulate_communication_windows(
    tle: TLE,
    station: GroundStation,
    start_utc: datetime,
    duration: timedelta,
    time_step: timedelta,
    *,
    uplink: LinkConfig,
    downlink: LinkConfig,
    requirements: CommunicationRequirements = CommunicationRequirements(),
) -> CommunicationAvailability:
    """Track once and evaluate dynamic link budgets and enabled receiver constraints."""
    tracking = track_satellite(tle, station, start_utc, duration, time_step)
    budget = analyze_link_budget(tracking, uplink=uplink, downlink=downlink)
    doppler_samples = ()
    if requirements.doppler_tolerance_hz is not None:
        configs = {"uplink": uplink, "downlink": downlink}
        doppler_samples = analyze_doppler(
            tracking,
            **{
                f"{direction}_frequency_hz": configs[direction].frequency_hz
                for direction in requirements.required_directions
            },
        ).samples
    return analyze_communication_windows(
        budget, requirements, doppler_samples=doppler_samples
    )
