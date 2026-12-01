import hashlib
import shutil
import subprocess
import zipfile

import pytest

import review_kit
from review_kit import build_review_kit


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
