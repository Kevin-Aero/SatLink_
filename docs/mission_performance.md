# Data throughput and mission performance

`ThroughputConfig` uses the existing BPSK, QPSK, 16-QAM and 64-QAM modulation
definitions. For channel bandwidth `B` in Hz, roll-off `a`, and modulation
order `M`, the raised-cosine model gives a maximum symbol rate of
`B / (1 + a)` baud and a maximum gross line rate of
`B * log2(M) / (1 + a)` bit/s.

| Metric | Calculation |
| --- | --- |
| Gross modulation rate | Bandwidth-limited line rate, subject to any configured gross rate cap |
| Actual symbol rate | Gross rate divided by `log2(M)` |
| Net information rate | Gross rate multiplied by coding rate |
| Payload rate | Net rate multiplied by `1 - protocol_overhead_fraction` |
| Gross, net, and payload spectral efficiencies | Each rate divided by the configured channel bandwidth |

Set the coding rate in `(0, 1]` and the roll-off and overhead fractions in
`[0, 1]`. A 3/4 code and 20% protocol overhead yield 60% payload efficiency.
For example, 16-QAM at 2.5 MHz and 0.25 roll-off yields 2 Mbaud, 8 Mbit/s gross,
6 Mbit/s net, and 4.8 Mbit/s payload.

`shannon_capacity_bps(B, snr_db)` gives the theoretical AWGN capacity
`B * log2(1 + 10**(snr_db / 10))`. SNR is measured over bandwidth `B`.
At 1 MHz and 10 dB SNR the bound is approximately 3.459 Mbit/s. This is a
separate calculation from the configured modem rates. Coding rate models
redundancy only. It supplies no FEC coding gain or post-decoder error model.

## Mission analysis

Use `analyze_mission_performance` for a precomputed dynamic link budget and
optional time-matched Doppler samples. Use `simulate_mission_performance`
to work directly from a TLE and ground station. The reported payload flows
in one direction, downlink by default. Use bidirectional communication
requirements to make the other direction a prerequisite for the transfer.

```python
from modules.communications.throughput import ThroughputConfig
from modules.mission.communication_windows import CommunicationRequirements
from modules.mission.mission_performance import analyze_mission_performance

report = analyze_mission_performance(
    budget,
    ThroughputConfig("QPSK", 1e6, roll_off=0.25, coding_rate=0.75,
                     protocol_overhead_fraction=0.2),
    requirements=CommunicationRequirements(
        direction="downlink", minimum_elevation_deg=10, required_margin_db=2,
    ),
    target_ber=1e-5,
    mission_target_bits=800_000_000,
)
```

The mission engine recalculates payload-link Eb/N₀ from C/N₀ and the gross
line rate at each sample. Use the same modulation and compatible RF
thresholds as the dynamic link budget. The link margin must meet the requested
margin, and an optional target BER independently imposes the raw AWGN Eb/N₀
floor for the selected modulation. The TLE entry point inherits the payload
link's BER target by default and uses the narrower of the configured modem
and receiver bandwidths. Receiver Doppler tolerance applies when enabled.
For precomputed budgets use the effective station and mission elevation mask
to interpolate crossings. If the supplied mask would admit a sample marked
invisible by tracking, that sample remains unavailable. The TLE entry point
automatically uses the larger of the two masks.

Supply `gross_rate_limit_bps` as a constant or a callable that takes each
`LinkBudgetSample` and returns a positive gross rate cap in bit/s. The TLE
entry point defaults to the payload link's configured bit rate. Analysis of
precomputed budgets defaults to the bandwidth-limited rate. The rate series
describes what the modem would send while usable. The per-sample usable rate
is zero when a requirement fails. Between samples, integration linearly
interpolates the configured payload rate and uses the threshold-crossing
times from the communication windows. It clips the trapezoid to each usable
portion of the interval, so a contact can contribute data even when both
adjacent sample timestamps are outside the contact. Intervals missing
required RF observations contribute zero transfer.

## Units and statistics

Data is reported in bits, bytes (8 bits), decimal MB (1,000,000 bytes), and
decimal GB (1,000,000,000 bytes). Each geometric pass has a transfer total,
including zero for a pass with no usable contact. Contact average divides
total payload bits by usable seconds. Mission average uses the elapsed time
from the first to last observation. Zero-duration averages are zero. Peak
usable throughput includes interpolated window boundaries. The maximum
configured rate is the largest sampled payload rate before availability
gating. Mission target completion is optional, takes a target in bits, and
can exceed 100% when transferred data exceeds the target.
