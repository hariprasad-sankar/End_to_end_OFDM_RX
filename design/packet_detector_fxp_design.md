# Fixed-point packet detector: design document

**Status:** implemented as bit-accurate Python models in `wifi_phy/packet_detection_fxp.py` and `wifi_phy/cordic.py`, with checks in `tests/`.
**Reference:** `packet_detection()` in `wifi_phy/packet_detection.py` (floating point).

**Contents**

- [1. Summary](#sec-1)
- [2. Block diagrams](#sec-2)
  - [Receiver overview](#sec-3)
  - [What each step does](#sec-4)
  - [Floating point (reference)](#sec-5)
  - [Fixed point (this design)](#sec-6)
- [3. How it works](#sec-7)
- [4. Number formats](#sec-8)
- [5. Why these choices](#sec-9)
- [6. Rough frequency offset](#sec-10)
- [7. Simulation setup](#sec-11)
- [8. Results](#sec-12)
  - [Detection rate against SINR](#sec-13)
  - [Effect of padding](#sec-14)
  - [Where to round](#sec-15)
  - [Effect of the input level](#sec-16)
  - [Choice of threshold](#sec-17)
  - [Full receiver](#sec-18)
  - [Start and frequency offset](#sec-19)
  - [Other checks](#sec-20)
  - [Limits of this analysis](#sec-21)
- [9. Open items](#sec-22)

<a id="sec-1"></a>

## 1. Summary

- The detector uses signed 2's complement, with a 5-bit input (Q1.4 for I and Q each). It needs no square root and no divider.
- **It detects 99.1% of packets at 10 dB SINR and 95.7% at 9 dB.** Floating point gets 99.7% and 97.8%, and a 4-bit input 94.6% and 88.0%.
- It needs about 0.3 dB more SINR than floating point for the same detection rate. A 4-bit input needs about 1.0 dB more.
- The threshold is 0.707, the square root of 1/2, so the test needs only a 1-bit shift and a comparison. It finds as many packets as the earlier 0.75 with about 1.2 dB less SINR, and gave no false alarms in 24 million noise samples.
- Products are added at full precision and rounded once, after the 16-sample sum. Rounding each product first makes the result depend on the frequency offset.
- The number of idle samples before the packet makes little difference, from 0 to 1000 samples.
- **The full receiver loses 0.9% of packets at 10 dB SINR and 8.6% at 9 dB.** It works at any frequency offset that 802.11a allows.
- The rough frequency offset is in fixed point too. It reuses the detector's `r` and finds its angle with a 7-step CORDIC, without changing the packet loss.

<a id="sec-2"></a>

## 2. Block diagrams

<a id="sec-3"></a>

### Receiver overview

[Figure 1](#fig-1) shows the whole receiver. This document designs the packet detection block and the rough frequency offset that uses its output. The STS is 10 repeats of 16 samples and has no cyclic prefix (CP). The 160 samples of the LTS include its 32-sample CP, and the 80 samples of each data symbol include its 16-sample CP.

<a id="fig-1"></a>
![Receiver block diagram](diagrams/receiver_block_diagram.png)

**Figure 1.** Receiver block diagram

<a id="sec-4"></a>

### What each step does

Packet detection and the rough frequency offset are in fixed point. Every other step, including the correction itself, is still floating point.

1. **AGC:** measures the average STS power and scales the samples to rms 0.25.
2. **Packet detection (STS):** finds the rough start, by comparing each sample with the one 16 samples earlier.
3. **Rough frequency offset (STS):** measures how much the phase turns from one 16-sample STS copy to the next, as the angle of the detector's `r`. Every sample, in the LTS and the data, is then turned back by that amount.
4. **Fine sync (LTS):** tries shifts of up to 20 samples around the rough start, and correlates the received LTS with a clean local copy. The largest peak is the start.
5. **Back off:** start 3 samples earlier than that. Starting late causes errors, while the cyclic prefix absorbs a small early start.
6. **Fine frequency offset (LTS):** measures how much the phase turns between the two LTS symbols, which are 64 samples apart, and corrects what the rough step left, in the LTS and the data.
7. **Channel estimate (LTS):** averages the two LTS symbols, takes the FFT, and divides by the known LTS. This gives one value of H per subcarrier.
8. **Equalize (data symbols):** removes the 16-sample cyclic prefix, takes the FFT, and divides by H.
9. **Pilot tracking:** measures the rotation left in each symbol from its 4 pilots, and turns the symbol back.
10. **Decide the bits:** keeps the 48 data subcarriers, and decides 1 if the real part is above 0.

<a id="sec-5"></a>

### Floating point (reference)

[Figure 2](#fig-2) shows the floating-point detector.

<a id="fig-2"></a>
![Floating-point packet detector](diagrams/packet_detector_float.png)

**Figure 2.** Floating-point packet detector

<a id="sec-6"></a>

### Fixed point (this design)

[Figure 3](#fig-3) shows the same detector in fixed point, with the format of each signal.

<a id="fig-3"></a>
![Fixed-point packet detector](diagrams/packet_detector_fxp.png)

**Figure 3.** Fixed-point packet detector

Compared with [Figure 2](#fig-2), it rounds and clips the input, rounds after the sums, and replaces the magnitude and divide blocks with squares and a comparison.

<a id="sec-7"></a>

## 3. How it works

The short training sequence (STS) at the start of a packet repeats every 16 samples. The detector compares each sample with the one 16 samples earlier:

- `p[n] = x[n] · conj(x[n-16])`, and `r[n]` is the sum of 16 values of `p`
- `q[n] = I² + Q²`, and `e[n]` is the sum of 16 values of `q`

During the STS, `|r|` is about equal to `e`. In noise, it is much smaller. A packet is declared when `|r| / e > 0.707` for 32 samples in a row.

Editable diagram sources, in `diagrams/`: `receiver_block_diagram.excalidraw`, `packet_detector_float.excalidraw` and `packet_detector_fxp.excalidraw`.

<a id="sec-8"></a>

## 4. Number formats

Qm.n has m integer bits **including the sign bit** and n fraction bits. [Table 1](#tab-1) lists the format of every signal.

<a id="tab-1"></a>
**Table 1.** Number formats

| Signal | Format | Bits | Step | Largest possible value | Rounded? |
|---|---|---|---|---|---|
| x (I and Q each) | Q1.4 | 5 | 0.0625 | 0.9375 | yes, and clipped |
| p (I and Q each) | Q2.8 | 10 | 0.0039 | 1.76 | no, exact |
| q | Q2.8 | 10 | 0.0039 | 1.76 | no, exact |
| sums of p and q | Q6.8 | 14 | 0.0039 | 28.125 | no, exact |
| r (I and Q each), e | Q6.6 | 12 | 0.0156 | 28.125 | yes, by 2 bits |
| \|r\|², e² | Q11.6 | 17 | 0.0156 | 791.02 | yes, by 6 bits |
| 2·\|r\|² | Q12.6 | 18 | 0.0313 | 1582.03 | no, exact |
| run counter | unsigned | 6 | 1 | 32 | – |

<a id="sec-9"></a>

## 5. Why these choices

**x: Q1.4, clipped to ±0.9375.** The AGC keeps the signal within ±1. Clipping at −0.9375 instead of −1 keeps the range symmetric, so `p` and `q` stay below 2. The fifth bit is what closes most of the gap to floating point ([Figure 4](#fig-4)).

**p and q: Q2.8.** Multiplying two numbers with 4 fraction bits gives 8 fraction bits, so this is exact. The largest value is 0.9375² + 0.9375² = 1.76.

**Sums: Q6.8.** Adding 16 values needs log2(16) = 4 more integer bits. The largest value is 16 × 1.76 = 28.125.

**r and e: Q6.6.** The sums are rounded once, by 2 bits, so the squaring stays small. [Figure 6](#fig-6) shows why this is done after the sum. All rounding is to nearest, with halves going up: add half a step, then shift.

**|r|² and e²: Q11.6.** The largest value is 28.125² = 791.02, which fits below 1024.

**Threshold: 0.707.** This is the square root of 1/2. Squaring both sides of `|r| / e > 0.707` gives `|r|² > e² / 2`, so the integer test is `2 · |r|² > e²`. Multiplying by 2 is a 1-bit shift, so no multiplier is needed. [Figure 8](#fig-8) shows what this threshold gains.

**Counter: 6 bits.** It adds 1 on a pass, returns to 0 on a fail, and declares a packet at 32. The reported index is the first of the 32 samples.

<a id="sec-10"></a>

## 6. Rough frequency offset

The rough frequency offset is also in fixed point, and it adds no multipliers. The detector's `r` already holds what is needed: every product `x[n] · conj(x[n-16])` turns by the same angle, which is 16 times the frequency offset per sample.

1. Wait 32 samples after the detector declares a packet, so every sample in the sum is inside the STS.
2. Take `r` from the detector, in Q6.6.
3. Find its angle with CORDIC: turn the point (x, y) towards the x-axis in 7 steps, and add up the turns in z. Step i turns by atan(2^-i), which needs only shifts and additions. The sign of y sets the direction.
4. Divide the angle by 16 to get the phase turn per sample. This is a 4-bit shift.

<a id="tab-2"></a>
**Table 2.** Number formats in the CORDIC

| Signal | Format | Bits | Largest possible value | Reason |
|---|---|---|---|---|
| r (I and Q each), y | Q6.6 | 12 | 28.125 | y only shrinks |
| x | Q7.6 | 13 | 46.3 | x grows by 1.65 |
| z (degrees) | Q8.6 | 14 | 99.0 | the sum of all 7 turns |
| direction | – | 1 | – | the sign of y |

- **Range:** CORDIC reaches ±99 degrees, which is ±344 kHz. 802.11a allows up to 232 kHz, or 67 degrees, which leaves room for noise.
- **Accuracy:** at 9 dB SINR, the error is typically 19 kHz, and the worst seen in about 10,000 packets was 76 kHz. An exact angle gives the same 19 kHz, so noise causes nearly all of it. More than 7 steps does not help.
- **Effect on the receiver:** none. The fine offset measures whatever the rough one leaves, up to 156 kHz, so the total is the same. In 11,200 packets at each of 8, 9 and 10 dB, the packet loss equals that of a floating-point estimate from 5 STS copies.

<a id="sec-11"></a>

## 7. Simulation setup

An AP sends a packet through a channel to a STA. [Table 3](#tab-3) lists the levels.

<a id="tab-3"></a>
**Table 3.** Signal levels and settings

| Item | Setting |
|---|---|
| Transmitted signal | 0 dB average power |
| Noise | fixed at −30 dB, half on I and half on Q |
| Scale factor on the signal | sets the SINR: SINR = scale + 30 dB |
| Interference | none yet, so SINR equals SNR |
| Frequency offset | 0.00017 cycles per sample, unless stated otherwise |
| AGC | one gain that brings the average STS power to rms 0.25 |
| Detected | the reported start is within 16 samples of the true start |

- The SINR is per received time sample. Each subcarrier sees 0.9 dB more, because only 52 of the 64 bins carry signal.
- In dBm at the antenna, assuming 20 MHz and a 10 dB noise figure: thermal noise is −101 dBm, and the receiver adds 10 dB, which gives −91 dBm. A 10 dB SINR is then a −81 dBm signal.
- The AGC is ideal: it is told where the STS is, and its gain applies from the first sample. The power it measures includes the noise.

<a id="sec-12"></a>

## 8. Results

<a id="sec-13"></a>

### Detection rate against SINR

[Figure 4](#fig-4) compares the detectors on the same received samples, with 3000 packets per point.

<a id="fig-4"></a>
![Detection rate against SINR](../results/plots/detector_sweep.png)

**Figure 4.** Packets detected against SINR

At 1 dB and below, almost no packet is found. That limit comes mainly from the threshold, since floating point has it too.

<a id="sec-14"></a>

### Effect of padding

[Figure 5](#fig-5) varies the number of idle samples before the packet, at 12 dB SINR with 1500 packets per point.

<a id="fig-5"></a>
![Effect of padding](../results/plots/padding_sweep_12dB.png)

**Figure 5.** Start estimate against the number of idle samples, at 12 dB SINR

Starting slightly early is expected, because the test passes just before the window is completely inside the STS. Fine sync corrects it later.

<a id="sec-15"></a>

### Where to round

The sums need to lose 2 fraction bits. [Figure 6](#fig-6) compares doing this on each product with doing it once after the sum, with 2000 packets per angle. The angle is that of `r`, which the frequency offset sets.

<a id="fig-6"></a>
![Where to round](../results/plots/design_rounding.png)

**Figure 6.** Packets detected against the angle of `r`, by rounding method

- **Rounding or truncating each product** adds a small error in the same direction 16 times. Depending on the angle, this makes `|r|` too big or too small.
- **Rounding after the sum** makes only one small error, so the angle does not matter.
- **In noise alone,** 13.9 samples in 10,000 pass the test with rounding after the sum, against 15.6 for float, 21 for rounding each product and 103 for truncating each product.

<a id="sec-16"></a>

### Effect of the input level

[Figure 7](#fig-7) varies the rms of `x`, to show what happens if the AGC sets the wrong level. It uses 2000 packets per point.

<a id="fig-7"></a>
![Effect of the input level](../results/plots/design_level.png)

**Figure 7.** Packets detected against the input level, at 12 dB SINR

A level that is too low costs much more than one that is too high. Below about 0.1, `|r|²` and `e²` are so small that rounding them to 6 fraction bits leaves almost nothing to compare.

<a id="sec-17"></a>

### Choice of threshold

[Figure 8](#fig-8) compares a threshold of 0.75, used in earlier versions, with 0.707. It uses 3000 packets per point.

<a id="fig-8"></a>
![Choice of threshold](../results/plots/design_threshold.png)

**Figure 8.** Packets detected with thresholds of 0.75 and 0.707

- **Cost:** in noise alone, the 5-bit test passes for 14 samples in 10,000, against 8 with 0.75.
- **False alarms:** none in 24 million noise samples or 18 million samples of WiFi data symbols, with either threshold. The longest run of passes was 16 with 0.707 and 15 with 0.75, and a packet needs 32.
- **Sensitivity:** 802.11a allows at most 10% packet loss at −82 dBm at its lowest rate. With a 10 dB noise figure, the detector now misses about 4% there, against 16% with 0.75.

<a id="sec-18"></a>

### Full receiver

[Figure 9](#fig-9) shows the whole receiver, with 1000 packets of 4176 bits per point. A packet is lost if it is missed or if any bit is wrong.

<a id="fig-9"></a>
![Full receiver](../results/plots/sinr_sweep.png)

**Figure 9.** Detection, bit error rate and packet loss of the full receiver

Apart from the rough frequency offset, everything after detection is the same floating-point code for both, so their bit error rates are close. At 10 dB, this design loses 0.9% of packets, and nearly all of those are missed detections.

[Figure 10](#fig-10) shows what each of the four receiver fixes contributes, with 2000 packets per point and the fixed-point detector.

<a id="fig-10"></a>
![Receiver fixes](../results/plots/tracking_sweep.png)

**Figure 10.** Bit errors after each receiver fix

- **Cause of the earlier errors:** the frequency estimate is right on average but slightly off in each packet. The estimate uses 64 samples and is applied over about 7000, so at 20 dB the points had typically turned by about 105° at the end of the packet. BPSK fails beyond 90°.
- **Better estimate:** `angle(Σ x[n]·conj(x[n+64]))` replaces the average of `imag(x[n]/x[n+64])`. Weak samples get little weight, and large offsets are read correctly.
- **Pilot tracking:** in each symbol, the angle of the sum of the 4 pilots gives the rotation, and the whole symbol is turned back by it. The error no longer builds up.
- **Channel estimate:** the two LTS symbols are the same but their noise is not, so averaging them halves the noise power in H. They are averaged before the FFT, so one FFT is still enough. At 9 dB, this cuts the bit error rate from 1.1e-4 to 0.5e-4.
- **Fine sync:** with the exact start, no FFT block takes in samples of a neighboring symbol. At 9 dB, this cuts the bit error rate from 0.5e-4 to 0.12e-4.
- **Remaining gap to theory:** about 0.5 dB, mainly from the noise still in H.

<a id="sec-19"></a>

### Start and frequency offset

[Figure 11](#fig-11) compares the fine sync used before with the present one, at 9 dB SINR with 1000 packets per offset.

<a id="fig-11"></a>
![Start and frequency offset](../results/plots/sync_sweep.png)

**Figure 11.** Where the start lands, and packets with wrong bits against the frequency offset

- **Before:** fine sync compared LTS 1 with LTS 2. The cyclic prefix makes every slightly early shift match as well as the right one, so noise picked the answer.
- **Now:** the received LTS is compared with a clean copy, which matches at one position only. The copy has no frequency offset, so the received signal has to be corrected first, using the STS.
- **Why the rough start is enough for this correction:** the STS repeats every 16 samples, so the phase turns by the same amount per copy anywhere inside it.
- **Range:** the LTS alone can measure up to 156 kHz, because its symbols are 64 samples apart. The STS copies are 16 apart, which raises this to 625 kHz. 802.11a allows up to 232 kHz between two radios (20 ppm each at 5.8 GHz).
- **Timing in hardware:** the detector decides about 60 samples into the STS, and `r` is taken 32 samples later. That leaves room before the STS ends, even when the detection is up to 16 samples late.

<a id="sec-20"></a>

### Other checks

- **False alarms:** none in 1 million noise-only samples at each of four input levels (rms 0.5, 0.25, 0.125 and 0.05).
- **Overflow:** none. With every sample at the clip limit, `|r|²` and `e²` reach exactly the largest value in [Table 1](#tab-1).
- **Hardware match:** a separate sample-by-sample version, with running sums and a counter, gives the same result on all 300 test packets, with both 4-bit and 5-bit inputs.

<a id="sec-21"></a>

### Limits of this analysis

- The AGC is ideal, and there is no multipath or interference.
- Except in [Figure 6](#fig-6) and [Figure 11](#fig-11), the frequency offset is fixed.
- [Figure 4](#fig-4) and [Figure 9](#fig-9) use one fixed channel phase, and the other figures use a random phase for each packet. At 12 dB both give nearly the same detection rates.
- The false alarm tests use random noise and WiFi data symbols, not other kinds of interference. A steady tone looks periodic, so it could trigger the detector at any threshold.

<a id="sec-22"></a>

## 9. Open items

1. **Multipath:** add echoes to the channel. The largest correlation peak may then be a later path, and echoes use up part of the cyclic prefix.
2. **Interference:** test false alarms and detection with interference, such as steady tones and Bluetooth.
3. **AGC:** model a real one, which has to settle during the STS while the detector is running.
4. **Verilog:** whether to write RTL is still to be decided.
