"""Bandwidth-limited modem throughput and theoretical AWGN channel capacity."""

import math
from dataclasses import dataclass

from modules.communications.modulation import ModulationScheme, modulation_parameters


@dataclass(frozen=True, slots=True)
class ThroughputConfig:
    """Modem parameters with protocol overhead as a fraction of net bits."""

    modulation: ModulationScheme | str
    bandwidth_hz: float
    roll_off: float = 0.25
    coding_rate: float = 1.0
    protocol_overhead_fraction: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "modulation", ModulationScheme(self.modulation))
        if not math.isfinite(self.bandwidth_hz) or self.bandwidth_hz <= 0:
            raise ValueError("Channel bandwidth must be finite and positive.")
        if not 0 <= self.roll_off <= 1:
            raise ValueError("Pulse-shaping roll-off must be in [0, 1].")
        if not 0 < self.coding_rate <= 1:
            raise ValueError("Coding rate must be in (0, 1].")
        if not 0 <= self.protocol_overhead_fraction <= 1:
            raise ValueError("Protocol overhead fraction must be in [0, 1].")


@dataclass(frozen=True, slots=True)
class ThroughputRates:
    bits_per_symbol: int
    symbol_rate_baud: float
    gross_bit_rate_bps: float
    net_bit_rate_bps: float
    payload_bit_rate_bps: float
    gross_spectral_efficiency_bps_hz: float
    net_spectral_efficiency_bps_hz: float
    payload_spectral_efficiency_bps_hz: float


def calculate_throughput(
    config: ThroughputConfig, *, gross_rate_limit_bps: float | None = None
) -> ThroughputRates:
    """Return configured modem rates, optionally limited by a gross line-rate cap."""
    if gross_rate_limit_bps is not None and (
        not math.isfinite(gross_rate_limit_bps) or gross_rate_limit_bps <= 0
    ):
        raise ValueError("Gross bit rate limit must be finite and positive.")

    bits = modulation_parameters(config.modulation).bits_per_symbol
    gross_rate = config.bandwidth_hz * (bits / (1 + config.roll_off))
    if gross_rate_limit_bps is not None:
        gross_rate = min(gross_rate, gross_rate_limit_bps)
    symbol_rate = gross_rate / bits
    if not math.isfinite(gross_rate) or symbol_rate == 0:
        raise ValueError("Configured modem rate is outside the numerical range.")
    net_rate = gross_rate * config.coding_rate
    payload_rate = net_rate * (1 - config.protocol_overhead_fraction)
    return ThroughputRates(
        bits_per_symbol=bits,
        symbol_rate_baud=symbol_rate,
        gross_bit_rate_bps=gross_rate,
        net_bit_rate_bps=net_rate,
        payload_bit_rate_bps=payload_rate,
        gross_spectral_efficiency_bps_hz=gross_rate / config.bandwidth_hz,
        net_spectral_efficiency_bps_hz=net_rate / config.bandwidth_hz,
        payload_spectral_efficiency_bps_hz=payload_rate / config.bandwidth_hz,
    )


def shannon_capacity_bps(bandwidth_hz: float, snr_db: float) -> float:
    """Return the AWGN capacity bound in bit/s for SNR over this bandwidth."""
    if not math.isfinite(bandwidth_hz) or bandwidth_hz <= 0:
        raise ValueError("Channel bandwidth must be finite and positive.")
    if not math.isfinite(snr_db):
        raise ValueError("SNR must be finite.")

    log_snr = snr_db * (math.log(10) / 10)
    if log_snr < -36:
        # At this scale log1p(SNR) rounds to SNR at double precision. Combine
        # the bandwidth and SNR first so an intermediate SNR cannot underflow.
        capacity = math.exp(math.log(bandwidth_hz) + log_snr - math.log(math.log(2)))
    else:
        log_one_plus_snr = max(0, log_snr) + math.log1p(math.exp(-abs(log_snr)))
        capacity = bandwidth_hz * (log_one_plus_snr / math.log(2))
    if not math.isfinite(capacity):
        raise ValueError("Shannon capacity is outside the numerical range.")
    return capacity
