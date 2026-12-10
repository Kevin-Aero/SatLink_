# Parabolic antenna calculations

Import these functions from `modules.calculations.link_budget`. Each returns an unrounded float.

| Function | Input units | Output |
| --- | --- | --- |
| `calculate_parabolic_gain(diameter_m, frequency_hz, efficiency)` | Diameter in metres, frequency in hertz, aperture efficiency in (0, 1] | On-axis gain in dBi |
| `calculate_half_power_beamwidth(diameter_m, frequency_hz)` | Diameter in metres and frequency in hertz | Estimated full half-power beamwidth in degrees |
| `calculate_pointing_loss(pointing_error_deg, beamwidth_deg)` | Nonnegative off-axis angle and full half-power beamwidth in degrees | Estimated attenuation in dB |
| `calculate_effective_eirp(tx_power_dbw, tx_antenna_gain_dbi, tx_losses_db=0.0, pointing_loss_db=0.0)` | Transmitter output in dBW, on-axis gain in dBi, nonnegative losses in dB | Effective EIRP in dBW |

The gain model uses $G = 10\log_{10}[\eta(\pi D/\lambda)^2]$. Full half-power beamwidth is approximately $70\lambda/D$ degrees. The beamwidth coefficient approximates a typical dish illumination. [ITU-R F.2323-2, equations 2 and 3](https://www.itu.int/dms_pub/itu-r/opb/rep/R-REP-F.2323-2-2023-PDF-E.pdf#page=32)

Pointing loss is approximated by $12(\theta/\mathrm{HPBW})^2$ dB near boresight. A pointing error equal to half the full beamwidth gives 3 dB attenuation. For a wide-angle sweep, use a measured or modeled radiation pattern to represent sidelobes. [NASA technical report, equation 3-6](https://ntrs.nasa.gov/api/citations/19720016511/downloads/19720016511.pdf#page=122)

## Link-budget integration

```python
from modules.calculations.link_budget import (
    calculate_effective_eirp,
    calculate_half_power_beamwidth,
    calculate_parabolic_gain,
    calculate_pointing_loss,
    evaluate_link_budget,
)

# Convert the dashboard's GHz and percent to Hz and a fraction.
frequency_hz = 2.2e9
gain_dbi = calculate_parabolic_gain(1.0, frequency_hz, 0.65)
beamwidth_deg = calculate_half_power_beamwidth(1.0, frequency_hz)
pointing_loss_db = calculate_pointing_loss(0.5, beamwidth_deg)

eirp_dbw = calculate_effective_eirp(20.0, gain_dbi, 1.0, pointing_loss_db)
result = evaluate_link_budget(
    tx_power_watts=100.0,
    tx_antenna_gain_dbi=gain_dbi,
    rx_antenna_gain_dbi=30.0,
    frequency_hz=frequency_hz,
    slant_range_m=500_000,
    system_temp_k=290,
    bandwidth_hz=1e6,
    bit_rate_bps=1e6,
    required_eb_n0_db=10.0,
    additional_losses_db=2.0,
    tx_losses_db=1.0,
    pointing_loss_db=pointing_loss_db,
)
```

`calculate_received_power` and `calculate_distance_sensitivity` accept the same two keyword-only loss arguments. Keep transmitter losses and pointing loss out of `additional_losses_db` so each loss is applied once. The reported `eirp_dbw` already includes both transmitter-side losses. In the received-power result, `total_losses_db` sums free-space and additional path losses.
