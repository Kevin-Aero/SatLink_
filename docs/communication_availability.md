# Communication availability

The mission engine combines WGS84 tracking, direction-specific dynamic link margins, and optional first-order Doppler shifts. Run it directly from a TLE with `simulate_communication_windows`, or use `analyze_communication_windows` with an existing `DynamicLinkBudget` and optional `DopplerSample` observations.

```python
from datetime import timedelta

from modules.mission.communication_windows import (
    CommunicationDirection,
    CommunicationRequirements,
    PassRanking,
    rank_passes,
    simulate_communication_windows,
)

# tle and station are SatLink orbit inputs. uplink and downlink are LinkConfigs.
report = simulate_communication_windows(
    tle,
    station,
    start_utc,
    timedelta(hours=24),
    timedelta(seconds=10),
    uplink=uplink,
    downlink=downlink,
    requirements=CommunicationRequirements(
        minimum_elevation_deg=10,
        required_margin_db=3,
        doppler_tolerance_hz=2500,
        direction=CommunicationDirection.BIDIRECTIONAL,
    ),
)

ranked_passes = rank_passes(report.passes, PassRanking.USABLE_DURATION)
```

## Feasibility

The elevation must reach the mission mask, and each required direction must meet the configured minimum link margin. The margin is the available `Eb/N₀` minus the direction's required `Eb/N₀`. Each enabled receiver check requires the magnitude of the uncompensated Doppler shift to be within the configured tolerance. All thresholds are inclusive. The two directions use their own carrier frequencies and share the configured margin floor and optional tolerance. `None` disables Doppler checks, and zero requires zero uncompensated shift.

The mission mask is authoritative for this analysis. The tracking station's visibility flag and the Day 10 budget's availability status can reflect different thresholds. The mission engine uses the underlying elevation and margin values and honors an invalid budget status.

Every sample includes the status of each enabled threshold and its limiting factor, if any. A missing or invalid observation produces an unknown threshold status with a propagation, link-budget, or Doppler data factor. All failed or unknown enabled constraints are retained, including simultaneous failures. A sample is feasible when every enabled constraint is met.

## Event timing and pass association

Link-budget timestamps must be strictly increasing and timezone-aware. Doppler observations may arrive in any order and are matched by their exact UTC instant. Duplicate Doppler timestamps are rejected when the check is enabled. A missing match makes the required Doppler observation unknown.

Between adjacent observations, the engine linearly interpolates elevation, each required link margin, and the **signed** Doppler shift. It divides each sample interval at every threshold crossing and assesses the interior of each resulting interval. Interpolating signed shift gives the two distinct crossings at the negative and positive receiver limits, even when both original samples are out of tolerance. A constraint with a missing or invalid endpoint is unknown over the full bracket. An isolated feasible instant contributes zero duration.

Consecutive visible intervals form a geometric pass under the mission mask. Pass IDs start at 1 and apply within the current analysis. The separate [pass predictor](pass_prediction.md) uses repeated propagation to refine event times and may report different boundaries or pass IDs. Each usable window carries its geometric pass ID. An outage includes all limiting factors active during that interval and carries a pass ID when it occurs within a pass. Neighboring outages with the same pass ID and factors are consolidated. Windows at the first or last observation are marked partial on that side.

## Statistics and ranking

| Metric | Definition |
| --- | --- |
| Simulation duration | Elapsed time between first and last link-budget observations |
| Geometric visibility duration | Sum of geometric pass durations |
| Usable communication duration | Sum of usable windows across all passes |
| Geometric availability | Geometric duration divided by simulation duration |
| Communication availability | Usable duration divided by simulation duration |
| Usable geometric contact | Usable duration divided by geometric duration |
| Average and longest window | Mean and maximum duration of individual usable windows |

Percentages use elapsed time and return zero for zero denominators. Average and longest window duration are `None` if there are no usable windows. Empty and single-sample runs have zero elapsed duration. Usable time is contained in geometric pass time by construction.

Passes can be ranked by total usable time, minimum margin across all required directions and usable window boundaries and interior samples, maximum elevation over the geometric pass, or total geometric contact time. Ranking is descending. Missing margins sort last and ties use chronological order and then pass ID.

## Resolution and limitations

The analysis assumes piecewise-linear behavior between valid samples. A shorter time step improves resolution for short peaks, outages, and nonlinear events between samples. An invalid propagation observation removes the adjacent brackets from estimated geometric visibility and can split a pass. Invalid RF or Doppler observations block usable time over adjacent brackets while retaining any independently supported visibility. Estimated event times use the precision of Python datetimes. The Doppler check models the uncompensated one-way shift and does not simulate receiver acquisition, tracking loops, or retuning.
