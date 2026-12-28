"""Floating-point packet detector. packet_detection_fxp.py is the fixed-point one."""

import numpy as np

# det_metric must stay above the threshold for DET_RUN positions.
DET_THRESHOLD = 0.5**0.5  # 0.707, so that the squared test is 2 |r|^2 > e^2
DET_RUN = 32


def packet_detection(rx):
    """Return (detected, r, e, det_metric).

    r is the 16-sample self-correlation, e the energy, and det_metric = |r| / e,
    which is close to 1 during the STS. detected is the first position where
    det_metric stays above DET_THRESHOLD for DET_RUN positions, or None. It is a
    coarse estimate, a few samples off; Receiver.packet_sync() refines it.
    """
    window = np.ones(16)
    r = np.convolve(rx[16:] * rx[:-16].conj(), window, "valid")
    e = np.convolve(np.abs(rx[16:]) ** 2, window, "valid")
    r, e = r[:-2], e[:-2]  # the MATLAB loop stops two windows early
    det_metric = np.divide(np.abs(r), e, out=np.zeros_like(e), where=e > 0)

    above = (det_metric > DET_THRESHOLD).astype(int)
    runs = np.flatnonzero(np.convolve(above, np.ones(DET_RUN, int), "valid") == DET_RUN)
    detected = int(runs[0]) if runs.size else None
    return detected, r, e, det_metric
