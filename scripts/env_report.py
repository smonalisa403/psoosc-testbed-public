"""Environment record written next to every benchmark CSV (README: Reproducibility).

Runs on macOS (the laptop) and Linux/aarch64 (Raspberry Pi OS). Uses only the standard
library and command-line tools that may or may not exist; missing values are recorded as null.
The machine's hostname is deliberately NOT recorded (results are published).

Usage: python -m scripts.env_report
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _run(*cmd: str) -> str | None:
    if shutil.which(cmd[0]) is None:
        return None
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10, cwd=REPO)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _cpu_model() -> str | None:
    if sys.platform == "darwin":
        return _run("sysctl", "-n", "machdep.cpu.brand_string")
    info = _read("/proc/cpuinfo") or ""
    for key in ("model name", "Model", "Hardware"):
        for line in info.splitlines():
            if line.startswith(key):
                return line.split(":", 1)[1].strip()
    return platform.processor() or None


def _physical_cores() -> int | None:
    if sys.platform == "darwin":
        v = _run("sysctl", "-n", "hw.physicalcpu")
        return int(v) if v else None
    info = _read("/proc/cpuinfo") or ""
    n = sum(1 for line in info.splitlines() if line.startswith("processor"))
    return n or None


def _ram_bytes() -> int | None:
    if sys.platform == "darwin":
        v = _run("sysctl", "-n", "hw.memsize")
        return int(v) if v else None
    for line in (_read("/proc/meminfo") or "").splitlines():
        if line.startswith("MemTotal:"):
            return int(line.split()[1]) * 1024
    return None


def _cpufreq() -> dict:
    base = "/sys/devices/system/cpu/cpu0/cpufreq/"
    d = {
        k: _read(base + f)
        for k, f in (
            ("governor", "scaling_governor"),
            ("cur_khz", "scaling_cur_freq"),
            ("min_khz", "scaling_min_freq"),
            ("max_khz", "scaling_max_freq"),
        )
    }
    return d if any(d.values()) else {}


def throttled() -> str | None:
    """Raspberry Pi: `vcgencmd get_throttled` (e.g. 'throttled=0x0'); None elsewhere."""
    return _run("vcgencmd", "get_throttled")


def _power() -> dict:
    if sys.platform == "darwin":
        out = _run("pmset", "-g", "batt")
        src = None
        if out:
            first = out.splitlines()[0]
            if "'" in first:
                src = first.split("'")[1]
        low_power = _run("pmset", "-g")
        lp = None
        if low_power:
            for line in low_power.splitlines():
                if "lowpowermode" in line:
                    lp = line.split()[-1]
        return {"source": src, "low_power_mode": lp}
    return {
        "vcgencmd_arm_clock": _run("vcgencmd", "measure_clock", "arm"),
        "vcgencmd_throttled": throttled(),
        "vcgencmd_temp": _run("vcgencmd", "measure_temp"),
    }


def on_ac_power() -> bool | None:
    """macOS: True when drawing from AC power (pmset -g batt); None where this cannot be read."""
    if sys.platform != "darwin":
        return None
    out = _run("pmset", "-g", "batt")
    return None if not out else "'AC Power'" in out.splitlines()[0]


_POWER_EVENT_KEYS = ("Using Batt", "Entering Sleep", "Entering DarkWake")


def power_events_since(since: datetime) -> list[str]:
    """macOS: pmset log lines at or after ``since`` that show the Mac on battery or asleep
    ("Using Batt", "Entering Sleep", "Entering DarkWake"). Empty list elsewhere."""
    if sys.platform != "darwin":
        return []
    out = _run("pmset", "-g", "log") or ""
    events = []
    for line in out.splitlines():
        if not any(k in line for k in _POWER_EVENT_KEYS):
            continue
        try:
            t = datetime.strptime(line[:25], "%Y-%m-%d %H:%M:%S %z")
        except ValueError:
            continue
        if t >= since:
            events.append(" ".join(line.split()))
    return events


def _version(pkg: str) -> str | None:
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return None


# module name -> distribution name, for the libraries whose versions matter for timing
_LIBS = {"gmpy2": "gmpy2", "Crypto": "pycryptodome", "numpy": "numpy",
         "py_arkworks_bls12381": "py_arkworks_bls12381"}


def _pins() -> dict[str, str]:
    """Exact pins (name==version) from pyproject.toml's dependencies."""
    pins = {}
    try:
        text = (REPO / "pyproject.toml").read_text()
    except OSError:
        return pins
    for line in text.splitlines():
        line = line.strip().strip(",").strip('"')
        if "==" in line and not line.startswith("#"):
            name, _, ver = line.partition("==")
            pins[name.strip().lower()] = ver.strip()
    return pins


def library_details() -> dict:
    """Exact version, file location and source (Debian apt package or pip) of gmpy2, pycryptodome and
    numpy, compared with the pins in pyproject.toml. On the 32-bit Raspberry Pi, gmpy2 comes from
    Debian's python3-gmpy2 (seen through --system-site-packages) and may differ from the pin."""
    import importlib
    pins = _pins()
    out: dict = {}
    for module, dist in _LIBS.items():
        d: dict = {"distribution": dist, "pinned": pins.get(dist.lower())}
        try:
            mod = importlib.import_module(module)
        except ImportError as exc:
            d["error"] = f"cannot import {module}: {exc}"
            out[dist] = d
            continue
        path = str(getattr(mod, "__file__", "") or "")
        d["version"] = _version(dist) or getattr(mod, "__version__", None)
        d["file"] = path
        d["source"] = "debian-apt" if "/dist-packages/" in path and "/usr/lib/" in path else "pip"
        if module == "gmpy2":
            d["module_version"] = mod.version()
            for fn in ("mp_version", "mpfr_version", "mpc_version"):
                if hasattr(mod, fn):
                    d[fn] = getattr(mod, fn)()
        d["differs_from_pin"] = bool(d["pinned"] and d["version"] and d["version"] != d["pinned"])
        out[dist] = d
    return out


def _bundle_git() -> dict:
    """No git checkout (the Pi bundle made by scripts/make_pi_bundle.sh): the commit recorded in
    BUNDLE_INFO.json when the bundle was made."""
    try:
        info = json.loads((REPO / "BUNDLE_INFO.json").read_text())
    except (OSError, ValueError):
        return {"commit": None, "dirty": None}
    g = info.get("git", {})
    out = {"commit": g.get("commit"), "dirty": g.get("dirty"), "source": "BUNDLE_INFO.json",
           "bundle_created_utc": info.get("created_utc")}
    if g.get("diff_vs_commit_sha256"):
        out["diff_vs_commit_sha256"] = g["diff_vs_commit_sha256"]
    return out


def _git() -> dict:
    """Commit, dirty flag and, for a dirty tree, the SHA-256 of ``git diff HEAD`` (tracked and
    staged files), so a run on uncommitted code can be matched to the commit that contains it:
    ``git diff --binary <commit> <later commit> | shasum -a 256``."""
    commit = _run("git", "rev-parse", "HEAD")
    if commit is None:
        return _bundle_git()
    status = _run("git", "status", "--porcelain", "--untracked-files=no")
    out = {"commit": commit, "dirty": bool(status) if status is not None else None}
    if status:
        diff = subprocess.run(
            ["git", "diff", "--binary", "HEAD"], capture_output=True, cwd=REPO
        ).stdout
        out["diff_vs_commit_sha256"] = hashlib.sha256(diff).hexdigest()
        out["diff_files"] = sorted(line[3:] for line in status.splitlines())
    return out


def python_bits() -> int:
    """Bit width of this Python (the userland), which can differ from the kernel's."""
    import struct
    return struct.calcsize("P") * 8


def platform_bits() -> dict:
    """Userland and kernel recorded separately. On the lab's Pi 4 the kernel is the 64-bit rpi-v8 one
    (platform.machine() = 'aarch64'), but Raspbian bookworm armhf and its CPython 3.11 are 32-bit."""
    machine = platform.machine().lower()
    kernel_bits = 64 if machine in ("aarch64", "arm64", "x86_64", "amd64") else 32
    out = {"python_bits": python_bits(), "kernel_machine": platform.machine(), "kernel_bits": kernel_bits,
           "kernel_release": platform.release()}
    if sys.platform.startswith("linux"):
        out["userland_arch"] = _run("dpkg", "--print-architecture")   # armhf, arm64, amd64, ...
    return out


def host_label() -> str:
    """Non-identifying host label for file names (no hostname): '<system>-<machine>', except a 32-bit
    ARM userland on a 64-bit kernel, labelled by its userland: 'linux-armv7l-armhf32'."""
    system, machine = platform.system().lower(), platform.machine().lower()
    if system == "linux" and python_bits() == 32 and machine.startswith(("aarch64", "armv8", "arm")):
        return "linux-armv7l-armhf32"
    return f"{system}-{machine}"


def wifi_info(iface: str = "wlan0") -> dict | None:
    """Wi-Fi band, channel, signal and bit rates of the link in use (Linux with iw). SSID and BSSID are
    deliberately not recorded (results are published). None if there is no such interface."""
    if not sys.platform.startswith("linux") or not Path(f"/sys/class/net/{iface}").exists():
        return None
    link = _run("iw", "dev", iface, "link")
    if link is None:
        return None
    out: dict = {"iface": iface, "connected": not link.startswith("Not connected")}
    for line in link.splitlines():
        key, _, val = line.strip().partition(":")
        if key in ("freq", "signal", "rx bitrate", "tx bitrate"):
            out[key.replace(" ", "_")] = val.strip()
    try:
        freq = int(float(out["freq"]))
    except (KeyError, ValueError):
        freq = None
    if freq:
        out["freq_mhz"] = freq
        if 2400 <= freq < 2500:
            out["band"], out["channel"] = "2.4GHz", 14 if freq == 2484 else (freq - 2407) // 5
        elif 5000 <= freq < 5900:
            out["band"], out["channel"] = "5GHz", (freq - 5000) // 5
        elif freq >= 5925:
            out["band"], out["channel"] = "6GHz", (freq - 5950) // 5
    info = _run("iw", "dev", iface, "info") or ""
    for line in info.splitlines():
        if line.strip().startswith("channel"):
            out["channel_info"] = line.strip()          # e.g. "channel 11 (2462 MHz), width: 20 MHz, ..."
    ps = _run("iw", "dev", iface, "get", "power_save")
    if ps:
        out["power_save"] = ps.split()[-1]
    return out


def collect_env(args: dict | None = None) -> dict:
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cpu_model": _cpu_model(),
        "cores_logical": os.cpu_count(),
        "cores_physical": _physical_cores(),
        "ram_bytes": _ram_bytes(),
        "os": platform.platform(),
        "system": platform.system(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "platform_bits": platform_bits(),
        "host_label_rule": host_label(),
        "wifi": wifi_info(),
        "libraries": {p: _version(p) for p in ("pycryptodome", "gmpy2", "numpy", "psoosc")},
        "library_details": library_details(),
        "git": _git(),
        "cpufreq": _cpufreq(),
        "power": _power(),
        "args": args or {},
    }


if __name__ == "__main__":
    print(json.dumps(collect_env(), indent=2))
