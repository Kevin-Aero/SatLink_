import pytest

from modules.communications.modulation import modulation_parameters, spectral_efficiency


@pytest.mark.parametrize(
    "scheme,order,bits", [("BPSK", 2, 1), ("QPSK", 4, 2), ("16-QAM", 16, 4), ("64-QAM", 64, 6)]
)
def test_modulation_parameters(scheme, order, bits):
    result = modulation_parameters(scheme)
    assert result.scheme == scheme
    assert result.order == order
    assert result.bits_per_symbol == bits


def test_symbol_rate_and_bandwidth():
    result = spectral_efficiency("16-QAM", 8e6, roll_off=0.25)
    assert result.bits_per_symbol == 4
    assert result.symbol_rate_baud == 2e6
    assert result.ideal_bits_per_second_per_hz == 4
    assert result.occupied_bandwidth_hz == 2.5e6
    assert result.practical_bits_per_second_per_hz == pytest.approx(3.2)
    assert spectral_efficiency("16-QAM", 8e6, roll_off=0).occupied_bandwidth_hz == 2e6


@pytest.mark.parametrize("scheme,rate,roll_off", [
    ("8-PSK", 1000, 0.25), ("QPSK", 0, 0.25), ("QPSK", float("inf"), 0.25),
    ("QPSK", 1000, -0.1), ("QPSK", 1000, 1.1), ("QPSK", 1000, float("nan")),
])
def test_invalid_modulation_or_spectral_parameters(scheme, rate, roll_off):
    with pytest.raises(ValueError):
        spectral_efficiency(scheme, rate, roll_off)
