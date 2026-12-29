# End_to_end_OFDM_RX

End-to-end 802.11-style OFDM link with channel effects: an AP transmits a packet, a
channel impairs it, and a STA receives it.

**Project page:** https://hariprasad-sankar.github.io/End_to_end_OFDM_RX/

## Run

Needs Python 3 with NumPy, plus matplotlib for `--plot`.

```
python main.py               # with channel impairments and noise
python main.py --sinr 20     # SINR in dB (default 30)
python main.py --fxp         # use the fixed-point packet detector
python main.py --no-noise    # ideal channel
python main.py --plot        # also show the figures
python -m sweeps.sinr        # detection, BER and packet errors from 20 to -3 dB
python -m pytest tests       # checks
```

## Signal levels

The transmitted packet has an average power of 0 dB and the noise is fixed at -30 dB. The
channel sets the SINR by scaling the signal: `SINR = scale + 30 dB`. The receiver's AGC
then uses the average power of the STS to bring the signal to rms 0.25.

## Results

The fixed-point packet detector uses a 5-bit input and stays within 0.3 dB of floating point.
The full receiver loses 0.9% of packets at 10 dB SINR and 8.6% at 9 dB.

![Detection, bit error rate and packet loss](results/plots/sinr_sweep.png)

All figures are in [`results/plots`](results/plots), and the
[design document](design/fixed_point_design.md) explains them.

![Receiver block diagram](design/diagrams/receiver_block_diagram.png)

## Layout

| Path | Contents |
|---|---|
| `main.py` | Connects `AP`, `Channel` and `STA`, and reports bit errors |
| **`wifi_phy/`** | **The link** |
| `wifi_phy/ap.py` | `AP`, which has a `Transmitter` as `ap.tx` |
| `wifi_phy/transmitter.py` | `Transmitter`: packet construction, preamble, BPSK, OFDM modulation |
| `wifi_phy/channel.py` | `Channel`: scale factor (sets the SINR), phase, frequency offset, fixed noise |
| `wifi_phy/sta.py` | `STA`, which has a `Receiver` as `sta.rx` |
| `wifi_phy/receiver.py` | `Receiver`: AGC, detection, rough frequency offset, fine sync, fine frequency offset, channel estimate, demodulation, pilot tracking |
| `wifi_phy/packet_detection.py` | Floating-point packet detector |
| `wifi_phy/packet_detection_fxp.py` | Fixed-point packet detector |
| `wifi_phy/cordic.py` | Angle of a complex number with CORDIC, in floating and fixed point; gives the fixed-point rough frequency offset |
| `wifi_phy/params.py` | Signal format shared by transmitter and receiver |
| `wifi_phy/plots.py` | Figures of `main.py` |
| **`sweeps/`** | **Simulations behind the results; run with `python -m sweeps.<name>`** |
| `sweeps/sinr.py` | Detection, BER and packet loss of the full receiver over SINR |
| `sweeps/detector.py` | Detection rate of the float, 4-bit and 5-bit detectors over SINR |
| `sweeps/padding.py` | Start estimate for different numbers of idle samples before the packet |
| `sweeps/design.py` | Studies behind the detector design: rounding, input level and threshold |
| `sweeps/cordic.py` | Studies behind the rough frequency offset: CORDIC steps, products added, effect on the receiver |
| `sweeps/tracking.py` | BER after each receiver fix |
| `sweeps/sync.py` | Where the packet start lands, and packet errors against the frequency offset |
| **`design/`** | **[Design document](design/fixed_point_design.md)** |
| `design/diagrams/` | Block diagrams as PNG, SVG and editable Excalidraw; `blocks/` has the inside of each receiver block |
| **`results/`** | **Output of the sweeps** |
| `results/plots/` | Figures |
| `results/data/` | The numbers behind them, as CSV |
| `index.html`, `flow.html`, `assets/` | The project page and its interactive flow diagram; the font is [Excalifont](https://plus.excalidraw.com/excalifont) (OFL) |
| `tests/` | Checks for the link and the fixed-point detector |
| `matlab/` | Original MATLAB version; run `main.m` from that folder |
