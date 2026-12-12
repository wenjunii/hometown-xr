"""Read saved context previews without fetching or changing source stories."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from config import PASSAGE_MAX_CHARS, PASSAGE_MAX_PARAGRAPHS
from text_normalization import normalize_extracted_text

CAPTURE_FIELDS = ("crawl_id", "source_file", "url", "warc_date")
BASELINE_FIELDS = ("contiguous_paragraphs", "contiguous_characters", "contiguous_sentences")
REPORT_STATUSES = {"review_candidate", "not_fetched", "archive_unavailable", "seed_not_verified", "still_short"}
MAX_REPORT_BYTES = 4 * 1024**2
BOUNDARIES = ("context_limit", "character_limit", "structural_boundary", "document_start", "document_end")


def recorded_captures(row: dict) -> list[dict]:
    """Only the primary capture and the same URL's recorded duplicates are eligible."""
    primary = {key: row.get(key) for key in CAPTURE_FIELDS}
    captures = [primary]
    seen = {(primary["crawl_id"], primary["warc_date"])}
    for item in row.get("captures") or []:
        capture = {key: item.get(key) for key in CAPTURE_FIELDS}
        identity = (capture["crawl_id"], capture["warc_date"])
        if (
            capture["url"] == primary["url"] and identity not in seen
            and all(isinstance(value, str) and value for value in capture.values())
        ):
            captures.append(capture)
            seen.add(identity)
    return captures


def load_context_report(path: str | Path) -> dict[str, dict]:
    """Read one bounded, explicitly chosen local context-preview report."""
    with Path(path).open("rb") as handle:
        data = handle.read(MAX_REPORT_BYTES + 1)
    if len(data) > MAX_REPORT_BYTES:
        raise ValueError("context report exceeds the 4 MiB size limit")
    report = json.loads(data.decode("utf-8-sig"))
    if (
        not isinstance(report, dict)
        or report.get("schema_version") != 1
        or report.get("read_only") is not True
        or report.get("generated_text") is not False
        or not isinstance(report.get("previews"), list)
        or len(report["previews"]) > 100
    ):
        raise ValueError("expected a saved stories context-preview report")
    previews = {}
    for preview in report["previews"]:
        story_id = preview.get("story_id") if isinstance(preview, dict) else None
        if not isinstance(story_id, str) or not story_id or story_id in previews:
            raise ValueError("context report has a missing or duplicate story ID")
        status = preview.get("status")
        if not isinstance(status, str) or status not in REPORT_STATUSES:
            raise ValueError("context report has an unknown preview status")
        previews[story_id] = preview
    return previews


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _archive_details(archive: object, row: dict) -> dict | None:
    if not isinstance(archive, dict):
        return None
    try:
        captured = datetime.fromisoformat(row["warc_date"].replace("Z", "+00:00"))
    except (KeyError, AttributeError, ValueError):
        return None
    if captured.tzinfo is None:
        return None
    digest = archive.get("raw_payload_sha256")
    filename = archive.get("filename")
    kind = archive.get("kind")
    if (
        archive.get("timestamp") != captured.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")
        or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
        or not isinstance(filename, str)
    ):
        return None
    if kind == "wet_conversion":
        if filename != row.get("source_file"):
            return None
    elif kind == "warc_response":
        prefix = re.escape(f"crawl-data/{row.get('crawl_id')}/segments/")
        if not re.fullmatch(prefix + r"[\w.-]+/warc/[\w.-]+\.warc\.gz", filename, re.ASCII):
            return None
    else:
        return None
    return {
        "kind": kind, "filename": filename, "raw_payload_sha256": digest,
        "timestamp": archive["timestamp"],
        **{key: archive[key] for key in ("offset", "length") if type(archive.get(key)) is int},
    }


def _matched_excerpt(excerpt: object, accepted: str) -> dict | None:
    if not isinstance(excerpt, dict) or excerpt.get("omissions") != []:
        return None
    rows = excerpt.get("paragraphs")
    first = excerpt.get("start_paragraph_index")
    seed_first = excerpt.get("seed_paragraph_index")
    seed_last = excerpt.get("seed_end_paragraph_index", seed_first)
    if (
        not isinstance(rows, list) or not 2 <= len(rows) <= PASSAGE_MAX_PARAGRAPHS
        or any(type(index) is not int for index in (first, seed_first, seed_last))
        or not 0 <= first <= seed_first <= seed_last < first + len(rows)
    ):
        return None
    paragraphs = []
    for index, row in enumerate(rows, first):
        if not isinstance(row, dict):
            return None
        if index == seed_first:
            role = "seed"
        elif seed_first < index <= seed_last:
            role = "seed_continuation"
        else:
            role = "context_before" if index < seed_first else "context_after"
        text = row.get("text")
        if (
            row.get("paragraph_index") != index or row.get("role") != role
            or not isinstance(text, str) or not 1 <= len(text) <= PASSAGE_MAX_CHARS
            or row.get("source_text_sha256") != _sha256(text)
        ):
            return None
        paragraphs.append({"paragraph_index": index, "role": role, "text": text})
    text = "\n\n".join(row["text"] for row in paragraphs)
    if (
        len(text) > PASSAGE_MAX_CHARS or excerpt.get("text") != text
        or excerpt.get("source_text_sha256") != _sha256(text)
    ):
        return None
    normalized = [" ".join(normalize_extracted_text(row["text"]).split()) for row in paragraphs]
    needle = " ".join(normalize_extracted_text(accepted).split())
    if not needle:
        return None
    match = re.compile(rf"(?<!\w){re.escape(needle)}(?!\w)")
    marked = " ".join(normalized[seed_first - first : seed_last - first + 1])
    if len(match.findall(" ".join(normalized))) != 1 or not match.search(marked):
        return None
    return {
        "paragraphs": paragraphs,
        "paragraph_count": len(paragraphs),
        "character_count": len(text),
        "start_paragraph_index": first,
        "end_paragraph_index": first + len(paragraphs) - 1,
        **{key: excerpt[key] for key in ("boundary_before", "boundary_after") if excerpt.get(key) in BOUNDARIES},
    }


def context_for_story(preview: dict, row: dict, quality: dict) -> dict:
    """Bind the saved preview to the current accepted passage and exact capture."""
    accepted = (row.get("seed") or {}).get("paragraph")
    captures = recorded_captures(row)
    checked = preview.get("checked_capture", preview.get("capture"))
    if (
        not isinstance(accepted, str) or not accepted.strip()
        or preview.get("accepted_match_paragraph") != accepted
        or preview.get("capture") != captures[0] or checked not in captures
        or preview.get("before") != {key: quality[key] for key in BASELINE_FIELDS}
    ):
        return {"status": "stale_report"}
    status = preview["status"]
    if status != "review_candidate":
        result = {"status": status}
        reason = preview.get("reason")
        occurrences = preview.get("matching_occurrences")
        if isinstance(reason, str):
            result["reason"] = reason[:200]
        if type(occurrences) is int and occurrences >= 0:
            result["matching_occurrences"] = occurrences
        return result
    archive = _archive_details(preview.get("archive"), checked)
    excerpt = _matched_excerpt(preview.get("proposed_excerpt"), accepted)
    if archive is None or excerpt is None:
        return {"status": "invalid_excerpt"}
    return {
        "status": status, "archive": archive, "excerpt": excerpt,
        "capture": checked, "alternate": checked != captures[0],
        "source_text_sha256": preview["proposed_excerpt"]["source_text_sha256"],
    }
