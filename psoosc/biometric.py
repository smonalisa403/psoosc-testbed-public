"""Emulated cancelable biometric (README: Emulated physical-security components; Teoh & Yuang style random projection / BioHash).

* ``FeatureSource`` supplies feature vectors f in R^d. ``SyntheticFeatureSource`` draws one
  person's f ~ N(0, I_d) and returns fresh readings f' = f + N(0, sigma^2 I_d). The interface is
  pluggable: a real dataset (e.g. FVC2002 features) can be added as another FeatureSource.
* ``CancelableTemplate`` holds the user token. The token seed determines a Gaussian projection
  matrix W in R^{256 x d}; the template is b = sign(W f) packed into 256 bits (32 B).
  Revocation = issue a new token seed (new W, unrelated template).

For f ~ N(0, I_d) and large d, each template bit flips with probability ~ arctan(sigma)/pi
(sigma = 0.1 -> ~3.2 %).
"""

from __future__ import annotations

import hashlib
import secrets
from abc import ABC, abstractmethod

import numpy as np

DEFAULT_D = 128
DEFAULT_SIGMA = 0.1
TEMPLATE_BITS = 256


class FeatureSource(ABC):
    """One person's biometric sensor."""

    d: int

    @abstractmethod
    def enrolment(self) -> np.ndarray:
        """The enrolment feature vector bio_TA."""

    @abstractmethod
    def reading(self) -> np.ndarray:
        """A fresh, noisy reading bio'_TA."""


class SyntheticFeatureSource(FeatureSource):
    """f ~ N(0, I_d); reading = f + N(0, sigma^2 I_d)."""

    def __init__(self, d: int = DEFAULT_D, sigma: float = DEFAULT_SIGMA,
                 rng: np.random.Generator | None = None) -> None:
        self.d = d
        self.sigma = sigma
        self._rng = rng if rng is not None else np.random.default_rng()
        self._f = self._rng.standard_normal(d)

    def enrolment(self) -> np.ndarray:
        return self._f.copy()

    def reading(self) -> np.ndarray:
        if self.sigma == 0:
            return self._f.copy()
        return self._f + self._rng.normal(0.0, self.sigma, self.d)


def projection_matrix(token_seed: bytes, d: int = DEFAULT_D, bits: int = TEMPLATE_BITS) -> np.ndarray:
    """W in R^{bits x d}, Gaussian entries from PCG64 seeded by SHAKE-256(token_seed)."""
    seed = int.from_bytes(hashlib.shake_256(b"\x20" + token_seed).digest(32), "big")
    return np.random.Generator(np.random.PCG64(seed)).standard_normal((bits, d))


class CancelableTemplate:
    """b = sign(W f) with W derived from the user token seed."""

    def __init__(self, token_seed: bytes | None = None, d: int = DEFAULT_D,
                 bits: int = TEMPLATE_BITS) -> None:
        self._token_seed = token_seed if token_seed is not None else secrets.token_bytes(32)
        self.d, self.bits = d, bits
        self._W = projection_matrix(self._token_seed, d, bits)

    def __call__(self, f: np.ndarray) -> bytes:
        """256-bit template (32 B)."""
        return np.packbits(self._W @ f >= 0).tobytes()

    def revoked(self) -> "CancelableTemplate":
        """Revocation: a new token seed, hence a new, unrelated template."""
        return CancelableTemplate(None, self.d, self.bits)
