# Time-dependent satellite link budget

The engine evaluates two independent one-way links for each WGS84 tracking
observation. `simulate_link_budget` propagates a parsed TLE with SGP4 and tracks it
from a `GroundStation`. `analyze_link_budget` accepts an existing iterable of
`TrackingSample` objects, including samples from `track_satellite` or
`track_orbit_samples`. This lets several RF designs use the same orbital
geometry. A caller with a Day 8 `ContactWindow` can use its `start_utc` and
`end_utc - start_utc` as the propagation start and duration.

## Example

```python
from datetime import UTC, datetime, timedelta

from modules.calculations.dynamic_link_budget import (
    AntennaConfig,
    LinkConfig,
    ParabolicDish,
    PointingModel,
    simulate_link_budget,
)
from modules.orbit import GroundStation, parse_tle

tle = parse_tle(
    "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
    "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
)
station = GroundStation("Bluffton", 40.8939, -83.8917, min_elevation_deg=10)
ground = AntennaConfig(
    gain=ParabolicDish(diameter_m=1.2, efficiency=0.65),
    cable_loss_db=1.0,
    pointing=PointingModel(error_deg=0.4),
)
space = AntennaConfig(gain=12.0, cable_loss_db=0.5, pointing=0.8)

uplink = LinkConfig(
    tx_power_watts=20.0,
    frequency_hz=2.05e9,
    tx_antenna=ground,
    rx_antenna=space,
    system_temp_k=500.0,
    bandwidth_hz=200e3,
    bit_rate_bps=64e3,
    required_eb_n0_db=6.0,
    additional_losses_db=0.7,
)
downlink = LinkConfig(
    tx_power_watts=5.0,
    frequency_hz=2.25e9,
    tx_antenna=space,
    rx_antenna=ground,
    system_temp_k=290.0,
    bandwidth_hz=500e3,
    bit_rate_bps=128e3,
    required_eb_n0_db=7.0,
)
result = simulate_link_budget(
    tle,
    station,
    datetime(2014, 1, 23, 11, 12, tzinfo=UTC),
    timedelta(minutes=25),
    timedelta(seconds=10),
    uplink=uplink,
    downlink=downlink,
)
for contact in result.passes:
    print(contact.start_utc, contact.downlink.worst_case_margin_db)
    print(contact.downlink.available_duration_seconds)
```

## Configuration and extension points

Each `LinkConfig` supplies transmitter power in W, carrier frequency in Hz,
receiver system noise temperature in K, equivalent noise bandwidth in Hz,
bit rate in bit/s, required Eb/N₀ in dB, and the transmitting and receiving
`AntennaConfig` objects. Use a system noise temperature referenced to the
receiver input after the receive cable and account for cable thermal effects
when estimating that temperature. Each antenna accepts boresight gain in dBi
or a `ParabolicDish` specified by diameter in m and fractional efficiency.
Each antenna has separate cable and pointing losses. Pointing can be a fixed
loss in dB or a `PointingModel` with fixed or modeled angular error in degrees.
A dish supplies its estimated beamwidth by default. A pointing model paired
with fixed gain requires an explicit full half-power beamwidth.

`additional_losses_db` accepts a non-negative loss in dB or a callable.
`atmospheric_loss` accepts an optional callable and defaults to zero loss.
Both callables receive `(tracking_sample, frequency_hz)` and return
non-negative finite loss in dB. A pointing error callable uses the same
arguments and returns an error angle between 0° and 180°. Models can use the
UTC timestamp, elevation, azimuth, range, or other tracking fields and capture
environmental inputs in a closure. They should cover every valid geometry
sample, including geometry below the visibility mask. For models defined
only above the horizon, return zero outside their physical domain. Any RF
values at those epochs are diagnostic. Use separate loss terms for separate
effects, including when a caller supplies both extra losses and atmosphere.
Invalid tracking bypasses all model calls. Invalid model outputs and model
exceptions are reported to the caller.

## Equations and loss accounting

Slant range comes from the tracking engine and is converted once from km to
m. The engine uses the same unrounded RF calculations as the static budget.
Let $d$ be slant range, $f$ carrier frequency, $c$ the speed of light,
$P_t$ transmitter power in W, $G_t$ and $G_r$ boresight gains in dBi,
and $L$ the non-negative attenuation terms in dB.

| Quantity | Equation |
| --- | --- |
| Wavelength | $\lambda = c/f$ |
| Parabolic boresight gain (dBi) | $10\log_{10}[\eta(\pi D/\lambda)^2]$ |
| Estimated full dish HPBW (degrees) | $70\lambda/D$ |
| Modeled pointing loss (dB) | $12(\theta/\mathrm{HPBW})^2$, a near-boresight approximation |
| Free-space path loss (dB) | $L_{\mathrm{fs}} = 20\log_{10}(4\pi d f/c)$ |
| Effective transmit EIRP (dBW) | $10\log_{10}(P_t)+G_t-L_{\mathrm{tx,cable}}-L_{\mathrm{tx,pointing}}$ |
| Total system loss (dB) | $L_{\mathrm{fs}}+L_{\mathrm{tx,cable}}+L_{\mathrm{tx,pointing}}+L_{\mathrm{rx,cable}}+L_{\mathrm{rx,pointing}}+L_{\mathrm{extra}}+L_{\mathrm{atm}}$ |
| Received carrier (dBW) | $C = \mathrm{EIRP}+G_r-L_{\mathrm{fs}}-L_{\mathrm{rx,cable}}-L_{\mathrm{rx,pointing}}-L_{\mathrm{extra}}-L_{\mathrm{atm}}$ |
| Receiver noise density (dBW/Hz) | $N_0=10\log_{10}(kT)$ |
| Receiver thermal noise (dBW) | $N=N_0+10\log_{10}(B)$ |
| C/N (dB) | $C-N$ |
| C/N₀ (dB-Hz) | $C-N_0$ |
| Eb/N₀ (dB) | $C/N_0-10\log_{10}(R_b)$ |
| Available link margin (dB) | $(E_b/N_0)_{\mathrm{available}}-(E_b/N_0)_{\mathrm{required}}$ |

Here $D$ is the dish diameter, $\eta$ aperture efficiency, $\theta$ pointing
error, $k=1.380649\times10^{-23}$ J/K, $T$ system noise temperature,
$B$ equivalent noise bandwidth, and $R_b$ bit rate. Add 30 to convert
a dBW power to dBm. Effective EIRP already includes transmit cable and pointing
losses. Use its received-carrier equation as shown, or subtract total system
loss from the transmitter's conducted power in dBW plus both antenna gains.
Uplink and downlink share geometry and use their own carrier and receiver
parameters throughout. Doppler tuning, interference, and transponder
coupling are outside this thermal-noise link model.

## Structured results

| Type | Contents |
| --- | --- |
| `DynamicLinkBudget` | Chronological tuple of `LinkBudgetSample` objects and tuple of `PassLinkStatistics` objects |
| `LinkBudgetSample` | UTC timestamp, elevation in degrees, slant range in m, visibility, uplink and downlink, tracking error code and message |
| `DirectionSample` | Status, unrounded `LinkMetrics`, `LossBreakdown`, both boresight gains and the independent `meets_margin` property |
| `LossBreakdown` | Each cable loss, fixed and calculated pointing losses for both antennas, user-provided additional attenuation, and atmosphere model output |
| `PassLinkStatistics` | Sequential pass ID, first and last sampled UTC times, sample count, slant range statistics and separate directional summaries |
| `PassDirectionStatistics` | Per-metric minimum, maximum and average, worst-case margin, and estimated available duration in seconds |

Input timestamps must be timezone-aware and strictly increasing. Status is
evaluated independently for each direction in this order.

| Status | Condition |
| --- | --- |
| `invalid` | Propagation or tracking geometry failed. Metrics and visibility are absent. A propagation error retains its original code and message. |
| `below_horizon` | Geometric elevation is less than 0°. |
| `below_elevation_mask` | Elevation is at or above the horizon and tracking reports it below the station's mask. |
| `insufficient_margin` | Geometrically visible with a negative link margin. |
| `available` | Geometrically visible with a link margin of zero or greater. |

Each sampled pass is a consecutive run of valid, geometrically visible
observations. Statistics use the arithmetic mean of samples in the reported
units, including the dB scale. Worst-case margin is the minimum observed
margin. Available duration sums the portions of adjacent in-pass intervals
where the linearly interpolated margin is at least zero, using actual UTC
spacing. A single point contributes zero seconds. Duration excludes
intervals that cross an invalid observation or span a visibility transition.
Pass boundaries, worst-case metrics, and availability therefore depend on
the tracking step. Sub-step fading and short passes between observations
can be missed. The Day 8 pass predictor can supply refined geometric
windows for a follow-up simulation.

## Verification

Run `python -m pytest -q` from the repository root. The numerical tests cover
static agreement, independent power and noise calculations, range and carrier
frequency scaling, uplink/downlink independence, precise margin checks,
pointing and atmosphere model integration, loss accounting, irregular sample
spacing, tracking errors, and a historical ISS pass propagated by SGP4.
