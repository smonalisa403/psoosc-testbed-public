"""Distributed Sparse Merkle Tree (DSMT) of pseudonyms (paper Section IV-F; D10).

IV-F: "assign the pseudonym to the first free leaf of the DSMT, hash the leaf, update the
Merkle root" (Register) and "set all of the vehicle's leaves to H("0") and update the root"
(Revoke). Every ledger node (RTA, RSUs) holds the same tree, rebuilt from the transactions in
the hash-chained ledger (``ledger.py``); that replication is the "distributed" part.

Design (D10, docs/DEVIATIONS.md):

* Leaves are addressed by a sequential index (first free leaf), depth 32 (2^32 leaves).
* Domain-separated SHA-256:
      leaf     = SHA-256(0x40 || cat(PID, compress(X_v), compress(R_v)))
      node     = SHA-256(0x41 || left || right)
      EMPTY    = 32 zero bytes                       (a never-used leaf)
      REVOKED  = H("0") = SHA-256(0x40 || "0")       (a revoked leaf)
  ``cat`` length-prefixes every field, so no real leaf input equals the 1-byte string "0".
* Empty-subtree hashes E[0] = EMPTY, E[i+1] = node(E[i], E[i]) are precomputed.
* Revoked leaves are never reused, so the first free leaf is always the next unused index and
  the tree is left-dense: level l holds ceil(n / 2^l) materialized nodes (n = leaves used); every
  node to their right is E[l]. Storage is one bytearray per level (32 B per node).

Proofs list the depth sibling hashes from the leaf up. ``Proof.to_bytes(compressed=True)``
replaces every sibling equal to the empty-subtree hash of its level with one bit of a bitmap.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Sequence

from .encoding import cat

LEAF_TAG = b"\x40"
NODE_TAG = b"\x41"
HASH_LEN = 32
DEFAULT_DEPTH = 32

EMPTY = bytes(HASH_LEN)
REVOKED = hashlib.sha256(LEAF_TAG + b"0").digest()  # H("0")


class ProofDecodeError(ValueError):
    pass


def leaf_hash_enc(PID: bytes, X_enc: bytes, R_enc: bytes) -> bytes:
    """Leaf of a registered pseudonym: SHA-256(0x40 || cat(PID, X_v, R_v)), points compressed."""
    return hashlib.sha256(LEAF_TAG + cat(PID, X_enc, R_enc)).digest()


def node_hash(left: bytes, right: bytes) -> bytes:
    """Internal node: SHA-256(0x41 || left || right)."""
    return hashlib.sha256(NODE_TAG + left + right).digest()


def empty_hashes(depth: int) -> list[bytes]:
    """E[0] = EMPTY, E[i+1] = node(E[i], E[i]) for i < depth."""
    e = [EMPTY]
    for _ in range(depth):
        e.append(node_hash(e[-1], e[-1]))
    return e


_EMPTY_CACHE: dict[int, list[bytes]] = {}


def _empties(depth: int) -> list[bytes]:
    e = _EMPTY_CACHE.get(depth)
    if e is None:
        e = _EMPTY_CACHE[depth] = empty_hashes(depth)
    return e


@dataclass(frozen=True)
class Proof:
    """Merkle path of leaf ``index``: ``siblings[l]`` is the sibling at level l (0 = leaves)."""
    index: int
    siblings: tuple[bytes, ...]

    def to_bytes(self, compressed: bool = True) -> bytes:
        """Full: depth (1 B) || index (4 B) || depth × 32 B.
        Compressed: depth (1 B) || index (4 B) || bitmap (ceil(depth/8) B) || non-empty siblings.
        Bit l of the bitmap (big-endian integer) is set when sibling l is NOT the empty-subtree hash."""
        depth = len(self.siblings)
        head = bytes([depth]) + self.index.to_bytes(4, "big")
        if not compressed:
            return head + b"".join(self.siblings)
        e = _empties(depth)
        bitmap, body = 0, []
        for lvl, s in enumerate(self.siblings):
            if s != e[lvl]:
                bitmap |= 1 << lvl
                body.append(s)
        return head + bitmap.to_bytes((depth + 7) // 8, "big") + b"".join(body)

    @classmethod
    def from_bytes(cls, data: bytes, compressed: bool = True) -> "Proof":
        if len(data) < 5:
            raise ProofDecodeError("proof too short")
        depth, index = data[0], int.from_bytes(data[1:5], "big")
        if not compressed:
            if len(data) != 5 + HASH_LEN * depth:
                raise ProofDecodeError("wrong proof length")
            return cls(index, tuple(data[5 + HASH_LEN * i:5 + HASH_LEN * (i + 1)] for i in range(depth)))
        nb = (depth + 7) // 8
        if len(data) < 5 + nb:
            raise ProofDecodeError("proof too short")
        bitmap = int.from_bytes(data[5:5 + nb], "big")
        if bitmap >> depth:
            raise ProofDecodeError("bitmap has bits above depth")
        e = _empties(depth)
        pos, sibs = 5 + nb, []
        for lvl in range(depth):
            if bitmap >> lvl & 1:
                if pos + HASH_LEN > len(data):
                    raise ProofDecodeError("proof too short")
                sibs.append(data[pos:pos + HASH_LEN])
                pos += HASH_LEN
            else:
                sibs.append(e[lvl])
        if pos != len(data):
            raise ProofDecodeError("trailing bytes in proof")
        return cls(index, tuple(sibs))


def root_from_proof(index: int, leaf: bytes, siblings: Sequence[bytes]) -> bytes:
    h = leaf
    for lvl, s in enumerate(siblings):
        h = node_hash(s, h) if (index >> lvl) & 1 else node_hash(h, s)
    return h


def verify(root: bytes, index: int, leaf: bytes, proof: Proof, depth: int = DEFAULT_DEPTH) -> bool:
    """IV-F Validate: does ``leaf`` sit at ``index`` under ``root``?

    Rejects a proof for another index, a sibling count other than ``depth`` and an index
    outside the tree."""
    if proof.index != index or not 0 <= index < (1 << depth) or len(proof.siblings) != depth:
        return False
    if len(leaf) != HASH_LEN or any(len(s) != HASH_LEN for s in proof.siblings):
        return False
    return root_from_proof(index, leaf, proof.siblings) == root


class DSMTFullError(Exception):
    pass


class DSMT:
    """Left-dense sparse Merkle tree; see the module docstring."""

    def __init__(self, depth: int = DEFAULT_DEPTH) -> None:
        if not 1 <= depth <= 32:
            raise ValueError("depth must be in 1..32 (indices are encoded on 4 bytes)")
        self.depth = depth
        self.E = _empties(depth)
        self.levels: list[bytearray] = [bytearray() for _ in range(depth + 1)]
        self.n = 0  # leaves used = index of the first free leaf

    # ---------------------------------------------------------------- reading
    def _node(self, lvl: int, i: int) -> bytes:
        lv = self.levels[lvl]
        o = HASH_LEN * i
        if o < len(lv):
            return bytes(lv[o:o + HASH_LEN])
        return self.E[lvl]

    @property
    def root(self) -> bytes:
        return self._node(self.depth, 0)

    def leaf(self, index: int) -> bytes:
        self._check_index(index)
        return self._node(0, index)

    def memory_bytes(self) -> int:
        """Bytes held in node storage (excludes Python object overhead)."""
        return sum(len(lv) for lv in self.levels)

    # ---------------------------------------------------------------- writing
    def _set(self, lvl: int, i: int, h: bytes) -> None:
        lv = self.levels[lvl]
        o = HASH_LEN * i
        if o == len(lv):
            lv += h
        else:
            lv[o:o + HASH_LEN] = h

    def _rehash_path(self, index: int) -> None:
        i = index
        for lvl in range(self.depth):
            p = i >> 1
            self._set(lvl + 1, p, node_hash(self._node(lvl, 2 * p), self._node(lvl, 2 * p + 1)))
            i = p

    def insert(self, leaf: bytes) -> int:
        """IV-F Register: put ``leaf`` at the first free leaf, update the root; return the index."""
        if len(leaf) != HASH_LEN:
            raise ValueError("leaf must be 32 bytes")
        if self.n >= 1 << self.depth:
            raise DSMTFullError("no free leaf")
        index = self.n
        self.n += 1
        self._set(0, index, leaf)
        self._rehash_path(index)
        return index

    def update(self, index: int, leaf: bytes) -> None:
        """Replace a used leaf (IV-F Revoke sets it to REVOKED) and update the root."""
        self._check_index(index)
        if len(leaf) != HASH_LEN:
            raise ValueError("leaf must be 32 bytes")
        self._set(0, index, leaf)
        self._rehash_path(index)

    def truncate(self, n: int) -> None:
        """Forget every leaf at index >= n (undo of inserts; used by benchmark rollback)."""
        if not 0 <= n <= self.n:
            raise ValueError("n out of range")
        self.n = n
        for lvl in range(self.depth + 1):
            keep = -(-n // (1 << lvl)) if n else 0
            del self.levels[lvl][HASH_LEN * keep:]
        if n:
            self._rehash_path(n - 1)

    @classmethod
    def from_leaves(cls, leaves: Sequence[bytes], depth: int = DEFAULT_DEPTH) -> "DSMT":
        """Build bottom-up in O(n) hashes (used when a node restarts and replays the ledger)."""
        t = cls(depth)
        if len(leaves) > 1 << depth:
            raise DSMTFullError("too many leaves")
        t.n = len(leaves)
        t.levels[0] = bytearray(b"".join(leaves))
        for lvl in range(depth):
            cur, E = t.levels[lvl], t.E[lvl]
            cnt = len(cur) // HASH_LEN
            nxt = bytearray()
            for p in range((cnt + 1) // 2):
                o = 2 * p * HASH_LEN
                left = bytes(cur[o:o + HASH_LEN])
                right = bytes(cur[o + HASH_LEN:o + 2 * HASH_LEN]) if 2 * p + 1 < cnt else E
                nxt += node_hash(left, right)
            t.levels[lvl + 1] = nxt
        return t

    # ---------------------------------------------------------------- proofs
    def _check_index(self, index: int) -> None:
        if not 0 <= index < self.n:
            raise IndexError(f"leaf {index} is not used (used: {self.n})")

    def prove(self, index: int) -> Proof:
        """Merkle path of any leaf in [0, 2^depth): a used leaf (member or revoked) or an EMPTY one."""
        if not 0 <= index < 1 << self.depth:
            raise IndexError("index outside the tree")
        sibs = []
        i = index
        for lvl in range(self.depth):
            sibs.append(self._node(lvl, i ^ 1))
            i >>= 1
        return Proof(index, tuple(sibs))

    def prove_member(self, index: int, leaf: bytes) -> Proof:
        """Membership proof of a registered pseudonym's leaf."""
        if self.leaf(index) != leaf:
            raise ValueError("leaf does not hold this pseudonym")
        return self.prove(index)

    def prove_revoked(self, index: int) -> Proof:
        """Proof that leaf ``index`` is H("0")."""
        if self.leaf(index) != REVOKED:
            raise ValueError("leaf is not revoked")
        return self.prove(index)

    def prove_empty(self, index: int) -> Proof:
        """Non-membership: proof that leaf ``index`` has never been used (EMPTY)."""
        if index < self.n:
            raise ValueError("leaf is in use")
        return self.prove(index)
