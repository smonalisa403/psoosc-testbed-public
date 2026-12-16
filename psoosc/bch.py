"""Binary BCH codes over GF(2^m), shortened to length n (pure Python + numpy, no C build).

Used by the code-offset fuzzy extractor (``fuzzy.py``). Default parameters (README: Emulated physical-security components):

    primitive BCH(511, 295) over GF(2^9), primitive polynomial x^9 + x^4 + 1,
    deg g(x) = 216, true correction capability t = 26,
    shortened to (n, k, t) = (256, 40, 26): corrects any 26 bit errors in a 256-bit word.

Representation: a word is a Python int, bit i = coefficient of x^i. Positions n..2^m-2 are the
shortened positions and are always zero. Encoding is systematic: message bits occupy
positions n-k..n-1, parity bits positions 0..n-k-1.

Decoding: syndromes (byte lookup tables) -> Berlekamp-Massey -> Chien search over the n used
positions (vectorized with numpy). A decoding failure (more than t errors detected, or an error
locator whose roots are not all in the used positions) raises ``BCHDecodeError``. As for any
bounded-distance decoder, more than t errors can also be *miscorrected* to a different codeword;
the caller (the ch_TA check) detects that.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

PRIM_POLY = {4: 0b10011, 5: 0b100101, 6: 0b1000011, 7: 0b10001001, 8: 0b100011101,
             9: 0b1000010001, 10: 0b10000001001}


class BCHDecodeError(Exception):
    """More errors than the code can correct were detected."""


class GF2m:
    """GF(2^m) with exp/log tables."""

    def __init__(self, m: int) -> None:
        self.m = m
        self.order = (1 << m) - 1  # multiplicative group order, = full code length
        poly = PRIM_POLY[m]
        exp = [0] * (2 * self.order)
        log = [0] * (1 << m)
        x = 1
        for i in range(self.order):
            exp[i] = x
            log[x] = i
            x <<= 1
            if x >> m:
                x ^= poly
        for i in range(self.order, 2 * self.order):
            exp[i] = exp[i - self.order]
        self.exp, self.log = exp, log

    def mul(self, a: int, b: int) -> int:
        if a == 0 or b == 0:
            return 0
        return self.exp[self.log[a] + self.log[b]]

    def inv(self, a: int) -> int:
        return self.exp[self.order - self.log[a]]

    def pow_alpha(self, e: int) -> int:
        return self.exp[e % self.order]


def _clmul(a: int, b: int) -> int:
    """Carry-less product of two GF(2)[x] polynomials as ints."""
    r = 0
    while b:
        if b & 1:
            r ^= a
        a <<= 1
        b >>= 1
    return r


def _clmod(a: int, g: int) -> int:
    """a mod g in GF(2)[x]."""
    dg = g.bit_length() - 1
    while a.bit_length() - 1 >= dg:
        a ^= g << (a.bit_length() - 1 - dg)
    return a


class BCH:
    """Binary narrow-sense BCH code of designed correction ``t_design``, shortened to length ``n``.

    Attributes: ``n`` (word length), ``k`` (message bits), ``t`` (true correction capability,
    which can exceed ``t_design`` when cyclotomic cosets coincide), ``g`` (generator polynomial).
    """

    def __init__(self, m: int = 9, t_design: int = 26, n: int = 256) -> None:
        gf = GF2m(m)
        self.gf = gf
        self.m = m
        self.n_full = gf.order
        # Roots of g: union of the cyclotomic cosets of 1..2*t_design.
        roots: set[int] = set()
        g = 1
        for i in range(1, 2 * t_design + 1):
            if i in roots:
                continue
            coset = self._coset(i)
            roots |= coset
            g = _clmul(g, self._minimal_poly(coset))
        self.g = g
        self.n_minus_k = g.bit_length() - 1
        self.k_full = self.n_full - self.n_minus_k
        # True designed distance: consecutive run of roots alpha^1, alpha^2, ...
        run = 0
        while (run + 1) in roots:
            run += 1
        self.t = run // 2
        if not (self.n_minus_k < n <= self.n_full):
            raise ValueError(f"shortened length n={n} must be in ({self.n_minus_k}, {self.n_full}]")
        self.n = n
        self.k = n - self.n_minus_k
        self._two_t = 2 * self.t
        self._build_syndrome_tables()
        # Chien search: Lambda(alpha^{-i}) for positions i = 0..n-1.
        self._exp_np = np.array(gf.exp, dtype=np.int64)
        self._pos = np.arange(n, dtype=np.int64)

    # ------------------------------------------------------------------ construction
    def _coset(self, i: int) -> set[int]:
        c, x = set(), i % self.n_full
        while x not in c:
            c.add(x)
            x = (2 * x) % self.n_full
        return c

    def _minimal_poly(self, coset: set[int]) -> int:
        """prod_{j in coset} (x - alpha^j); coefficients end up in GF(2)."""
        gf = self.gf
        poly = [1]  # coefficients over GF(2^m), lowest degree first
        for j in sorted(coset):
            a = gf.pow_alpha(j)
            new = [0] * (len(poly) + 1)
            for d, c in enumerate(poly):
                new[d + 1] ^= c
                new[d] ^= gf.mul(c, a)
            poly = new
        if any(c not in (0, 1) for c in poly):
            raise AssertionError("minimal polynomial not binary")
        return sum(c << d for d, c in enumerate(poly))

    def _build_syndrome_tables(self) -> None:
        """T[j][p][b] = contribution of byte value b at byte position p to S_j (odd j only)."""
        gf = self.gf
        nbytes = (self.n + 7) // 8
        self._nbytes = nbytes
        self._odd = list(range(1, self._two_t, 2))
        tables = []
        for j in self._odd:
            per_pos = []
            for p in range(nbytes):
                bit_vals = [gf.pow_alpha(j * (8 * p + bit)) for bit in range(8)]
                tab = [0] * 256
                for b in range(1, 256):
                    low = b & -b
                    tab[b] = tab[b ^ low] ^ bit_vals[low.bit_length() - 1]
                per_pos.append(tab)
            tables.append(per_pos)
        self._tables = tables

    # ------------------------------------------------------------------ encode / decode
    def encode(self, msg: int) -> int:
        """Systematic codeword for a k-bit message."""
        if msg >> self.k:
            raise ValueError("message longer than k bits")
        shifted = msg << self.n_minus_k
        return shifted | _clmod(shifted, self.g)

    def is_codeword(self, c: int) -> bool:
        return c >> self.n == 0 and _clmod(c, self.g) == 0

    def syndromes(self, r: int) -> list[int]:
        """[S_1, ..., S_2t], S_j = r(alpha^j). Even syndromes by S_2j = S_j^2."""
        gf = self.gf
        rb = r.to_bytes(self._nbytes, "little")
        S = [0] * (self._two_t + 1)
        for idx, j in enumerate(self._odd):
            tab = self._tables[idx]
            s = 0
            for p, b in enumerate(rb):
                if b:
                    s ^= tab[p][b]
            S[j] = s
        for j in range(2, self._two_t + 1, 2):
            S[j] = gf.mul(S[j // 2], S[j // 2])
        return S[1:]

    def _berlekamp_massey(self, S: list[int]) -> list[int]:
        """Error-locator polynomial Lambda (lowest degree first)."""
        gf = self.gf
        C, B = [1], [1]
        L, m_, b = 0, 1, 1
        for nn in range(len(S)):
            d = S[nn]
            for i in range(1, L + 1):
                if i < len(C) and C[i]:
                    d ^= gf.mul(C[i], S[nn - i])
            if d == 0:
                m_ += 1
                continue
            coef = gf.mul(d, gf.inv(b))
            T = C[:]
            need = len(B) + m_
            if len(C) < need:
                C = C + [0] * (need - len(C))
            for i, bi in enumerate(B):
                if bi:
                    C[i + m_] ^= gf.mul(coef, bi)
            if 2 * L <= nn:
                L, B, b, m_ = nn + 1 - L, T, d, 1
            else:
                m_ += 1
        while len(C) > 1 and C[-1] == 0:
            C.pop()
        return C

    def decode(self, r: int) -> int:
        """Nearest codeword within distance t of the n-bit word r; BCHDecodeError otherwise."""
        if r >> self.n:
            raise ValueError("word longer than n bits")
        S = self.syndromes(r)
        if not any(S):
            return r
        lam = self._berlekamp_massey(S)
        L = len(lam) - 1
        if L > self.t:
            raise BCHDecodeError(f"error locator degree {L} > t = {self.t}")
        # Chien search: position i is in error iff Lambda(alpha^{-i}) = 0.
        gf = self.gf
        acc = np.zeros(self.n, dtype=np.int64)
        for d, c in enumerate(lam):
            if c:
                e = (gf.log[c] - d * self._pos) % gf.order
                acc ^= self._exp_np[e]
        err_pos = np.flatnonzero(acc == 0)
        if len(err_pos) != L:
            raise BCHDecodeError(f"{len(err_pos)} roots in the used positions, expected {L}")
        for i in err_pos.tolist():
            r ^= 1 << i
        return r


@lru_cache(maxsize=None)
def default_code() -> BCH:
    """Shortened BCH(256, 40, t=26) from BCH(511, 295) over GF(2^9)."""
    return BCH(m=9, t_design=26, n=256)
