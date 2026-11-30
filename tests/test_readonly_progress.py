import sqlite3
from contextlib import closing

import pytest

import progress
from audit import build_audit_plan
from database_checkpoint import database_sync_status
from progress import ProgressTracker
from recovery_campaign import build_recovery_plan


def test_missing_checkpoint_is_not_restored_by_read_only_plans(tmp_path, monkeypatch):
    path = tmp_path / "absent" / "progress.db"
    archived = tmp_path / "progress.db.gz"
    archived.write_bytes(b"untouched archive")
    monkeypatch.setattr(progress, "DB_PATH", path)
    monkeypatch.setattr(progress, "DB_ARCHIVE_PATH", archived)
    tracker = ProgressTracker(read_only=True)

    assert tracker.get_summary()["total_files"] == 0
    assert tracker.database_status["status"] == "missing"
    assert not tracker.database_status["available"]
    assert build_audit_plan("signature")["progress_database"]["status"] == "missing"
    assert not build_recovery_plan()["progress_database"]["available"]
    assert not path.parent.exists()
    assert archived.read_bytes() == b"untouched archive"


def test_legacy_schema_is_read_without_migrating(tmp_path):
    path = tmp_path / "progress.db"
    with closing(sqlite3.connect(path)) as writer, writer:
        writer.executescript(
            """
            CREATE TABLE processing_state (
                file_path TEXT PRIMARY KEY, crawl_id TEXT, status TEXT,
                records_processed INTEGER, matches_found INTEGER,
                error_message TEXT, started_at TEXT, completed_at TEXT
            );
            INSERT INTO processing_state VALUES
                ('completed.gz', 'crawl', 'completed', 9, 2, NULL, NULL, 'date'),
                ('failed.gz', 'crawl', 'failed', 0, 0, '503', NULL, 'date');
            """
        )
    before = path.read_bytes()
    tracker = ProgressTracker(path, read_only=True)

    assert tracker.get_summary()["total_matches"] == 2
    assert tracker.get_failure_summary()["retryable_now"] == 1
    assert tracker.get_filter_signature_summary("signature")["unknown"] == 1
    assert tracker.get_signature_adoptions() == []
    assert tracker.sample_completed_for_audit("signature", 1)[0]["signature_state"] == "unknown"
    assert tracker.select_failed_sources()[0]["attempt_count"] == 0
    assert tracker.database_status["status"] == "legacy"
    assert path.read_bytes() == before


def test_read_only_handle_cannot_initialize_crawl_paths(tmp_path):
    path = tmp_path / "progress.db"
    tracker = ProgressTracker(path)
    tracker.initialize_paths(["existing"])
    before = path.read_bytes()
    viewer = ProgressTracker(path, read_only=True)

    assert viewer.get_summary()["pending"] == 1
    assert viewer.database_status["status"] == "current"
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        viewer.initialize_paths(["unexpected"])
    assert path.read_bytes() == before


def test_reader_sees_committed_wal_rows_and_does_not_create_missing_sidecars(tmp_path):
    path = tmp_path / "progress.db"
    ProgressTracker(path)
    viewer = ProgressTracker(path, read_only=True)
    with closing(sqlite3.connect(path)) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        with writer:
            writer.execute("INSERT INTO processing_state(file_path) VALUES ('existing')")
        assert viewer.get_summary()["pending"] == 1
        assert viewer.database_status["available"]

    before = sorted(tmp_path.iterdir())
    assert viewer.get_summary()["total_files"] == 0
    assert viewer.database_status["status"] == "unavailable"
    assert "sidecars" in viewer.database_status["detail"]
    assert sorted(tmp_path.iterdir()) == before


def test_code_only_checkpoint_reports_unavailable_archive_without_restoring(tmp_path):
    path = tmp_path / "progress.db"
    archive = tmp_path / "archive.gz"
    archive.write_bytes(b"version https://git-lfs.github.com/spec/v1\n")

    result = database_sync_status(path, archive)
    assert not result["synchronized"]
    assert result["archive_error"]
    assert not path.exists()
