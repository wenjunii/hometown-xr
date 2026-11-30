import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(params=[("maintenance", "plan"), ("operations", "status")])
def wrapper(request, tmp_path):
    shell = shutil.which("pwsh")
    if not shell:
        pytest.skip("PowerShell is not installed")
    name, action = request.param
    root = tmp_path / "code only"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    script = scripts / f"{name}.ps1"
    shutil.copyfile(ROOT / "scripts" / script.name, script)
    (root / "main.py").write_text(
        "import json, sys\n"
        "print(json.dumps({'args': sys.argv[1:], 'no_bytecode': sys.dont_write_bytecode}))\n",
        encoding="utf-8",
    )
    command = [shell, "-NoProfile", "-File", str(script), "-Profile", "3080"]
    return command, name, action


def test_readonly_wrapper_reuses_python_and_forwards_exact_bundle_path(wrapper, tmp_path):
    command, name, action = wrapper
    pin = "a" * 40
    bundle = tmp_path / "private evidence.json"
    run = subprocess.run(
        [*command, "-PythonExecutable", sys.executable,
         "-ExpectedCommit", pin, "-Evidence5090", str(bundle)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert run.returncode == 0, run.stderr
    report = json.loads(run.stdout)
    assert report["no_bytecode"]
    assert report["args"] == [
        name, action, "--profile", "3080", "--expected-commit", pin, "--evidence-5090", str(bundle)
    ]


def test_readonly_wrapper_refuses_invalid_python(wrapper, tmp_path):
    command, _, _ = wrapper
    run = subprocess.run(
        [*command, "-PythonExecutable", str(tmp_path / "missing python")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert run.returncode != 0
    assert "PythonExecutable must point to an existing" in run.stderr
