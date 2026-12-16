"""Set the Pi's clock from the laptop's clock over the router network (no internet, no NTP).

    sudo .venv/bin/python -m scripts.clock_sync --server <MAC_IP> [--out DIR]
    python -m scripts.clock_sync --server 127.0.0.1 --no-set          # measure only

Why: the RSU rejects a ciphertext whose Ts (vehicle clock) differs from its own clock by more than
ΔT = 2000 ms, and a Pi without internet (and without a real-time clock) boots with a stale time.

Method (Cristian's algorithm, best of N):
  1. N round trips of a TIME request to the laptop (RTA port): a = local time, s = server time,
     b = local time; offset = s - (a + b) / 2, uncertainty <= (b - a) / 2. The sample with the smallest
     round trip is kept.
  2. If running as root on Linux (and not --no-set): stop systemd-timesyncd's NTP (it has no server to
     reach and would otherwise fight the change; ``timedatectl set-ntp false``), then measure again and
     step the clock with ``clock_settime(CLOCK_REALTIME, now + offset)``.
  3. Measure again and report the remaining offset.

Writes ``clock_sync_<UTC timestamp>.json`` (offsets before/after, round trips, all samples) to --out.
Exit status: 0 = |offset after| <= --max-ms, 1 = larger, 2 = laptop unreachable.
Uses only the standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from net import protocol as p
from psoosc.units import ms_signed, ms_value

REPO = Path(__file__).resolve().parent.parent


def measure(host: str, port: int, n: int, timeout_s: float = 5.0) -> dict:
    """n TIME round trips; returns the best sample (min RTT) and all samples (ns)."""
    samples = []
    with socket.create_connection((host, port), timeout=timeout_s) as sock:
        p.tune(sock)
        p.send_msg(sock, p.TIME)          # first exchange warms up the connection; not used
        p.recv_msg(sock)
        for _ in range(n):
            a = time.time_ns()
            p.send_msg(sock, p.TIME)
            rtype, reply = p.recv_msg(sock)
            b = time.time_ns()
            if rtype != p.OK:
                raise p.ProtocolError(reply.decode(errors="replace"))
            s = int.from_bytes(reply, "big")
            samples.append({"rtt_ns": b - a, "offset_ns": s - (a + b) // 2})
            time.sleep(0.01)
    best = min(samples, key=lambda x: x["rtt_ns"])
    return {"offset_ms": best["offset_ns"] / 1e6, "rtt_ms": best["rtt_ns"] / 1e6,
            "uncertainty_ms": best["rtt_ns"] / 2e6, "n": n, "samples": samples}


def _chown_to_sudo_user(path: Path) -> None:
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if uid and gid and hasattr(os, "chown"):
        for q in (path, path.parent):
            try:
                os.chown(q, int(uid), int(gid))
            except OSError:
                pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Set this machine's clock from the laptop's (TIME requests)")
    ap.add_argument("--server", required=True, help="laptop address on the router, e.g. 192.168.0.100")
    ap.add_argument("--port", type=int, default=p.DEFAULT_RTA_PORT, help="RTA port (TIME is served on both)")
    ap.add_argument("--samples", type=int, default=50)
    ap.add_argument("--no-set", action="store_true", help="only measure the offset")
    ap.add_argument("--max-ms", type=float, default=50.0, help="largest acceptable |offset| after setting")
    ap.add_argument("--out", type=Path, default=REPO / "results" / "clock_sync")
    a = ap.parse_args(argv)

    can_set = sys.platform.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0
    do_set = can_set and not a.no_set
    rec: dict = {"timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "server": a.server, "port": a.port, "method": "best-of-N round trip (Cristian), TIME request",
                 "set_clock": do_set}
    try:
        before = measure(a.server, a.port, a.samples)
    except OSError as exc:
        print(f"[clock] cannot reach the laptop at {a.server}:{a.port}: {exc}\n"
              f"        Are the servers running (scripts/mac_start_servers.sh) and both on the router Wi-Fi?")
        return 2
    rec["before"] = before
    print(f"[clock] offset laptop - this machine: {ms_signed(before['offset_ms'])} ms "
          f"(best round trip {ms_value(before['rtt_ms'])} ms of {a.samples})")
    after = before
    if do_set:
        rec["timedatectl_set_ntp_false"] = subprocess.run(
            ["timedatectl", "set-ntp", "false"], capture_output=True, text=True).returncode
        fresh = measure(a.server, a.port, a.samples)
        offset_ns = round(fresh["offset_ms"] * 1e6)
        time.clock_settime_ns(time.CLOCK_REALTIME, time.time_ns() + offset_ns)
        rec["applied_offset_ms"] = offset_ns / 1e6
        after = measure(a.server, a.port, a.samples)
        rec["after"] = after
        print(f"[clock] clock stepped by {ms_signed(offset_ns / 1e6)} ms; offset now {ms_signed(after['offset_ms'])} ms "
              f"(+/- {ms_value(after['uncertainty_ms'])} ms)")
    elif not a.no_set:
        print("[clock] not root or not Linux: measured only (run with sudo on the Pi to set the clock)")
    ok = abs(after["offset_ms"]) <= a.max_ms
    rec["offset_after_ms"] = after["offset_ms"]
    rec["ok"] = ok
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / f"clock_sync_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(rec, indent=2) + "\n")
    _chown_to_sudo_user(path)
    print(f"[clock] {'OK' if ok else 'OFFSET TOO LARGE'} (limit {a.max_ms} ms); record: {path}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
