"""Estimate payload transfer across time-dependent Earth-space contacts."""

import math
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from modules.calculations.dynamic_link_budget import (
    DynamicLinkBudget,
    LinkBudgetSample,
    LinkConfig,
    LinkStatus,
    analyze_link_budget,
)
from modules.calculations.link_budget import calculate_eb_n0
from modules.communications.ber import required_eb_n0_db, theoretical_ber
from modules.communications.throughput import (
    ThroughputConfig,
    ThroughputRates,
    calculate_throughput,
)
from modules.mission.communication_windows import (
    CommunicationAvailability,
    CommunicationDirection,
    CommunicationRequirements,
    CommunicationWindow,
    analyze_communication_windows,
)
from modules.orbit.doppler import DopplerSample, analyze_doppler
from modules.orbit.ground_station import GroundStation
from modules.orbit.satellite_tracking import track_satellite
from modules.orbit.tle_parser import TLE

GrossRateLimit = float | Callable[[LinkBudgetSample], float]


@dataclass(frozen=True, slots=True)
class DataVolume:
    bits: float

    @property
    def bytes(self) -> float:
        return self.bits / 8

    @property
    def megabytes(self) -> float:
        """Decimal MB (1,000,000 bytes)."""
        return self.bytes / 1_000_000

    @property
    def gigabytes(self) -> float:
        """Decimal GB (1,000,000,000 bytes)."""
        return self.bytes / 1_000_000_000


@dataclass(frozen=True, slots=True)
class ThroughputSample:
    timestamp_utc: datetime
    configured_rates: ThroughputRates
    eb_n0_db: float | None
    theoretical_ber: float | None
    usable_payload_bps: float


@dataclass(frozen=True, slots=True)
class PassPerformance:
    pass_id: int
    start_utc: datetime
    end_utc: datetime
    usable_duration_seconds: float
    transferred: DataVolume


@dataclass(frozen=True, slots=True)
class MissionPerformance:
    availability: CommunicationAvailability
    samples: tuple[ThroughputSample, ...]
    passes: tuple[PassPerformance, ...]
    transferred: DataVolume
    average_contact_payload_bps: float
    average_mission_payload_bps: float
    maximum_configured_payload_bps: float
    peak_usable_payload_bps: float
    mission_target_completion_percent: float | None

    @property
    def usable_duration_seconds(self) -> float:
        return self.availability.statistics.usable_communication_seconds


def _requirements_for_payload(
    direction: CommunicationDirection | str, requirements: CommunicationRequirements | None
) -> tuple[str, CommunicationRequirements]:
    direction = CommunicationDirection(direction)
    if direction == CommunicationDirection.BIDIRECTIONAL:
        raise ValueError("Select uplink or downlink as the payload direction.")
    if requirements is None:
        requirements = CommunicationRequirements(direction=direction)
    if direction.value not in requirements.required_directions:
        raise ValueError("Communication requirements must include the payload direction.")
    return direction.value, requirements


def _budget_at_rate(
    sample: LinkBudgetSample, direction: str, gross_bps: float, minimum_elevation_deg: float
) -> LinkBudgetSample:
    # A lower analysis mask cannot make a station-rejected sample visible. With
    # the actual station mask, retain the elevations for crossing interpolation.
    if (
        sample.is_visible is False
        and sample.elevation_deg is not None
        and sample.elevation_deg >= minimum_elevation_deg
    ):
        sample = replace(sample, elevation_deg=None)

    budget = getattr(sample, direction)
    metrics = budget.metrics
    if sample.error_code or budget.status == LinkStatus.INVALID or metrics is None:
        return sample
    required = budget.required_eb_n0_db
    if required is None:
        required = metrics.eb_n0_db - metrics.link_margin_db
    if not math.isfinite(metrics.c_n0_db_hz) or not math.isfinite(required):
        return replace(sample, **{direction: replace(budget, status=LinkStatus.INVALID)})

    eb_n0 = calculate_eb_n0(metrics.c_n0_db_hz, gross_bps)
    adjusted_metrics = replace(metrics, eb_n0_db=eb_n0, link_margin_db=eb_n0 - required)
    return replace(sample, **{direction: replace(budget, metrics=adjusted_metrics)})


def interpolate_payload_rate(
    left: ThroughputSample, right: ThroughputSample, timestamp: datetime
) -> float:
    """Interpolate the configured payload rate within a usable contact segment."""
    span = (right.timestamp_utc - left.timestamp_utc).total_seconds()
    fraction = (timestamp - left.timestamp_utc).total_seconds() / span if span else 0.0
    return (
        (1 - fraction) * left.configured_rates.payload_bit_rate_bps
        + fraction * right.configured_rates.payload_bit_rate_bps
    )


def integrate_payload_segment(
    left: ThroughputSample, right: ThroughputSample, start: datetime, end: datetime
) -> tuple[float, float]:
    """Return bits and peak payload rate for a contact inside one sample pair."""
    start_rate = interpolate_payload_rate(left, right, start)
    end_rate = interpolate_payload_rate(left, right, end)
    bits = (start_rate / 2 + end_rate / 2) * (end - start).total_seconds()
    return bits, max(start_rate, end_rate)


def _integrate_windows(
    samples: tuple[ThroughputSample, ...], windows: tuple[CommunicationWindow, ...]
) -> Iterator[tuple[int, float, float]]:
    """Yield pass ID, bits and peak rate for each window and sample overlap."""
    index = 0
    for window in windows:
        while index + 1 < len(samples) and samples[index + 1].timestamp_utc <= window.start_utc:
            index += 1
        while index + 1 < len(samples) and samples[index].timestamp_utc < window.end_utc:
            left, right = samples[index : index + 2]
            start = max(window.start_utc, left.timestamp_utc)
            end = min(window.end_utc, right.timestamp_utc)
            bits, peak_rate = integrate_payload_segment(left, right, start, end)
            yield window.pass_id, bits, peak_rate
            if right.timestamp_utc > window.end_utc:
                break
            index += 1


def analyze_mission_performance(
    link_budget: DynamicLinkBudget,
    throughput: ThroughputConfig,
    *,
    payload_direction: CommunicationDirection | str = CommunicationDirection.DOWNLINK,
    requirements: CommunicationRequirements | None = None,
    doppler_samples: Iterable[DopplerSample] = (),
    gross_rate_limit_bps: GrossRateLimit | None = None,
    target_ber: float | None = None,
    mission_target_bits: float | None = None,
) -> MissionPerformance:
    """Reassess the payload link at its gross modem rate and integrate usable windows."""
    direction, requirements = _requirements_for_payload(payload_direction, requirements)
    if mission_target_bits is not None and (
        not math.isfinite(mission_target_bits) or mission_target_bits <= 0
    ):
        raise ValueError("Mission data target must be finite and positive in bits.")

    eb_n0_floors = {}
    if target_ber is not None:
        eb_n0_floors[direction] = required_eb_n0_db(throughput.modulation, target_ber)

    if callable(gross_rate_limit_bps):
        rates = tuple(
            calculate_throughput(throughput, gross_rate_limit_bps=gross_rate_limit_bps(sample))
            for sample in link_budget.samples
        )
    else:
        rate = calculate_throughput(throughput, gross_rate_limit_bps=gross_rate_limit_bps)
        rates = (rate,) * len(link_budget.samples)
    observations = tuple(
        _budget_at_rate(sample, direction, rate.gross_bit_rate_bps, requirements.minimum_elevation_deg)
        for sample, rate in zip(link_budget.samples, rates)
    )
    availability = analyze_communication_windows(
        replace(link_budget, samples=observations),
        requirements,
        doppler_samples=doppler_samples,
        minimum_eb_n0_db=eb_n0_floors,
    )

    rows = []
    for sample, assessment, rate in zip(observations, availability.samples, rates):
        payload = getattr(sample, direction)
        eb_n0 = None
        if (
            not sample.error_code and sample.elevation_deg is not None
            and payload.status != LinkStatus.INVALID and payload.metrics is not None
        ):
            eb_n0 = payload.metrics.eb_n0_db
        rows.append(ThroughputSample(
            assessment.timestamp_utc, rate, eb_n0,
            theoretical_ber(throughput.modulation, eb_n0) if eb_n0 is not None else None,
            rate.payload_bit_rate_bps if assessment.feasible else 0.0,
        ))
    samples = tuple(rows)

    bits_by_pass: dict[int, list[float]] = {contact.pass_id: [] for contact in availability.passes}
    peak = max((sample.usable_payload_bps for sample in samples), default=0.0)
    for pass_id, bits, rate in _integrate_windows(samples, availability.windows):
        if not math.isfinite(bits):
            raise ValueError("Transferred data is outside the numerical range.")
        bits_by_pass[pass_id].append(bits)
        peak = max(peak, rate)
    try:
        passes = tuple(
            PassPerformance(
                contact.pass_id, contact.start_utc, contact.end_utc,
                contact.usable_duration_seconds, DataVolume(math.fsum(bits_by_pass[contact.pass_id])),
            )
            for contact in availability.passes
        )
        total_bits = math.fsum(contact.transferred.bits for contact in passes)
    except OverflowError as error:
        raise ValueError("Transferred data is outside the numerical range.") from error

    usable = availability.statistics.usable_communication_seconds
    duration = availability.statistics.simulation_duration_seconds
    completion = 100 * (total_bits / mission_target_bits) if mission_target_bits is not None else None
    if completion is not None and not math.isfinite(completion):
        raise ValueError("Mission target completion is outside the numerical range.")
    return MissionPerformance(
        availability=availability,
        samples=samples,
        passes=passes,
        transferred=DataVolume(total_bits),
        average_contact_payload_bps=total_bits / usable if usable else 0.0,
        average_mission_payload_bps=total_bits / duration if duration else 0.0,
        maximum_configured_payload_bps=max((rate.payload_bit_rate_bps for rate in rates), default=0.0),
        peak_usable_payload_bps=peak,
        mission_target_completion_percent=completion,
    )


def analyze_configured_mission(
    budget: DynamicLinkBudget,
    station: GroundStation,
    doppler_samples: Iterable[DopplerSample] = (),
    *,
    uplink: LinkConfig,
    downlink: LinkConfig,
    throughput: ThroughputConfig,
    payload_direction: CommunicationDirection | str = CommunicationDirection.DOWNLINK,
    requirements: CommunicationRequirements | None = None,
    gross_rate_limit_bps: GrossRateLimit | None = None,
    target_ber: float | None = None,
    mission_target_bits: float | None = None,
) -> MissionPerformance:
    """Apply a station mask and RF hardware constraints to a precomputed budget."""
    direction, requirements = _requirements_for_payload(payload_direction, requirements)
    configs = {"uplink": uplink, "downlink": downlink}
    payload_link = configs[direction]
    if payload_link.modulation is not None and payload_link.modulation != throughput.modulation:
        raise ValueError("The payload link and throughput configuration must use the same modulation.")
    throughput = replace(
        throughput, bandwidth_hz=min(throughput.bandwidth_hz, payload_link.bandwidth_hz)
    )
    requirements = replace(
        requirements,
        minimum_elevation_deg=max(requirements.minimum_elevation_deg, station.min_elevation_deg),
    )
    if gross_rate_limit_bps is None:
        gross_rate_limit_bps = payload_link.bit_rate_bps
    if target_ber is None:
        target_ber = payload_link.target_ber
    return analyze_mission_performance(
        budget, throughput, payload_direction=direction, requirements=requirements,
        doppler_samples=doppler_samples,
        gross_rate_limit_bps=gross_rate_limit_bps, target_ber=target_ber,
        mission_target_bits=mission_target_bits,
    )


def simulate_mission_performance(
    tle: TLE,
    station: GroundStation,
    start_utc: datetime,
    duration: timedelta,
    time_step: timedelta,
    *,
    uplink: LinkConfig,
    downlink: LinkConfig,
    throughput: ThroughputConfig,
    payload_direction: CommunicationDirection | str = CommunicationDirection.DOWNLINK,
    requirements: CommunicationRequirements | None = None,
    gross_rate_limit_bps: GrossRateLimit | None = None,
    target_ber: float | None = None,
    mission_target_bits: float | None = None,
) -> MissionPerformance:
    """Track once, using the station mask and the selected link's modem constraints."""
    _, effective_requirements = _requirements_for_payload(payload_direction, requirements)
    tracking = track_satellite(tle, station, start_utc, duration, time_step)
    budget = analyze_link_budget(tracking, uplink=uplink, downlink=downlink)
    doppler_samples = ()
    if effective_requirements.doppler_tolerance_hz is not None:
        configs = {"uplink": uplink, "downlink": downlink}
        doppler_samples = analyze_doppler(
            tracking,
            **{
                f"{required}_frequency_hz": configs[required].frequency_hz
                for required in effective_requirements.required_directions
            },
        ).samples
    return analyze_configured_mission(
        budget, station, doppler_samples,
        uplink=uplink, downlink=downlink, throughput=throughput,
        payload_direction=payload_direction, requirements=requirements,
        gross_rate_limit_bps=gross_rate_limit_bps, target_ber=target_ber,
        mission_target_bits=mission_target_bits,
    )
