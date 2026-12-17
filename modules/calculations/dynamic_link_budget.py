"""Evaluate independent one-way RF links on time-dependent tracking geometry."""

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from itertools import groupby, pairwise
from statistics import mean

from modules.calculations.link_budget import (
    calculate_half_power_beamwidth,
    calculate_link_metrics,
    calculate_parabolic_gain,
    calculate_pointing_loss,
)
from modules.communications.ber import required_eb_n0_db, theoretical_ber
from modules.communications.modulation import ModulationScheme
from modules.orbit.ground_station import GroundStation
from modules.orbit.satellite_tracking import TrackingSample, track_satellite
from modules.orbit.tle_parser import TLE
from modules.propagation import UnsupportedPropagation
from modules.propagation.propagation_model import PropagationLoss, PropagationModel

ObservationModel = Callable[[TrackingSample, float], float]


def _nonnegative(value: float, name: str) -> float:
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and non-negative.")
    return value


def _model_value(
    value: float | ObservationModel, sample: TrackingSample, frequency_hz: float
) -> float:
    return value(sample, frequency_hz) if callable(value) else value


@dataclass(frozen=True, slots=True)
class ParabolicDish:
    diameter_m: float
    efficiency: float

    def __post_init__(self) -> None:
        calculate_parabolic_gain(self.diameter_m, 1.0, self.efficiency)


@dataclass(frozen=True, slots=True)
class PointingModel:
    """Convert boresight error in degrees into attenuation at one antenna."""

    error_deg: float | ObservationModel
    beamwidth_deg: float | None = None

    def __post_init__(self) -> None:
        if self.beamwidth_deg is not None:
            calculate_pointing_loss(0.0, self.beamwidth_deg)
        if not callable(self.error_deg):
            calculate_pointing_loss(self.error_deg, 1.0)


@dataclass(frozen=True, slots=True)
class AntennaConfig:
    """One antenna, specified by fixed boresight gain or a parabolic dish."""

    gain: float | ParabolicDish
    cable_loss_db: float = 0.0
    pointing: float | PointingModel = 0.0

    def __post_init__(self) -> None:
        _nonnegative(self.cable_loss_db, "Cable loss")
        if not isinstance(self.gain, ParabolicDish) and not math.isfinite(self.gain):
            raise ValueError("Antenna gain must be finite.")
        if isinstance(self.pointing, PointingModel):
            if self.pointing.beamwidth_deg is None and not isinstance(
                self.gain, ParabolicDish
            ):
                raise ValueError(
                    "A pointing model for fixed gain requires a beamwidth."
                )
        else:
            _nonnegative(self.pointing, "Pointing loss")


@dataclass(frozen=True, slots=True)
class LinkConfig:
    """RF inputs for one direction. Temperatures refer to the receiver input."""

    tx_power_watts: float
    frequency_hz: float
    tx_antenna: AntennaConfig
    rx_antenna: AntennaConfig
    system_temp_k: float
    bandwidth_hz: float
    bit_rate_bps: float
    required_eb_n0_db: float | None = None
    additional_losses_db: float | ObservationModel = 0.0
    atmospheric_loss: ObservationModel | None = None
    propagation_model: PropagationModel | None = None
    modulation: ModulationScheme | str | None = None
    target_ber: float | None = None

    def __post_init__(self) -> None:
        for name in (
            "tx_power_watts",
            "frequency_hz",
            "system_temp_k",
            "bandwidth_hz",
            "bit_rate_bps",
        ):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive.")
        if self.modulation is not None:
            object.__setattr__(self, "modulation", ModulationScheme(self.modulation))
        if self.target_ber is not None:
            if self.modulation is None or self.required_eb_n0_db is not None:
                raise ValueError("A BER target requires modulation and no manual Eb/N0 threshold.")
            if not 1e-300 <= self.target_ber < 0.5:
                raise ValueError("Target BER must be in [1e-300, 0.5).")
        elif self.required_eb_n0_db is None or not math.isfinite(self.required_eb_n0_db):
            raise ValueError("Enter a finite Eb/N0 threshold or a modulation and target BER.")
        if not callable(self.additional_losses_db):
            _nonnegative(self.additional_losses_db, "Additional loss")
        if self.atmospheric_loss is not None and not callable(self.atmospheric_loss):
            raise ValueError("Atmospheric loss must be callable.")
        if self.propagation_model is not None and (
            self.atmospheric_loss is not None or self.additional_losses_db != 0.0
        ):
            raise ValueError("Configure propagation losses through the propagation model or the legacy inputs.")


class LinkStatus(StrEnum):
    INVALID = "invalid"
    BELOW_HORIZON = "below_horizon"
    BELOW_ELEVATION_MASK = "below_elevation_mask"
    INSUFFICIENT_MARGIN = "insufficient_margin"
    AVAILABLE = "available"


@dataclass(frozen=True, slots=True)
class LossBreakdown:
    tx_cable_db: float
    rx_cable_db: float
    tx_fixed_pointing_db: float
    rx_fixed_pointing_db: float
    tx_modeled_pointing_db: float
    rx_modeled_pointing_db: float
    additional_db: float
    atmospheric_db: float


@dataclass(frozen=True, slots=True)
class LinkMetrics:
    eirp_dbw: float
    fspl_db: float
    total_system_losses_db: float
    received_power_dbw: float
    received_power_dbm: float
    noise_power_dbw: float
    noise_power_dbm: float
    c_n_db: float
    c_n0_db_hz: float
    eb_n0_db: float
    link_margin_db: float


@dataclass(frozen=True, slots=True)
class DirectionSample:
    status: LinkStatus
    metrics: LinkMetrics | None = None
    losses: LossBreakdown | None = None
    tx_gain_dbi: float | None = None
    rx_gain_dbi: float | None = None
    error_message: str | None = None
    propagation: PropagationLoss | None = None
    theoretical_ber: float | None = None
    required_eb_n0_db: float | None = None

    @property
    def meets_margin(self) -> bool | None:
        return self.metrics.link_margin_db >= 0 if self.metrics is not None else None


@dataclass(frozen=True, slots=True)
class LinkBudgetSample:
    timestamp_utc: datetime
    elevation_deg: float | None
    slant_range_m: float | None
    is_visible: bool | None
    uplink: DirectionSample
    downlink: DirectionSample
    error_code: int = 0
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class MetricStatistics:
    minimum: float
    maximum: float
    average: float


@dataclass(frozen=True, slots=True)
class PassDirectionStatistics:
    metrics: dict[str, MetricStatistics]
    available_duration_seconds: float

    @property
    def worst_case_margin_db(self) -> float | None:
        margin = self.metrics.get("link_margin_db")
        return margin.minimum if margin is not None else None


@dataclass(frozen=True, slots=True)
class PassLinkStatistics:
    pass_id: int
    start_utc: datetime
    end_utc: datetime
    sample_count: int
    slant_range_m: MetricStatistics
    uplink: PassDirectionStatistics
    downlink: PassDirectionStatistics


@dataclass(frozen=True, slots=True)
class DynamicLinkBudget:
    samples: tuple[LinkBudgetSample, ...]
    passes: tuple[PassLinkStatistics, ...]


@dataclass(frozen=True, slots=True)
class _PreparedAntenna:
    antenna: AntennaConfig
    gain_dbi: float
    beamwidth_deg: float | None

    def pointing_losses(
        self, sample: TrackingSample, frequency_hz: float
    ) -> tuple[float, float]:
        pointing = self.antenna.pointing
        if isinstance(pointing, PointingModel):
            error = _model_value(pointing.error_deg, sample, frequency_hz)
            return 0.0, calculate_pointing_loss(error, self.beamwidth_deg)
        return pointing, 0.0


def _prepare_antenna(antenna: AntennaConfig, frequency_hz: float) -> _PreparedAntenna:
    gain = antenna.gain
    beamwidth = None
    if isinstance(antenna.pointing, PointingModel):
        beamwidth = antenna.pointing.beamwidth_deg
        if beamwidth is None:
            beamwidth = calculate_half_power_beamwidth(gain.diameter_m, frequency_hz)
    if isinstance(gain, ParabolicDish):
        gain = calculate_parabolic_gain(gain.diameter_m, frequency_hz, gain.efficiency)
    return _PreparedAntenna(antenna, gain, beamwidth)


class _PreparedLink:
    def __init__(self, config: LinkConfig) -> None:
        self.config = config
        self.required_eb_n0_db = (
            required_eb_n0_db(config.modulation, config.target_ber)
            if config.target_ber is not None
            else config.required_eb_n0_db
        )
        self.tx = _prepare_antenna(config.tx_antenna, config.frequency_hz)
        self.rx = _prepare_antenna(config.rx_antenna, config.frequency_hz)

    def evaluate(
        self,
        sample: TrackingSample,
        slant_range_m: float,
        geometry_status: LinkStatus | None,
    ) -> DirectionSample:
        config = self.config
        frequency = config.frequency_hz
        tx_fixed, tx_modeled = self.tx.pointing_losses(sample, frequency)
        rx_fixed, rx_modeled = self.rx.pointing_losses(sample, frequency)
        propagation = None
        try:
            if config.propagation_model is not None:
                propagation = config.propagation_model.evaluate(
                    frequency, slant_range_m, sample.elevation_deg
                )
                additional = propagation.additional_db
                atmospheric = propagation.gaseous_db
                excess_loss = propagation.excess_loss_db
            else:
                additional = _nonnegative(
                    _model_value(config.additional_losses_db, sample, frequency),
                    "Additional loss",
                )
                atmospheric = (
                    _nonnegative(config.atmospheric_loss(sample, frequency), "Atmospheric loss")
                    if config.atmospheric_loss is not None
                    else 0.0
                )
                excess_loss = additional + atmospheric
        except UnsupportedPropagation as exc:
            return DirectionSample(geometry_status or LinkStatus.INVALID, error_message=str(exc))
        tx_pointing = tx_fixed + tx_modeled
        rx_cable = self.rx.antenna.cable_loss_db
        tx_cable = self.tx.antenna.cable_loss_db
        losses = LossBreakdown(
            tx_cable,
            rx_cable,
            tx_fixed,
            rx_fixed,
            tx_modeled,
            rx_modeled,
            additional,
            atmospheric,
        )
        raw = calculate_link_metrics(
            tx_power_watts=config.tx_power_watts,
            tx_antenna_gain_dbi=self.tx.gain_dbi,
            rx_antenna_gain_dbi=self.rx.gain_dbi,
            frequency_hz=frequency,
            slant_range_m=slant_range_m,
            system_temp_k=config.system_temp_k,
            bandwidth_hz=config.bandwidth_hz,
            bit_rate_bps=config.bit_rate_bps,
            required_eb_n0_db=self.required_eb_n0_db,
            additional_losses_db=rx_cable + rx_fixed + rx_modeled + excess_loss,
            tx_losses_db=tx_cable,
            pointing_loss_db=tx_pointing,
        )
        raw["total_system_losses_db"] = raw["total_losses_db"] + tx_cable + tx_pointing
        if not math.isfinite(raw["total_system_losses_db"]):
            raise ValueError("Total system losses must be finite.")
        metrics = LinkMetrics(
            **{item.name: raw[item.name] for item in fields(LinkMetrics)}
        )
        status = geometry_status
        if status is None:
            status = (
                LinkStatus.AVAILABLE
                if metrics.link_margin_db >= 0
                else LinkStatus.INSUFFICIENT_MARGIN
            )
        ber = (
            theoretical_ber(config.modulation, metrics.eb_n0_db)
            if config.modulation is not None
            else None
        )
        return DirectionSample(
            status, metrics, losses, self.tx.gain_dbi, self.rx.gain_dbi,
            propagation=propagation, theoretical_ber=ber,
            required_eb_n0_db=self.required_eb_n0_db,
        )


def _evaluate_sample(
    sample: TrackingSample, uplink: _PreparedLink, downlink: _PreparedLink
) -> LinkBudgetSample:
    distance = sample.slant_range_km
    elevation = sample.elevation_deg
    range_m = distance * 1000 if distance is not None else None
    if (
        sample.error_code
        or range_m is None
        or not math.isfinite(range_m)
        or range_m <= 0
        or elevation is None
        or not -90 <= elevation <= 90
        or sample.is_visible is None
    ):
        invalid = DirectionSample(LinkStatus.INVALID)
        return LinkBudgetSample(
            sample.timestamp_utc,
            None,
            None,
            None,
            invalid,
            invalid,
            sample.error_code,
            sample.error_message if sample.error_code else "Invalid tracking geometry.",
        )
    geometry_status = None
    if elevation < 0:
        geometry_status = LinkStatus.BELOW_HORIZON
    elif not sample.is_visible:
        geometry_status = LinkStatus.BELOW_ELEVATION_MASK
    return LinkBudgetSample(
        sample.timestamp_utc,
        elevation,
        range_m,
        geometry_status is None,
        uplink.evaluate(sample, range_m, geometry_status),
        downlink.evaluate(sample, range_m, geometry_status),
    )


def _statistics(values: Iterable[float]) -> MetricStatistics:
    values = tuple(values)
    return MetricStatistics(min(values), max(values), mean(values))


def _available_fraction(left_margin: float, right_margin: float) -> float:
    if left_margin >= 0 and right_margin >= 0:
        return 1.0
    if left_margin < 0 and right_margin < 0:
        return 0.0
    positive = max(left_margin, right_margin)
    negative = abs(min(left_margin, right_margin))
    scale = max(positive, negative)
    return (positive / scale) / (positive / scale + negative / scale)


def _direction_statistics(
    samples: list[LinkBudgetSample], directions: list[DirectionSample]
) -> PassDirectionStatistics:
    metrics = [direction.metrics for direction in directions]
    valid_metrics = [metric for metric in metrics if metric is not None]
    return PassDirectionStatistics(
        metrics={
            item.name: _statistics(getattr(row, item.name) for row in valid_metrics)
            for item in fields(LinkMetrics)
            if valid_metrics
        },
        available_duration_seconds=sum(
            (right.timestamp_utc - left.timestamp_utc).total_seconds()
            * _available_fraction(a.link_margin_db, b.link_margin_db)
            for (left, right), (a, b) in zip(pairwise(samples), pairwise(metrics))
            if a is not None and b is not None
        ),
    )


def _passes(samples: tuple[LinkBudgetSample, ...]) -> Iterable[PassLinkStatistics]:
    pass_id = 0
    for visible, run in groupby(samples, key=lambda sample: sample.is_visible is True):
        if visible:
            pass_id += 1
            window = list(run)
            yield PassLinkStatistics(
                pass_id,
                window[0].timestamp_utc,
                window[-1].timestamp_utc,
                len(window),
                _statistics(sample.slant_range_m for sample in window),
                _direction_statistics(window, [sample.uplink for sample in window]),
                _direction_statistics(window, [sample.downlink for sample in window]),
            )


def analyze_link_budget(
    samples: Iterable[TrackingSample], *, uplink: LinkConfig, downlink: LinkConfig
) -> DynamicLinkBudget:
    """Analyze chronological tracking samples and summarize each sampled pass."""
    prepared_uplink = _PreparedLink(uplink)
    prepared_downlink = _PreparedLink(downlink)
    results = []
    previous = None
    for sample in samples:
        if sample.timestamp_utc.utcoffset() is None:
            raise ValueError("Tracking timestamps must be timezone-aware.")
        timestamp = sample.timestamp_utc.astimezone(UTC)
        if previous is not None and timestamp <= previous:
            raise ValueError("Tracking timestamps must increase strictly.")
        if sample.timestamp_utc.tzinfo is not UTC:
            sample = replace(sample, timestamp_utc=timestamp)
        results.append(_evaluate_sample(sample, prepared_uplink, prepared_downlink))
        previous = timestamp
    ordered = tuple(results)
    return DynamicLinkBudget(ordered, tuple(_passes(ordered)))


def simulate_link_budget(
    tle: TLE,
    station: GroundStation,
    start_utc: datetime,
    duration: timedelta,
    time_step: timedelta,
    *,
    uplink: LinkConfig,
    downlink: LinkConfig,
) -> DynamicLinkBudget:
    """Propagate a TLE, track from a WGS84 station, and analyze both RF links."""
    samples = track_satellite(tle, station, start_utc, duration, time_step)
    return analyze_link_budget(samples, uplink=uplink, downlink=downlink)
