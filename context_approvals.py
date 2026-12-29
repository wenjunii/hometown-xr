"""Optional, private human approvals for recovered excerpts, separate from story reviews."""

from __future__ import annotations

import hashlib
import html
import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from story_context_review import CAPTURE_FIELDS
from story_markdown import story_markdown


def _digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _record(row: dict, preview: dict) -> dict:
    excerpt = preview["excerpt"]
    return {
        "schema_version": 1,
        "generated_text": False,
        "story_id": row["story_id"],
        "match_numbers": row.get("match_numbers", []),
        "language": row.get("language"),
        "accepted_match_paragraph": row["seed"]["paragraph"],
        "primary_capture": {key: row.get(key) for key in CAPTURE_FIELDS},
        "saved_story_sha256": _digest(row["story"]),
        "saved_omissions": row["story"].get("omissions", []),
        "recovered_capture": preview["capture"],
        "alternate_capture": preview["alternate"],
        "archive": preview["archive"],
        "story": {
            **excerpt,
            "text": "\n\n".join(p["text"] for p in excerpt["paragraphs"]),
            "source_text_sha256": preview["source_text_sha256"],
        },
    }


def _markdown_text(value: str) -> str:
    # Archive text must not embed images, links or markup in the reading copy.
    return re.sub(r"([\\`*_\[\]#~|])", r"\\\1", html.escape(value, quote=False))


def _collection(rows: list[dict], *, approved: bool) -> str:
    title = "Approved story collection" if approved else "Private reading copy | Not approved"
    lines = ["# " + title, ""]
    for number, row in enumerate(rows, 1):
        story = row["story"]
        capture = row["recovered_capture"]
        matches = ", ".join(map(str, row["match_numbers"]))
        gaps = story.get("recovered_gaps", [])
        if gaps:
            note = f"Same capture, {sum(g['paragraphs'] for g in gaps)} omitted paragraphs recovered"
        elif row["alternate_capture"]:
            note = "Alternate capture, separate excerpt"
        else:
            note = "Contiguous excerpt around the accepted match"
        lines.extend([
            f"## Matches {matches}", "",
            f"{note} | {capture['warc_date']} | {row['language']}", "",
            f"Source: {_markdown_text(capture['url'])}", "",
        ])
        if approved:
            lines.extend([f"[Plain text](story-{number:04d}.txt)", ""])
        for paragraph in story["paragraphs"]:
            value = _markdown_text(paragraph["text"])
            lines.extend([*(f"> {line}" for line in value.splitlines()), ""])
        lines.extend([f"Source text SHA-256: `{story['source_text_sha256']}`", ""])
    return "\n".join(lines)


def private_directory(directory: Path) -> Path:
    resolved = directory.resolve()
    if not resolved.is_dir() or any(
        (p / ".git").is_file() or (p / ".git" / "HEAD").is_file()
        for p in (resolved, *resolved.parents)
    ):
        raise ValueError("use an existing private directory outside Git")
    return resolved


def write_reading_copy(path: Path, index) -> int:
    """Render verified, not-yet-approved candidates without creating a decision ledger."""
    private_directory(path.parent)
    rows = [
        _record(index.by_id[key], preview)
        for key, preview in index.context_previews.items() if preview["status"] == "review_candidate"
    ]
    rows.sort(key=lambda row: (not row["story"].get("recovered_gaps"), row["match_numbers"], row["story_id"]))
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(_collection(rows, approved=False))
    return len(rows)


class ContextApprovals:
    """Bind approvals to the reviewed content, not just a reusable story ID."""

    def __init__(self, directory: Path, inputs: list[Path]):
        self.directory = private_directory(directory)
        self.ledger = self.directory / "context-decisions.jsonl"
        if self.ledger in (path.resolve() for path in inputs):
            raise ValueError("invalid approval ledger path")
        self.inputs = inputs
        self.initial = self._fingerprints()
        self.lock = threading.RLock()
        self.records = {}
        self.keys = {}

    def _fingerprints(self) -> list[str | None]:
        digests = []
        for path in self.inputs:
            if not path.exists():
                digests.append(None)
                continue
            with path.open("rb") as handle:
                digests.append(hashlib.file_digest(handle, "sha256").hexdigest())
        return digests

    def _require_current(self) -> None:
        if self.initial != self._fingerprints():
            raise ValueError("report or source export changed; reopen the comparison")

    def bind(self, rows: dict, previews: dict) -> None:
        self._require_current()
        self.records = {
            key: _record(rows[key], preview) for key, preview in previews.items()
            if preview["status"] == "review_candidate"
        }
        self.keys = {key: _digest(record) for key, record in self.records.items()}

    def approved(self) -> dict[str, dict]:
        decisions = {}
        with self.lock:
            if self.ledger.is_symlink() or (
                self.ledger.exists() and (not self.ledger.is_file() or self.ledger.stat().st_nlink != 1)
            ):
                raise ValueError("unsafe approval ledger")
            if self.ledger.exists():
                with self.ledger.open(encoding="utf-8") as handle:
                    for line in handle:
                        item = json.loads(line)
                        if not isinstance(item, dict) or item.get("kind") != "context-decision-v1":
                            raise ValueError("unrecognized approval ledger")
                        key = item["story_id"]
                        if key in self.keys and item["evidence_sha256"] == self.keys[key]:
                            decisions[key] = item
        return {key: item for key, item in decisions.items() if item["approved"] is True}

    def decide(self, story_id: str, digest: str, approved: bool) -> dict:
        if (
            story_id not in self.keys or digest != self.keys[story_id]
            or type(approved) is not bool
        ):
            raise ValueError("a current verified excerpt and an explicit decision are required")
        with self.lock:
            self._require_current()
            self.approved()
            decision = {
                "kind": "context-decision-v1", "story_id": story_id,
                "evidence_sha256": digest, "approved": approved,
                "reviewed_at": datetime.now(timezone.utc).isoformat(),
            }
            with self.ledger.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(decision, sort_keys=True) + "\n")
            return decision

    def export(self) -> dict:
        with self.lock:
            self._require_current()
            approved = self.approved()
            if not approved:
                raise ValueError("no current recovered excerpts approved")
            rows = sorted(
                ({**self.records[key], "approval": review} for key, review in approved.items()),
                key=lambda row: (row["match_numbers"], row["story_id"]),
            )
            lines = ["# Approved recovered excerpts", ""]
            for row in rows:
                capture = row["recovered_capture"]
                gaps = sum(item["paragraph_count"] for item in row["saved_omissions"])
                restored = sum(g["paragraphs"] for g in row["story"].get("recovered_gaps", []))
                gap_note = (
                    f"- Same capture: {restored} omitted paragraphs recovered." if restored
                    else f"- Separate contiguous excerpt; the saved version omitted {gaps} paragraphs."
                )
                lines.extend([
                    "## Matches " + ", ".join(map(str, row["match_numbers"])), "",
                    f"- Source: {capture['url']}",
                    f"- Original capture: {row['primary_capture']['warc_date']}",
                    f"- Recovered capture: {capture['warc_date']} ({capture['crawl_id']})",
                    *([gap_note] if gaps or restored else []),
                    f"- Archive: {row['archive']['kind']} | {row['archive']['filename']}",
                    f"- Source text SHA-256: {row['story']['source_text_sha256']}",
                    "", story_markdown(row["story"]), "",
                ])
            # A new directory for each export keeps withdrawn and superseded editions distinct.
            folder = self.directory / datetime.now(timezone.utc).strftime("approved-%Y%m%dT%H%M%S%fZ")
            folder.mkdir()
            with (folder / "recovered.jsonl").open("x", encoding="utf-8", newline="\n") as handle:
                for row in rows:
                    handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            (folder / "recovered.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
            for number, row in enumerate(rows, 1):
                (folder / f"story-{number:04d}.txt").write_bytes(row["story"]["text"].encode())
            (folder / "collection.md").write_text(_collection(rows, approved=True), encoding="utf-8", newline="\n")
            return {"exported": len(rows), "folder": folder.name}
