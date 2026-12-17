"""One transmission run, from AES-GCM payloads to verified delivery.

Everything the dashboard displays comes out of :func:`run_pipeline`. Nothing is
typed in or generated for display only:

1. Real AES-GCM packets are built with ``AESEncryptor`` (``nonce || ciphertext``,
   the same framing ``main.run_experiment`` uses).
2. ``CDMASimulator.run`` spreads, mixes, adds noise and runs all four receivers.
3. Each receiver's recovered bits are turned back into bytes and decrypted. The
   GCM tag only verifies if every bit of that packet came back correct, so
   "delivered" is a cryptographic check, not a BER threshold.
4. Fixed and Adaptive PIC-LMS are re-timed on the same received signal
   (median of several interleaved runs) and their decisions are asserted to be
   identical to the simulator's, so the timing shown belongs to the result shown.
5. Packets that fail are retransmitted (stop-and-wait ARQ) until delivered, with
   a fresh noise realisation each round. Total time to send = air time + receiver
   processing time, summed over rounds. This is the "time to send data".
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np

from secure_cdma_blockchain_network.cdma_simulator import CDMASimulationResult, CDMASimulator
from secure_cdma_blockchain_network.encryption_module import AESEncryptor, EncryptedPacket
from secure_cdma_blockchain_network.interference_estimator import InterferenceEstimator
from secure_cdma_blockchain_network.signal_processing import bits_to_bytes, bpsk_to_bits

from .codes import build_codes

NONCE_BYTES = 12

#: Receivers in the order the simulator applies them.
RECEIVERS: tuple[str, ...] = ("Matched filter", "MMSE", "Fixed PIC-LMS", "Adaptive PIC-LMS")
BEFORE = "Fixed PIC-LMS"
AFTER = "Adaptive PIC-LMS"


@dataclass
class PipelineConfig:
    num_users: int = 12
    spreading_factor: int = 32
    code_family: str = "Random bipolar"
    ebn0_db: float = 8.0
    packet_bytes: int = 32
    seed: int = 7
    chip_rate_mcps: float = 3.84   # WCDMA chip rate, used only for air time
    max_rounds: int = 20


# ------------------------------------------------------------------ helpers --


def noise_power_for_ebn0(ebn0_db: float) -> float:
    """Per-chip noise variance for a given Eb/N0.

    Codes are normalised so each bit carries energy Eb = sum(code^2) = 1. With
    real AWGN of variance sigma^2 per chip, N0/2 = sigma^2, so sigma^2 = 1 / (2 Eb/N0).
    """
    return 1.0 / (2.0 * 10.0 ** (ebn0_db / 10.0))


def theory_ber(ebn0_db: float) -> float:
    """Single-user BPSK in AWGN: Q(sqrt(2 Eb/N0)). No multi-user receiver can beat this."""
    return 0.5 * math.erfc(math.sqrt(10.0 ** (ebn0_db / 10.0)))


def _bits_for(result: CDMASimulationResult, receiver: str) -> np.ndarray:
    return {
        "Matched filter": result.rx_bits_mf,
        "MMSE": result.rx_bits_mmse,
        "Fixed PIC-LMS": result.rx_bits_pic,
        "Adaptive PIC-LMS": result.rx_bits_pic_adaptive,
    }[receiver]


def _run_fixed(est: InterferenceEstimator, noisy: np.ndarray) -> np.ndarray:
    """Exactly what CDMASimulator.run does for the fixed receiver."""
    sym = est.iterative_parallel_interference_cancellation(noisy, iterations=3)
    return est.adaptive_lms_refinement(noisy, sym)


def _run_adaptive(est: InterferenceEstimator, noisy: np.ndarray) -> np.ndarray:
    return est.adaptive_pic_lms(noisy)[0]


def time_receivers(
    codes: np.ndarray,
    noise_power: float,
    result: CDMASimulationResult,
    repeats: int = 5,
    which: tuple[str, ...] = (BEFORE, AFTER),
) -> dict[str, float]:
    """Median processing time of each receiver on this run's received signal.

    Runs are interleaved (fixed, adaptive, fixed, ...) so neither one is always
    first and benefits or suffers from cache warm-up. The decisions from every
    timed call are checked against the simulator's own output.
    """
    est = InterferenceEstimator(codes, noise_power=noise_power)
    fns = {BEFORE: _run_fixed, AFTER: _run_adaptive}
    samples: dict[str, list[float]] = {name: [] for name in which}
    for _ in range(max(1, repeats)):
        for name in which:
            start = time.perf_counter()
            symbols = fns[name](est, result.noisy_signal)
            samples[name].append(time.perf_counter() - start)
            if not np.array_equal(bpsk_to_bits(symbols), _bits_for(result, name)):
                raise AssertionError(f"Re-timed {name} does not reproduce the simulator's decisions")
    return {name: float(np.median(v)) for name, v in samples.items()}


def build_packets(num_users: int, packet_bytes: int, seed: int):
    """Real AES-GCM packets. Plaintexts are seeded; key and nonces are random, as in the project."""
    rng = np.random.default_rng(seed)
    encryptor = AESEncryptor()
    packets: dict[int, EncryptedPacket] = {}
    payloads: dict[int, bytes] = {}
    for uid in range(num_users):
        plain = rng.integers(0, 256, size=packet_bytes, dtype=np.uint8).tobytes()
        packet = encryptor.encrypt(uid, plain)
        packets[uid] = packet
        payloads[uid] = packet.nonce + packet.ciphertext
    return encryptor, packets, payloads


def verify_delivery(encryptor: AESEncryptor, user_ids: list[int], rx_bits: np.ndarray) -> dict[int, bool]:
    """Decrypt each recovered packet. True only if the AES-GCM tag verifies."""
    ok: dict[int, bool] = {}
    for row, uid in enumerate(user_ids):
        raw = bits_to_bytes(rx_bits[row])
        packet = EncryptedPacket(user_id=uid, nonce=raw[:NONCE_BYTES], ciphertext=raw[NONCE_BYTES:])
        try:
            encryptor.decrypt(packet)
            ok[uid] = True
        except Exception:  # InvalidTag
            ok[uid] = False
    return ok


def _simulate(config: PipelineConfig, codes: np.ndarray, payloads: dict[int, bytes], seed: int):
    noise = noise_power_for_ebn0(config.ebn0_db)
    sim = CDMASimulator(
        num_users=len(payloads), spreading_factor=config.spreading_factor, noise_power=noise, seed=seed
    )
    sim.codes = codes
    return sim.run(payloads)


# ---------------------------------------------------------------- results --


@dataclass
class ReceiverResult:
    name: str
    bits_total: int
    bit_errors: int
    ber: float
    ber_upper95: float          # 3/N when zero errors (rule of three), else ber
    per_user_ber: np.ndarray
    delivered_first: dict[int, bool]


@dataclass
class ArqRound:
    round: int
    users_sent: int
    delivered: int
    air_ms: float
    rx_ms: float


@dataclass
class Delivery:
    receiver: str
    rounds: list[ArqRound]
    delivered_users: list[int]
    failed_users: list[int]

    @property
    def total_ms(self) -> float:
        return sum(r.air_ms + r.rx_ms for r in self.rounds)

    @property
    def air_ms(self) -> float:
        return sum(r.air_ms for r in self.rounds)

    @property
    def rx_ms(self) -> float:
        return sum(r.rx_ms for r in self.rounds)

    @property
    def transmissions(self) -> int:
        return sum(r.users_sent for r in self.rounds)


@dataclass
class RunResult:
    config: PipelineConfig
    noise_power: float
    chip_snr_db: float           # what CDMASimulator reports as snr_db (per chip)
    sir_db: float
    mai_power: float
    theory_ber: float
    bits_per_user: int
    receivers: dict[str, ReceiverResult]
    rx_time_ms: dict[str, float]     # median, first transmission
    adaptive_condition: str
    adaptive_iterations: int
    adaptive_mu: float
    adaptive_probe: float
    delivery: dict[str, Delivery]
    measured_noise_var: float
    warnings: list[str] = field(default_factory=list)
    payloads: dict[int, bytes] = field(default_factory=dict)   # the exact bytes transmitted
    composite: np.ndarray | None = None
    noisy: np.ndarray | None = None


def _receiver_result(name: str, tx_bits: np.ndarray, rx_bits: np.ndarray, delivered: dict[int, bool]):
    errors = int(np.sum(tx_bits != rx_bits))
    total = int(tx_bits.size)
    ber = errors / total
    return ReceiverResult(
        name=name,
        bits_total=total,
        bit_errors=errors,
        ber=ber,
        ber_upper95=(3.0 / total) if errors == 0 else ber,
        per_user_ber=np.mean(tx_bits != rx_bits, axis=1),
        delivered_first=delivered,
    )


def _arq(
    config: PipelineConfig,
    codes: np.ndarray,
    payloads: dict[int, bytes],
    encryptor: AESEncryptor,
    receiver: str,
    first_ok: dict[int, bool],
    first_rx_ms: float,
    air_ms_per_round: float,
    timing_repeats: int,
) -> Delivery:
    """Stop-and-wait ARQ: resend every packet whose GCM tag failed."""
    rounds = [ArqRound(1, len(first_ok), sum(first_ok.values()), air_ms_per_round, first_rx_ms)]
    delivered = [u for u, ok in first_ok.items() if ok]
    pending = [u for u, ok in first_ok.items() if not ok]
    noise = noise_power_for_ebn0(config.ebn0_db)

    r = 1
    while pending and r < config.max_rounds:
        r += 1
        sub_codes = codes[pending]
        sub_payloads = {i: payloads[u] for i, u in enumerate(pending)}
        result = _simulate(config, sub_codes, sub_payloads, seed=config.seed + 1000 * r)
        rx_ms = time_receivers(sub_codes, noise, result, repeats=timing_repeats, which=(receiver,))[receiver] * 1e3
        ok = verify_delivery(encryptor, pending, _bits_for(result, receiver))
        rounds.append(ArqRound(r, len(pending), sum(ok.values()), air_ms_per_round, rx_ms))
        delivered += [u for u in pending if ok[u]]
        pending = [u for u in pending if not ok[u]]

    return Delivery(receiver, rounds, sorted(delivered), pending)


# -------------------------------------------------------------------- run --


def run_pipeline(config: PipelineConfig, timing_repeats: int = 5, with_arq: bool = True) -> RunResult:
    codes = build_codes(config.code_family, config.num_users, config.spreading_factor, seed=config.seed)
    noise = noise_power_for_ebn0(config.ebn0_db)
    encryptor, packets, payloads = build_packets(config.num_users, config.packet_bytes, config.seed)
    user_ids = sorted(payloads)

    result = _simulate(config, codes, payloads, seed=config.seed)
    bits_per_user = int(result.tx_bits.shape[1])

    receivers = {}
    for name in RECEIVERS:
        rx = _bits_for(result, name)
        receivers[name] = _receiver_result(name, result.tx_bits, rx, verify_delivery(encryptor, user_ids, rx))

    timing = time_receivers(codes, noise, result, repeats=timing_repeats)
    rx_ms = {k: v * 1e3 for k, v in timing.items()}

    air_ms = bits_per_user * config.spreading_factor / (config.chip_rate_mcps * 1e6) * 1e3
    delivery = {}
    if with_arq:
        for name in (BEFORE, AFTER):
            delivery[name] = _arq(
                config, codes, payloads, encryptor, name,
                receivers[name].delivered_first, rx_ms[name], air_ms, max(1, timing_repeats // 2),
            )

    measured_noise = float(np.var(result.noisy_signal - result.mixed_signal))
    p_theory = theory_ber(config.ebn0_db)

    warnings: list[str] = []
    for name, rr in receivers.items():
        expected = rr.bits_total * p_theory
        if expected >= 10 and rr.bit_errors < expected - 3 * math.sqrt(expected):
            warnings.append(
                f"{name} made {rr.bit_errors} errors but even a single user with no interference "
                f"should make about {expected:.0f}. That is physically impossible and points to a bug."
            )
    if abs(measured_noise - noise) / noise > 0.1:
        warnings.append(f"Measured noise variance {measured_noise:.4g} is far from requested {noise:.4g}.")

    return RunResult(
        config=config,
        noise_power=noise,
        chip_snr_db=result.snr_db,
        sir_db=result.sir_db,
        mai_power=result.interference_power_est,
        theory_ber=p_theory,
        bits_per_user=bits_per_user,
        receivers=receivers,
        rx_time_ms=rx_ms,
        adaptive_condition=result.adaptive_condition,
        adaptive_iterations=result.adaptive_iterations,
        adaptive_mu=result.adaptive_mu,
        adaptive_probe=result.adaptive_probe_interference,
        delivery=delivery,
        measured_noise_var=measured_noise,
        warnings=warnings,
        payloads=payloads,
        composite=result.mixed_signal,
        noisy=result.noisy_signal,
    )


# ----------------------------------------------------------------- sweeps --


def sweep_ebn0(config: PipelineConfig, points: list[float]) -> dict[str, list]:
    out: dict[str, list] = {"ebn0_db": [], "Theory (1 user, no interference)": []}
    for name in RECEIVERS:
        out[name] = []
        out[name + " errors"] = []
    for x in points:
        run = run_pipeline(PipelineConfig(**{**config.__dict__, "ebn0_db": float(x)}), timing_repeats=1, with_arq=False)
        out["ebn0_db"].append(float(x))
        out["Theory (1 user, no interference)"].append(run.theory_ber)
        for name in RECEIVERS:
            out[name].append(run.receivers[name].ber)
            out[name + " errors"].append(run.receivers[name].bit_errors)
    out["bits"] = run.receivers[RECEIVERS[0]].bits_total if points else 0
    return out


def sweep_users(config: PipelineConfig, points: list[int]) -> dict[str, list]:
    keys = ["users", "condition", "iterations", "before_ber", "after_ber",
            "before_ms", "after_ms", "before_delivered_pct", "after_delivered_pct",
            "before_total_ms", "after_total_ms"]
    out: dict[str, list] = {k: [] for k in keys}
    for k in points:
        try:
            run = run_pipeline(PipelineConfig(**{**config.__dict__, "num_users": int(k)}), timing_repeats=3)
        except ValueError:
            continue
        b, a = run.receivers[BEFORE], run.receivers[AFTER]
        out["users"].append(int(k))
        out["condition"].append(run.adaptive_condition)
        out["iterations"].append(run.adaptive_iterations)
        out["before_ber"].append(b.ber)
        out["after_ber"].append(a.ber)
        out["before_ms"].append(run.rx_time_ms[BEFORE])
        out["after_ms"].append(run.rx_time_ms[AFTER])
        out["before_delivered_pct"].append(100 * sum(b.delivered_first.values()) / k)
        out["after_delivered_pct"].append(100 * sum(a.delivered_first.values()) / k)
        out["before_total_ms"].append(run.delivery[BEFORE].total_ms)
        out["after_total_ms"].append(run.delivery[AFTER].total_ms)
    return out
