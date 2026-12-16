"""Registration and Tracing Authority (RTA): Setup, RG2, RG4 (RTA side), and the IV-F
operations Register, Revoke and Trace on the ledger (``pseudonym.PseudonymRegistry``)."""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass

from . import ec, scheme
from .encoding import DEFAULT_MSG_LEN, PartialKeyResponse, RG1Request, RG4Request
from .ledger import DEFAULT_CACHE_MB, configure_sqlite
from .msk import EmulatedKeySource, MskRecord, PhysicalKeySource
from .pseudonym import PseudonymRegistry, Receipt, RegistryError


class RegistrationError(Exception):
    pass


@dataclass(frozen=True)
class IndexRecord:
    """IV-F per-vehicle index record kept by the RTA (private, not on the ledger)."""
    RID: bytes
    pseudonyms: tuple[tuple[bytes, int], ...]  # (PID, leaf index)
    revoked: bool


_INDEX_SCHEMA = """
CREATE TABLE IF NOT EXISTS vehicles(RID BLOB PRIMARY KEY, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pseudonyms(PID BLOB PRIMARY KEY, RID BLOB NOT NULL, leaf INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS pseudonyms_rid ON pseudonyms(RID);
CREATE TABLE IF NOT EXISTS pending(PID BLOB PRIMARY KEY, RID BLOB NOT NULL, X BLOB NOT NULL, R BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS xkeys(X BLOB PRIMARY KEY);
CREATE TABLE IF NOT EXISTS rsus(ID BLOB PRIMARY KEY);
"""


class RTAIndex:
    """The RTA's private store (separate SQLite file from the public ledger; D10).

    * vehicles:   RID -> revoked flag
    * pseudonyms: the index set of each RID: (PID, leaf)
    * pending:    keys issued in RG2 whose Register (after RG3) has not happened yet
    * xkeys:      every X_v ever issued (D9: the same X_v is never registered twice)
    """

    def __init__(self, path: str | os.PathLike = ":memory:", cache_mb: int | None = DEFAULT_CACHE_MB) -> None:
        self.path = str(path)
        self.cache_mb = cache_mb
        self.db = sqlite3.connect(self.path, isolation_level=None)
        configure_sqlite(self.db, self.path, cache_mb)
        self.db.executescript(_INDEX_SCHEMA)
        self._bulk = False

    def close(self) -> None:
        self.db.close()

    def _tx(self, stmts):
        db = self.db
        if not self._bulk:
            db.execute("BEGIN")
        try:
            for sql, args in stmts:
                db.execute(sql, args)
            if not self._bulk:
                db.execute("COMMIT")
        except BaseException:
            if not self._bulk:
                db.execute("ROLLBACK")
            raise

    def begin_bulk(self) -> None:
        self.db.execute("BEGIN")
        self._bulk = True

    def end_bulk(self) -> None:
        self._bulk = False
        self.db.execute("COMMIT")

    # ---------------------------------------------------------------- queries
    def is_revoked(self, RID: bytes) -> bool:
        row = self.db.execute("SELECT revoked FROM vehicles WHERE RID=?", (RID,)).fetchone()
        return bool(row and row[0])

    def x_known(self, X_enc: bytes) -> bool:
        return self.db.execute("SELECT 1 FROM xkeys WHERE X=?", (X_enc,)).fetchone() is not None

    def pending(self, PID: bytes) -> tuple[bytes, bytes, bytes] | None:
        row = self.db.execute("SELECT RID, X, R FROM pending WHERE PID=?", (PID,)).fetchone()
        return (bytes(row[0]), bytes(row[1]), bytes(row[2])) if row else None

    def rid_of(self, PID: bytes) -> bytes | None:
        row = self.db.execute("SELECT RID FROM pseudonyms WHERE PID=?", (PID,)).fetchone()
        return bytes(row[0]) if row else None

    def record(self, RID: bytes) -> IndexRecord | None:
        row = self.db.execute("SELECT revoked FROM vehicles WHERE RID=?", (RID,)).fetchone()
        if row is None:
            return None
        ps = self.db.execute("SELECT PID, leaf FROM pseudonyms WHERE RID=? ORDER BY leaf", (RID,)).fetchall()
        return IndexRecord(RID, tuple((bytes(p), leaf) for p, leaf in ps), bool(row[0]))

    def rsu_known(self, ID: bytes) -> bool:
        return self.db.execute("SELECT 1 FROM rsus WHERE ID=?", (ID,)).fetchone() is not None

    def size_bytes(self) -> int:
        if self.path == ":memory:":
            return (self.db.execute("PRAGMA page_count").fetchone()[0]
                    * self.db.execute("PRAGMA page_size").fetchone()[0])
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        total = os.path.getsize(self.path)
        if os.path.exists(self.path + "-wal"):
            total += os.path.getsize(self.path + "-wal")
        return total

    # ---------------------------------------------------------------- updates
    def add_pending(self, PID, RID, X_enc, R_enc) -> None:
        self._tx([("INSERT INTO pending VALUES (?,?,?,?)", (PID, RID, X_enc, R_enc)),
                  ("INSERT INTO xkeys VALUES (?)", (X_enc,))])

    def commit_pseudonym(self, PID, RID, leaf) -> None:
        self._tx([("DELETE FROM pending WHERE PID=?", (PID,)),
                  ("INSERT OR IGNORE INTO vehicles(RID, revoked) VALUES (?, 0)", (RID,)),
                  ("INSERT INTO pseudonyms VALUES (?,?,?)", (PID, RID, leaf))])

    def mark_revoked(self, RID) -> None:
        """IV-F Revoke: remove the index set, mark the vehicle revoked (pending issuances dropped)."""
        self._tx([("DELETE FROM pseudonyms WHERE RID=?", (RID,)),
                  ("DELETE FROM pending WHERE RID=?", (RID,)),
                  ("INSERT INTO vehicles(RID, revoked) VALUES (?, 1) "
                   "ON CONFLICT(RID) DO UPDATE SET revoked=1", (RID,))])

    def add_rsu(self, ID) -> None:
        self._tx([("INSERT INTO rsus VALUES (?)", (ID,))])

    # ---------------------------------------------------------------- bench/test undo
    def _drop_registration(self, PID, RID, X_enc) -> None:
        """Forget a registration completely (pseudonym, pending entry, X_v, vehicle row)."""
        self._tx([("DELETE FROM pseudonyms WHERE PID=?", (PID,)),
                  ("DELETE FROM pending WHERE PID=?", (PID,)),
                  ("DELETE FROM xkeys WHERE X=?", (X_enc,)),
                  ("DELETE FROM vehicles WHERE RID=? AND NOT EXISTS "
                   "(SELECT 1 FROM pseudonyms WHERE pseudonyms.RID = vehicles.RID)", (RID,))])

    def _unrevoke(self, rec: IndexRecord) -> None:
        stmts = [("UPDATE vehicles SET revoked=0 WHERE RID=?", (rec.RID,))]
        stmts += [("INSERT INTO pseudonyms VALUES (?,?,?)", (PID, rec.RID, leaf)) for PID, leaf in rec.pseudonyms]
        self._tx(stmts)


class RTA:
    """Holds only (P_pub, tau_TA, B_TA, ch_TA, D_TA) — never s. Every operation that needs
    the msk recovers it through the physical path (RG2) into a local variable."""

    def __init__(self, registry: PseudonymRegistry, key_source: PhysicalKeySource | None = None,
                 msg_len: int = DEFAULT_MSG_LEN, index: RTAIndex | None = None) -> None:
        self.registry = registry
        self.index = index if index is not None else RTAIndex()
        self._source = key_source if key_source is not None else EmulatedKeySource()
        self.params: scheme.SystemParams
        self.record: MskRecord  # (P_pub, tau_TA, B_TA, ch_TA, D_TA)
        self.params, self.record = scheme.setup(self._source, msg_len)

    # ---------------------------------------------------------------- RG2 / RG4
    def register_vehicle(self, req: RG1Request) -> PartialKeyResponse:
        """RG2: recover s, RID = PID XOR H3(s·X_v); reject if RID is revoked or X_v is already
        registered (D9: a non-revoked RID may hold several pseudonyms); issue (R_v, mu_v)."""
        X_enc = ec.compress(req.X_v)
        s = scheme.recover_msk(self.record, self._source)
        try:
            RID = scheme.recover_rid(s, req.PID, req.X_v)
            if self.index.is_revoked(RID):
                raise RegistrationError("RID is revoked")
            if self.index.x_known(X_enc):
                raise RegistrationError("X_v already registered")
            if self.index.pending(req.PID) is not None or self.registry.get_entry(req.PID) is not None:
                raise RegistrationError("PID already in use")
            R_v, mu_v = scheme.issue_partial_key(s, req.PID, req.X_v)
        finally:
            del s
        self.index.add_pending(req.PID, RID, X_enc, ec.compress(R_v))
        return PartialKeyResponse(R=R_v, mu=mu_v)

    def register_rsu(self, req: RG4Request) -> PartialKeyResponse:
        """RG4 (RTA side): R_rsu = r_rsu·P, h_rsu = H4(R_rsu || ID_rsu || X_rsu), mu_rsu = r_rsu + h_rsu·s."""
        if self.index.rsu_known(req.ID_rsu):
            raise RegistrationError("ID_rsu already registered")
        s = scheme.recover_msk(self.record, self._source)
        try:
            R_rsu, mu_rsu = scheme.issue_partial_key(s, req.ID_rsu, req.X_rsu)
        finally:
            del s
        self.index.add_rsu(req.ID_rsu)
        return PartialKeyResponse(R=R_rsu, mu=mu_rsu)

    # ---------------------------------------------------------------- IV-F
    def register_pseudonym(self, PID: bytes, X_v: ec.Point, R_v: ec.Point) -> Receipt:
        """IV-F Register (after the vehicle's RG3 check): check the revocation status, assign the
        first free DSMT leaf, update the root, append a block, store the index."""
        X_enc, R_enc = ec.compress(X_v), ec.compress(R_v)
        p = self.index.pending(PID)
        if p is None or p[1] != X_enc or p[2] != R_enc:
            raise RegistrationError("no matching RG2 issuance for this pseudonym")
        RID = p[0]
        if self.index.is_revoked(RID):
            raise RegistrationError("RID is revoked")
        try:
            receipt = self.registry.register_pseudonym(PID, X_enc, R_enc)
        except RegistryError as exc:
            raise RegistrationError(str(exc)) from exc
        self.index.commit_pseudonym(PID, RID, receipt.leaves[0])
        return receipt

    def revoke_vehicle(self, RID: bytes) -> Receipt | None:
        """IV-F Revoke: set all of the vehicle's leaves to H("0") (one block), remove the index
        set, mark the vehicle revoked. Returns None if it had no pseudonym on the ledger."""
        rec = self.index.record(RID)
        if rec is not None and rec.revoked:
            raise RegistrationError("vehicle already revoked")
        receipt = None
        if rec is not None and rec.pseudonyms:
            receipt = self.registry.revoke_pseudonyms(rec.pseudonyms)
        self.index.mark_revoked(RID)
        return receipt

    def revoke(self, PID: bytes) -> Receipt | None:
        """Revoke the vehicle that owns PID (all of its pseudonyms)."""
        RID = self.index.rid_of(PID)
        if RID is None:
            raise KeyError(PID)
        return self.revoke_vehicle(RID)

    def trace(self, PID: bytes) -> bytes:
        """IV-F Trace: X_v from PID's Register transaction on the ledger, recover s (RG2 path),
        RID = PID XOR H3(s·X_v). Works for revoked pseudonyms too."""
        X_v = ec.decompress(self.registry.registration_tx(PID).X)
        s = scheme.recover_msk(self.record, self._source)
        try:
            return scheme.recover_rid(s, PID, X_v)
        finally:
            del s


def make_system(msg_len: int = DEFAULT_MSG_LEN, key_source: PhysicalKeySource | None = None,
                ledger_path: str | os.PathLike = ":memory:", index_path: str | os.PathLike = ":memory:",
                clock=None):
    """RTA + LocalRegistry on a SQLite ledger, and a LedgerDirectory for vehicles.
    Returns (rta, registry, directory). Each RSU should get its own LedgerDirectory (its own cache)."""
    from .ledger import SQLiteLedger
    from .pseudonym import LedgerDirectory, LocalRegistry
    ledger = SQLiteLedger(ledger_path, **({"clock": clock} if clock else {}))
    registry = LocalRegistry(ledger)
    rta = RTA(registry, key_source, msg_len, RTAIndex(index_path))
    return rta, registry, LedgerDirectory(registry, rta)
