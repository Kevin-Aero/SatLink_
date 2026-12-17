"""Coherent BPSK, QPSK and square-QAM modulation parameters."""

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite


class ModulationScheme(StrEnum):
    BPSK = "BPSK"
    QPSK = "QPSK"
    QAM16 = "16-QAM"
    QAM64 = "64-QAM"


@dataclass(frozen=True, slots=True)
class ModulationParameters:
    scheme: ModulationScheme
    order: int

    @property
    def bits_per_symbol(self) -> int:
        return self.order.bit_length() - 1


_ORDERS = {
    ModulationScheme.BPSK: 2,
    ModulationScheme.QPSK: 4,
    ModulationScheme.QAM16: 16,
    ModulationScheme.QAM64: 64,
}


def modulation_parameters(scheme: ModulationScheme | str) -> ModulationParameters:
    """Return constellation size and bits per uncoded symbol."""
    scheme = ModulationScheme(scheme)
    return ModulationParameters(scheme, _ORDERS[scheme])


@dataclass(frozen=True, slots=True)
class SpectralEfficiency:
    bits_per_symbol: int
    symbol_rate_baud: float
    ideal_bits_per_second_per_hz: float
    occupied_bandwidth_hz: float
    practical_bits_per_second_per_hz: float


def spectral_efficiency(
    scheme: ModulationScheme | str, bit_rate_bps: float, roll_off: float = 0.25
) -> SpectralEfficiency:
    """Size a raised-cosine-shaped signal using the uncoded bit rate and excess bandwidth."""
    if not isfinite(bit_rate_bps) or bit_rate_bps <= 0:
        raise ValueError("Bit rate must be finite and positive.")
    if not 0 <= roll_off <= 1:
        raise ValueError("Pulse-shaping roll-off must be in [0, 1].")
    bits = modulation_parameters(scheme).bits_per_symbol
    symbol_rate = bit_rate_bps / bits
    bandwidth = symbol_rate * (1 + roll_off)
    if bandwidth == 0 or not isfinite(bandwidth):
        raise ValueError("Occupied bandwidth is outside the numerical range.")
    return SpectralEfficiency(bits, symbol_rate, float(bits), bandwidth, bits / (1 + roll_off))
