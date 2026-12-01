import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from venv import EnvBuilder

import pytest


@pytest.fixture(scope="module")
def audit_script():
    powershell = shutil.which("pwsh")
    if not powershell:
        pytest.skip("PowerShell is not installed")

    with TemporaryDirectory(prefix="hometown-xr-audit-test-") as directory:
        root = Path(directory)
        script = root / "scripts" / "dependency-audit.ps1"
        script.parent.mkdir()
        shutil.copyfile(Path(__file__).resolve().parents[1] / "scripts" / script.name, script)
        if os.name == "nt":
            EnvBuilder(with_pip=False).create(root / ".venv")
        else:
            executable = root / ".venv" / "Scripts" / "python.exe"
            executable.parent.mkdir(parents=True)
            executable.symlink_to(sys.executable)

        for filename, key in (
            ("dependency_profiles.py", "HXR_TEST_PROFILE_EXIT"),
            ("dependency_audit.py", "HXR_TEST_AUDIT_EXIT"),
        ):
            (root / filename).write_text(
                "import json, os, sys\n"
                "from pathlib import Path\n"
                "print(json.dumps([Path(sys.argv[0]).name, *sys.argv[1:]]))\n"
                f"raise SystemExit(int(os.environ[{key!r}]))\n",
                encoding="utf-8",
            )
        yield powershell, script


@pytest.mark.parametrize(("profile_exit", "audit_exit"), [(0, 0), (7, 0), (0, 8), (7, 8)])
def test_dependency_audit_runs_both_checks(audit_script, profile_exit, audit_exit):
    powershell, script = audit_script
    command = """
$PSNativeCommandUseErrorActionPreference = $true
$Result = 0
try {
    & $env:HXR_TEST_AUDIT_SCRIPT -Requirements "selected requirements.txt"
}
catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    $Result = 1
}
if (-not $PSNativeCommandUseErrorActionPreference) { exit 2 }
exit $Result
"""
    result = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
        env={
            **os.environ,
            "HXR_TEST_AUDIT_SCRIPT": str(script),
            "HXR_TEST_PROFILE_EXIT": str(profile_exit),
            "HXR_TEST_AUDIT_EXIT": str(audit_exit),
        },
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == int(bool(profile_exit or audit_exit)), result.stderr
    assert [json.loads(line) for line in result.stdout.splitlines()] == [
        ["dependency_profiles.py", "--check"],
        ["dependency_audit.py", "--requirements", "selected requirements.txt"],
    ]
    expected = []
    if profile_exit:
        expected.append(f"Dependency profile validation failed with exit code {profile_exit}.")
    if audit_exit:
        expected.append(f"Dependency vulnerability policy failed with exit code {audit_exit}.")
    assert result.stderr.strip() == " ".join(expected)
