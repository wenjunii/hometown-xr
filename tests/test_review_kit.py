import hashlib
import json
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

import review_kit
from review_kit import build_review_kit, verify_review_kit


def git(root, *args, request=b""):
    return subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        cwd=root,
        input=request,
        capture_output=True,
        check=True,
    ).stdout


def commit_files(root):
    git(root, "add", "-f", "--", ".")
    git(root, "commit", "-qm", "Synthetic code review fixture")
    return git(root, "rev-parse", "HEAD").decode().strip()


@pytest.fixture
def history(tmp_path):
    if not shutil.which("git"):
        pytest.skip("Git is not installed")
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "core.autocrlf", "true")
    for name, content in {
        "README.md": b"Pinned instructions\n",
        "scripts/tool.ps1": b"Write-Output 'committed'\n",
        ".github/workflows/ci.yml": b"name: Test\n",
        "tests/fixtures/filter_cases.json": b"[]\n",
        "tests/fixtures/unreviewed.json": b"{}\n",
        "docs/notes.json": b'{"example": "private report"}\n',
        "data/output/result.json": b'{"example": "private research"}\n',
        ".codex/config.toml": b'model = "local-only"\n',
        ".env": b"fixture only\n",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    previous = commit_files(root)
    (root / "requirements-lock.txt").write_bytes(b"example==1.0\n")
    return root, previous, commit_files(root)


def test_code_zip_uses_exact_git_blobs_and_excludes_private_files(history, tmp_path):
    root, previous, commit = history
    (root / "scripts/tool.ps1").write_bytes(b"Write-Output 'local edit'\n")
    output = tmp_path / "code review.zip"
    report = build_review_kit(root, commit, output, require_ancestors=(previous,))

    assert report["review_only"] is True
    assert report["contains_project_data"] is False
    assert report["verified_ancestors"] == [previous]
    assert report["commit"] == commit
    assert report["sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert report["files"] == 5
    prefix = f"hometown-xr-{commit[:8]}-review-only/"
    with zipfile.ZipFile(output) as archive:
        assert archive.comment == commit.encode("ascii")
        assert set(archive.namelist()) == {
            prefix + path for path in (
                "README.md", "scripts/tool.ps1", ".github/workflows/ci.yml",
                "tests/fixtures/filter_cases.json", "requirements-lock.txt",
            )
        }
        assert archive.read(prefix + "scripts/tool.ps1") == git(
            root, "show", f"{commit}:scripts/tool.ps1",
        )


def test_code_zip_refuses_incomplete_ancestry_and_floating_refs(history, tmp_path):
    root, previous, commit = history
    output = tmp_path / "review.zip"
    with pytest.raises(ValueError, match="not a verified ancestor"):
        build_review_kit(root, previous, output, require_ancestors=(commit,))
    with pytest.raises(ValueError, match="full Git commit ID"):
        build_review_kit(root, "HEAD", output)
    assert not output.exists()


def test_compare_marks_stale_code_and_locks_without_certifying_runtime(history, tmp_path, monkeypatch):
    import portable_transfer

    root, old, new = history
    archive = tmp_path / "review.zip"
    kit = build_review_kit(root, old, archive)
    monkeypatch.setattr(portable_transfer, "compare_local_checkpoint", lambda source: {"data_matches_checkpoint": True})
    result = review_kit.compare_review_kit(root, archive, old, kit["sha256"], root, new)
    assert result["local_committed_head"] == new
    assert result["git_files_verified"] and not result["kit"]["same_tree"]
    assert "review_zip_outdated" in result["attention"]
    assert "review_zip_pin_differs" not in result["attention"]
    assert not result["kit"]["same_commit"] and result["kit"]["changed_files"] == 1
    assert result["kit"]["changed_manifests"] == ["requirements-lock.txt"]
    assert result["validation_reference"]["same_commit"]
    assert not result["gpu_evidence_verified"] and not result["deployment_approved"]
    assert not result["applied"] and result["production"]["data_matches_checkpoint"]
    with pytest.raises(ValueError, match="checksum"):
        review_kit.compare_review_kit(root, archive, old, "0" * 64, root, new)


@pytest.mark.parametrize("outside_kit", [False, True])
def test_compare_distinguishes_pin_drift_from_review_file_changes(history, tmp_path, monkeypatch, outside_kit):
    import portable_transfer

    root, _, previous = history
    if outside_kit:
        (root / "docs/notes.json").write_bytes(b"{}")
        pinned = commit_files(root)
    else:
        git(root, "commit", "--allow-empty", "-qm", "Different commit, identical tree")
        pinned = git(root, "rev-parse", "HEAD").decode().strip()
    archive = tmp_path / "review.zip"
    kit = build_review_kit(root, pinned, archive)
    git(root, "switch", "--detach", previous)
    monkeypatch.setattr(portable_transfer, "compare_local_checkpoint", lambda source: {})
    result = review_kit.compare_review_kit(root, archive, pinned, kit["sha256"], root, pinned)
    assert result["git_files_verified"] and not result["kit"]["same_commit"]
    assert result["kit"]["same_tree"] == (not outside_kit)
    assert result["kit"]["changed_files"] == 0
    assert "review_zip_outdated" not in result["attention"]
    assert {"review_zip_pin_differs", "validation_pin_differs"} <= set(result["attention"])
    assert not result["gpu_evidence_verified"] and not result["transfer_approved"]


@pytest.mark.parametrize("change", ["bytes", "mode", "missing", "extra"])
def test_git_check_rejects_repacked_files_even_with_matching_zip_hash(history, tmp_path, change):
    root, _, pinned = history
    original = tmp_path / "original.zip"
    archive = tmp_path / "review.zip"
    build_review_kit(root, pinned, original)
    prefix = f"hometown-xr-{pinned[:8]}-review-only/"
    with zipfile.ZipFile(original) as src, zipfile.ZipFile(archive, "w") as dest:
        dest.comment = src.comment
        for member in src.infolist():
            payload = src.read(member)
            if member.filename == prefix + "README.md":
                if change == "missing":
                    continue
                if change == "bytes":
                    payload = b"X" + payload[1:]
                if change == "mode":
                    member.external_attr ^= 0o111 << 16
            dest.writestr(member, payload)
        if change == "extra":
            dest.writestr(prefix + "extra.py", b"# Extra file\n")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert not verify_review_kit(archive, pinned, digest)["git_files_verified"]
    with pytest.raises(ValueError, match="differs from the pinned Git commit"):
        verify_review_kit(archive, pinned, digest, git_root=root)
    with pytest.raises(ValueError, match="differs from the pinned Git commit"):
        review_kit.compare_review_kit(root, archive, pinned, digest, root, pinned)


def test_handoff_flags_private_decisions_without_showing_them(history, tmp_path, monkeypatch):
    import portable_transfer

    root, old, new = history
    archive = tmp_path / "review.zip"
    kit = build_review_kit(root, old, archive)
    directory = tmp_path / "private"
    directory.mkdir()
    (directory / "annotations.jsonl").write_text("sensitive research\n")
    decision = {"kind": "context-decision-v1", "story_id": "private-id", "evidence_sha256": "b" * 64}
    (directory / "context-decisions.jsonl").write_text(
        "".join(json.dumps({**decision, "approved": value}) + "\n" for value in (True, False))
    )
    (root / "uncommitted.py").write_text("# changed\n")
    monkeypatch.setattr(portable_transfer, "compare_local_checkpoint", lambda source: {
        "code_matches_checkpoint": True, "data_matches_checkpoint": True,
    })
    result = review_kit.compare_review_kit(
        root, archive, old, kit["sha256"], root, new, review_directories=(directory,),
    )
    assert not result["transfer_approved"]
    assert {"review_zip_outdated", "uncommitted_code", "reconcile_private_reviews"} <= set(result["attention"])
    assert result["private_reviews"][0]["withdrawn_records"] == 1
    assert result["private_reviews"][0]["approved_records"] == 0
    assert "private-id" not in json.dumps(result) and "sensitive research" not in json.dumps(result)


def test_code_zip_does_not_overwrite_or_write_inside_checkout(history, tmp_path):
    root, _, commit = history
    existing = tmp_path / "review.zip"
    existing.write_bytes(b"keep")
    with pytest.raises(ValueError, match="already exists"):
        build_review_kit(root, commit, existing)
    with pytest.raises(ValueError, match="outside the checkout"):
        build_review_kit(root, commit, root / "review.zip")
    other = tmp_path / "other"
    git(root, "worktree", "add", "-q", "--detach", str(other), commit)
    with pytest.raises(ValueError, match="outside the checkout"):
        build_review_kit(root, commit, other / "review.zip")
    with pytest.raises(ValueError, match="new ZIP"):
        build_review_kit(root, commit, tmp_path / "existing.zip:stream.zip")
    assert existing.read_bytes() == b"keep"
    assert not (root / "review.zip").exists()


def test_code_zip_refuses_credentials_in_selected_code(history, tmp_path):
    root, _, _ = history
    (root / "scripts/tool.ps1").write_bytes(b"-----BEGIN " + b"PRIVATE KEY-----\n")
    commit = commit_files(root)
    output = tmp_path / "review.zip"
    with pytest.raises(ValueError, match="credential scan blocked scripts/tool.ps1"):
        build_review_kit(root, commit, output)
    assert not output.exists()


def test_code_zip_refuses_links_and_large_inputs(history, tmp_path, monkeypatch):
    root, _, commit = history
    output = tmp_path / "review.zip"
    with monkeypatch.context() as context:
        context.setattr(review_kit, "MAX_CODE_BYTES", 1)
        with pytest.raises(ValueError, match="code-only size limit"):
            build_review_kit(root, commit, output)
    oid = git(root, "hash-object", "-w", "--stdin", request=b"README.md").decode().strip()
    git(root, "update-index", "--add", "--cacheinfo", f"120000,{oid},scripts/link.ps1")
    git(root, "commit", "-qm", "Fixture Git link")
    linked = git(root, "rev-parse", "HEAD").decode().strip()
    with pytest.raises(ValueError, match="unsafe or colliding review archive path"):
        build_review_kit(root, linked, output)
    assert not output.exists()


def test_verify_built_zip_without_git(history, tmp_path, monkeypatch):
    root, _, commit = history
    path = tmp_path / "review.zip"
    built = build_review_kit(root, commit, path)
    original = path.read_bytes()

    def unexpected_git(*args, **kwargs):
        pytest.fail("offline verification used Git")

    monkeypatch.setattr(review_kit, "_git", unexpected_git)
    report = verify_review_kit(path, commit.upper(), built["sha256"].upper())
    assert report["verified"] and report["review_only"]
    assert not report["git_files_verified"]
    assert report["commit"] == commit
    assert report["files"] == built["files"]
    assert path.read_bytes() == original
    assert {entry.name for entry in tmp_path.iterdir()} == {"source", "review.zip"}


def test_powershell_sender_verifies_against_git_from_another_directory(history, tmp_path):
    pwsh = shutil.which("pwsh")
    if not pwsh:
        pytest.skip("PowerShell is not installed")
    root, _, commit = history
    archive = tmp_path / "code review.zip"
    kit = build_review_kit(root, commit, archive)
    for name in ("review_kit.py", "credential_guard.py", "scripts/review-kit.ps1"):
        shutil.copyfile(Path(review_kit.__file__).parent / name, root / name)
    result = subprocess.run(
        [pwsh, "-NoProfile", "-NonInteractive", "-File", str(root / "scripts/review-kit.ps1"),
         "-Action", "verify", "-CheckGit", "-PythonExecutable", sys.executable,
         "-Commit", commit, "-Archive", archive.name, "-ExpectedSha256", kit["sha256"]],
        cwd=tmp_path, capture_output=True, text=True, timeout=90 if sys.platform == "win32" else 30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["git_files_verified"] is True


PIN = "a" * 40
PREFIX = f"hometown-xr-{PIN[:8]}-review-only/"


def _fixture_zip(tmp_path, members):
    path = tmp_path / "review.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.comment = PIN.encode("ascii")
        for name, content in members:
            archive.writestr(PREFIX + name if isinstance(name, str) else name, content)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("launcher", ["python", "powershell"])
def test_detached_verifier_uses_trusted_python(tmp_path, monkeypatch, launcher):
    path, sha = _fixture_zip(tmp_path, [("README.md", b"Review only\n")])
    trusted = tmp_path / "trusted verifier"
    trusted.mkdir()
    root = Path(review_kit.__file__).parent
    for name in ("review_kit.py", "credential_guard.py"):
        shutil.copyfile(root / name, trusted / name)
    monkeypatch.setenv("PYTHONHOME", str(tmp_path / "invalid home"))
    if launcher == "powershell":
        pwsh = shutil.which("pwsh")
        if not pwsh:
            pytest.skip("PowerShell is not installed")
        script = trusted / "scripts/review-kit.ps1"
        script.parent.mkdir()
        shutil.copyfile(root / "scripts/review-kit.ps1", script)
        # Explicit selection must bypass even an existing, broken local environment.
        stale = trusted / ".venv/Scripts/python.exe"
        stale.parent.mkdir(parents=True)
        stale.touch()
        command = [
            pwsh, "-NoProfile", "-NonInteractive", "-File", str(script),
            "-PythonExecutable", sys.executable, "-Action", "verify",
            "-Commit", PIN, "-Archive", path.name, "-ExpectedSha256",
        ]
    else:
        command = [
            sys.executable, "-B", "-s", "-E", str(trusted / "review_kit.py"),
            "--action", "verify", "--commit", PIN, "--archive", path.name, "--expected-sha256",
        ]

    before = set(tmp_path.rglob("*"))
    for checksum in (sha, "0" * 64):
        result = subprocess.run(
            [*command, checksum], cwd=tmp_path, capture_output=True, text=True,
            timeout=90 if sys.platform == "win32" else 30,
        )
        if checksum == sha:
            assert result.returncode == 0, result.stderr
            assert json.loads(result.stdout)["verified"]
        else:
            assert result.returncode != 0
            assert "checksum" in result.stderr
    assert set(tmp_path.rglob("*")) == before


def test_verify_legacy_directory_entries_and_pins(tmp_path):
    path, sha = _fixture_zip(tmp_path, [
        ("", b""), ("scripts/", b""), ("scripts/tool.ps1", b"Write-Output 'ok'\n"),
    ])
    assert verify_review_kit(path, PIN, sha)["files"] == 1
    with pytest.raises(ValueError, match="checksum"):
        verify_review_kit(path, PIN, "b" * 64)
    with pytest.raises(ValueError, match="expected commit"):
        verify_review_kit(path, "a" * 8 + "b" * 32, sha)
    with pytest.raises(ValueError, match="full Git commit"):
        verify_review_kit(path, PIN[:8], sha)
    with pytest.raises(ValueError, match="full expected SHA-256"):
        verify_review_kit(path, PIN, sha[:12])


@pytest.mark.parametrize("name, reason", [
    ("data/report.json", "outside the code-only allowlist"),
    ("../README.md", "unsafe or colliding path"),
    ("README.md/../tool.py", "unsafe or colliding path"),
    ("unused/", "unexpected directories"),
    ("readme.py", "unsafe or colliding path"),
])
def test_verify_rejects_unexpected_and_colliding_members(tmp_path, name, reason):
    members = [("Readme.py", b"# fixture\n"), (name, b"" if name.endswith("/") else b"# fixture\n")]
    path, sha = _fixture_zip(tmp_path, members)
    with pytest.raises(ValueError, match=reason):
        verify_review_kit(path, PIN, sha)


def test_verify_rejects_links_and_credential_patterns(tmp_path):
    link = zipfile.ZipInfo(PREFIX + "scripts/link.ps1")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    path, sha = _fixture_zip(tmp_path, [(link, b"../../other")])
    with pytest.raises(ValueError, match="unsafe or unsupported entry"):
        verify_review_kit(path, PIN, sha)
    path, sha = _fixture_zip(tmp_path, [("README.md", b"-----BEGIN " + b"PRIVATE KEY-----\n")])
    with pytest.raises(ValueError, match="credential scan blocked"):
        verify_review_kit(path, PIN, sha)


def test_verify_enforces_budgets_and_checks_crc(tmp_path, monkeypatch):
    payload = b"EXACT FIXTURE TO BECOME CORRUPTED\n"
    path, sha = _fixture_zip(tmp_path, [("README.md", payload)])
    with monkeypatch.context() as patch:
        patch.setattr(review_kit, "MAX_ZIP_BYTES", 1)
        with pytest.raises(ValueError, match="archive size limit"):
            verify_review_kit(path, PIN, sha)
    with monkeypatch.context() as patch:
        patch.setattr(review_kit, "MAX_CODE_BYTES", 1)
        with pytest.raises(ValueError, match="code-only size limit"):
            verify_review_kit(path, PIN, sha)
    corrupted = path.read_bytes().replace(payload, b"X" + payload[1:], 1)
    assert hashlib.sha256(corrupted).hexdigest() != sha
    path.write_bytes(corrupted)
    with pytest.raises(ValueError, match="invalid or corrupt review ZIP"):
        verify_review_kit(path, PIN, hashlib.sha256(corrupted).hexdigest())
