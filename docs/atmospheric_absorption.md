# Atmospheric gaseous attenuation

SatLink uses ITU-Rpy 0.4.0 and ITU-R P.676-12 (08/2019). Annex 1
line-by-line calculations give local oxygen/dry-air and water-vapor specific
attenuations in dB/km. The Earth-space path uses the Annex 2 equivalent
heights in km and the cosecant approximation. The path loss in dB is
`(gamma_oxygen * h_oxygen + gamma_water * h_water) / sin(elevation)`.

| Input | Unit | Supported range |
| --- | --- | --- |
| Dry-air pressure at the station | hPa | 1–1100 |
| Temperature at the station | K | 180–319 |
| Water vapor density at the station | g/m³ | 0–50 |
| Station altitude above mean sea level | km | −0.5–10 |
| Frequency | GHz | 1–350 |
| Apparent elevation | degrees | 5–90 |

The weather values must represent the station altitude. The equivalent-height
method derives the atmospheric column from those local measurements without a
separate altitude correction. The environmental input bounds are SatLink
guards for this approximation. They do not guarantee equal accuracy across
climates or in the oxygen band around 60 GHz. The dynamic adapter uses the
geometric elevation as an approximation to the apparent elevation.

Use `gaseous_attenuation` for a single calculation and the four `sweep_*`
functions for arrays of scenarios. Set
`LinkConfig(atmospheric_loss=environment.slant_loss_db, ...)` to compute the
loss during tracking. The engine adds the callback's dB output once. An
out-of-range observation records a direction-level error and has no RF
metrics. Pass duration excludes intervals touching such observations.

At 12 GHz, 1013.25 hPa, 288.15 K and 7.5 g/m³, the ITU validation example
gives 0.008698264 dB/km from dry air and 0.009535388 dB/km from water vapor.
The approximate path at 20° yields 0.172085562 dB, matching ITU-Rpy.

- [ITU-R P.676-12](https://www.itu.int/rec/R-REC-P.676-12-201908-S/en)
- [ITU validation examples via ITU-Rpy](https://itu-rpy.readthedocs.io/en/latest/validation/itur676_12.html)
