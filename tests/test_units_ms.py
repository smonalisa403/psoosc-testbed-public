"""Every time a reader sees is in ms (README: Measurement methodology): no µs, us or ns as a time unit in the
generated tables, the figure texts, the testbed draft or the console formatters."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TABLE_DIR = REPO / "results" / "tables"
DRAFT = REPO / "docs" / "testbed_section_draft.md"

# µs in any spelling (micro sign, Greek mu, LaTeX), "us"/"ns" after a number or as a bracketed unit,
# and the unit words. "us" as an English word ("lets us") is not matched: it needs a number or a
# bracket in front.
BAD_UNIT = re.compile(
    r"µs|μs|\\mu\s*\$?\s*\\?(?:mathrm\{)?s\b|\\textmu|\\si\{\\micro|"
    r"(?:\d|\(|\[)\s*(?:us|ns)\b|"
    r"\bmicro-?seconds?\b|\bnano-?seconds?\b",
    re.IGNORECASE,
)


def bad_units(text: str) -> list[str]:
    # HTML comments name the source CSVs (raw data stays in ns); they are not shown to readers.
    shown = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    return [m.group(0) for m in BAD_UNIT.finditer(shown)]


def test_pattern_catches_non_ms_units():
    for s in ("0.47 µs", "0.47 μs", r"0.47 $\mu$s", "12 us ", "Median (us)", "350 ns", "[ns]",
              "in microseconds", r"\si{\micro\second}"):
        assert bad_units(s), s
    for s in ("0.00047 ms", "lets us compare", "runs", "n = 5", "<!-- from x_ns.csv, 3 ns -->", "D6 modes"):
        assert not bad_units(s), s


def _files():
    files = sorted(TABLE_DIR.glob("*.md")) + sorted(TABLE_DIR.glob("*.tex"))
    if DRAFT.exists():
        files.append(DRAFT)
    return files


@pytest.mark.parametrize("path", _files(), ids=lambda p: p.name)
def test_generated_text_has_only_ms(path: Path):
    assert not bad_units(path.read_text()), f"{path.relative_to(REPO)}: non-ms time unit"


def test_tables_exist():
    assert any(TABLE_DIR.glob("*.md")) and any(TABLE_DIR.glob("*.tex"))


def _figure_texts(fig) -> list[str]:
    import matplotlib.text

    fig.canvas.draw()  # creates the tick labels
    return [t.get_text() for t in fig.findobj(matplotlib.text.Text) if t.get_text()]


def test_figure_labels_have_only_ms(tmp_path, monkeypatch):
    """Redraw every paper figure into tmp_path and check all of its texts: axis labels, titles,
    legend entries and tick labels."""
    import matplotlib

    matplotlib.use("pdf")
    import matplotlib.figure

    texts: dict[str, list[str]] = {}
    orig = matplotlib.figure.Figure.savefig

    def savefig(self, fname, *a, **k):
        texts[Path(str(fname)).name] = _figure_texts(self)
        return orig(self, fname, *a, **k)

    monkeypatch.setattr(matplotlib.figure.Figure, "savefig", savefig)

    from analysis import comparison, make_figures

    try:
        make_figures.dsmt_register_cdf("darwin-arm64", fig_dir=tmp_path)
        comparison.make_all(out_dir=tmp_path / "tables", fig_dir=tmp_path)
    except FileNotFoundError as exc:
        pytest.skip(f"raw results not available: {exc}")
    assert texts, "no figure was drawn"
    for name, ts in texts.items():
        bad = [t for t in ts if bad_units(t)]
        assert not bad, f"{name}: {bad}"
        # time axes are labelled in ms
        assert not any(re.search(r"\(µs|\(us|\(ns", t) for t in ts), name


def test_console_formatters_print_ms():
    from bench.common import fmt_ns
    from net import demo, rta_server
    from psoosc.units import ms_signed, ms_unit, ms_value

    for ns, want in ((470, "0.00047 ms"), (5_000, "0.0050 ms"), (417_000, "0.4170 ms"),
                     (211_810_000, "211.8100 ms")):
        assert fmt_ns(ns) == want
        assert ms_unit(ns) == want
        assert demo.ms(ns) == want
        assert rta_server.ms(ns) == want
    assert ms_signed(22.5) == "+22.5000" and ms_signed(-0.0004) == "-0.00040"
    assert ms_value(0) == "0.0000"
