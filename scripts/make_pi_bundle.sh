#!/usr/bin/env bash
# Laptop (needs internet): build the pendrive bundle for the Raspberry Pi (32-bit Raspbian, armhf).
#
#   bash scripts/make_pi_bundle.sh
#
# Creates dist/ps-oosc-pi/ with only what the Pi needs, plus dist/ps-oosc-pi.tar.gz (the same folder in
# one file; a FAT/exFAT pendrive would lose the files' permissions, the tarball keeps them):
#   psoosc/ net/ bench/ scripts/ tests/ analysis/ (tests import analysis.common), baselines/ (opcounts.yaml:
#   tests/test_comparison.py needs it, so pytest fails on the Pi without it), config/ (if present),
#   pyproject.toml, requirements-pi.txt, README.md, LICENSE (if present), PI_README.txt,
#   wheels/            linux_armv7l wheels for CPython 3.11 from piwheels (pycryptodome, numpy, pytest and
#                      its dependencies); gmpy2 is not among them: pi_setup.sh installs it with apt
#                      (python3-gmpy2) or builds it. pi_setup.sh needs internet anyway (apt), and falls
#                      back to piwheels/PyPI for anything not in wheels/.
#   BUNDLE_INFO.json   git commit + dirty flag of the code, creation time, SHA-256 of every wheel
#                      (the Pi has no .git: scripts/env_report.py reads the commit from here)
# Never included: .venv, results/, docs/ (the unpublished paper lives there), .git, __pycache__.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || { echo "No .venv on the laptop: python3 -m venv .venv && .venv/bin/pip install -e '.[test,analysis]'"; exit 1; }
DIST=dist/ps-oosc-pi
PY_VERSION=3.11   # the Pi: Raspbian bookworm armhf, Python 3.11.2

rm -rf "$DIST" dist/ps-oosc-pi.tar.gz
mkdir -p "$DIST/wheels"

echo "== code"
for d in psoosc net bench scripts tests analysis baselines config; do
    [ -d "$d" ] || continue
    rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.pytest_cache' --exclude '.DS_Store' "$d" "$DIST/"
done
for f in pyproject.toml requirements-pi.txt README.md LICENSE PI_README.txt; do
    [ -f "$f" ] && cp "$f" "$DIST/"
done
[ -f "$DIST/PI_README.txt" ] || { echo "PI_README.txt is missing"; exit 1; }

echo "== wheels for the Pi: linux_armv7l, CPython $PY_VERSION (piwheels, PyPI for pure-Python ones)"
# gmpy2 is left out: it has no armv7l wheel; pi_setup.sh installs Debian's python3-gmpy2 instead.
grep -v '^gmpy2==' requirements-pi.txt > "$DIST/wheels/.req.txt"
"$PY" -m pip download --disable-pip-version-check --quiet --only-binary=:all: \
    --platform linux_armv7l --implementation cp --python-version "$PY_VERSION" \
    --index-url https://www.piwheels.org/simple --extra-index-url https://pypi.org/simple \
    -d "$DIST/wheels" -r "$DIST/wheels/.req.txt"
ls -1 "$DIST/wheels"

echo "== resolution check (every requirement except gmpy2 is in wheels/)"
tmp=$(mktemp -d)
if ! "$PY" -m pip install --disable-pip-version-check --quiet --dry-run --ignore-installed --no-index \
    --find-links "$DIST/wheels" --only-binary=:all: --platform linux_armv7l \
    --implementation cp --python-version "$PY_VERSION" --target "$tmp" -r "$DIST/wheels/.req.txt"; then
    echo "FAILED: wheels/ does not cover requirements-pi.txt"; rm -rf "$tmp" "$DIST"; exit 1
fi
rm -rf "$tmp" "$DIST/wheels/.req.txt"
echo "  all requirements except gmpy2 resolve from wheels/ (the Pi still needs internet for apt)"

echo "== BUNDLE_INFO.json"
"$PY" - "$DIST" <<'PY'
import hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
from scripts.env_report import _git
dist = Path(sys.argv[1])
info = {
    "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "git": _git(),
    "target": "Raspbian bookworm armhf (32-bit), CPython 3.11; gmpy2 from Debian (python3-gmpy2)",
    "wheels": {w.name: hashlib.sha256(w.read_bytes()).hexdigest() for w in sorted((dist / "wheels").glob("*.whl"))},
}
(dist / "BUNDLE_INFO.json").write_text(json.dumps(info, indent=2) + "\n")
g = info["git"]
print(f"  commit {g.get('commit')} dirty={g.get('dirty')}")
if g.get("dirty"):
    print("  NOTE: uncommitted changes are in this bundle; commit first for a clean record")
PY

echo "== safety check"
bad=$(find "$DIST" \( -name '.git' -o -name '.venv' -o -name 'results' -o -name 'docs' -o -name 'paper*' -o -name '__pycache__' \) -print)
if [ -n "$bad" ]; then
    echo "REFUSING: these must not be in the bundle:"; echo "$bad"; rm -rf "$DIST"; exit 1
fi
echo "  no .git, .venv, results/, docs/, paper*, __pycache__"

COPYFILE_DISABLE=1 tar --no-xattrs --no-mac-metadata -czf dist/ps-oosc-pi.tar.gz -C dist ps-oosc-pi
echo
echo "bundle folder : $DIST  ($(du -sh "$DIST" | cut -f1))"
echo "bundle file   : dist/ps-oosc-pi.tar.gz  ($(du -h dist/ps-oosc-pi.tar.gz | cut -f1))"
echo "Copy dist/ps-oosc-pi.tar.gz to the pendrive (PI_README.txt is inside it and next to it):"
cp "$DIST/PI_README.txt" dist/PI_README.txt
echo "  dist/PI_README.txt (a copy, to read before unpacking)"
