"""Component-wise Earth-space propagation loss in dB."""

from dataclasses import dataclass
from math import isfinite

from modules.calculations.link_budget import calculate_fspl
from modules.propagation.atmospheric_absorption import AtmosphericEnvironment, gaseous_attenuation
from modules.propagation.rain_attenuation import DeterministicRain, StatisticalRain


@dataclass(frozen=True, slots=True)
class PropagationLoss:
    free_space_db: float
    gaseous_db: float
    rain_db: float
    additional_db: float

    @property
    def excess_loss_db(self) -> float:
        """Propagation losses other than free-space spreading."""
        return self.gaseous_db + self.rain_db + self.additional_db

    @property
    def total_db(self) -> float:
        return self.free_space_db + self.excess_loss_db


@dataclass(frozen=True, slots=True)
class PropagationModel:
    """Optional gas and rain models with a fixed additional path loss."""

    atmosphere: AtmosphericEnvironment | None = None
    rain: DeterministicRain | StatisticalRain | None = None
    additional_loss_db: float = 0

    def __post_init__(self) -> None:
        if not isfinite(self.additional_loss_db) or self.additional_loss_db < 0:
            raise ValueError("Additional propagation loss must be finite and non-negative.")

    def evaluate(
        self, frequency_hz: float, slant_range_m: float, elevation_deg: float
    ) -> PropagationLoss:
        """Evaluate loss components for the current frequency, range and elevation."""
        fspl = calculate_fspl(frequency_hz, slant_range_m)
        if not -90 <= elevation_deg <= 90:
            raise ValueError("Tracking elevation must be in [-90, 90] degrees.")
        frequency_ghz = frequency_hz / 1e9
        gas = (
            gaseous_attenuation(self.atmosphere, frequency_ghz, elevation_deg).slant_path_db
            if self.atmosphere is not None else 0.0
        )
        rain = self.rain.attenuation_db(frequency_ghz, elevation_deg) if self.rain is not None else 0.0
        result = PropagationLoss(fspl, gas, rain, self.additional_loss_db)
        if not isfinite(result.total_db):
            raise ValueError("Total propagation loss must be finite.")
        return result
