"""Per-connection SQLite page-cache counters (sqlite3_db_status) and process block-I/O counters,
for diagnostics only (bench_dsmt --count-pages). Never used inside timed loops.

Python's ``sqlite3`` module does not expose ``sqlite3_db_status``. The C function is called through
ctypes on the library the ``_sqlite3`` extension uses (statically linked in python.org builds,
dynamically elsewhere; ``dlsym`` on the extension's handle finds it in both cases). The ``sqlite3*``
handle is the first field after ``PyObject_HEAD`` in CPython's ``pysqlite_Connection``; the handle is
accepted only if ``sqlite3_db_filename`` on it returns the connection's own file, otherwise the
counters are reported as unavailable (None).
"""

from __future__ import annotations

import ctypes
import os
import resource
import sys

CACHE_HIT, CACHE_MISS, CACHE_WRITE = 7, 8, 9   # SQLITE_DBSTATUS_CACHE_{HIT,MISS,WRITE}

try:
    import _sqlite3

    _lib = ctypes.CDLL(_sqlite3.__file__)
    _lib.sqlite3_db_status.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int),
                                       ctypes.POINTER(ctypes.c_int), ctypes.c_int]
    _lib.sqlite3_db_filename.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    _lib.sqlite3_db_filename.restype = ctypes.c_char_p
except (ImportError, OSError, AttributeError):  # pragma: no cover
    _lib = None

_HEAD = ctypes.sizeof(ctypes.c_ssize_t) + ctypes.sizeof(ctypes.c_void_p)  # PyObject_HEAD (non-debug build)


class PageCounter:
    """Cache hits / misses / page writes of one sqlite3.Connection since the last ``read()``."""

    def __init__(self, conn, path: str | os.PathLike) -> None:
        self.handle = None
        if _lib is None or hasattr(sys, "gettotalrefcount"):   # debug builds have a larger head
            return
        h = ctypes.c_void_p.from_address(id(conn) + _HEAD).value
        name = _lib.sqlite3_db_filename(h, b"main") if h else None
        if name and os.path.realpath(name.decode()) == os.path.realpath(os.fspath(path)):
            self.handle = h
            self.read()

    @property
    def available(self) -> bool:
        return self.handle is not None

    def _get(self, op: int) -> int:
        cur, hi = ctypes.c_int(), ctypes.c_int()
        if _lib.sqlite3_db_status(self.handle, op, ctypes.byref(cur), ctypes.byref(hi), 1) != 0:
            raise RuntimeError("sqlite3_db_status failed")
        return cur.value

    def read(self) -> dict[str, int | None]:
        """Counters since the previous read (they are reset by reading)."""
        if not self.available:
            return {"hit": None, "miss": None, "write": None}
        return {"hit": self._get(CACHE_HIT), "miss": self._get(CACHE_MISS), "write": self._get(CACHE_WRITE)}


def io_counters() -> dict[str, int]:
    """Process block input/output operations (physical I/O, not OS page-cache hits) and page faults."""
    r = resource.getrusage(resource.RUSAGE_SELF)
    return {"inblock": r.ru_inblock, "oublock": r.ru_oublock, "majflt": r.ru_majflt, "minflt": r.ru_minflt}
