from dataclasses import replace

import pytest

from modules.communications.throughput import (
    ThroughputConfig,
    calculate_throughput,
    shannon_capacity_bps,
)


CONFIG = ThroughputConfig("16-QAM", 2.5e6, 0.25, 0.75, 0.2)


def test_channel_rate_coding_and_overhead():
    rates = calculate_throughput(CONFIG)
    assert rates.bits_per_symbol == 4
    assert rates.symbol_rate_baud == 2e6
    assert rates.gross_bit_rate_bps == 8e6
    assert rates.net_bit_rate_bps == 6e6
    assert rates.payload_bit_rate_bps == pytest.approx(4.8e6)
    assert rates.gross_spectral_efficiency_bps_hz == pytest.approx(3.2)
    assert rates.net_spectral_efficiency_bps_hz == pytest.approx(2.4)
    assert rates.payload_spectral_efficiency_bps_hz == pytest.approx(1.92)


def test_gross_cap_and_payload_efficiency():
    rates = calculate_throughput(CONFIG, gross_rate_limit_bps=4e6)
    assert rates.symbol_rate_baud == 1e6
    assert rates.net_bit_rate_bps == 3e6
    assert rates.payload_bit_rate_bps == pytest.approx(2.4e6)
    assert calculate_throughput(CONFIG, gross_rate_limit_bps=10e6) == calculate_throughput(CONFIG)
    assert calculate_throughput(replace(CONFIG, protocol_overhead_fraction=1)).payload_bit_rate_bps == 0


@pytest.mark.parametrize("updates", [
    {"modulation": "8-PSK"}, {"bandwidth_hz": 0}, {"bandwidth_hz": float("inf")},
    {"roll_off": -0.1}, {"coding_rate": 0}, {"coding_rate": 1.2},
    {"protocol_overhead_fraction": -0.5}, {"protocol_overhead_fraction": float("nan")},
])
def test_invalid_configuration(updates):
    with pytest.raises(ValueError):
        replace(CONFIG, **updates)


@pytest.mark.parametrize("limit", [0, -1, float("nan"), float("inf")])
def test_invalid_gross_rate_limit(limit):
    with pytest.raises(ValueError, match="Gross bit rate"):
        calculate_throughput(CONFIG, gross_rate_limit_bps=limit)


def test_shannon_reference_and_extreme_snr():
    assert shannon_capacity_bps(1e6, 0) == 1e6
    assert shannon_capacity_bps(1e6, 10) == pytest.approx(3_459_431.6186)
    assert shannon_capacity_bps(1e6, -10) == pytest.approx(137_503.5237)
    assert shannon_capacity_bps(1e6, 4000) == pytest.approx(1.328771238e9)
    assert shannon_capacity_bps(1e300, -4000) == pytest.approx(1.4426950409e-100, rel=1e-10, abs=0)


@pytest.mark.parametrize("bandwidth,snr", [(0, 0), (float("inf"), 0), (1e6, float("nan"))])
def test_shannon_rejects_invalid_input(bandwidth, snr):
    with pytest.raises(ValueError):
        shannon_capacity_bps(bandwidth, snr)
