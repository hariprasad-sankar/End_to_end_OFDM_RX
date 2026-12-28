"""Channel between the AP and the STA."""

import numpy as np

N_IDLE = 100  # default idle samples before the packet, and always after it
NOISE_DB = -30  # noise power relative to the 0 dB transmitted signal


class Channel:
    """Adds idle samples, a scale factor, phase and frequency offsets, and noise.

    The noise power is fixed at NOISE_DB. The scale factor on the signal sets the SINR:

        SINR (dB) = scale_db - NOISE_DB

    The SINR is per received time sample, over the full 20 MHz. There is no interference
    yet, so it equals the SNR.
    """

    def __init__(self, rng, sinr_db=30, phase=-3 * np.pi / 4, cfo=0.00017, n_idle=N_IDLE):
        self.rng = rng
        self.sinr_db = sinr_db
        self.phase = phase  # radians
        self.n_idle = n_idle  # idle samples before the packet
        self.cfo = cfo  # cycles/sample; the receiver corrects by +cfo

    @property
    def scale_db(self):
        return self.sinr_db + NOISE_DB

    @property
    def scale(self):
        """Amplitude scale factor on the transmitted signal."""
        return 10 ** (self.scale_db / 20)

    @property
    def packet_start(self):
        """True start of the packet. Used by the ideal AGC, and to report how close the
        receiver's own estimate got."""
        return self.n_idle

    def packet_transmission(self, packet):
        """Return the received samples for a transmitted packet of 0 dB power."""
        x = np.concatenate([np.zeros(self.n_idle), packet, np.zeros(N_IDLE)])
        n = np.arange(1, x.size + 1)
        x = self.scale * x * np.exp(1j * self.phase)
        x = x * np.exp(-1j * 2 * np.pi * self.cfo * n)
        return x + self.noise(x.size)

    def noise(self, size):
        """Complex noise of power NOISE_DB, half on I and half on Q."""
        std = np.sqrt(10 ** (NOISE_DB / 10) / 2)
        return std * (self.rng.standard_normal(size) + 1j * self.rng.standard_normal(size))
