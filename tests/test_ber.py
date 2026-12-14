from dataclasses import replace
from math import erfc, inf, sqrt

import pytest

from modules.calculations.dynamic_link_budget import analyze_link_budget
from modules.communications.ber import required_eb_n0_db, theoretical_ber
from modules.communications.modulation import ModulationScheme
from test_dynamic_link_budget import DOWNLINK, UPLINK, sample


@pytest.mark.parametrize("eb_n0_db", [-20, 0, 10, 25])
def test_bpsk_and_qpsk_match_exact_awgn_formula(eb_n0_db):
    reference = erfc(sqrt(10 ** (eb_n0_db / 10))) / 2
    assert theoretical_ber("BPSK", eb_n0_db) == pytest.approx(reference, rel=1e-12, abs=0)
    assert theoretical_ber("BPSK", eb_n0_db) == theoretical_ber("QPSK", eb_n0_db)


@pytest.mark.parametrize("scheme,levels", [("16-QAM", 4), ("64-QAM", 8)])
@pytest.mark.parametrize("eb_n0_db", [-8, 0, 9])
def test_qam_matches_awgn_decision_region_probabilities(scheme, levels, eb_n0_db):
    bits = levels.bit_length() - 1
    scale = sqrt(6 * bits * 10 ** (eb_n0_db / 10) / (levels**2 - 1))
    probabilities = 0.0
    for sent in range(levels):
        for decoded in range(levels):
            lower = (2 * (decoded - sent) - 1) * scale if decoded > 0 else -inf
            upper = (2 * (decoded - sent) + 1) * scale if decoded < levels - 1 else inf
            sent_gray = sent ^ (sent >> 1)
            received_gray = decoded ^ (decoded >> 1)
            bit_errors = (sent_gray ^ received_gray).bit_count()
            probability = (erfc(-upper / sqrt(2)) - erfc(-lower / sqrt(2))) / 2
            probabilities += bit_errors * probability
    expected = probabilities / (levels * bits)
    assert theoretical_ber(scheme, eb_n0_db) == pytest.approx(expected, rel=1e-12)


def test_bpsk_threshold_reference():
    assert required_eb_n0_db("BPSK", 1e-5) == pytest.approx(9.58785835)
    assert theoretical_ber("BPSK", 0) == pytest.approx(0.0786496035)


@pytest.mark.parametrize("scheme", list(ModulationScheme))
def test_ber_is_monotone_and_inverts_small_targets(scheme):
    points = [theoretical_ber(scheme, value) for value in (-10, 0, 10, 20)]
    assert 0 < points[3] < points[2] < points[1] < points[0] < 0.5
    for target in (0.49, 1e-5, 1e-75, 1e-300):
        threshold = required_eb_n0_db(scheme, target)
        assert theoretical_ber(scheme, threshold) == pytest.approx(target, rel=1e-9, abs=0)
    assert theoretical_ber(scheme, 1e300) == 0


@pytest.mark.parametrize("target", [-1, 0, 1e-301, 0.5, 1, float("nan")])
def test_invalid_target_ber(target):
    with pytest.raises(ValueError, match="Target BER"):
        required_eb_n0_db("BPSK", target)


def test_invalid_modulation_and_eb_n0():
    with pytest.raises(ValueError):
        theoretical_ber("8-PSK", 0)
    with pytest.raises(ValueError, match="finite"):
        theoretical_ber("QPSK", inf)


def test_dynamic_threshold_and_manual_mode():
    uplink = replace(
        UPLINK, tx_power_watts=0.05, required_eb_n0_db=None, modulation="BPSK", target_ber=1e-5
    )
    downlink = replace(DOWNLINK, modulation="64-QAM")
    report = analyze_link_budget(
        [sample(0, distance=500), sample(20, distance=1000), sample(30, error=1)],
        uplink=uplink, downlink=downlink,
    )
    for row in report.samples[:2]:
        observed = row.uplink
        assert observed.required_eb_n0_db == pytest.approx(9.58785835)
        assert observed.metrics.link_margin_db == pytest.approx(
            observed.metrics.eb_n0_db - observed.required_eb_n0_db
        )
        assert observed.theoretical_ber == theoretical_ber("BPSK", observed.metrics.eb_n0_db)
        assert row.downlink.required_eb_n0_db == DOWNLINK.required_eb_n0_db
        assert row.downlink.theoretical_ber == theoretical_ber("64-QAM", row.downlink.metrics.eb_n0_db)
    assert report.samples[0].uplink.theoretical_ber < report.samples[1].uplink.theoretical_ber
    assert report.samples[2].uplink.theoretical_ber is None
    with pytest.raises(ValueError, match="BER target"):
        replace(UPLINK, modulation="BPSK", target_ber=1e-5)
    with pytest.raises(ValueError, match="BER target"):
        replace(UPLINK, required_eb_n0_db=None, target_ber=1e-5)
