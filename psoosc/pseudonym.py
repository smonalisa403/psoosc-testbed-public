"""Decentralized pseudonym management (paper Section IV-F) on the DSMT and the ledger.

* ``PseudonymRegistry`` is the ledger-side interface. Its operations mirror the M7 Fabric chaincode
  (RegisterPseudonym, RevokePseudonym, ValidatePseudonym via ``prove``, reads for Trace), so a
  Fabric client can implement it later. Points cross it SEC1-compressed (wire format).
* ``LocalRegistry`` implements it with an in-memory DSMT and a ``SQLiteLedger``. On start it
  rebuilds the DSMT from the ledger and checks the head root (restart).
* ``LedgerDirectory`` is what vehicles and RSUs use (``directory.PublicKeyDirectory``): lookups go
  through a cache whose entries are admitted only after a Merkle proof verifies against the
  latest root, and revocation blocks evict entries as soon as they are on the ledger (D10).

The RTA's private per-vehicle index (RID -> pseudonyms, leaves, revoked flag) is kept by the RTA
(``rta.RTAIndex``), not on the ledger.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterator, Sequence

from . import dsmt, ec, scheme
from .directory import DirectoryError, PublicKeyDirectory, PublicKeyEntry, Status
from .ledger import (Block, PseudonymRow, RegPseudonymTx, RegRsuTx, RevokeTx, SQLiteLedger, decode_tx)

if TYPE_CHECKING:
    from .rta import RTA


class RegistryError(Exception):
    pass


@dataclass(frozen=True)
class Receipt:
    height: int          # block that holds the operation
    root: bytes          # DSMT root after it
    leaves: tuple[int, ...]


@dataclass(frozen=True)
class ValidationData:
    """Everything a verifier needs for IV-F Validate."""
    entry: PseudonymRow
    proof: dsmt.Proof
    root: bytes
    height: int


class PseudonymRegistry(ABC):
    """IV-F ledger operations (local now, Hyperledger Fabric in M7)."""

    @abstractmethod
    def register_pseudonym(self, PID: bytes, X_enc: bytes, R_enc: bytes) -> Receipt:
        """First free leaf <- leaf hash of (PID, X_v, R_v); new root; new block."""

    @abstractmethod
    def revoke_pseudonyms(self, items: Sequence[tuple[bytes, int]]) -> Receipt:
        """Every listed (PID, leaf) <- H("0"); new root; ONE new block."""

    @abstractmethod
    def register_rsu(self, ID_rsu: bytes, X_enc: bytes, R_enc: bytes) -> Receipt: ...

    @abstractmethod
    def get_entry(self, PID: bytes) -> PseudonymRow | None: ...

    @abstractmethod
    def validation_data(self, PID: bytes) -> ValidationData | None:
        """Entry + Merkle proof of its leaf + the root and height it was proved against."""

    @abstractmethod
    def registration_tx(self, PID: bytes) -> RegPseudonymTx:
        """The Register transaction of PID, read from its block (source of truth for Trace)."""

    @abstractmethod
    def rsu_tx(self, ID_rsu: bytes) -> RegRsuTx: ...

    @abstractmethod
    def height(self) -> int: ...

    @abstractmethod
    def latest_root(self) -> bytes: ...

    @abstractmethod
    def blocks_since(self, height: int) -> Iterator[Block]: ...

    @abstractmethod
    def verify_chain(self, replay: bool = True) -> int: ...


class LocalRegistry(PseudonymRegistry):
    """DSMT in memory + SQLiteLedger. One instance stands for the replicated ledger state that
    every node (RTA, RSUs) holds in the decentralized setting."""

    def __init__(self, ledger: SQLiteLedger | None = None, depth: int = dsmt.DEFAULT_DEPTH) -> None:
        self.ledger = ledger if ledger is not None else SQLiteLedger(":memory:")
        self.depth = depth
        self.tree = dsmt.DSMT.from_leaves(self.ledger.leaves(), depth)
        head = self.ledger.head()
        if head is not None and head.dsmt_root != self.tree.root:
            raise RegistryError("DSMT rebuilt from the ledger does not match the head block's root")

    # ---------------------------------------------------------------- writes
    def register_pseudonym(self, PID, X_enc, R_enc):
        if self.ledger.pseudonym(PID) is not None:
            raise RegistryError("PID already on the ledger")
        n = self.tree.n
        leaf = self.tree.insert(dsmt.leaf_hash_enc(PID, X_enc, R_enc))
        try:
            b = self.ledger.append([RegPseudonymTx(PID, X_enc, R_enc, leaf)], self.tree.root)
        except BaseException:
            self.tree.truncate(n)
            raise
        return Receipt(b.height, b.dsmt_root, (leaf,))

    def revoke_pseudonyms(self, items):
        items = tuple((PID, int(leaf)) for PID, leaf in items)
        if not items:
            raise RegistryError("nothing to revoke")
        old = []
        for PID, leaf in items:
            e = self.ledger.pseudonym(PID)
            if e is None or e.leaf != leaf or e.revoked:
                raise RegistryError("unknown or already revoked pseudonym")
            old.append((leaf, self.tree.leaf(leaf)))
        for _, leaf in items:
            self.tree.update(leaf, dsmt.REVOKED)
        try:
            b = self.ledger.append([RevokeTx(items)], self.tree.root)
        except BaseException:
            for leaf, h in old:
                self.tree.update(leaf, h)
            raise
        return Receipt(b.height, b.dsmt_root, tuple(leaf for _, leaf in items))

    def register_rsu(self, ID_rsu, X_enc, R_enc):
        if self.ledger.rsu(ID_rsu) is not None:
            raise RegistryError("ID_rsu already on the ledger")
        b = self.ledger.append([RegRsuTx(ID_rsu, X_enc, R_enc)], self.tree.root)
        return Receipt(b.height, b.dsmt_root, ())

    def _undo_last(self) -> None:
        """Bench/test only: remove the head block and undo its effect on the DSMT."""
        head = self.ledger.head()
        if head is None:
            raise RegistryError("empty ledger")
        for tx in reversed(head.txs):
            if isinstance(tx, RegPseudonymTx):
                if tx.leaf != self.tree.n - 1:
                    raise RegistryError("can only undo the last leaf")
                self.tree.truncate(tx.leaf)
            elif isinstance(tx, RevokeTx):
                for PID, leaf in tx.items:
                    e = self.ledger.pseudonym(PID)
                    self.tree.update(leaf, dsmt.leaf_hash_enc(PID, e.X, e.R))
        self.ledger._truncate(head.height - 1)
        prev = self.ledger.head()
        if (prev.dsmt_root if prev else dsmt.empty_hashes(self.depth)[-1]) != self.tree.root:
            raise RegistryError("undo left an inconsistent root")

    # ---------------------------------------------------------------- reads
    def get_entry(self, PID):
        return self.ledger.pseudonym(PID)

    def validation_data(self, PID):
        e = self.ledger.pseudonym(PID)
        if e is None:
            return None
        return ValidationData(e, self.tree.prove(e.leaf), self.tree.root, self.ledger.height)

    def registration_tx(self, PID):
        e = self.ledger.pseudonym(PID)
        if e is None:
            raise KeyError(PID)
        for tx in self.ledger.block(e.reg_height).txs:
            if isinstance(tx, RegPseudonymTx) and tx.PID == PID:
                return tx
        raise RegistryError("registration transaction missing from its block")

    def rsu_tx(self, ID_rsu):
        r = self.ledger.rsu(ID_rsu)
        if r is None:
            raise KeyError(ID_rsu)
        for tx in self.ledger.block(r.height).txs:
            if isinstance(tx, RegRsuTx) and tx.ID == ID_rsu:
                return tx
        raise RegistryError("RSU transaction missing from its block")

    def height(self):
        return self.ledger.height

    def latest_root(self):
        return self.tree.root

    def blocks_since(self, height):
        return self.ledger.blocks_since(height)

    def verify_chain(self, replay=True):
        return self.ledger.verify_chain(replay, self.depth)


# ===================================================================== reader view

def validate(v: ValidationData, depth: int = dsmt.DEFAULT_DEPTH) -> Status:
    """IV-F Validate: check the pseudonym's Merkle proof and status against the root.

    ACTIVE   - the leaf at entry.leaf is the leaf hash of (PID, X, R) under the root;
    REVOKED  - the leaf is H("0") under the root;
    UNKNOWN  - neither proof holds (the world-state entry is not backed by the tree)."""
    e = v.entry
    if not e.revoked and dsmt.verify(v.root, e.leaf, dsmt.leaf_hash_enc(e.PID, e.X, e.R), v.proof, depth):
        return Status.ACTIVE
    if e.revoked and dsmt.verify(v.root, e.leaf, dsmt.REVOKED, v.proof, depth):
        return Status.REVOKED
    return Status.UNKNOWN


class LedgerDirectory(PublicKeyDirectory):
    """Ledger view of one node (a vehicle or an RSU), with a proof-checked cache (D10).

    resolve(PID):
      1. sync: if the ledger grew since the last call, read the new blocks and evict every PID
         named in a Revoke transaction;
      2. cache hit -> ACTIVE (a cached entry was proved against an earlier root, registrations
         never change existing leaves, and revocations evict, so it is valid under the latest root);
      3. miss -> fetch entry + proof, verify against the latest root, decompress X, R,
         compute h = H4(R || PID || X), cache if ACTIVE.
    ``proof_failures`` counts world-state entries whose proof did not verify (reported UNKNOWN).
    """

    def __init__(self, registry: PseudonymRegistry, rta: "RTA | None" = None, cache: bool = True) -> None:
        self.registry, self.rta, self.cache_enabled = registry, rta, cache
        self._cache: dict[bytes, PublicKeyEntry] = {}
        self._rsu_cache: dict[bytes, PublicKeyEntry] = {}
        self._synced = registry.height()
        self.proof_failures = 0

    # ---------------------------------------------------------------- writes
    def publish_vehicle(self, PID, X_v, R_v):
        """RG3 -> IV-F Register, executed by the RTA."""
        if self.rta is None:
            raise DirectoryError("no RTA attached: cannot register a pseudonym")
        self.rta.register_pseudonym(PID, X_v, R_v)

    def publish_rsu(self, ID_rsu, X_rsu, R_rsu):
        """RG4: the RSU writes (ID_rsu, X_rsu, R_rsu) to the ledger."""
        try:
            self.registry.register_rsu(ID_rsu, ec.compress(X_rsu), ec.compress(R_rsu))
        except RegistryError as exc:
            raise DirectoryError(str(exc)) from exc

    def revoke(self, PID):
        if self.rta is None:
            raise DirectoryError("no RTA attached")
        self.rta.revoke(PID)

    # ---------------------------------------------------------------- reads
    def clear_cache(self) -> None:
        self._cache.clear()

    def sync(self) -> None:
        h = self.registry.height()
        if h == self._synced:
            return
        for b in self.registry.blocks_since(self._synced):
            for raw in b.tx_bytes:
                if raw[0] == RevokeTx.KIND:
                    for PID, _ in decode_tx(raw).items:
                        self._cache.pop(PID, None)
        self._synced = h

    def _fetch(self, PID: bytes) -> tuple[Status, PublicKeyEntry | None, PseudonymRow | None]:
        v = self.registry.validation_data(PID)
        if v is None:
            return Status.UNKNOWN, None, None
        st = validate(v)
        if st is Status.UNKNOWN:
            self.proof_failures += 1
            return Status.UNKNOWN, None, v.entry
        if st is Status.REVOKED:
            return Status.REVOKED, None, v.entry
        X, R = ec.decompress(v.entry.X), ec.decompress(v.entry.R)
        return Status.ACTIVE, PublicKeyEntry(PID, X, R, scheme.h_of(R, PID, X)), v.entry

    def resolve(self, PID):
        self.sync()
        e = self._cache.get(PID)
        if e is not None:
            return Status.ACTIVE, e
        st, e, _ = self._fetch(PID)
        if e is not None and self.cache_enabled:
            self._cache[PID] = e
        return st, e

    def vehicle_status(self, PID):
        return self.resolve(PID)[0]

    def lookup_vehicle(self, PID):
        """Entry for PID in any status (a revoked entry is read from its Register transaction)."""
        st, e = self.resolve(PID)
        if e is not None:
            return e
        if st is Status.UNKNOWN:
            raise KeyError(PID)
        tx = self.registry.registration_tx(PID)
        X, R = ec.decompress(tx.X), ec.decompress(tx.R)
        return PublicKeyEntry(PID, X, R, scheme.h_of(R, PID, X))

    def lookup_rsu(self, ID_rsu):
        """RSU keys are read from their RG4 transaction in the chain (RSUs are not DSMT leaves)."""
        e = self._rsu_cache.get(ID_rsu)
        if e is None:
            tx = self.registry.rsu_tx(ID_rsu)
            X, R = ec.decompress(tx.X), ec.decompress(tx.R)
            e = PublicKeyEntry(ID_rsu, X, R, scheme.h_of(R, ID_rsu, X))
            if self.cache_enabled:
                self._rsu_cache[ID_rsu] = e
        return e
