"""Hash-chained ledger (paper Section IV-F "append a block"; D10).

Each IV-F operation (Register, Revoke) and each RSU registration (RG4) appends one block.
A block header is

    height (8 B) || prev_hash (32 B) || ts_ms (8 B) || dsmt_root (32 B) || tx_root (32 B)   = 112 B

block_hash = SHA-256(0x42 || header); tx_hash = SHA-256(0x43 || tx); tx_root is the binary Merkle
root of the tx hashes (node = SHA-256(0x44 || l || r), an odd last node is promoted).
Blocks are numbered from 1; block 1 has prev_hash = 32 zero bytes.

``Ledger`` is the interface a Hyperledger Fabric client can implement later (M7).
``SQLiteLedger`` is the local implementation: table ``blocks`` is the chain itself; the tables
``pseudonyms`` and ``rsus`` are a derived world state (like Fabric's state database), rebuildable
from the blocks and never trusted by verifiers: a pseudonym read from it is checked with a
Merkle proof against the latest root, and full-chain verification recomputes everything.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import sqlite3
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterator, Sequence, Union

from . import dsmt
from .encoding import ID_LEN, cat

BLOCK_TAG, TX_TAG, TXNODE_TAG = b"\x42", b"\x43", b"\x44"
HEADER_LEN = 8 + 32 + 8 + 32 + 32
GENESIS_PREV = bytes(32)
POINT_LEN = 33
LEAF_LEN = 4
#: SQLite page cache per connection (D10, "tuned"): 64 MB. None = SQLite's default (2000 KiB).
DEFAULT_CACHE_MB = 64


def configure_sqlite(db, path: str, cache_mb: int | None) -> None:
    """WAL + synchronous=NORMAL for files (D10) and the page-cache size (None = SQLite default)."""
    if path != ":memory:":
        db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    if cache_mb is not None:
        db.execute(f"PRAGMA cache_size=-{int(cache_mb) * 1024}")  # negative = KiB


class ChainError(Exception):
    """Full-chain verification failed."""


class LedgerError(Exception):
    pass


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


# --------------------------------------------------------------------- transactions

@dataclass(frozen=True)
class RegPseudonymTx:
    """IV-F Register: pseudonym (PID, X_v, R_v) at DSMT leaf ``leaf``."""
    PID: bytes
    X: bytes  # SEC1 compressed
    R: bytes
    leaf: int
    KIND = 1

    def to_bytes(self) -> bytes:
        return bytes([self.KIND]) + cat(self.PID, self.X, self.R, self.leaf.to_bytes(LEAF_LEN, "big"))


@dataclass(frozen=True)
class RevokeTx:
    """IV-F Revoke: every listed leaf is set to H("0"). Lists (PID, leaf) pairs, never the RID."""
    items: tuple[tuple[bytes, int], ...]
    KIND = 2

    def to_bytes(self) -> bytes:
        fields = []
        for PID, leaf in self.items:
            fields += [PID, leaf.to_bytes(LEAF_LEN, "big")]
        return bytes([self.KIND]) + cat(*fields)


@dataclass(frozen=True)
class RegRsuTx:
    """RG4: (ID_rsu, X_rsu, R_rsu). RSUs are ledger entries but not DSMT leaves (D10)."""
    ID: bytes
    X: bytes
    R: bytes
    KIND = 3

    def to_bytes(self) -> bytes:
        return bytes([self.KIND]) + cat(self.ID, self.X, self.R)


Tx = Union[RegPseudonymTx, RevokeTx, RegRsuTx]


def _split_cat(data: bytes) -> list[bytes]:
    out, i = [], 0
    while i < len(data):
        if i + 2 > len(data):
            raise LedgerError("truncated field")
        n = int.from_bytes(data[i:i + 2], "big")
        if i + 2 + n > len(data):
            raise LedgerError("truncated field")
        out.append(data[i + 2:i + 2 + n])
        i += 2 + n
    return out


def decode_tx(data: bytes) -> Tx:
    if not data:
        raise LedgerError("empty tx")
    kind, f = data[0], _split_cat(data[1:])
    if kind == RegPseudonymTx.KIND:
        if [len(x) for x in f] != [ID_LEN, POINT_LEN, POINT_LEN, LEAF_LEN]:
            raise LedgerError("bad register tx")
        return RegPseudonymTx(f[0], f[1], f[2], int.from_bytes(f[3], "big"))
    if kind == RevokeTx.KIND:
        if not f or len(f) % 2 or any(len(f[i]) != ID_LEN or len(f[i + 1]) != LEAF_LEN
                                      for i in range(0, len(f), 2)):
            raise LedgerError("bad revoke tx")
        return RevokeTx(tuple((f[i], int.from_bytes(f[i + 1], "big")) for i in range(0, len(f), 2)))
    if kind == RegRsuTx.KIND:
        if [len(x) for x in f] != [ID_LEN, POINT_LEN, POINT_LEN]:
            raise LedgerError("bad RSU tx")
        return RegRsuTx(f[0], f[1], f[2])
    raise LedgerError(f"unknown tx kind {kind}")


def tx_hash(tx_bytes: bytes) -> bytes:
    return hashlib.sha256(TX_TAG + tx_bytes).digest()


def tx_root(tx_bytes: Sequence[bytes]) -> bytes:
    """Binary Merkle root of the tx hashes (32 zero bytes for no tx)."""
    level = [tx_hash(t) for t in tx_bytes]
    if not level:
        return bytes(32)
    while len(level) > 1:
        nxt = [hashlib.sha256(TXNODE_TAG + level[i] + level[i + 1]).digest()
               for i in range(0, len(level) - 1, 2)]
        if len(level) % 2:
            nxt.append(level[-1])
        level = nxt
    return level[0]


def encode_body(tx_bytes: Sequence[bytes]) -> bytes:
    return cat(*tx_bytes)


def decode_body(body: bytes) -> list[bytes]:
    return _split_cat(body)


# --------------------------------------------------------------------- blocks

@dataclass(frozen=True)
class Block:
    height: int
    prev_hash: bytes
    ts_ms: int
    dsmt_root: bytes
    tx_root: bytes
    body: bytes  # encode_body(tx bytes)

    def header(self) -> bytes:
        return (self.height.to_bytes(8, "big") + self.prev_hash + self.ts_ms.to_bytes(8, "big")
                + self.dsmt_root + self.tx_root)

    @property
    def hash(self) -> bytes:
        return hashlib.sha256(BLOCK_TAG + self.header()).digest()

    @property
    def tx_bytes(self) -> list[bytes]:
        return decode_body(self.body)

    @property
    def txs(self) -> list[Tx]:
        return [decode_tx(t) for t in self.tx_bytes]

    def size_bytes(self) -> int:
        """Serialized size: header + block hash + body."""
        return HEADER_LEN + 32 + len(self.body)


# --------------------------------------------------------------------- interface

class Ledger(ABC):
    """Append-only hash-chained ledger (implemented locally by SQLiteLedger, by Fabric in M7)."""

    @abstractmethod
    def append(self, txs: Sequence[Tx], dsmt_root: bytes) -> Block: ...

    @property
    @abstractmethod
    def height(self) -> int:
        """Number of blocks (= height of the head block; 0 when empty)."""

    @abstractmethod
    def head(self) -> Block | None: ...

    @abstractmethod
    def block(self, height: int) -> Block: ...

    @abstractmethod
    def iter_blocks(self, start: int = 1) -> Iterator[Block]:
        """Blocks ``start``, ``start+1``, ... up to the head."""

    def blocks_since(self, height: int) -> Iterator[Block]:
        """Blocks after ``height``."""
        return self.iter_blocks(height + 1)

    @abstractmethod
    def pseudonym(self, PID: bytes) -> "PseudonymRow | None":
        """World-state row for PID (derived; verifiers check it against a Merkle proof)."""

    @abstractmethod
    def rsu(self, ID_rsu: bytes) -> "RsuRow | None": ...

    def verify_chain(self, replay: bool = True, depth: int = dsmt.DEFAULT_DEPTH) -> int:
        """Full-chain verification; returns the number of blocks checked, raises ChainError.

        Links: consecutive heights from 1, prev_hash = hash of the previous block, tx_root
        recomputed from the body, non-decreasing timestamps, every tx decodes.
        replay=True also rebuilds the DSMT from the transactions and checks every block's root:
        registrations must use the first free leaf, revocations must name a registered,
        not yet revoked (PID, leaf) pair."""
        prev, prev_ts, h = GENESIS_PREV, -1, 0
        tree = dsmt.DSMT(depth) if replay else None
        leaf_of: dict[bytes, int] = {}
        revoked: set[int] = set()
        for b in self.iter_blocks():
            h += 1
            if b.height != h:
                raise ChainError(f"block {h}: height {b.height}")
            if b.prev_hash != prev:
                raise ChainError(f"block {h}: prev_hash does not match block {h - 1}")
            if b.ts_ms < prev_ts:
                raise ChainError(f"block {h}: timestamp goes back")
            try:
                raw = b.tx_bytes
                txs = [decode_tx(t) for t in raw]
            except LedgerError as exc:
                raise ChainError(f"block {h}: {exc}") from exc
            if tx_root(raw) != b.tx_root:
                raise ChainError(f"block {h}: tx_root mismatch")
            if replay:
                for tx in txs:
                    if isinstance(tx, RegPseudonymTx):
                        if tx.leaf != tree.n or tx.PID in leaf_of:
                            raise ChainError(f"block {h}: bad register (leaf {tx.leaf})")
                        tree.insert(dsmt.leaf_hash_enc(tx.PID, tx.X, tx.R))
                        leaf_of[tx.PID] = tx.leaf
                    elif isinstance(tx, RevokeTx):
                        for PID, leaf in tx.items:
                            if leaf_of.get(PID) != leaf or leaf in revoked:
                                raise ChainError(f"block {h}: bad revoke (leaf {leaf})")
                            tree.update(leaf, dsmt.REVOKED)
                            revoked.add(leaf)
                if tree.root != b.dsmt_root:
                    raise ChainError(f"block {h}: DSMT root mismatch")
            prev, prev_ts = b.hash, b.ts_ms
        if h != self.height:
            raise ChainError(f"chain has {h} blocks, head says {self.height}")
        head = self.head()
        if head is not None and head.hash != prev:
            raise ChainError("head hash mismatch")
        return h


@dataclass(frozen=True)
class PseudonymRow:
    PID: bytes
    leaf: int
    X: bytes
    R: bytes
    reg_height: int
    revoked_height: int | None

    @property
    def revoked(self) -> bool:
        return self.revoked_height is not None


@dataclass(frozen=True)
class RsuRow:
    ID: bytes
    X: bytes
    R: bytes
    height: int


# --------------------------------------------------------------------- SQLite

_SCHEMA = """
CREATE TABLE IF NOT EXISTS blocks(height INTEGER PRIMARY KEY, hash BLOB NOT NULL, prev_hash BLOB NOT NULL,
    ts INTEGER NOT NULL, root BLOB NOT NULL, tx_root BLOB NOT NULL, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS pseudonyms(PID BLOB PRIMARY KEY, leaf INTEGER NOT NULL UNIQUE, X BLOB NOT NULL,
    R BLOB NOT NULL, reg_height INTEGER NOT NULL, revoked_height INTEGER);
CREATE TABLE IF NOT EXISTS rsus(ID BLOB PRIMARY KEY, X BLOB NOT NULL, R BLOB NOT NULL, height INTEGER NOT NULL);
"""


class SQLiteLedger(Ledger):
    """Local ledger in one SQLite file (WAL, synchronous=NORMAL, 64 MB page cache; D10).
    ``":memory:"`` for tests. ``cache_mb=None`` keeps SQLite's default cache (2000 KiB)."""

    def __init__(self, path: str | os.PathLike = ":memory:", clock=_now_ms,
                 cache_mb: int | None = DEFAULT_CACHE_MB) -> None:
        self.path = str(path)
        self.clock = clock
        self.cache_mb = cache_mb
        self.db = sqlite3.connect(self.path, isolation_level=None)
        configure_sqlite(self.db, self.path, cache_mb)
        self.db.executescript(_SCHEMA)
        self._bulk = 0
        self._head: Block | None = None
        self._load_head()

    def close(self) -> None:
        self.db.close()

    def _load_head(self) -> None:
        row = self.db.execute("SELECT height, prev_hash, ts, root, tx_root, body FROM blocks "
                              "ORDER BY height DESC LIMIT 1").fetchone()
        self._head = Block(*row) if row else None

    # ---------------------------------------------------------------- writing
    @contextlib.contextmanager
    def bulk(self):
        """Group many appends in one SQLite transaction (population of large ledgers)."""
        if self._bulk == 0:
            self.db.execute("BEGIN")
        self._bulk += 1
        try:
            yield self
        except BaseException:
            self._bulk -= 1
            if self._bulk == 0:
                self.db.execute("ROLLBACK")
                self._load_head()
            raise
        self._bulk -= 1
        if self._bulk == 0:
            self.db.execute("COMMIT")

    def append(self, txs: Sequence[Tx], dsmt_root: bytes) -> Block:
        raw = [t.to_bytes() for t in txs]
        head = self._head
        h = head.height + 1 if head else 1
        ts = max(self.clock(), head.ts_ms if head else 0)
        b = Block(h, head.hash if head else GENESIS_PREV, ts, dsmt_root, tx_root(raw), encode_body(raw))
        db = self.db
        own = self._bulk == 0
        if own:
            db.execute("BEGIN")
        try:
            db.execute("INSERT INTO blocks VALUES (?,?,?,?,?,?,?)",
                       (h, b.hash, b.prev_hash, ts, dsmt_root, b.tx_root, b.body))
            for tx in txs:
                if isinstance(tx, RegPseudonymTx):
                    db.execute("INSERT INTO pseudonyms VALUES (?,?,?,?,?,NULL)",
                               (tx.PID, tx.leaf, tx.X, tx.R, h))
                elif isinstance(tx, RevokeTx):
                    for PID, leaf in tx.items:
                        cur = db.execute("UPDATE pseudonyms SET revoked_height=? WHERE PID=? AND leaf=? "
                                         "AND revoked_height IS NULL", (h, PID, leaf))
                        if cur.rowcount != 1:
                            raise LedgerError("revoke of an unknown or revoked pseudonym")
                elif isinstance(tx, RegRsuTx):
                    db.execute("INSERT INTO rsus VALUES (?,?,?,?)", (tx.ID, tx.X, tx.R, h))
            if own:
                db.execute("COMMIT")
        except BaseException:
            if own:
                db.execute("ROLLBACK")
            raise
        self._head = b
        return b

    def _truncate(self, height: int) -> None:
        """Bench/test only: drop every block above ``height`` and undo its world-state changes."""
        db = self.db
        own = self._bulk == 0
        if own:
            db.execute("BEGIN")
        db.execute("DELETE FROM blocks WHERE height > ?", (height,))
        db.execute("DELETE FROM pseudonyms WHERE reg_height > ?", (height,))
        db.execute("UPDATE pseudonyms SET revoked_height = NULL WHERE revoked_height > ?", (height,))
        db.execute("DELETE FROM rsus WHERE height > ?", (height,))
        if own:
            db.execute("COMMIT")
        self._load_head()

    # ---------------------------------------------------------------- reading
    @property
    def height(self) -> int:
        return self._head.height if self._head else 0

    def head(self) -> Block | None:
        return self._head

    def block(self, height: int) -> Block:
        row = self.db.execute("SELECT height, prev_hash, ts, root, tx_root, body FROM blocks WHERE height=?",
                              (height,)).fetchone()
        if row is None:
            raise KeyError(height)
        return Block(*row)

    def iter_blocks(self, start: int = 1) -> Iterator[Block]:
        cur = self.db.execute("SELECT height, prev_hash, ts, root, tx_root, body FROM blocks "
                              "WHERE height >= ? ORDER BY height", (start,))
        for row in cur:
            yield Block(*row)

    def stored_hash(self, height: int) -> bytes:
        return self.db.execute("SELECT hash FROM blocks WHERE height=?", (height,)).fetchone()[0]

    def pseudonym(self, PID: bytes) -> PseudonymRow | None:
        row = self.db.execute("SELECT PID, leaf, X, R, reg_height, revoked_height FROM pseudonyms WHERE PID=?",
                              (PID,)).fetchone()
        return PseudonymRow(*row) if row else None

    def rsu(self, ID_rsu: bytes) -> RsuRow | None:
        row = self.db.execute("SELECT ID, X, R, height FROM rsus WHERE ID=?", (ID_rsu,)).fetchone()
        return RsuRow(*row) if row else None

    def leaves(self) -> list[bytes]:
        """Current DSMT leaves in index order, from the world state (node restart)."""
        out = []
        for PID, leaf, X, R, rev in self.db.execute(
                "SELECT PID, leaf, X, R, revoked_height FROM pseudonyms ORDER BY leaf"):
            if leaf != len(out):
                raise LedgerError("world state has a gap in the leaf indices")
            out.append(dsmt.REVOKED if rev is not None else dsmt.leaf_hash_enc(PID, X, R))
        return out

    def size_bytes(self) -> int:
        """Bytes on disk after a WAL checkpoint: database file + WAL (the -shm index is not data).
        page_count × page_size for ":memory:"."""
        if self.path == ":memory:":
            pc = self.db.execute("PRAGMA page_count").fetchone()[0]
            ps = self.db.execute("PRAGMA page_size").fetchone()[0]
            return pc * ps
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        total = os.path.getsize(self.path)
        for suffix in ("-wal",):
            p = self.path + suffix
            if os.path.exists(p):
                total += os.path.getsize(p)
        return total
