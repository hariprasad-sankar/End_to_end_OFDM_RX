"""Receiver: baseband samples to bits."""

from dataclasses import dataclass

import numpy as np

from .cordic import FRAC as ANGLE_FRAC
from .cordic import compute_angle_fxp
from .packet_detection import packet_detection
from .packet_detection_fxp import R_FRAC, packet_detection_fxp, window_sums
from .params import (
    ACTIVE_BINS, DATA_BINS, L_SEQ, N_CP, N_FFT, N_LTS, N_LTS_GUARD, N_STS, N_SYM, PILOT,
    PILOT_BINS, TX_SCALE, to_fft_order,
)  # fmt: skip

# Rms level the AGC sets, with the fixed-point full scale = 1.
AGC_TARGET_RMS = 0.25

# Rough frequency estimate: STS copies used, and where they start after the detected
# index. The detector fires on the last of 32 windows of 16 products, each of which
# reaches 16 samples back, so it needs 63 samples from the detected index.
STS_LEN = 16
STS_COPIES = 5
STS_WAIT = 63

# Fine timing: shifts tried around the detected start, in samples.
SYNC_SEARCH = 20
# Early timing is absorbed by the cyclic prefix and the channel estimate, but late
# timing causes errors. So start this many samples before the start that sync finds.
SYNC_BACKOFF = 3

# One LTS symbol in time, scaled to unit energy: the local copy for fine timing
_LTS = np.fft.ifft(to_fft_order(L_SEQ))
LTS_COPY = _LTS / np.sqrt(np.sum(np.abs(_LTS) ** 2))


@dataclass
class RxResult:
    bits: np.ndarray
    symbols: np.ndarray  # equalized, one OFDM symbol per column
    detected: int  # coarse packet start, from detection
    edge: int  # fine packet start, from sync
    start: int  # the one used: edge - SYNC_BACKOFF
    sync_shifts: np.ndarray
    sync_metric: np.ndarray
    rough_f: float  # frequency offset from the STS, cycles/sample
    delta_f: float  # total frequency offset: from the STS plus what the LTS adds
    h: np.ndarray  # channel estimate per FFT bin, after the AGC
    phase: np.ndarray  # rotation the pilots show in each symbol, radians
    agc_gain: float


class Receiver:
    def __init__(self, fxp=False, pilot_tracking=True):
        self.fxp = fxp  # use the fixed-point packet detector
        self.pilot_tracking = pilot_tracking

    def receive(self, rx, n_sym, sts_start):
        """Decode an impaired packet of n_sym OFDM symbols into an RxResult. sts_start
        is the true start of the STS, used only by the AGC."""
        rx, agc_gain = self.agc(rx, sts_start)
        detected = self.packet_detection(rx)
        if detected is None:
            raise RuntimeError("no packet detected")
        rough_f = self.rough_freq_est(rx, detected)
        rx = self.freq_offset_comp(rx, rough_f)
        edge, shifts, sync_metric = self.packet_sync(rx, detected)
        start = edge - SYNC_BACKOFF
        ltf_start = start + N_STS

        fine_f = self.freq_offset_est(rx, ltf_start)
        rx = self.freq_offset_comp(rx, fine_f)
        h = self.channel_estimation(rx, ltf_start)

        data_start = ltf_start + N_LTS
        payload = rx[data_start : data_start + n_sym * N_SYM]
        if payload.size < n_sym * N_SYM:
            raise RuntimeError("packet runs past the end of the received samples")
        # Unlike main.m, decode the equalized symbols, not the unequalized ones.
        symbols = self.amp_phase_comp(self.ofdm_demod(payload), h)
        phase = np.zeros(n_sym)
        if self.pilot_tracking:
            symbols, phase = self.pilot_phase_comp(symbols)
        return RxResult(
            bits=self.packet_deconstructor(symbols),
            symbols=symbols,
            detected=detected,
            edge=edge,
            start=start,
            sync_shifts=shifts,
            sync_metric=sync_metric,
            rough_f=rough_f,
            delta_f=rough_f + fine_f,
            h=h,
            phase=phase,
            agc_gain=agc_gain,
        )

    def receive_ideal(self, packet):
        """Decode a packet that did not go through a channel. Return (bits, symbols)."""
        symbols = self.ofdm_demod(packet[N_STS + N_LTS :] / TX_SCALE)
        return self.packet_deconstructor(symbols), symbols

    def agc(self, rx, sts_start):
        """Scale all of rx by one gain that brings the average power of the STS to the
        target. Return (scaled rx, gain).

        The measured power includes noise. This AGC is ideal: it is told where the STS
        is, and the gain applies from the first sample. A real one would have to find
        the level while the detector is already running.
        """
        power = np.mean(np.abs(rx[sts_start : sts_start + N_STS]) ** 2)
        gain = AGC_TARGET_RMS / np.sqrt(power) if power > 0 else 1.0
        return gain * rx, gain

    def packet_detection(self, rx):
        """Return the coarse packet start, or None."""
        if self.fxp:
            return packet_detection_fxp(rx)[0]
        return packet_detection(rx)[0]

    def rough_freq_est(self, rx, detected):
        """Estimate the frequency offset (cycles/sample) from STS_COPIES copies of the
        STS, after the detector has fired.

        The copies are 16 samples apart, so every term of sum x[n] x*[n+16] has the angle
        2 pi 16 delta_f. This holds anywhere in the STS, so the detected start does not
        have to be exact. Works up to +-1/32 cycles/sample.
        """
        if self.fxp:
            return self.rough_freq_est_fxp(rx, detected)
        first = detected + STS_WAIT
        sts = rx[first : first + STS_COPIES * STS_LEN]
        r = np.sum(sts[:-STS_LEN] * sts[STS_LEN:].conj())
        return np.angle(r) / (2 * np.pi * STS_LEN)

    def rough_freq_est_fxp(self, rx, detected):
        """The fixed-point version. It adds no multipliers: it takes the detector's own r,
        32 samples after the detector fires, and gets its angle with CORDIC.

        That r is one sum of 16 products, so it is noisier than the 5 copies above, but
        well within what fine sync and the fine estimate can handle. CORDIC reaches +-99
        degrees, which is +-340 kHz. The detector conjugates the older sample, so the
        sign is opposite.
        """
        r_re, r_im, _ = window_sums(rx)
        n = detected + STS_WAIT
        if n >= r_re.size:
            raise RuntimeError("packet runs past the end of the received samples")
        angle = compute_angle_fxp(complex(r_re[n], r_im[n]) / 2**R_FRAC)
        return -angle / 2**ANGLE_FRAC / 360 / STS_LEN

    def packet_sync(self, rx, coarse_start):
        """Refine the detected start. Return (edge, shifts, metric).

        For each shift s in -SYNC_SEARCH..SYNC_SEARCH, the first LTS symbol should begin
        at ref = coarse_start + s + STS + guard. Correlate the 64 samples from there, and
        the 64 after them, with the known LTS. The metric is the sum of the two
        magnitudes, and the largest one gives the start.

        The LTS does not repeat within a symbol, so there is one sharp peak. The local
        copy has no frequency offset, so the received one must be corrected first: an
        offset of 1/64 cycles/sample would cancel the peak completely.
        """
        shifts = np.arange(-SYNC_SEARCH, SYNC_SEARCH + 1)
        metric = np.zeros(shifts.size)
        for i, s in enumerate(shifts):
            ref = coarse_start + s + N_STS + N_LTS_GUARD
            if ref < 0 or ref + 2 * N_FFT > rx.size:
                continue
            both = rx[ref : ref + 2 * N_FFT].reshape(2, N_FFT)
            metric[i] = np.sum(np.abs(both @ LTS_COPY.conj()))
        return coarse_start + int(shifts[metric.argmax()]), shifts, metric

    def freq_offset_est(self, rx, ltf_start):
        """Estimate what is left of the frequency offset from the two LTS symbols.

        The second symbol repeats the first 64 samples later, so every term of
        sum x[n] x*[n+64] has the angle 2 pi 64 delta_f. Summing first gives weak, noisy
        samples little weight. MATLAB averages imag(x[n] / x[n+64]) instead, where one
        small x[n+64] can spoil the result. Works up to +-1/128 cycles/sample.
        """
        lts = rx[ltf_start + N_LTS_GUARD : ltf_start + N_LTS]
        r = np.sum(lts[:N_FFT] * lts[N_FFT:].conj())
        return np.angle(r) / (2 * np.pi * N_FFT)

    def freq_offset_comp(self, rx, delta_f):
        """Remove the frequency offset. main.m multiplies by exp(-1j...), which
        doubles the offset instead of cancelling it."""
        n = np.arange(1, rx.size + 1)
        return rx * np.exp(1j * 2 * np.pi * delta_f * n)

    def channel_estimation(self, rx, ltf_start):
        """Estimate the channel on each subcarrier from both LTS symbols.

        The symbols are the same but their noise is not, so averaging them halves the
        noise power in the estimate. Averaging before the FFT needs only one FFT.
        """
        lts = rx[ltf_start + N_LTS_GUARD : ltf_start + N_LTS]
        y = np.fft.fft((lts[:N_FFT] + lts[N_FFT:]) / 2)
        x = to_fft_order(L_SEQ)
        h = np.zeros(N_FFT, dtype=complex)
        h[ACTIVE_BINS] = y[ACTIVE_BINS] / x[ACTIVE_BINS]
        return h

    def ofdm_demod(self, payload):
        """Split the payload into symbols, remove the cyclic prefix, and take the FFT."""
        symbols = payload.reshape(N_SYM, -1, order="F")
        return np.fft.fft(symbols[N_CP:], axis=0)

    def amp_phase_comp(self, symbols, h):
        """Divide each subcarrier (row) by its channel estimate; nulls stay 0."""
        out = np.zeros_like(symbols)
        out[ACTIVE_BINS] = symbols[ACTIVE_BINS] / h[ACTIVE_BINS, None]
        return out

    def pilot_phase_comp(self, symbols):
        """Undo the rotation of each OFDM symbol (column). Return (symbols, phase).

        The frequency estimate is never exact, so the points keep rotating slowly. The
        pilots are known, so z = sum p_rx p_local* over the 4 pilots has the angle of
        that rotation. The products are summed before taking the angle, since angles
        near +-180 degrees do not average correctly.
        """
        z = np.sum(symbols[PILOT_BINS] * np.conj(PILOT), axis=0)
        phase = np.angle(z)  # atan2, so the full +-180 degrees
        return symbols * np.exp(-1j * phase), phase

    def packet_deconstructor(self, symbols):
        """BPSK-demodulate the data subcarriers into a serial bit stream."""
        # The points are -1 and +1, so the boundary is 0. MATLAB instead counts only
        # values that round to exactly +1 as a 1.
        bits = (symbols[DATA_BINS].real > 0).astype(int)
        return bits.ravel(order="F")
