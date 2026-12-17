"""Schedule one active communication link over overlapping station windows."""

import math
from collections import defaultdict
from collections.abc import Hashable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from itertools import pairwise
from typing import Generic, TypeVar

from modules.mission.communication_windows import TimeInterval
from modules.mission.ground_station_network import (
    GroundStationNetworkAnalysis,
    StationAnalysis,
)
from modules.mission.mission_performance import (
    DataVolume,
    integrate_payload_segment,
    interpolate_payload_rate,
)

LinkId = TypeVar("LinkId", bound=Hashable)


class SelectionMetric(StrEnum):
    LINK_MARGIN = "link_margin"
    ELEVATION = "elevation"
    SLANT_RANGE = "slant_range"
    THROUGHPUT = "throughput"


@dataclass(frozen=True, slots=True)
class HandoverPolicy:
    metric: SelectionMetric = SelectionMetric.THROUGHPUT
    handover_delay: timedelta = timedelta(0)
    minimum_dwell: timedelta = timedelta(0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "metric", SelectionMetric(self.metric))
        if self.handover_delay < timedelta(0) or self.minimum_dwell < timedelta(0):
            raise ValueError("Handover delay and minimum dwell must be non-negative.")


@dataclass(frozen=True, slots=True)
class ScheduledInterval(TimeInterval, Generic[LinkId]):
    link_id: LinkId | None
    transferred: DataVolume


@dataclass(frozen=True, slots=True)
class HandoverOpportunity(Generic[LinkId]):
    timestamp_utc: datetime
    current_link: LinkId
    candidate_link: LinkId
    switched: bool


@dataclass(frozen=True, slots=True)
class Handover(Generic[LinkId]):
    timestamp_utc: datetime
    current_link: LinkId
    next_link: LinkId
    ready_utc: datetime


@dataclass(frozen=True, slots=True)
class LinkPerformance:
    usable_seconds: float
    transferred: DataVolume


@dataclass(frozen=True, slots=True)
class NetworkOptimization(Generic[LinkId]):
    timestamps_utc: tuple[datetime, ...]
    selected_by_timestamp: tuple[LinkId | None, ...]
    schedule: tuple[ScheduledInterval[LinkId], ...]
    available_intervals: tuple[TimeInterval, ...]
    overlapping_intervals: tuple[TimeInterval, ...]
    opportunities: tuple[HandoverOpportunity[LinkId], ...]
    handovers: tuple[Handover[LinkId], ...]
    individual: dict[LinkId, LinkPerformance]
    combined: LinkPerformance
    available_seconds: float

    @property
    def availability_percent(self) -> float:
        duration = (
            (self.timestamps_utc[-1] - self.timestamps_utc[0]).total_seconds()
            if self.timestamps_utc
            else 0.0
        )
        return 100 * self.available_seconds / duration if duration else 0.0

    @property
    def contact_improvement_seconds(self) -> float:
        return self.combined.usable_seconds - max(
            (item.usable_seconds for item in self.individual.values()), default=0.0
        )

    @property
    def transfer_improvement(self) -> DataVolume:
        return DataVolume(
            self.combined.transferred.bits
            - max(
                (item.transferred.bits for item in self.individual.values()),
                default=0.0,
            )
        )


def union_intervals(intervals: list[TimeInterval]) -> tuple[TimeInterval, ...]:
    """Merge overlapping and touching half-open UTC intervals."""
    merged: list[TimeInterval] = []
    for interval in sorted(intervals, key=lambda item: item.start_utc):
        if interval.start_utc == interval.end_utc:
            continue
        if merged and interval.start_utc <= merged[-1].end_utc:
            last = merged[-1]
            merged[-1] = TimeInterval(
                last.start_utc, max(last.end_utc, interval.end_utc)
            )
        else:
            merged.append(TimeInterval(interval.start_utc, interval.end_utc))
    return tuple(merged)


def _margin(station: StationAnalysis, index: int, direction: str) -> float | None:
    payload = station.config.link.payload_direction
    link = getattr(station.link_budget.samples[index], direction)
    if link.metrics is None:
        return None
    margin = link.metrics.link_margin_db
    if direction == payload:
        adjusted = station.performance.samples[index].eb_n0_db
        if adjusted is not None:
            margin += adjusted - link.metrics.eb_n0_db
    return margin


def _observation(
    station: StationAnalysis, index: int, metric: SelectionMetric
) -> float | None:
    sample = station.tracking[index]
    if metric is SelectionMetric.ELEVATION:
        return sample.elevation_deg
    return -sample.slant_range_km if sample.slant_range_km is not None else None


def _interpolate(first: float | None, last: float | None, fraction: float) -> float:
    if first is None or last is None:
        return -math.inf
    return (1 - fraction) * first + fraction * last


def _score(station, index, next_index, when, timestamps, metric):
    left, right = timestamps[index], timestamps[next_index]
    if metric is SelectionMetric.THROUGHPUT:
        samples = station.performance.samples
        return interpolate_payload_rate(samples[index], samples[next_index], when)
    fraction = (when - left) / (right - left) if right > left else 0.0
    if metric is SelectionMetric.LINK_MARGIN:
        requirements = station.config.link.requirements
        directions = (
            requirements.required_directions
            if requirements
            else (station.config.link.payload_direction.value,)
        )
        return min(
            _interpolate(
                _margin(station, index, direction),
                _margin(station, next_index, direction),
                fraction,
            )
            for direction in directions
        )
    return _interpolate(
        _observation(station, index, metric),
        _observation(station, next_index, metric),
        fraction,
    )


def optimize_links(
    timestamps_utc: tuple[datetime, ...],
    links: Mapping[LinkId, StationAnalysis],
    policy: HandoverPolicy = HandoverPolicy(),
) -> NetworkOptimization[LinkId]:
    """Choose one usable link across aligned station or satellite/station reports."""
    if any(t.utcoffset() != timedelta(0) for t in timestamps_utc) or any(
        a >= b for a, b in pairwise(timestamps_utc)
    ):
        raise ValueError("Selection requires a strictly increasing UTC timeline.")

    starts, ends = defaultdict(list), defaultdict(list)
    individual = {}
    intervals: list[TimeInterval] = []
    for link_id, station in links.items():
        if link_id is None:
            raise ValueError("Link identifiers cannot be None.")
        report = station.performance
        if tuple(sample.timestamp_utc for sample in report.samples) != timestamps_utc:
            raise ValueError("All link timelines must match the selection timeline.")
        individual[link_id] = LinkPerformance(
            report.usable_duration_seconds, report.transferred
        )
        for window in report.availability.windows:
            starts[window.start_utc].append(link_id)
            ends[window.end_utc].append(link_id)
            intervals.append(window)

    available = union_intervals(intervals)
    schedule: list[ScheduledInterval[LinkId]] = []
    overlaps: list[TimeInterval] = []
    opportunities: list[HandoverOpportunity[LinkId]] = []
    handovers: list[Handover[LinkId]] = []
    active: set[LinkId] = set()
    order = {link_id: i for i, link_id in enumerate(links)}
    current = None
    ready = selected_since = None
    index = 0
    for start, end in pairwise(
        sorted(set(timestamps_utc) | starts.keys() | ends.keys())
    ):
        active.difference_update(ends.get(start, ()))
        active.update(starts.get(start, ()))
        while (
            index + 1 < len(timestamps_utc) - 1 and timestamps_utc[index + 1] <= start
        ):
            index += 1
        if len(active) > 1:
            overlaps.append(TimeInterval(start, end))
        previous = current
        if active and (ready is None or start >= ready or current not in active):
            scores = {
                link_id: (
                    _score(
                        links[link_id],
                        index,
                        index + 1,
                        start,
                        timestamps_utc,
                        policy.metric,
                    ),
                    -order[link_id],
                )
                for link_id in active
            }
            if current not in active:
                current = max(scores, key=scores.__getitem__)
            elif len(active) > 1:
                alternative = max(active - {current}, key=scores.__getitem__)
                can_switch = (
                    scores[alternative][0] > scores[current][0]
                    and start - selected_since >= policy.minimum_dwell
                )
                opportunities.append(
                    HandoverOpportunity(start, current, alternative, can_switch)
                )
                if can_switch:
                    current = alternative
        elif not active:
            current = None

        if current != previous:
            if current is not None and previous is not None:
                try:
                    ready = start + policy.handover_delay
                except OverflowError:
                    ready = datetime.max.replace(tzinfo=UTC)
                handovers.append(Handover(start, previous, current, ready))
            elif current is not None:
                ready = start
            else:
                ready = None
            selected_since = ready

        if current is None or ready >= end:
            schedule.append(ScheduledInterval(start, end, None, DataVolume(0.0)))
            continue
        transmit_start = max(start, ready)
        if transmit_start > start:
            schedule.append(
                ScheduledInterval(start, transmit_start, None, DataVolume(0.0))
            )
        samples = links[current].performance.samples
        bits, _ = integrate_payload_segment(
            samples[index], samples[index + 1], transmit_start, end
        )
        schedule.append(
            ScheduledInterval(transmit_start, end, current, DataVolume(bits))
        )

    selected: list[LinkId | None] = []
    intervals_iter = iter(schedule)
    slot = next(intervals_iter, None)
    for when in timestamps_utc[:-1]:
        while slot is not None and slot.end_utc <= when:
            slot = next(intervals_iter, None)
        selected.append(slot.link_id if slot else None)

    if timestamps_utc:
        last = len(timestamps_utc) - 1
        candidates = [
            link_id
            for link_id, station in links.items()
            if station.performance.availability.samples[last].feasible
        ]
        if last == 0:
            current = max(
                candidates,
                key=lambda link_id: (
                    _score(
                        links[link_id],
                        0,
                        0,
                        timestamps_utc[0],
                        timestamps_utc,
                        policy.metric,
                    ),
                    -order[link_id],
                ),
                default=None,
            )
        elif current not in candidates or ready > timestamps_utc[-1]:
            current = None
        selected.append(current)

    return NetworkOptimization(
        timestamps_utc,
        tuple(selected),
        tuple(schedule),
        available,
        union_intervals(overlaps),
        tuple(opportunities),
        tuple(handovers),
        individual,
        LinkPerformance(
            math.fsum(
                slot.duration_seconds for slot in schedule if slot.link_id is not None
            ),
            DataVolume(math.fsum(slot.transferred.bits for slot in schedule)),
        ),
        math.fsum(interval.duration_seconds for interval in available),
    )


def optimize_ground_station_network(
    network: GroundStationNetworkAnalysis,
    policy: HandoverPolicy = HandoverPolicy(),
) -> NetworkOptimization[str]:
    return optimize_links(network.timestamps_utc, network.stations, policy)
