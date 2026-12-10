# Receiver noise and link quality

| Quantity | Formula |
| --- | --- |
| Thermal noise power (W) | N = kTB |
| Noise spectral density (W/Hz) | N₀ = kT |
| Carrier-to-noise density (dB-Hz) | C/N₀ = C (dBW) − 10 log₁₀(kT) |
| Energy per bit to noise density (dB) | Eb/N₀ = C/N₀ − 10 log₁₀(Rb) |
| Link margin (dB) | Available Eb/N₀ − required Eb/N₀ |

T is the effective receiver system temperature in kelvin, B is receiver noise bandwidth in hertz, Rb is the bit rate in bits per second, and k is the Boltzmann constant. Receiver noise bandwidth affects total thermal noise. C/N₀ uses the noise density per hertz.

## Reference case

Use 2.2 GHz, 1000 km slant range, 10 W transmit power, 15 dBi transmitter gain, 35 dBi receiver gain, 2 dB additional loss, 290 K receiver system temperature, 1 MHz noise bandwidth, 1 Mbps bit rate, and a 10 dB required Eb/N₀.

| Output | Value |
| --- | --- |
| EIRP | 25.00 dBW |
| FSPL | 159.30 dB |
| Received carrier power | −101.30 dBW (−71.30 dBm) |
| Thermal noise | −113.98 dBm |
| C/N₀ | 102.68 dB-Hz |
| Available Eb/N₀ | 42.68 dB |
| Link margin | +32.68 dB |

Pass/fail uses the full-precision margin and passes at zero or above. The displayed margin is rounded to two decimal places.
