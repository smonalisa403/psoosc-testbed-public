"""Emulated noisy PUF (README: Emulated physical-security components).

    PUF(c) = SHAKE-256(0x30 || device_secret || c) truncated to RESPONSE_BITS = 1533 bits
             (192 B, top 3 bits zero), then each of the 1533 bits flips independently with
             probability p_noise (default 0.03) on every evaluation.

The response length matches the PUF-stage code Rep(3) o BCH(511, 421) (``fuzzy.puf_code``).

Enrolment (Setup) builds the reference response by majority vote over ENROLL_VOTES = 11 noisy
evaluations (``enroll_response``), as in PUF key generation practice; each later evaluation (RG2)
is a single noisy reading. Without the vote, two noisy readings differ at rate 2p(1-p) (~5.8 % at
p = 0.03) instead of ~p.

No hardware PUF is available; this is a software emulation measured on the RTA host. The device
secret never leaves the object: it is stored in a name-mangled attribute, has no accessor, is not
shown by repr, and the object refuses to be pickled or copied.
"""

from __future__ import annotations

import hashlib
import secrets

import numpy as np

DEFAULT_P_NOISE = 0.03
RESPONSE_BITS = 1533
ENROLL_VOTES = 11


class EmulatedPUF:
    def __init__(self, p_noise: float = DEFAULT_P_NOISE, rng: np.random.Generator | None = None,
                 response_bits: int = RESPONSE_BITS) -> None:
        if not 0.0 <= p_noise <= 0.5:
            raise ValueError("p_noise must be in [0, 0.5]")
        self.p_noise = p_noise
        self.response_bits = response_bits
        self.response_bytes = (response_bits + 7) // 8
        self._mask = (1 << response_bits) - 1
        self.__secret = secrets.token_bytes(32)
        self._rng = rng if rng is not None else np.random.default_rng()

    def ideal(self, challenge: bytes) -> bytes:
        """Noise-free response (for tests and BER measurement only)."""
        r = int.from_bytes(hashlib.shake_256(b"\x30" + self.__secret + challenge).digest(self.response_bytes), "big")
        return (r & self._mask).to_bytes(self.response_bytes, "big")

    def __call__(self, challenge: bytes) -> bytes:
        """One noisy evaluation PUF(c)."""
        r = self.ideal(challenge)
        if self.p_noise == 0:
            return r
        flips = int.from_bytes(np.packbits(self._rng.random(self.response_bits) < self.p_noise,
                                           bitorder="little").tobytes(), "little")
        return (int.from_bytes(r, "big") ^ flips).to_bytes(self.response_bytes, "big")

    def enroll_response(self, challenge: bytes, votes: int = ENROLL_VOTES) -> bytes:
        """Reference response at enrolment: bitwise majority of ``votes`` (odd) noisy evaluations."""
        if votes % 2 == 0:
            raise ValueError("votes must be odd")
        if self.p_noise == 0 or votes == 1:
            return self(challenge)
        bits = np.unpackbits(np.frombuffer(b"".join(self(challenge) for _ in range(votes)), dtype=np.uint8)
                             ).reshape(votes, -1)
        return np.packbits(bits.sum(axis=0) > votes // 2).tobytes()

    def __repr__(self) -> str:
        return f"EmulatedPUF(p_noise={self.p_noise})"

    def __reduce__(self):
        raise TypeError("EmulatedPUF cannot be pickled or copied (device secret)")
