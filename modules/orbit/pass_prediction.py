"""Predict geometric contact windows from the Day 7 tracking engine."""

from bisect import bisect_left, bisect_right
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from itertools import pairwise

from modules.orbit.ground_station import GroundStation
from modules.orbit.satellite_tracking import TrackingSample, track_satellite
from modules.orbit.tle_parser import TLE

_REFINEMENT = timedelta(seconds=0.125)


class PassPredictionError(RuntimeError):
    """Tracking failed, so continuous visibility could not be established."""

    def __init__(self, sample: TrackingSample) -> None:
        self.timestamp_utc = sample.timestamp_utc
        self.error_code = sample.error_code
        super().__init__(
            f"Propagation failed at {self.timestamp_utc.isoformat()} "
            f"(code {self.error_code}): {sample.error_message}"
        )


@dataclass(frozen=True, slots=True)
class ContactWindow:
    pass_id: int
    aos_utc: datetime | None
    los_utc: datetime | None
    start_utc: datetime
    end_utc: datetime
    duration_seconds: float
    max_elevation_deg: float
    max_elevation_utc: datetime
    min_slant_range_km: float
    tca_utc: datetime
    aos_azimuth_deg: float | None
    los_azimuth_deg: float | None
    is_complete: bool


@dataclass(frozen=True, slots=True)
class PassStatistics:
    window_count: int
    complete_count: int
    partial_count: int
    total_contact_seconds: float
    average_duration_seconds: float | None
    longest_pass_id: int | None
    shortest_pass_id: int | None
    longest_duration_seconds: float | None
    shortest_duration_seconds: float | None
    max_observed_elevation_deg: float
    visibility_percent: float


@dataclass(frozen=True, slots=True)
class PassPrediction:
    windows: tuple[ContactWindow, ...]
    statistics: PassStatistics

    def to_records(self) -> list[dict]:
        """Return flat, DataFrame-ready contact window records."""
        return [asdict(window) for window in self.windows]


def _elevation(sample: TrackingSample) -> float:
    return sample.elevation_deg


def _slant_range(sample: TrackingSample) -> float:
    return sample.slant_range_km


def _crossing(left, right, mask, at: Callable[[datetime], TrackingSample]) -> datetime:
    """Refine a bracket whose endpoints are on opposite sides of the mask."""
    if _elevation(left) == mask:
        return left.timestamp_utc
    if _elevation(right) == mask:
        return right.timestamp_utc
    visible_on_left = _elevation(left) > mask
    lo, hi = left.timestamp_utc, right.timestamp_utc
    while hi - lo > _REFINEMENT:
        mid = lo + (hi - lo) / 2
        if (_elevation(at(mid)) >= mask) == visible_on_left:
            lo = mid
        else:
            hi = mid
    return lo + (hi - lo) / 2


def _extrema(samples, value, at, *, maximize):
    """Refine local extrema and check the first and last mesh intervals."""
    direction = 1 if maximize else -1
    scores = [direction * value(sample) for sample in samples]
    brackets = {(0, 1), (len(samples) - 2, len(samples) - 1)}
    for index in range(1, len(samples) - 1):
        left, middle, right = scores[index - 1 : index + 2]
        if middle >= max(left, right) and middle > min(left, right):
            brackets.add((index - 1, index + 1))

    for first, last in sorted(brackets):
        lo, hi = samples[first].timestamp_utc, samples[last].timestamp_utc
        while hi - lo > _REFINEMENT:
            a = lo + (hi - lo) / 3
            b = hi - (hi - lo) / 3
            if direction * value(at(a)) < direction * value(at(b)):
                lo = a
            else:
                hi = b
        yield at(lo + (hi - lo) / 2)


def _intervals(samples, mask, at):
    start = samples[0].timestamp_utc if _elevation(samples[0]) >= mask else None
    aos = None
    for left, right in pairwise(samples):
        was_visible = _elevation(left) >= mask
        visible = _elevation(right) >= mask
        if was_visible == visible:
            continue
        event = _crossing(left, right, mask, at)
        if visible:
            start = aos = event
        else:
            if event > start:
                los = event if event < samples[-1].timestamp_utc else None
                yield start, event, aos, los
            start = aos = None
    end = samples[-1].timestamp_utc
    if start is not None and end > start:
        yield start, end, aos, None


def _statistics(windows: tuple[ContactWindow, ...], duration: timedelta, peak: float):
    total_seconds = sum(
        (w.end_utc - w.start_utc for w in windows), timedelta(0)
    ).total_seconds()
    complete = sum(w.is_complete for w in windows)
    longest = max(windows, key=lambda w: w.duration_seconds, default=None)
    shortest = min(windows, key=lambda w: w.duration_seconds, default=None)
    return PassStatistics(
        window_count=len(windows),
        complete_count=complete,
        partial_count=len(windows) - complete,
        total_contact_seconds=total_seconds,
        average_duration_seconds=total_seconds / len(windows) if windows else None,
        longest_pass_id=longest.pass_id if longest else None,
        shortest_pass_id=shortest.pass_id if shortest else None,
        longest_duration_seconds=longest.duration_seconds if longest else None,
        shortest_duration_seconds=shortest.duration_seconds if shortest else None,
        max_observed_elevation_deg=peak,
        visibility_percent=100 * (total_seconds / duration.total_seconds()),
    )


def predict_passes(
    tle: TLE,
    station: GroundStation,
    start_utc: datetime,
    duration: timedelta,
    time_step: timedelta,
) -> PassPrediction:
    """Find and refine geometric visibility windows for one station and TLE."""
    if duration <= timedelta(0):
        raise ValueError("Prediction duration must be positive.")
    if time_step <= timedelta(0):
        raise ValueError("Prediction time step must be positive.")
    if start_utc.utcoffset() is None:
        raise ValueError("Prediction start must be a timezone-aware datetime.")
    period_step = timedelta(minutes=tle.orbital_period_minutes) / 120
    scan_step = min(time_step, timedelta(seconds=30), period_step)

    def checked(sample):
        if sample.error_code:
            raise PassPredictionError(sample)
        return sample

    grid = [
        checked(sample)
        for sample in track_satellite(tle, station, start_utc, duration, scan_step)
    ]
    cache = {sample.timestamp_utc: sample for sample in grid}

    def at(when: datetime) -> TrackingSample:
        if when not in cache:
            (sample,) = track_satellite(tle, station, when, timedelta(0), scan_step)
            cache[when] = checked(sample)
        return cache[when]

    peaks = list(_extrema(grid, _elevation, at, maximize=True))
    troughs = list(_extrema(grid, _elevation, at, maximize=False))
    points = {sample.timestamp_utc: sample for sample in (*grid, *peaks, *troughs)}
    times = sorted(points)
    ordered = [points[when] for when in times]
    windows = []
    maximum_observed = max(map(_elevation, ordered))
    for start, end, aos, los in _intervals(ordered, station.min_elevation_deg, at):
        interior = ordered[bisect_right(times, start) : bisect_left(times, end)]
        in_window = [at(start), *interior, at(end)]
        peak = max(
            (*in_window, *_extrema(in_window, _elevation, at, maximize=True)),
            key=_elevation,
        )
        closest = min(
            (*in_window, *_extrema(in_window, _slant_range, at, maximize=False)),
            key=_slant_range,
        )
        maximum_observed = max(maximum_observed, _elevation(peak))
        windows.append(
            ContactWindow(
                pass_id=len(windows) + 1,
                aos_utc=aos,
                los_utc=los,
                start_utc=start,
                end_utc=end,
                duration_seconds=(end - start).total_seconds(),
                max_elevation_deg=peak.elevation_deg,
                max_elevation_utc=peak.timestamp_utc,
                min_slant_range_km=closest.slant_range_km,
                tca_utc=closest.timestamp_utc,
                aos_azimuth_deg=at(aos).azimuth_deg if aos is not None else None,
                los_azimuth_deg=at(los).azimuth_deg if los is not None else None,
                is_complete=aos is not None and los is not None,
            )
        )
    windows = tuple(windows)
    return PassPrediction(windows, _statistics(windows, duration, maximum_observed))
