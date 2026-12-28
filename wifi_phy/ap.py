"""Access point: the sending side of the link."""

from .transmitter import Transmitter

LENGTH = 4160  # default payload bits; 16 more are added


class AP:
    def __init__(self, rng):
        self.rng = rng
        self.tx = Transmitter()

    def random_bits(self, length=LENGTH):
        """Return length + 16 random bits."""
        return (self.rng.standard_normal(length + 16) >= 0).astype(int)

    def send(self, bits):
        """Return the transmitted samples for bits."""
        return self.tx.transmit(bits)
