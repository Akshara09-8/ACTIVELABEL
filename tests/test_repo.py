"""Repo hygiene: no secrets committed, README links resolve, no common misspellings."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
    return [f for f in out.stdout.splitlines() if (ROOT / f).is_file()]


def test_secret_scan_finds_nothing():
    pytest.importorskip("detect_secrets")
    exe = Path(sys.executable).with_name("detect-secrets")
    cmd = [str(exe) if exe.exists() or exe.with_suffix(".exe").exists() else "detect-secrets"]
    out = subprocess.run(
        [*cmd, "scan", *tracked_files()], cwd=ROOT, capture_output=True, text=True, check=True
    )
    found = {f: [h["type"] for h in hits] for f, hits in json.loads(out.stdout)["results"].items()}
    assert found == {}, f"possible secrets committed: {found}"


DOCS = ["README.md", "api/README.md", "web/README.md", "data/README.md", "docs/report.md"]


@pytest.mark.parametrize("doc", DOCS)
def test_relative_links_resolve(doc):
    path = ROOT / doc
    if not path.exists():
        pytest.skip(f"{doc} not written yet")
    text = path.read_text(encoding="utf-8")
    broken = []
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            continue
        if not (path.parent / target.split("#")[0]).exists():
            broken.append(target)
    assert broken == [], f"{doc} links to missing files: {broken}"


def test_spelling():
    if (
        shutil.which("codespell") is None
        and not Path(sys.executable).with_name("codespell.exe").exists()
    ):
        pytest.skip("codespell not installed")
    exe = shutil.which("codespell") or str(Path(sys.executable).with_name("codespell.exe"))
    files = [d for d in DOCS if (ROOT / d).exists()]
    out = subprocess.run([exe, *files], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout


def test_readme_and_report_numbers_match_results():
    """Every table in the write-up is generated from results/; fail if anyone edits by hand."""
    from experiments import make_tables

    assert make_tables.main(["--check"]) == 0
