import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {"model": "gpt-6.3-astra", "model_reasoning_effort": "xhigh"}


@pytest.fixture
def checkout(tmp_path):
    folder = tmp_path / "other checkout"
    (folder / "scripts").mkdir(parents=True)
    for name in ("codex_project.py", "codex-project.ps1"):
        shutil.copyfile(ROOT / "scripts" / name, folder / "scripts" / name)
    return folder


def run_cli(checkout, *args):
    return subprocess.run(
        [sys.executable, "-I", "-B", str(checkout / "scripts/codex_project.py"), *args],
        cwd=checkout.parent, capture_output=True, text=True, timeout=30,
    )


def test_project_preference_is_opt_in_and_repeatable(checkout):
    config = checkout / ".codex/config.toml"
    preview = run_cli(checkout)
    assert preview.returncode == 1 and json.loads(preview.stdout)["status"] == "missing"
    assert not config.parent.exists()
    applied = run_cli(checkout, "--apply")
    assert applied.returncode == 0 and json.loads(applied.stdout)["status"] == "created"
    assert tomllib.loads(config.read_text()) == EXPECTED
    with config.open("a", encoding="utf-8") as stream:
        stream.write('# preserve this comment\n[local]\nvalue = "private fixture"\n')
    before = config.read_bytes()
    for args in ([], ["--apply"]):
        again = run_cli(checkout, *args)
        assert again.returncode == 0 and json.loads(again.stdout)["status"] == "matched"
        assert "private fixture" not in again.stdout + again.stderr
        assert config.read_bytes() == before
    assert not (checkout.parent / ".codex").exists()


@pytest.mark.parametrize("contents, code", [
    ('model = "private fixture"\n', 1),
    ('[profile]\nmodel = "gpt-6.3-astra"\nmodel_reasoning_effort = "xhigh"\n', 1),
    ('model = "gpt-6.3-astra"\nmodel_reasoning_effort = "max"\n', 1),
    ('model = "private fixture\n', 2),
])
def test_existing_settings_are_not_printed_or_overwritten(checkout, contents, code):
    config = checkout / ".codex/config.toml"
    config.parent.mkdir()
    config.write_bytes(contents.encode())
    result = run_cli(checkout, "--apply")
    assert result.returncode == code
    assert "private fixture" not in result.stdout + result.stderr
    assert config.read_bytes() == contents.encode()


@pytest.mark.parametrize("link_folder", [True, False])
def test_linked_settings_are_refused(checkout, link_folder):
    other = checkout.parent / "outside"
    other.mkdir()
    folder = checkout / ".codex"
    try:
        if link_folder:
            folder.symlink_to(other, target_is_directory=True)
        else:
            folder.mkdir()
            (folder / "config.toml").symlink_to(other / "missing.toml")
    except OSError:
        pytest.skip("Creating symlinks is not available on this host")
    assert run_cli(checkout, "--apply").returncode == 2
    assert not list(other.iterdir())


def test_powershell_applies_only_to_its_own_checkout(checkout):
    pwsh = shutil.which("pwsh")
    if not pwsh:
        pytest.skip("PowerShell is not installed")
    result = subprocess.run(
        [pwsh, "-NoProfile", "-NonInteractive", "-File", str(checkout / "scripts/codex-project.ps1"),
         "-PythonExecutable", sys.executable, "-Apply"],
        cwd=checkout.parent, capture_output=True, text=True,
        timeout=90 if sys.platform == "win32" else 30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "created"
    assert tomllib.loads((checkout / ".codex/config.toml").read_text()) == EXPECTED
    assert not (checkout.parent / ".codex").exists()


def test_private_settings_ignored_and_forced_add_blocked(checkout):
    shutil.copyfile(ROOT / ".gitignore", checkout / ".gitignore")
    subprocess.run(["git", "init", "-q"], cwd=checkout, check=True)
    assert run_cli(checkout, "--apply").returncode == 0
    path = ".codex/config.toml"
    subprocess.run(["git", "check-ignore", "-q", "--", path], cwd=checkout, check=True)
    subprocess.run(["git", "add", "-f", "--", path], cwd=checkout, check=True)
    scan = subprocess.run(
        [sys.executable, "-B", str(ROOT / "credential_guard.py"), "--scope", "staged"],
        cwd=checkout, capture_output=True, text=True, timeout=30,
    )
    assert scan.returncode == 1 and "credential-like path" in scan.stderr
    assert (checkout / path).is_file()
