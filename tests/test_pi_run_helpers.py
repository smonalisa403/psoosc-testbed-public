"""scripts/pi_run_helpers.py: throttle detection used by scripts/pi_run_all.sh (B-FAIL rule)."""

from __future__ import annotations

from scripts.pi_run_helpers import cmd_throttle_check, throttle_summary


def _log(tmp_path, values):
    f = tmp_path / "throttle_log.csv"
    f.write_text("utc,temp_c,throttled,arm_hz\n" + "".join(
        f"2026-12-12T10:00:{i:02d}.000Z,55.0,{v},1500000000\n" for i, v in enumerate(values)))
    return f


def test_clean_run(tmp_path):
    s = throttle_summary(_log(tmp_path, ["0x0", "0x0", "0x0"]))
    assert not s["throttled"] and not s["under_voltage"] and s["samples"] == 3


def test_sticky_bits_from_before_the_run_do_not_count(tmp_path):
    s = throttle_summary(_log(tmp_path, ["0x20000", "0x20000"]))
    assert not s["throttled"]


def test_current_throttling_counts(tmp_path):
    f = _log(tmp_path, ["0x0", "0x60006", "0x60000"])
    assert throttle_summary(f)["throttled"]
    assert cmd_throttle_check(str(f)) == 1


def test_new_sticky_bit_counts(tmp_path):
    assert throttle_summary(_log(tmp_path, ["0x0", "0x80000"]))["throttled"]


def test_under_voltage(tmp_path):
    f = _log(tmp_path, ["0x0", "0x50005"])
    assert throttle_summary(f)["under_voltage"]
    assert cmd_throttle_check(str(f)) == 3
