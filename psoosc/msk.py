"""Physical protection of the master secret key: interface, emulated source, test placeholder.

The msk equations themselves (D_TA, ch_TA, s') live in ``scheme.protect_msk`` /
``scheme.recover_msk``. This module only supplies the *physical* inputs to them:

    Setup (paper IV-A d, corrected per D3):
        (T_TA, tau_TA) = FGen(bio_TA)       # stabilize the cancelable template
        R_TA           = PUF(T_TA)
        (A_TA, B_TA)   = FGen(R_TA)
    RG2 (corrected per D3):
        T_TA  = FRep(bio'_TA, tau_TA)
        R'_TA = PUF(T_TA)
        A_TA  = FRep(R'_TA, B_TA)

``PhysicalKeySource.enroll`` performs the Setup chain and ``reproduce`` the RG2 chain.
``EmulatedKeySource`` (the default since M3) uses the emulated cancelable biometric
(``biometric.py``), the BCH code-offset fuzzy extractor (``fuzzy.py``) for both FGen stages and the
noisy PUF (``puf.py``), README: Emulated physical-security components. ``NoiselessKeySource`` is the M1 placeholder, kept
only for tests that need a noise-free source.
"""

from __future__ import annotations

import hashlib
import secrets
from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from . import ec
from .bch import BCHDecodeError
from .biometric import DEFAULT_D, DEFAULT_SIGMA, CancelableTemplate, FeatureSource, SyntheticFeatureSource
from .fuzzy import FGen, FRep, puf_code
from .puf import DEFAULT_P_NOISE, EmulatedPUF


class MskError(Exception):
    """The msk could not be recovered (base class)."""


class MskTamperedError(MskError):
    """ch_TA != H2(s' || D_TA): the msk path (helper data, D_TA, biometric or PUF) was altered."""


class MskRecoveryError(MskError):
    """A fuzzy extractor could not decode: the reading was too far from the enrolled one.

    ``stage`` is "bio" (T_TA = FRep(bio'_TA, tau_TA)) or "puf" (A_TA = FRep(R'_TA, B_TA)).
    """

    def __init__(self, stage: str) -> None:
        super().__init__(f"FRep failed at the {stage} stage (too many errors)")
        self.stage = stage


@dataclass(frozen=True)
class Enrollment:
    """Output of the Setup chain. T_TA and A_TA are secret and must be discarded after use."""

    T_TA: bytes
    tau_TA: bytes
    A_TA: bytes
    B_TA: bytes


@dataclass(frozen=True)
class MskRecord:
    """What the RTA keeps after Setup: (P_pub, tau_TA, B_TA, ch_TA, D_TA). No s, no T_TA."""

    P_pub: ec.Point
    tau_TA: bytes
    B_TA: bytes
    ch_TA: bytes
    D_TA: bytes


class PhysicalKeySource(ABC):
    """Biometric + PUF + fuzzy extractors of the RTA (see module docstring)."""

    @abstractmethod
    def enroll(self) -> Enrollment:
        """(T_TA, tau_TA) = FGen(bio_TA); R_TA = PUF(T_TA); (A_TA, B_TA) = FGen(R_TA)."""

    @abstractmethod
    def reproduce(self, tau_TA: bytes, B_TA: bytes) -> tuple[bytes, bytes]:
        """T_TA = FRep(bio'_TA, tau_TA); R'_TA = PUF(T_TA); A_TA = FRep(R'_TA, B_TA).

        Returns (T_TA, A_TA). With a wrong biometric, wrong device or altered helper
        data the result differs, and the ch_TA check in scheme.recover_msk fails.
        """


class EmulatedKeySource(PhysicalKeySource):
    """Emulated biometric + PUF + fuzzy extractors (README: Emulated physical-security components, corrected per D3).

    Parts can be passed in to build impostor scenarios (another person with the same token,
    a revoked token, another PUF device); by default each part is fresh.

        enroll():    b = template(bio_TA);  (T_TA, tau_TA) = FGen(b);  R_TA = PUF(T_TA) (majority vote);
                     (A_TA, B_TA) = FGen(R_TA)
        reproduce(): b' = template(bio'_TA); T_TA = FRep(b', tau_TA); R'_TA = PUF(T_TA);
                     A_TA = FRep(R'_TA, B_TA)

    Decoding failures raise ``MskRecoveryError`` (stage "bio" or "puf").
    """

    def __init__(self, features: FeatureSource | None = None, template: CancelableTemplate | None = None,
                 puf: EmulatedPUF | None = None, *, d: int = DEFAULT_D, sigma: float = DEFAULT_SIGMA,
                 p_noise: float = DEFAULT_P_NOISE, rng: np.random.Generator | None = None) -> None:
        rng = rng if rng is not None else np.random.default_rng()
        self.features = features if features is not None else SyntheticFeatureSource(d, sigma, rng)
        self.template = template if template is not None else CancelableTemplate(d=self.features.d)
        self.puf = puf if puf is not None else EmulatedPUF(p_noise, rng)

    def enroll(self) -> Enrollment:
        b = self.template(self.features.enrolment())
        T_TA, tau_TA = FGen(b)
        R_TA = self.puf.enroll_response(T_TA)
        A_TA, B_TA = FGen(R_TA, puf_code())
        return Enrollment(T_TA=T_TA, tau_TA=tau_TA, A_TA=A_TA, B_TA=B_TA)

    def reproduce(self, tau_TA: bytes, B_TA: bytes) -> tuple[bytes, bytes]:
        b_prime = self.template(self.features.reading())
        try:
            T_TA = FRep(b_prime, tau_TA)
        except BCHDecodeError:
            raise MskRecoveryError("bio") from None
        R_prime = self.puf(T_TA)
        try:
            A_TA = FRep(R_prime, B_TA, puf_code())
        except BCHDecodeError:
            raise MskRecoveryError("puf") from None
        return T_TA, A_TA


class NoiselessKeySource(PhysicalKeySource):
    """M1 PLACEHOLDER (tests only) — not a security component.

    Models an ideal, noise-free biometric and PUF: the "biometric" is a fixed secret
    ``_bio`` and the "device" a fixed secret ``_device``. FGen picks random helper
    strings; FRep is a deterministic function of (secret, helper), so altering
    tau_TA or B_TA changes T_TA / A_TA exactly like a real fuzzy extractor would
    (with overwhelming probability). There is no noise and no error correction.
    """

    def __init__(self) -> None:
        self._bio = secrets.token_bytes(32)
        self._device = secrets.token_bytes(32)

    def _T(self, tau_TA: bytes) -> bytes:
        return hashlib.shake_256(b"bio|" + self._bio + tau_TA).digest(32)

    def _A(self, T_TA: bytes, B_TA: bytes) -> bytes:
        R_TA = hashlib.shake_256(b"puf|" + self._device + T_TA).digest(32)
        return hashlib.shake_256(b"fext|" + R_TA + B_TA).digest(32)

    def enroll(self) -> Enrollment:
        tau_TA = secrets.token_bytes(32)
        B_TA = secrets.token_bytes(32)
        T_TA = self._T(tau_TA)
        return Enrollment(T_TA=T_TA, tau_TA=tau_TA, A_TA=self._A(T_TA, B_TA), B_TA=B_TA)

    def reproduce(self, tau_TA: bytes, B_TA: bytes) -> tuple[bytes, bytes]:
        T_TA = self._T(tau_TA)
        return T_TA, self._A(T_TA, B_TA)
