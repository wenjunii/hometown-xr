import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def pwsh():
    shell = shutil.which("pwsh")
    if not shell:
        pytest.skip("PowerShell is not installed")
    return shell


@pytest.mark.parametrize(("wrapper", "entry", "args"), [
    ("review-kit", "review_kit.py", ["-Commit", "a" * 40, "-Archive", "unused.zip"]),
    ("transfer", "portable_transfer.py", ["-Action", "source-check"]),
    ("stories", "main.py", ["-Action", "quality"]),
    ("stories", "main.py", ["-Action", "context-preview"]),
    ("codex-project", "scripts/codex_project.py", []),
    ("security-check", "credential_guard.py", ["-Scope", "staged"]),
])
def test_success_without_report_is_rejected(tmp_path, pwsh, wrapper, entry, args):
    root = tmp_path / "isolated checkout"
    script = root / "scripts" / f"{wrapper}.ps1"
    script.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "scripts" / script.name, script)
    (root / entry).write_text("print('   ')\n", encoding="utf-8")
    if wrapper != "security-check":
        args = [*args, "-PythonExecutable", sys.executable]

    result = subprocess.run(
        [pwsh, "-NoProfile", "-NonInteractive", "-File", str(script), *args],
        cwd=tmp_path, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode != 0
    assert "report received" in result.stderr
    assert not result.stdout.strip()
