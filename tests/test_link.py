"""Checks for the signal levels: transmitter power, channel SINR and AGC."""

import numpy as np

from wifi_phy import AP, STA, Channel
from wifi_phy.params import ACTIVE_BINS, DATA_BINS, N_FFT, N_SD, N_STS, PILOT, PILOT_BINS
from wifi_phy.receiver import AGC_TARGET_RMS, Receiver


def power_db(x):
    return 10 * np.log10(np.mean(np.abs(x) ** 2))


def test_transmitter_power_is_0_db():
    ap = AP(np.random.default_rng(0))
    packet = ap.send(ap.random_bits())
    assert abs(power_db(packet)) < 0.1
    assert abs(power_db(packet[:N_STS])) < 0.1


def test_channel_sets_sinr_by_scaling_the_signal():
    for sinr_db in (20, 10, 0, -3):
        rng = np.random.default_rng(1)
        packet = AP(rng).send(AP(rng).random_bits())
        channel = Channel(rng, sinr_db)
        noise = channel.noise(200000)
        assert abs(power_db(noise) + 30) < 0.1
        assert abs(power_db(noise.real) - power_db(noise.imag)) < 0.1
        channel.noise = np.zeros  # signal alone
        signal = channel.packet_transmission(packet)[channel.packet_start : channel.packet_start + packet.size]
        assert abs(power_db(signal) - power_db(noise) - sinr_db) < 0.2


def test_agc_brings_the_sts_to_the_target():
    for sinr_db in (30, 10, -3):
        rng = np.random.default_rng(2)
        ap, channel = AP(rng), Channel(rng, sinr_db)
        rx = channel.packet_transmission(ap.send(ap.random_bits()))
        start = channel.packet_start
        out, gain = Receiver().agc(rx, start)
        rms = np.sqrt(np.mean(np.abs(out[start : start + N_STS]) ** 2))
        assert abs(rms - AGC_TARGET_RMS) < 1e-12
        assert np.allclose(out, gain * rx)


def test_bit_decision_uses_the_sign():
    values = np.resize([0.9, 0.4, 1.7, -0.2, -1.8], N_SD)
    symbols = np.zeros((N_FFT, 1), complex)
    symbols[DATA_BINS, 0] = values
    bits = Receiver().packet_deconstructor(symbols)
    assert np.array_equal(bits, np.resize([1, 1, 1, 0, 0], N_SD))


def test_start_is_found_for_any_padding():
    rng = np.random.default_rng(4)
    ap = AP(rng)
    for n_idle in (0, 1, 15, 16, 37, 100, 333, 1000):
        for fxp in (False, True):
            channel = Channel(rng, sinr_db=30, n_idle=n_idle)
            bits = ap.random_bits()
            samples = channel.packet_transmission(ap.send(bits))
            result = STA(fxp).receive(samples, bits.size // N_SD, channel.packet_start)
            assert abs(result.detected - n_idle) <= 16
            assert result.edge == n_idle


def test_frequency_offset_estimate_is_exact_without_noise():
    rng = np.random.default_rng(5)
    packet = AP(rng).send(np.zeros(N_SD, int))
    for cfo in (0, 0.00017, -0.001, 0.005, -0.007):
        n = np.arange(packet.size)
        rx = packet * np.exp(-2j * np.pi * cfo * n)
        assert abs(Receiver().freq_offset_est(rx, N_STS) - cfo) < 1e-12


def test_pilots_undo_any_rotation():
    rng = np.random.default_rng(6)
    angles = np.radians([0, 48, 90, 135, 179, -179, -100])
    sent = np.zeros((N_FFT, angles.size), complex)
    sent[ACTIVE_BINS] = rng.choice([-1, 1], (ACTIVE_BINS.size, angles.size))
    sent[PILOT_BINS] = PILOT
    out, phase = Receiver().pilot_phase_comp(sent * np.exp(1j * angles))
    assert np.allclose(phase, angles)
    assert np.allclose(out, sent)


def test_long_packets_decode_without_errors():
    """Without pilot tracking, the leftover offset ruins many of these packets."""
    rng = np.random.default_rng(7)
    ap = AP(rng)
    errors = {True: 0, False: 0}
    for _ in range(30):
        channel = Channel(rng, sinr_db=20, phase=rng.uniform(0, 2 * np.pi))
        bits = ap.random_bits()
        samples = channel.packet_transmission(ap.send(bits))
        for tracking in errors:
            rx = Receiver(pilot_tracking=tracking)
            result = rx.receive(samples, bits.size // N_SD, channel.packet_start)
            errors[tracking] += np.count_nonzero(result.bits != bits)
    assert errors[True] == 0
    assert errors[False] > 1000


def test_channel_estimate_averages_both_lts_symbols():
    """The noise power in H is half of what one LTS symbol gives."""
    rng = np.random.default_rng(8)
    packet = AP(rng).send(np.zeros(N_SD, int))
    rx = Receiver()
    clean = rx.channel_estimation(packet, N_STS)[ACTIVE_BINS]
    assert np.allclose(clean, clean[0])  # flat without a channel
    power = 0.1
    error = []
    for _ in range(500):
        noise = rng.standard_normal(packet.size) + 1j * rng.standard_normal(packet.size)
        h = rx.channel_estimation(packet + noise * np.sqrt(power / 2), N_STS)[ACTIVE_BINS]
        error.append(np.mean(np.abs(h - clean) ** 2))
    one_symbol = N_FFT * power  # the FFT adds the noise of 64 samples; the LTS is +-1
    assert abs(np.mean(error) / one_symbol - 0.5) < 0.02


def test_any_80211_frequency_offset_works():
    """802.11a allows 20 ppm per radio: 232 kHz between two radios at 5.8 GHz."""
    rng = np.random.default_rng(9)
    ap = AP(rng)
    for khz in (-400, -232, -100, 0, 100, 232, 400):
        for fxp in (False, True):
            cfo = khz / 20e3  # cycles/sample at 20 MHz
            channel = Channel(rng, sinr_db=15, cfo=cfo, phase=rng.uniform(0, 2 * np.pi))
            bits = ap.random_bits()
            samples = channel.packet_transmission(ap.send(bits))
            result = STA(fxp).receive(samples, bits.size // N_SD, channel.packet_start)
            if fxp:  # one sum of 16, and CORDIC stops at 99 degrees = 344 kHz
                assert abs(result.rough_f * 20e3 - np.clip(khz, -344, 344)) < 60
            else:
                assert abs(result.rough_f - cfo) < 25 / 20e3
            assert abs(result.delta_f - cfo) < 3 / 20e3
            assert result.edge == channel.packet_start
            assert np.array_equal(result.bits, bits)
