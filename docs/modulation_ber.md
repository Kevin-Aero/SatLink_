# Digital modulation and theoretical BER

The engine models equiprobable uncoded symbols, coherent maximum-likelihood
detection, and additive white Gaussian noise (AWGN). QPSK and square QAM use
Gray labels on each independent axis. The model assumes ideal synchronization
and contains no fading, coding gain or modem implementation losses.

| Scheme | Modulation order | Bits per symbol |
| --- | ---: | ---: |
| BPSK | 2 | 1 |
| QPSK | 4 | 2 |
| 16-QAM | 16 | 4 |
| 64-QAM | 64 | 6 |

For coherent BPSK and Gray-coded QPSK, BER is exactly
`Q(sqrt(2 * gamma_b))`, where `gamma_b = 10**(Eb/N0_dB / 10)`. For the
square QAM schemes, let `x = sqrt(3 * log2(M) * gamma_b / (M - 1))`.

- 16-QAM uses `(3 Q(x) + 2 Q(3x) - Q(5x)) / 4`.
- 64-QAM uses `(7 Q(x) + 6 Q(3x) - Q(5x) + Q(9x) - Q(13x)) / 12`.

Both QAM expressions are exact for binary-reflected Gray labels and ideal
hard decisions. They count bit errors across all decision boundaries on each
axis, including errors beyond adjacent constellation points. SciPy evaluates
the Gaussian tail as `ndtr(-x)` to avoid cancellation. The inverse uses
`ndtri` for BPSK and QPSK and Brent's method for QAM. Supported inverse
targets span `[1e-300, 0.5)`. Forward BER can round to 0.5 at very low
Eb/N₀ or underflow to zero at very high Eb/N₀.

For uncoded bit rate `R_b` and roll-off `alpha`, symbol rate is
`R_b / log2(M)` in baud. The estimated null-to-null RF bandwidth for
raised-cosine shaping is `symbol_rate * (1 + alpha)` Hz. Ideal spectral
efficiency is `log2(M)` bit/s/Hz. With roll-off, the estimate is
`log2(M) / (1 + alpha)` bit/s/Hz. Neither value accounts for framing,
pilots, guard bands or other overhead.

Set `LinkConfig(modulation="BPSK", target_ber=1e-5, ...)` to derive the
required Eb/N₀ once per link. The effective threshold is subtracted from
each observation's Eb/N₀ to compute the link margin. To set the threshold
manually, supply `required_eb_n0_db` and omit the BER target. A manual
threshold can be used with a modulation selection to report
`DirectionSample.theoretical_ber` alongside the margin.

The tests recover 9.587858 dB at a BPSK BER of 10⁻⁵, compare QAM with direct
Gaussian integration over all decision regions, and verify inversion down to
10⁻³⁰⁰ for each scheme.

- [Gray-coded uncoded AWGN performance reference](https://www.mathworks.com/help/comm/ref/berawgn.html)
