"""Station: the receiving side of the link."""

from .receiver import Receiver


class STA:
    def __init__(self, fxp=False):
        """fxp selects the fixed-point packet detector."""
        self.rx = Receiver(fxp=fxp)

    def receive(self, samples, n_sym, sts_start):
        """Decode n_sym OFDM symbols from the received samples into an RxResult.
        sts_start is the true start of the STS, used only by the AGC."""
        return self.rx.receive(samples, n_sym, sts_start)
