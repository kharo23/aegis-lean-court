# ruff: noqa: E501
"""The tables in the README and docs/v2_results.md must be exactly what the tracked evidence JSON gives."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _rows(script: str, evidence: str) -> list[str]:
    out = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / script),
            "--from-evidence",
            str(ROOT / "docs" / "evidence" / evidence),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [
        ln
        for ln in out.splitlines()
        if ln.startswith("| ") and not ln.startswith("| Planner") and not ln.startswith("| Shift")
    ]


def _tables(text: str, header_prefix: str) -> list[list[str]]:
    """Every markdown table whose header line starts with header_prefix, as its list of data rows, in document order."""
    lines, out, i = text.splitlines(), [], 0
    while i < len(lines):
        if lines[i].startswith(header_prefix):
            j = i + 2
            rows = []
            while j < len(lines) and lines[j].startswith("| "):
                rows.append(lines[j])
                j += 1
            out.append(rows)
            i = j
        else:
            i += 1
    return out


def test_platform_batch_tables_match_readme_and_docs():
    rows = _rows("build_platform_evidence.py", "cyberwave_platform_batch_2026-12-21.json")
    assert len(rows) == 12
    for doc in ("README.md", "docs/v2_results.md"):
        tables = _tables((ROOT / doc).read_text(), "| Planner | Checks | Planned")
        assert tables == [rows[:6], rows[6:]], doc  # first batch, then second batch, nothing else


def test_extended_scenario_table_matches_readme_and_docs():
    rows = _rows("build_shift_evidence.py", "cyberwave_platform_extended_scenario_2026-12-21.json")
    assert len(rows) == 4
    for doc in ("README.md", "docs/v2_results.md"):
        tables = _tables((ROOT / doc).read_text(), "| Shift | Checks")
        assert tables == [rows], doc
