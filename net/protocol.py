"""Length-prefixed TCP framing shared by the Mac servers (RTA, RSU) and the vehicle client.

Frame = 4-byte big-endian length L || 1-byte message type || payload (L - 1 bytes).
The ciphertext gamma travels unchanged as ``Ciphertext.to_bytes()`` inside a GAMMA frame,
so the framing adds 5 bytes per message.

Two services run on the laptop (net/mac_servers.py), each on its own port:

RSU port (default 5555), request -> reply:
    HELLO   mode (1 B: 0 faithful, 1 optimized)
            -> P_pub (33) || |m| (2) || ΔT ms (4) || ID_rsu (16) || X_rsu (33) || R_rsu (33) || server time ms (8)
    GAMMA   ciphertext bytes                          -> outcome (1 B) || t_rsu ns (8 B)

RTA port (default 5556):
    RG1     RG1Request bytes (PID || X_v)            -> PartialKeyResponse bytes (R_v || mu_v) || t_rta ns (8)
    PUBLISH PID (16) || X_v (33) || R_v (33)         -> leaf (8) || height (8) || t_rta ns (8) || root
    REVOKE  PID (16)                                  -> height (8) || t_rta ns (8) || root
                                                        (height 0 and empty root: no pseudonym on the ledger)
    TRACE   PID (16)                                  -> RID (16) || t_rta ns (8)

Both ports:
    TIME    (empty)                                   -> server unix time in ns (8)   (clock sync)
    STATUS  (empty)                                   -> JSON (server environment record)
    ERROR   is a reply only: UTF-8 reason.

The t_* trailers are measurement instrumentation (the server-side processing time); they are not part
of the scheme's messages, whose sizes are those of psoosc/encoding.py.
"""

from __future__ import annotations

import socket
import struct

HELLO, RG1, PUBLISH, GAMMA, STATUS, OK, ERROR, TIME, REVOKE, TRACE = range(1, 11)
TYPE_NAMES = {HELLO: "HELLO", RG1: "RG1", PUBLISH: "PUBLISH", GAMMA: "GAMMA", STATUS: "STATUS", OK: "OK",
              ERROR: "ERROR", TIME: "TIME", REVOKE: "REVOKE", TRACE: "TRACE"}
MODES = ("faithful", "optimized")
OUTCOMES = ("accept", "malformed", "stale", "replay", "unknown_pid", "revoked", "invalid")

HEADER = struct.Struct(">IB")
FRAME_OVERHEAD = HEADER.size  # 5 B
MAX_FRAME = 1 << 20
DEFAULT_PORT = 5555      # RSU
DEFAULT_RTA_PORT = 5556  # RTA
T_LEN = 8                # server-time trailer (ns, big-endian)


class ProtocolError(Exception):
    pass


def frame(mtype: int, payload: bytes = b"") -> bytes:
    """Encode one frame."""
    return HEADER.pack(len(payload) + 1, mtype) + payload


def _recv_exactly(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("connection closed")
        buf += chunk
    return bytes(buf)


def recv_msg(sock: socket.socket) -> tuple[int, bytes]:
    """Read one frame; returns (type, payload)."""
    length, mtype = HEADER.unpack(_recv_exactly(sock, HEADER.size))
    if not 1 <= length <= MAX_FRAME:
        raise ProtocolError(f"bad frame length {length}")
    return mtype, _recv_exactly(sock, length - 1) if length > 1 else b""


def send_msg(sock: socket.socket, mtype: int, payload: bytes = b"") -> None:
    sock.sendall(frame(mtype, payload))


def tune(sock: socket.socket) -> None:
    """TCP_NODELAY: without it Nagle's algorithm and delayed ACKs add tens of ms per message."""
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
