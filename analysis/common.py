"""Helpers shared by the analysis scripts: locating result CSVs and writing tables.

Tables are always generated from CSVs in results/raw/ (README: Reproducibility), never typed by hand.
Each table is written as Markdown (``.md``) and LaTeX/booktabs (``.tex``).
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Sequence

from bench.common import RAW_DIR, REPO, default_host
from psoosc.units import ms as _ms

TABLE_DIR = REPO / "results" / "tables"


ROW_KEYS = {
    "primitives": ("name",),
    "phases": ("name", "mode", "directory"),
    "msk": ("name", "part"),
    "msk_rates": ("sweep", "sigma", "p_noise"),
    "msk_impostor": ("impostor",),
    "batch": ("name", "n", "k", "variant", "mode", "directory"),
    "dsmt": ("name", "N", "sqlite_cache_mb"),
    "dsmt_sizes": ("kind", "N", "sqlite_cache_mb"),
}


def sqlite_cache_of(row: dict[str, str]) -> str:
    """SQLite page cache of a dsmt row: "default" (untuned, first M4 run: no column or 0) or "<MB> MB"."""
    v = row.get("sqlite_cache_mb") or "0"
    return "default" if int(v) == 0 else f"{int(v)} MB"


def directory_of(row: dict[str, str]) -> str:
    """RSU read path of a phases/batch row: "ledger" (M4) or "memory" (M2 rows have no column)."""
    return row.get("directory") or "memory"


def current_rows(rows: list[dict[str, str]], bench: str) -> list[dict[str, str]]:
    """One row per key without ``directory``: the ledger measurement (M4, the current code) when
    there is one, otherwise the in-memory one (M2). Order of first appearance is kept."""
    keys = [k for k in ROW_KEYS[bench] if k != "directory"]
    best: dict[tuple, dict[str, str]] = {}
    for r in rows:
        k = tuple(r.get(x, "") for x in keys)
        if k not in best or (directory_of(r) == "ledger" and directory_of(best[k]) != "ledger"):
            best[k] = r
    return list(best.values())


def merged_rows(bench: str, host: str | None = None,
                raw_dir: Path = RAW_DIR) -> tuple[list[dict[str, str]], list[Path]]:
    """Rows of all full-run CSVs of ``bench`` for ``host``; when the same row (same key, see
    ROW_KEYS) was measured more than once, the most recent measurement wins. This lets single
    rows be re-run (``--only``) without re-running the whole benchmark.

    Returns (rows in first-seen order, the CSV files that supplied at least one returned row).
    """
    host = host or default_host()
    files = sorted(p for p in raw_dir.glob(f"{bench}_{host}_*.csv"))
    if not files:
        raise FileNotFoundError(f"no {bench} results for host {host!r} in {raw_dir}")
    keys = ROW_KEYS[bench]
    merged: dict[tuple, tuple[dict[str, str], Path]] = {}
    for f in files:
        for r in read_rows(f):
            r["source_csv"] = f.name
            merged[tuple(r.get(k, "") for k in keys)] = (r, f)
    rows = [r for r, _ in merged.values()]
    used = sorted({f for _, f in merged.values()})
    return rows, used


def latest_csv(stem: str, host: str | None = None, raw_dir: Path = RAW_DIR) -> Path:
    """Most recent results/raw/<stem>_<host>_<ts>.csv (for result files that are not merged by row)."""
    host = host or default_host()
    files = sorted(raw_dir.glob(f"{stem}_{host}_*.csv"))
    if not files:
        raise FileNotFoundError(f"no {stem} results for host {host!r} in {raw_dir}")
    return files[-1]


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def ms(ns: float | str) -> str:
    """Nanoseconds -> ms string for every reported time (README: Measurement methodology); see psoosc.units."""
    return _ms(ns)


def _tex_escape(s: str) -> str:
    out = str(s)
    for a, b in (("\\", r"\textbackslash{}"), ("_", r"\_"), ("%", r"\%"), ("&", r"\&"),
                 ("#", r"\#"), ("^", r"\textasciicircum{}"), ("|", r"$|$"), ("µ", r"$\mu$"), ("×", r"$\times$"), ("·", r"$\cdot$"),
                 ("−", "--"), ("–", "--"), ("≥", r"$\geq$"), ("Σ", r"$\Sigma$"),
                 ("→", r"$\rightarrow$"), ("γ", r"$\gamma$"), ("δ", r"$\delta$"),
                 ("β", r"$\beta$"), ("μ", r"$\mu$"), ("α", r"$\alpha$"), ("±", r"$\pm$"), ("σ", r"$\sigma$"), ("≤", r"$\leq$"),
                 ("τ", r"$\tau$"), ("⊕", r"$\oplus$"), ("′", "$'$"), ("…", r"\dots{}"), ("‖", r"$\|$"),
                 ("∘", r"$\circ$"), ("⌈", r"$\lceil$"), ("⌉", r"$\rceil$")):
        out = out.replace(a, b)
    return out


def write_table(stem: str, headers: Sequence[str], rows: Sequence[Sequence[object]], *,
                caption: str, sources: Sequence[Path], align: str | None = None,
                notes: Sequence[str] = (), out_dir: Path = TABLE_DIR, append: bool = False,
                label: str | None = None) -> str:
    """Write ``<stem>.md`` and ``<stem>.tex``; return the Markdown text.

    ``append=True`` adds the table after the existing contents of both files (several tables in
    one file); ``label`` overrides the LaTeX label (default ``tab:<stem>``)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    src = ", ".join(p.name for p in sources)
    def cell(c: object) -> str:
        return str(c).replace("|", "\\|")

    md = [f"**{caption}**", "", "| " + " | ".join(cell(h) for h in headers) + " |",
          "|" + "|".join("---" if i == 0 else "---:" for i in range(len(headers))) + "|"]
    md += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    md += [""] + [f"_{n}_" for n in notes] + ([""] if notes else []) + [f"<!-- generated from {src} -->", ""]
    md_text = "\n".join(md)
    _write(out_dir / f"{stem}.md", md_text, append)

    align = align or ("l" + "r" * (len(headers) - 1))
    tex = [f"% generated by analysis/ from {src} -- do not edit by hand",
           r"\begin{table}[t]", r"\centering", rf"\caption{{{_tex_escape(caption)}}}",
           rf"\label{{tab:{(label or stem).replace('_', '-')}}}", rf"\begin{{tabular}}{{{align}}}", r"\toprule",
           " & ".join(_tex_escape(h) for h in headers) + r" \\", r"\midrule"]
    tex += [" & ".join(_tex_escape(str(c)) for c in r) + r" \\" for r in rows]
    tex += [r"\bottomrule", r"\end{tabular}"]
    for n in notes:
        tex.append(rf"\par\smallskip{{\footnotesize {_tex_escape(n)}}}")
    tex += [r"\end{table}", ""]
    _write(out_dir / f"{stem}.tex", "\n".join(tex), append)
    return md_text


def _write(path: Path, text: str, append: bool) -> None:
    if append and path.exists():
        path.write_text(path.read_text() + "\n" + text)
    else:
        path.write_text(text)
