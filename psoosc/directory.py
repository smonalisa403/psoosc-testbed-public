"""Public-key directory (the "ledger" view used by RSUs and vehicles).

Paper IV-B RG3/RG4 write (PID, X_v, R_v) and (ID_rsu, X_rsu, R_rsu) to the blockchain;
IV-E looks them up; IV-F revokes pseudonyms. Since M4 the implementation used everywhere is
``pseudonym.LedgerDirectory`` (DSMT + hash-chained ledger). ``InMemoryDirectory`` is the M1
stand-in, kept only as the M2 baseline of the RSU's read path (``--directory memory``).

Each entry also caches h = H4(R || ID || X) (D1), which every verifier would
otherwise recompute.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from . import ec, scheme


class Status(Enum):
    UNKNOWN = "unknown"
    ACTIVE = "active"
    REVOKED = "revoked"


@dataclass(frozen=True)
class PublicKeyEntry:
    ID: bytes  # PID for vehicles, ID_rsu for RSUs
    X: ec.Point
    R: ec.Point
    h: int  # H4(R || ID || X)


class DirectoryError(Exception):
    pass


class PublicKeyDirectory(ABC):
    @abstractmethod
    def publish_vehicle(self, PID: bytes, X_v: ec.Point, R_v: ec.Point) -> None: ...

    @abstractmethod
    def publish_rsu(self, ID_rsu: bytes, X_rsu: ec.Point, R_rsu: ec.Point) -> None: ...

    @abstractmethod
    def vehicle_status(self, PID: bytes) -> Status: ...

    @abstractmethod
    def lookup_vehicle(self, PID: bytes) -> PublicKeyEntry:
        """Entry for PID (any status). Raises KeyError if unknown."""

    @abstractmethod
    def lookup_rsu(self, ID_rsu: bytes) -> PublicKeyEntry:
        """Raises KeyError if unknown."""

    @abstractmethod
    def revoke(self, PID: bytes) -> None: ...

    def resolve(self, PID: bytes) -> tuple[Status, PublicKeyEntry | None]:
        """(status, entry) in one lookup; entry is None unless the status is ACTIVE."""
        st = self.vehicle_status(PID)
        return st, (self.lookup_vehicle(PID) if st is Status.ACTIVE else None)


class InMemoryDirectory(PublicKeyDirectory):
    """M1 stand-in: plain dictionaries, no Merkle tree, no blocks."""

    def __init__(self) -> None:
        self._vehicles: dict[bytes, PublicKeyEntry] = {}
        self._revoked: set[bytes] = set()
        self._rsus: dict[bytes, PublicKeyEntry] = {}

    @classmethod
    def from_registry(cls, registry) -> "InMemoryDirectory":
        """Copy of every pseudonym and RSU on a ledger (M2 baseline for benchmarks)."""
        d = cls()
        led = registry.ledger
        for PID, X, R, rev in led.db.execute("SELECT PID, X, R, revoked_height FROM pseudonyms"):
            d.publish_vehicle(bytes(PID), ec.decompress(X), ec.decompress(R))
            if rev is not None:
                d.revoke(bytes(PID))
        for ID, X, R in led.db.execute("SELECT ID, X, R FROM rsus"):
            d.publish_rsu(bytes(ID), ec.decompress(X), ec.decompress(R))
        return d

    def resolve(self, PID):
        e = self._vehicles.get(PID)
        if e is None:
            return Status.UNKNOWN, None
        return (Status.REVOKED, None) if PID in self._revoked else (Status.ACTIVE, e)

    def publish_vehicle(self, PID, X_v, R_v):
        if PID in self._vehicles:
            raise DirectoryError("PID already published")
        self._vehicles[PID] = PublicKeyEntry(PID, X_v, R_v, scheme.h_of(R_v, PID, X_v))

    def publish_rsu(self, ID_rsu, X_rsu, R_rsu):
        if ID_rsu in self._rsus:
            raise DirectoryError("ID_rsu already published")
        self._rsus[ID_rsu] = PublicKeyEntry(ID_rsu, X_rsu, R_rsu, scheme.h_of(R_rsu, ID_rsu, X_rsu))

    def vehicle_status(self, PID):
        if PID not in self._vehicles:
            return Status.UNKNOWN
        return Status.REVOKED if PID in self._revoked else Status.ACTIVE

    def lookup_vehicle(self, PID):
        return self._vehicles[PID]

    def lookup_rsu(self, ID_rsu):
        return self._rsus[ID_rsu]

    def revoke(self, PID):
        if PID not in self._vehicles:
            raise KeyError(PID)
        self._revoked.add(PID)
