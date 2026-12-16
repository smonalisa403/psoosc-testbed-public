"""Host label and environment-record helpers (scripts/env_report.py), with the Pi's outputs faked."""

from __future__ import annotations

import pytest

from scripts import env_report as e

IW_LINK = """Connected to <redacted> (on wlan0)
\tSSID: <redacted>
\tfreq: 2462
\tsignal: -29 dBm
\trx bitrate: 72.2 MBit/s
\ttx bitrate: 5.5 MBit/s
"""


@pytest.mark.parametrize("system, machine, bits, label", [
    ("Linux", "aarch64", 32, "linux-armv7l-armhf32"),    # the lab's Pi: armhf Python on the rpi-v8 kernel
    ("Linux", "armv7l", 32, "linux-armv7l-armhf32"),     # 32-bit kernel too
    ("Linux", "aarch64", 64, "linux-aarch64"),           # a 64-bit Raspberry Pi OS
    ("Darwin", "arm64", 64, "darwin-arm64"),
    ("Linux", "x86_64", 64, "linux-x86_64"),
])
def test_host_label(monkeypatch, system, machine, bits, label):
    monkeypatch.setattr(e.platform, "system", lambda: system)
    monkeypatch.setattr(e.platform, "machine", lambda: machine)
    monkeypatch.setattr(e, "python_bits", lambda: bits)
    assert e.host_label() == label


def test_platform_bits_on_pi(monkeypatch):
    monkeypatch.setattr(e.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(e.platform, "release", lambda: "6.6.51+rpt-rpi-v8")
    monkeypatch.setattr(e, "python_bits", lambda: 32)
    monkeypatch.setattr(e.sys, "platform", "linux")
    monkeypatch.setattr(e, "_run", lambda *cmd: "armhf")
    d = e.platform_bits()
    assert d == {"python_bits": 32, "kernel_machine": "aarch64", "kernel_bits": 64,
                 "kernel_release": "6.6.51+rpt-rpi-v8", "userland_arch": "armhf"}


def test_wifi_info_band_channel_and_no_ssid(monkeypatch):
    replies = {("iw", "dev", "wlan0", "link"): IW_LINK,
               ("iw", "dev", "wlan0", "info"): "\tchannel 11 (2462 MHz), width: 20 MHz, center1: 2462 MHz",
               ("iw", "dev", "wlan0", "get", "power_save"): "Power save: off"}
    monkeypatch.setattr(e.sys, "platform", "linux")
    monkeypatch.setattr(e.Path, "exists", lambda self: True)
    monkeypatch.setattr(e, "_run", lambda *cmd: replies.get(cmd))
    w = e.wifi_info()
    assert (w["band"], w["channel"], w["freq_mhz"], w["power_save"]) == ("2.4GHz", 11, 2462, "off")
    assert w["tx_bitrate"] == "5.5 MBit/s" and w["channel_info"].startswith("channel 11")
    assert "<redacted>" not in repr(w)       # SSID and BSSID are not recorded
