"""Transmitter: bits to baseband samples."""

import numpy as np

from .params import (
    DATA_BINS, L_SEQ, N_CP, N_FFT, N_LTS_GUARD, N_SD, PILOT, PILOT_BINS, S_SEQ, TX_SCALE,
    to_fft_order,
)  # fmt: skip


class Transmitter:
    def transmit(self, bits):
        """Return the packet (complex samples) that carries bits."""
        return self.packet_construction(bits)

    def packet_construction(self, bits):
        """Preamble followed by the data symbols, at an average power of 0 dB."""
        symbols = self.subcarrier_mapping(self.bpsk_mod(bits))
        return TX_SCALE * np.concatenate([self.preamble(), self.ofdm_mod(symbols)])

    def preamble(self):
        """160 STS samples followed by 160 LTS samples (32-sample CP + 2 symbols)."""
        sts = np.fft.ifft(to_fft_order(S_SEQ))
        lts = np.fft.ifft(to_fft_order(L_SEQ))
        return np.concatenate([sts, sts, sts[:32], lts[-N_LTS_GUARD:], lts, lts])

    def bpsk_mod(self, bits):
        """Map bits 0, 1 to -1, +1."""
        return 2 * bits - 1

    def subcarrier_mapping(self, points):
        """Put the points on the data subcarriers, one OFDM symbol per column, and
        PILOT on the pilots."""
        if points.size % N_SD:
            raise ValueError(f"the number of bits must be a multiple of {N_SD}")
        # MATLAB reshapes column-first, hence order="F".
        data = points.reshape(N_SD, -1, order="F")
        symbols = np.zeros((N_FFT, data.shape[1]), dtype=complex)
        symbols[PILOT_BINS] = PILOT
        symbols[DATA_BINS] = data
        return symbols

    def ofdm_mod(self, symbols):
        """IFFT each column, add the cyclic prefix, and make one serial stream."""
        time = np.fft.ifft(symbols, axis=0)
        return np.vstack([time[-N_CP:], time]).ravel(order="F")
