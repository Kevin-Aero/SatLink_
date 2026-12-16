"""Public API for TLE parsing, orbital propagation, and ground station tracking."""

from modules.orbit.doppler import (
    CarrierSample,
    CarrierStatistics,
    DopplerAnalysis,
    DopplerSample,
    PassDoppler,
    analyze_doppler,
    analyze_pass_doppler,
    doppler_shift_hz,
)
from modules.orbit.ground_station import GroundStation
from modules.orbit.orbit_propagator import OrbitSample, propagate_orbit
from modules.orbit.pass_prediction import (
    ContactWindow,
    PassPrediction,
    PassPredictionError,
    PassStatistics,
    predict_passes,
)
from modules.orbit.satellite_tracking import (
    TrackingSample,
    track_orbit_samples,
    track_satellite,
)
from modules.orbit.tle_parser import TLE, parse_tle

__all__ = [
    "TLE",
    "CarrierSample",
    "CarrierStatistics",
    "ContactWindow",
    "DopplerAnalysis",
    "DopplerSample",
    "GroundStation",
    "OrbitSample",
    "PassDoppler",
    "PassPrediction",
    "PassPredictionError",
    "PassStatistics",
    "TrackingSample",
    "analyze_doppler",
    "analyze_pass_doppler",
    "doppler_shift_hz",
    "parse_tle",
    "predict_passes",
    "propagate_orbit",
    "track_orbit_samples",
    "track_satellite",
]
