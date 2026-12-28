"""Signal format shared by the transmitter and the receiver."""

import numpy as np

N_FFT = 64
N_CP = 16
N_SYM = N_FFT + N_CP  # samples per OFDM symbol
N_SD = 48  # data subcarriers per OFDM symbol
N_STS = 160
N_LTS = 160
N_LTS_GUARD = 32  # guard interval at the start of the LTS

# Subcarriers in FFT order
DATA_BINS = np.r_[1:7, 8:21, 22:27, 38:43, 44:57, 58:64]
PILOT_BINS = np.array([7, 21, 43, 57])
PILOT = 1  # value sent on every pilot; 802.11 varies the sign
ACTIVE_BINS = np.r_[1:27, 38:64]  # data and pilots; the rest are nulls

# Scale that gives the transmitted packet an average power of 1 (0 dB). An IFFT output
# has power N_active / N_FFT^2.
TX_SCALE = N_FFT / np.sqrt(ACTIVE_BINS.size)

# 802.11 training sequences, subcarriers -26..26
# fmt: off
S_SEQ = np.sqrt(13 / 6) * (1 + 1j) * np.array([
    0, 0, 1, 0, 0, 0, -1, 0, 0, 0, 1, 0, 0, 0, -1, 0, 0, 0, -1, 0, 0, 0, 1, 0, 0, 0,
    0,
    0, 0, 0, -1, 0, 0, 0, -1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0,
])
L_SEQ = np.array([
    1, 1, -1, -1, 1, 1, -1, 1, -1, 1, 1, 1, 1, 1, 1, -1, -1, 1, 1, -1, 1, -1, 1, 1, 1, 1,
    0,
    1, -1, -1, 1, 1, -1, 1, -1, 1, -1, -1, -1, -1, -1, 1, 1, -1, -1, 1, -1, 1, -1, 1, 1, 1, 1,
])
# fmt: on


def to_fft_order(seq):
    """Map subcarriers -26..26 to 64 FFT bins, with DC first."""
    return np.concatenate([seq[26:], np.zeros(11), seq[:26]])
