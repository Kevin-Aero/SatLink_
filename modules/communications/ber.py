"""Exact uncoded BER and inverse Eb/N0 for coherent detection in AWGN."""

from math import fsum, isfinite, log10, sqrt

from scipy.optimize import brentq
from scipy.special import ndtr, ndtri

from modules.communications.modulation import ModulationParameters, ModulationScheme, modulation_parameters

# (Decision-boundary distance in odd steps, bit-error coefficient) from exact
# Gray-coded PAM on each independent QAM axis, with its normalization divisor.
_QAM_TERMS = {
    ModulationScheme.QAM16: (4, ((1, 3), (3, 2), (5, -1))),
    ModulationScheme.QAM64: (12, ((1, 7), (3, 6), (5, -1), (9, 1), (13, -1))),
}


def _ber(parameters: ModulationParameters, eb_n0_db: float) -> float:
    # All supported curves have underflowed by 100 dB.
    if eb_n0_db > 100:
        return 0.0
    root_eb_n0 = 10 ** (eb_n0_db / 20)
    if parameters.order <= 4:
        return float(ndtr(-sqrt(2) * root_eb_n0))
    divisor, terms = _QAM_TERMS[parameters.scheme]
    x = sqrt(3 * parameters.bits_per_symbol / (parameters.order - 1)) * root_eb_n0
    probability = fsum(coefficient * ndtr(-distance * x) for distance, coefficient in terms)
    return min(0.5, probability / divisor)


def theoretical_ber(scheme: ModulationScheme | str, eb_n0_db: float) -> float:
    """Return bit error probability at the specified Eb/N0 in dB."""
    if not isfinite(eb_n0_db):
        raise ValueError("Eb/N0 must be finite.")
    return _ber(modulation_parameters(scheme), eb_n0_db)


def required_eb_n0_db(scheme: ModulationScheme | str, target_ber: float) -> float:
    """Invert the exact BER curve for targets in [1e-300, 0.5)."""
    if not 1e-300 <= target_ber < 0.5:
        raise ValueError("Target BER must be in [1e-300, 0.5).")
    parameters = modulation_parameters(scheme)
    if parameters.order <= 4:
        return 20 * log10(float(-ndtri(target_ber)) / sqrt(2))

    def relative_error(eb_n0_db: float) -> float:
        return _ber(parameters, eb_n0_db) / target_ber - 1

    return brentq(relative_error, -400, 100)
