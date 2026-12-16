"""Laptop side of the testbed: the RTA service and the RSU service, each on its own TCP port.

    python -m net.mac_servers [--host 0.0.0.0] [--rsu-port 5555] [--rta-port 5556]
                              [--msg-len 100] [--delta-t 2000] [--quiet] [--summary FILE.json]
                              [--demo [--ip-label IP]]

--demo is the evidence mode for the paper's console figures (net/demo.py): short timestamped lines per
protocol step. It is console-only; never run benchmarks against --demo servers.

(scripts/mac_start_servers.sh wraps this with caffeinate, the IP printout and a log file.)

Both services run in ONE process and ONE thread: a ``selectors`` loop over the two listening sockets
and every open connection. The RSU objects and the SQLite ledger are not thread-safe, and the
one-thread design adds no hand-off latency between receiving a ciphertext and Un-SignCrypting it.
Requests are handled one at a time, in arrival order; several vehicles can stay connected at once.

The services share the local SQLite ledger (the stand-in for the M7 blockchain): the RTA writes
Register/Revoke blocks, and each RSU reads it through its own proof-checked LedgerDirectory.

Each request's console line is printed after its reply has been sent, so printing is not part of any
measured time. Ctrl-C stops the servers and prints (and with --summary writes) a summary.
"""

from __future__ import annotations

import argparse
import json
import selectors
import signal
import socket
import struct
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from psoosc.encoding import DEFAULT_MSG_LEN
from psoosc.rsu import DEFAULT_DELTA_T_MS
from scripts.env_report import collect_env, on_ac_power, power_events_since

from . import protocol as p
from .rsu_server import RSUService
from .rta_server import RTAService


def _ts() -> str:
    t = time.time()
    return time.strftime("%H:%M:%S", time.localtime(t)) + f".{int(t * 1000) % 1000:03d}"


class MacServers:
    """RTA (port ``rta_port``) + RSU (port ``rsu_port``). Build it in the thread that will serve it."""

    def __init__(self, host: str = "0.0.0.0", rsu_port: int = p.DEFAULT_PORT,
                 rta_port: int = p.DEFAULT_RTA_PORT, msg_len: int = DEFAULT_MSG_LEN,
                 delta_T_ms: int = DEFAULT_DELTA_T_MS, quiet: bool = False,
                 rta_cls=RTAService, rsu_cls=RSUService) -> None:
        self.quiet = quiet
        self.started = datetime.now().astimezone().replace(microsecond=0)
        self._stop = threading.Event()
        self.rta = rta_cls(msg_len, self.log)
        self.rsu = rsu_cls(self.rta, self.log, delta_T_ms)
        self.params = self.rta.params
        self.delta_T_ms = delta_T_ms
        self.errors = 0
        self.connections = 0
        self.sel = selectors.DefaultSelector()
        self._listeners: list[socket.socket] = []
        ports = {}
        for service, port in ((self.rsu, rsu_port), (self.rta, rta_port)):
            ls = socket.create_server((host, port), backlog=64)
            ls.setblocking(False)
            self.sel.register(ls, selectors.EVENT_READ, ("listen", service, None))
            self._listeners.append(ls)
            ports[service.role] = ls.getsockname()[1]
        self.rsu_port, self.rta_port = ports["RSU"], ports["RTA"]
        self.host = host
        self.log("SRV", f"listening on {host}: RSU port {self.rsu_port}, RTA port {self.rta_port} "
                        f"(|m| = {msg_len} B, dT = {delta_T_ms} ms)")

    # ------------------------------------------------------------------ console
    def log(self, role: str, msg: str) -> None:
        if not self.quiet:
            print(f"[{_ts()}] {role:<3} | {msg}", flush=True)

    # ------------------------------------------------------------------ loop
    def serve_forever(self, poll_interval: float = 0.2) -> None:
        try:
            while not self._stop.is_set():
                for key, _ in self.sel.select(poll_interval):
                    kind, service, state = key.data
                    if kind == "listen":
                        self._accept(key.fileobj, service)
                    else:
                        self._readable(key.fileobj, service, state)
        finally:
            self._close_all()

    def shutdown(self) -> None:
        self._stop.set()

    def _accept(self, ls: socket.socket, service) -> None:
        try:
            conn, addr = ls.accept()
        except (BlockingIOError, OSError):
            return
        conn.setblocking(True)
        p.tune(conn)
        self.connections += 1
        state = {"buf": bytearray(), "peer": f"{addr[0]}:{addr[1]}"}
        self.sel.register(conn, selectors.EVENT_READ, ("conn", service, state))
        self.log(service.role, f"connection from {state['peer']}")

    def _drop(self, sock: socket.socket, service, state, why: str = "closed") -> None:
        try:
            self.sel.unregister(sock)
        except (KeyError, ValueError):
            pass
        sock.close()
        self.log(service.role, f"connection from {state['peer']} {why}")

    def _readable(self, sock: socket.socket, service, state) -> None:
        try:
            data = sock.recv(1 << 16)
        except OSError:
            data = b""
        if not data:
            self._drop(sock, service, state)
            return
        buf = state["buf"]
        buf += data
        while len(buf) >= p.HEADER.size:
            length, mtype = p.HEADER.unpack_from(buf)
            if not 1 <= length <= p.MAX_FRAME:
                self._drop(sock, service, state, f"dropped (bad frame length {length})")
                return
            if len(buf) < 4 + length:
                break
            payload = bytes(buf[p.HEADER.size:4 + length])
            del buf[:4 + length]
            if not self._dispatch(sock, service, state, mtype, payload):
                self._drop(sock, service, state, "closed (send failed)")
                return

    def _dispatch(self, sock, service, state, mtype: int, payload: bytes) -> bool:
        line = None
        try:
            if mtype == p.TIME:
                reply = struct.pack(">Q", time.time_ns())
            elif mtype == p.STATUS:
                reply = json.dumps(self.status()).encode()
            else:
                reply, line = service.handle(state, mtype, payload)
            rtype = p.OK
        except Exception as exc:  # any failure becomes an ERROR reply; the server keeps running
            self.errors += 1
            rtype, reply = p.ERROR, f"{type(exc).__name__}: {exc}".encode()
            line = f"rejected {p.TYPE_NAMES.get(mtype, mtype)} from {state['peer']}: {type(exc).__name__}: {exc}"
            if not isinstance(exc, (ValueError, KeyError, LookupError)) and type(exc).__name__ not in (
                    "RegistrationError", "DecodeError", "RegistryError", "MskError"):
                traceback.print_exc()
        try:
            p.send_msg(sock, rtype, reply)
        except OSError:
            return False
        if line:
            self.log(service.role, line)
        return True

    def _close_all(self) -> None:
        for key in list(self.sel.get_map().values()):
            try:
                key.fileobj.close()
            except OSError:
                pass
        self.sel.close()

    # ------------------------------------------------------------------ status
    def status(self) -> dict:
        return {"env": collect_env({"role": "mac_servers", "msg_len": self.params.msg_len,
                                    "delta_T_ms": self.delta_T_ms, "rsu_port": self.rsu_port,
                                    "rta_port": self.rta_port}),
                "started": self.started.isoformat(),
                "on_ac_power": on_ac_power(),
                "power_events_since_start": power_events_since(self.started),
                "verdicts": dict(self.rsu.counts),
                "rta_operations": dict(self.rta.counts),
                "errors": self.errors,
                "connections": self.connections,
                "setup_ns": self.rta.setup_ns,
                "ledger_height": self.rta.registry.height()}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="PS-OOSC testbed: RTA + RSU servers (laptop side)")
    ap.add_argument("--host", default="0.0.0.0", help="address to listen on (127.0.0.1 for localhost tests)")
    ap.add_argument("--rsu-port", "--port", type=int, default=p.DEFAULT_PORT)
    ap.add_argument("--rta-port", type=int, default=p.DEFAULT_RTA_PORT)
    ap.add_argument("--msg-len", type=int, default=DEFAULT_MSG_LEN, help="|m| in bytes")
    ap.add_argument("--delta-t", type=int, default=DEFAULT_DELTA_T_MS, help="freshness window dT in ms")
    ap.add_argument("--quiet", action="store_true", help="no per-request console lines")
    ap.add_argument("--verbose", action="store_true", help=argparse.SUPPRESS)  # old flag: now the default
    ap.add_argument("--summary", type=Path, default=None, help="write a JSON summary here on exit")
    ap.add_argument("--demo", action="store_true",
                    help="evidence mode for the paper figures (net/demo.py): one short timestamped line per "
                         "protocol step; console only, no benchmark may run against it")
    ap.add_argument("--ip-label", default=None, help="--demo: the Wi-Fi address to show in the console")
    a = ap.parse_args(argv)
    if a.demo:
        from .demo import serve_demo
        serve_demo(a)
        return
    bar = "=" * 100
    if not a.quiet:
        print(bar)
        print(" PS-OOSC testbed - laptop: RTA (Setup, RG2/RG4, IV-F Register/Revoke/Trace) + RSU (Un-SignCryption)")
        print(f" started {datetime.now().astimezone().isoformat(timespec='seconds')}   python "
              f"{sys.version.split()[0]}   curve P-256")
        print(bar, flush=True)
    def _term(signum, frame):  # SIGTERM / SIGHUP: stop like Ctrl-C, so the summary is still written
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGHUP, _term)
    srv = MacServers(a.host, a.rsu_port, a.rta_port, a.msg_len, a.delta_t, a.quiet)
    srv.log("SRV", "ready. Waiting for the vehicle (Ctrl-C to stop).")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    st = srv.status()
    if a.summary:  # written before printing, in case the console is already gone
        a.summary.parent.mkdir(parents=True, exist_ok=True)
        a.summary.write_text(json.dumps(st, indent=2) + "\n")
    print(f"\n{bar}\n stopped. Un-SignCryption verdicts {st['verdicts']}; RTA operations {st['rta_operations']}; "
          f"ledger height {st['ledger_height']}; errors {st['errors']}; power events "
          f"{len(st['power_events_since_start'])}\n{bar}", flush=True)
    if a.summary:
        print(f"summary written to {a.summary}", flush=True)


if __name__ == "__main__":
    main()
