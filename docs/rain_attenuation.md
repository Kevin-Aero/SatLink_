# Rain attenuation and propagation loss

SatLink uses ITU-R P.838-3 (03/2005) coefficients from ITU-Rpy 0.4.0.
Specific attenuation is `gamma_R = k * R**alpha` in dB/km, with rain rate
`R` in mm/h. The coefficients depend on frequency, elevation and polarization
tilt relative to horizontal. Use 0° for horizontal, 90° for vertical and 45°
for circular polarization. The specific model covers 1–1000 GHz, elevations
0–90° and tilt −90–90°. SatLink accepts rain rates from 0 to 1000 mm/h.

| Model | Rain input | Slant conditions | Result |
| --- | --- | --- | --- |
| `DeterministicRain` | User-specified instantaneous rain rate and rain height | 1–1000 GHz, elevation greater than 0° and up to 90° | Uniform rain-layer specific attenuation multiplied by the path through the layer |
| `StatisticalRain` | One-minute rain rate exceeded for 0.01% of an average year, and rain height | 1–55 GHz, elevation greater than 0° and up to 90°, exceedance from 0.001% to 5% | ITU-R P.618-13 (12/2017) long-term attenuation exceeded for the requested percentage |

Both methods assume an Earth-space ray that leaves the rain layer. The
geometric path above the station is vertical rain depth divided by sine of
elevation at 5° and above. Below 5° the P.618 effective Earth radius of 8500 km
accounts for curvature. The deterministic scenario assumes the entire modeled
path has the supplied instantaneous rain rate and can overestimate localized
storms. P.618 adjusts the horizontal and vertical effective lengths for
rain-cell structure, computes attenuation at 0.01% of the time, and scales
to the requested exceedance percentage. This percentile can be evaluated at
each pass elevation as a planning scenario.

Latitude and longitude use signed degrees in ±90° and ±180°. Station altitude
(−0.5–10 km) and rain height (0–15 km) are above mean sea level. If a
statistical height or reference rate is omitted, ITU-Rpy's P.839-4 and
P.837-7 climatology supplies it. Both models return zero for a zero rate or
when the station is at or above the rain height.

Use `PropagationModel(atmosphere=..., rain=..., additional_loss_db=...)` with
`LinkConfig(propagation_model=...)`. The resulting `DirectionSample.propagation`
exposes free-space, gas, rain, additional and total loss. The RF calculation
uses free-space spreading plus the excess propagation losses once each.
Configure the extra dB on the propagation model when it is enabled.
Communication windows use the resulting margins. Antenna and cable losses
are tracked in the link budget separately from propagation loss.

The ITU P.838-3 reference case at 14.25 GHz, elevation 31.07699124°, horizontal
polarization and 26.48052 mm/h gives 1.58130839 dB/km. For the published
P.618-13 case using those RF settings, 51.5°N, 0.14°W and station altitude
0.031382984 km, the 1% attenuation is 0.495317069 dB. The test suite also
compares both P.618 elevation formulas and the exceedance boundaries against
ITU-Rpy. Cloud attenuation and scintillation are outside the model.

- [ITU validation examples for P.838-3](https://itu-rpy.readthedocs.io/en/latest/validation/itur838_3.html)
- [ITU validation examples for P.618-13](https://itu-rpy.readthedocs.io/en/latest/validation/itur618_13.html)
