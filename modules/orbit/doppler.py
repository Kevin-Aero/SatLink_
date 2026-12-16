"""First-order Doppler analysis of WGS84 station-relative tracking samples."""

import math
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from itertools import groupby, pairwise

import numpy as np

from modules.calculations.link_budget import SPEED_OF_LIGHT
from modules.orbit.ground_station import GroundStation
from modules.orbit.pass_prediction import ContactWindow, PassPrediction
from modules.orbit.satellite_tracking import TrackingSample, track_satellite
from modules.orbit.tle_parser import TLE


@dataclass(frozen=True, slots=True)
class CarrierSample:
    shift_hz: float
    received_frequency_hz: float
    doppler_rate_hz_s: float | None
    tuning_correction_hz: float
    exceeds_tolerance: bool | None


@dataclass(frozen=True, slots=True)
class DopplerSample:
    timestamp_utc: datetime
    range_rate_m_s: float | None
    uplink: CarrierSample | None
    downlink: CarrierSample | None
    error_code: int
    error_message: str | None


@dataclass(frozen=True, slots=True)
class CarrierStatistics:
    max_positive_shift_hz: float | None
    max_negative_shift_hz: float | None
    max_absolute_shift_hz: float | None
    max_absolute_doppler_rate_hz_s: float | None


@dataclass(frozen=True, slots=True)
class DopplerAnalysis:
    samples: tuple[DopplerSample, ...]
    uplink_statistics: CarrierStatistics | None
    downlink_statistics: CarrierStatistics | None

    def to_records(self) -> list[dict]:
        """Flatten the two carriers into prefixed columns for a DataFrame."""
        rows = []
        fields = CarrierSample.__dataclass_fields__
        for sample in self.samples:
            row = asdict(sample)
            for name in ("uplink", "downlink"):
                carrier = row.pop(name)
                for field in fields:
                    row[f"{name}_{field}"] = carrier[field] if carrier else None
            rows.append(row)
        return rows


@dataclass(frozen=True, slots=True)
class PassDoppler:
    window: ContactWindow
    analysis: DopplerAnalysis


def _validate_frequency(frequency_hz: float) -> None:
    if not math.isfinite(frequency_hz) or frequency_hz <= 0:
        raise ValueError("Nominal carrier frequency must be finite and positive.")


def _validate_range_rate(range_rate_m_s: float) -> None:
    if not math.isfinite(range_rate_m_s) or abs(range_rate_m_s) >= SPEED_OF_LIGHT:
        raise ValueError(
            "Range rate must be finite and below the speed of light in magnitude."
        )


def doppler_shift_hz(frequency_hz: float, range_rate_m_s: float) -> float:
    """Return the first-order shift in Hz. Positive radial rate means receding."""
    _validate_frequency(frequency_hz)
    _validate_range_rate(range_rate_m_s)
    return -(range_rate_m_s / SPEED_OF_LIGHT) * frequency_hz


def _validate_carriers(uplink, downlink, tolerance):
    if uplink is None and downlink is None:
        raise ValueError("Provide at least one nominal carrier frequency.")
    for carrier in (uplink, downlink):
        if carrier is not None:
            _validate_frequency(carrier)
    if tolerance is not None and (not math.isfinite(tolerance) or tolerance < 0):
        raise ValueError("Frequency tolerance must be finite and non-negative.")


def _carrier_sample(frequency, rate, acceleration, tolerance):
    if frequency is None or rate is None:
        return None
    shift = doppler_shift_hz(frequency, rate)
    received = frequency + shift
    if not math.isfinite(received):
        raise ValueError(
            "Predicted received frequency exceeds the supported numeric range."
        )
    return CarrierSample(
        shift_hz=shift,
        received_frequency_hz=received,
        doppler_rate_hz_s=(
            -(acceleration / SPEED_OF_LIGHT) * frequency
            if acceleration is not None
            else None
        ),
        tuning_correction_hz=shift,
        exceeds_tolerance=abs(shift) > tolerance if tolerance is not None else None,
    )


def _statistics(carrier, frequency):
    if frequency is None:
        return None
    valid = [sample for sample in carrier if sample is not None]
    return CarrierStatistics(
        max_positive_shift_hz=max(
            (s.shift_hz for s in valid if s.shift_hz > 0), default=None
        ),
        max_negative_shift_hz=min(
            (s.shift_hz for s in valid if s.shift_hz < 0), default=None
        ),
        max_absolute_shift_hz=max((abs(s.shift_hz) for s in valid), default=None),
        max_absolute_doppler_rate_hz_s=max(
            (
                abs(s.doppler_rate_hz_s)
                for s in valid
                if s.doppler_rate_hz_s is not None
            ),
            default=None,
        ),
    )


def _accelerations(timestamps, rates):
    """Differentiate each uninterrupted run with its actual sample spacing."""
    result = [None] * len(rates)
    for valid, indices in groupby(
        range(len(rates)), key=lambda i: rates[i] is not None
    ):
        if not valid:
            continue
        run = list(indices)
        if len(run) < 2:
            continue
        first, last = run[0], run[-1]
        seconds = [(timestamps[i] - timestamps[first]).total_seconds() for i in run]
        values = rates[first : last + 1]
        gradients = np.gradient(values, seconds, edge_order=2 if len(run) >= 3 else 1)
        result[first : last + 1] = map(float, gradients)
    return result


def analyze_doppler(
    samples: Iterable[TrackingSample],
    *,
    uplink_frequency_hz: float | None = None,
    downlink_frequency_hz: float | None = None,
    tolerance_hz: float | None = None,
) -> DopplerAnalysis:
    """Analyze timestamped Day 7 samples with independent one-way carriers."""
    _validate_carriers(uplink_frequency_hz, downlink_frequency_hz, tolerance_hz)
    tracking = list(samples)
    if any(sample.timestamp_utc.utcoffset() is None for sample in tracking):
        raise ValueError("Tracking timestamps must be timezone-aware.")
    timestamps = [sample.timestamp_utc.astimezone(UTC) for sample in tracking]
    if any(a >= b for a, b in pairwise(timestamps)):
        raise ValueError("Tracking timestamps must increase strictly.")

    rates = [
        sample.range_rate_km_s * 1000
        if sample.error_code == 0 and sample.range_rate_km_s is not None
        else None
        for sample in tracking
    ]
    for rate in rates:
        if rate is not None:
            _validate_range_rate(rate)
    accelerations = _accelerations(timestamps, rates)
    output = tuple(
        DopplerSample(
            timestamp_utc=timestamp,
            range_rate_m_s=rate,
            uplink=_carrier_sample(
                uplink_frequency_hz, rate, acceleration, tolerance_hz
            ),
            downlink=_carrier_sample(
                downlink_frequency_hz, rate, acceleration, tolerance_hz
            ),
            error_code=sample.error_code,
            error_message=sample.error_message,
        )
        for sample, timestamp, rate, acceleration in zip(
            tracking, timestamps, rates, accelerations
        )
    )
    return DopplerAnalysis(
        output,
        _statistics((sample.uplink for sample in output), uplink_frequency_hz),
        _statistics((sample.downlink for sample in output), downlink_frequency_hz),
    )


def analyze_pass_doppler(
    tle: TLE,
    station: GroundStation,
    prediction: PassPrediction,
    time_step: timedelta,
    *,
    uplink_frequency_hz: float | None = None,
    downlink_frequency_hz: float | None = None,
    tolerance_hz: float | None = None,
) -> tuple[PassDoppler, ...]:
    """Sample each Day 8 contact window independently, including both endpoints."""
    _validate_carriers(uplink_frequency_hz, downlink_frequency_hz, tolerance_hz)
    if time_step <= timedelta(0):
        raise ValueError("Doppler time step must be positive.")

    return tuple(
        PassDoppler(
            window,
            analyze_doppler(
                track_satellite(
                    tle,
                    station,
                    window.start_utc,
                    window.end_utc - window.start_utc,
                    time_step,
                ),
                uplink_frequency_hz=uplink_frequency_hz,
                downlink_frequency_hz=downlink_frequency_hz,
                tolerance_hz=tolerance_hz,
            ),
        )
        for window in prediction.windows
    )
