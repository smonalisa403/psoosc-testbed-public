"""M6 comparison: the Table V/VI transcription in baselines/opcounts.yaml and the pricing arithmetic."""

from __future__ import annotations

import pytest

pytest.importorskip("yaml")

from analysis.comparison import CLASSES, cost, load_opcounts, size  # noqa: E402

SPEC = load_opcounts()
T4 = {k: v * 1e6 for k, v in SPEC["table_iv_ms"].items()}          # ns
# Values where the paper's text disagrees with its own Table V (DEVIATIONS.md, notes for the authors).
KNOWN_PAPER_INCONSISTENCIES = {("wang26", "offline"), ("wang26", "total"), ("wang26", "unsign")}


def _schemes():
    return [(s["key"], s) for s in SPEC["schemes"]]


@pytest.mark.parametrize("key, s", _schemes())
def test_transcription_matches_paper_stated_totals(key, s):
    st = s["paper_stated"]
    for ph in ("offline", "online", "total"):
        if ph not in st:
            continue
        v = cost(s["offline"], T4) + cost(s["online"], T4) if ph == "total" else cost(s[ph], T4)
        ok = abs(v / 1e6 - st[ph]) < 0.002
        assert ok != ((key, ph) in KNOWN_PAPER_INCONSISTENCIES), (key, ph, v / 1e6, st[ph])
    a, b = st["unsign"]
    slope = (cost(s["unsign"], T4, 1) - cost(s["unsign"], T4, 0)) / 1e6
    const = cost(s["unsign"], T4, 0) / 1e6
    ok = abs(slope - a) < 0.002 and abs(const - b) < 0.002
    assert ok != ((key, "unsign") in KNOWN_PAPER_INCONSISTENCIES), (key, slope, const, a, b)
    assert size(s.get("ciphertext_table_vi", s["ciphertext"]), SPEC["paper_sizes_bytes"]) == st["ciphertext"]


def test_only_known_classes_and_all_schemes():
    assert len(SPEC["schemes"]) == 8
    for s in SPEC["schemes"]:
        for ph in ("offline", "online", "unsign"):
            if s[ph] != "NA":
                assert set(s[ph]) <= set(CLASSES)
    assert set(SPEC["pricing"]) == set(CLASSES)


def test_cost_missing_price_is_none_and_na_is_zero():
    prices = {c: 1.0 for c in CLASSES} | {"Ebpc": None}
    assert cost({"Esmc": 2, "Ebpc": 1}, prices) is None
    assert cost({"Esmc": 2, "Ehc": 3}, prices) == 5.0
    assert cost("NA", prices) == 0.0
    assert cost({"Esmc": [2, 1], "Eepac": [2, -1]}, prices, 3) == 7 + 5


def test_ours_ciphertext_is_one_point_one_scalar():
    ours = next(s for s in SPEC["schemes"] if s["key"] == "ours")
    assert size(ours["ciphertext"], SPEC["testbed_sizes_bytes"]) == 189   # = measured serialized γ (D5)
