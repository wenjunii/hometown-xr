"""Propose longer contiguous source excerpts without changing accepted matches."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import requests
from warcio.archiveiterator import ArchiveIterator
from warcio.exceptions import ArchiveLoadFailed

from config import CC_BASE_URL, PASSAGE_MAX_CHARS, PASSAGE_MAX_PARAGRAPHS
from full_source_recovery import extract_visible_document
from story_context import expand_story_window
from story_review import DEFAULT_STORY_EXPORT, DEFAULT_STORY_REVIEWS, build_quality_review_report
from text_normalization import normalize_extracted_text

MAX_FETCHES = 10
MAX_INDEX_BYTES = 256 * 1024
MAX_CAPTURE_BYTES = 2 * 1024 * 1024
MAX_SEED_PARAGRAPHS = 6
logger = logging.getLogger(__name__)


def _timestamp(value: str) -> str:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("capture timestamp has no timezone")
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")


def _bounded_get(
    session: requests.Session,
    url: str,
    limit: int,
    *,
    params: dict | None = None,
    byte_range: tuple[int, int] | None = None,
) -> bytes:
    headers = {"Accept-Encoding": "identity"}
    if byte_range is not None:
        start, end = byte_range
        headers["Range"] = f"bytes={start}-{end}"
    deadline = monotonic() + 25
    with session.get(
        url, params=params, headers=headers, stream=True, allow_redirects=False, timeout=(5, 10)
    ) as response:
        response.raise_for_status()
        if byte_range is None:
            if response.status_code != 200:
                raise ValueError("index did not return a successful exact lookup")
        elif (
            response.status_code != 206
            or not response.headers.get("Content-Range", "").startswith(f"bytes {start}-{end}/")
        ):
            raise ValueError("archive did not return the requested byte range")
        data = bytearray()
        for chunk in response.iter_content(chunk_size=32 * 1024):
            if monotonic() > deadline or len(data) + len(chunk) > limit:
                raise ValueError("archive lookup exceeded the pilot budget")
            data.extend(chunk)
    return bytes(data)


def fetch_exact_document(session: requests.Session, capture: dict) -> dict:
    """Fetch only a uniquely identified, bounded Common Crawl response."""
    crawl, address, warc_date = (
        str(capture.get(key) or "") for key in ("crawl_id", "url", "warc_date")
    )
    if not re.fullmatch(r"CC-MAIN-[0-9]{4}-[0-9]{2}", crawl):
        raise ValueError("capture does not have a supported indexed crawl")
    url = urlsplit(address)
    if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None:
        raise ValueError("capture URL is not a public HTTP address")
    timestamp = _timestamp(warc_date)
    raw = _bounded_get(
        session, f"https://index.commoncrawl.org/{crawl}-index", MAX_INDEX_BYTES,
        params={"url": address, "output": "json", "from": timestamp, "to": timestamp},
    )
    locations = set()
    path_pattern = rf"crawl-data/{crawl}/segments/[A-Za-z0-9_.-]+/warc/[A-Za-z0-9_.-]+\.warc\.gz"
    for line in raw.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or (
            row.get("timestamp") != timestamp or row.get("url") != address
            or str(row.get("status")) != "200"
        ):
            continue
        filename = str(row.get("filename") or "")
        offset, length = str(row.get("offset", "")), str(row.get("length", ""))
        if not (
            re.fullmatch(path_pattern, filename)
            and re.fullmatch(r"[0-9]{1,16}", offset)
            and re.fullmatch(r"[0-9]{1,10}", length)
        ):
            continue
        if filename.split("/")[3] in {".", ".."}:
            continue
        locations.add((filename, int(offset), int(length)))
    if len(locations) != 1:
        raise LookupError("no unique exact capture in the Common Crawl index")
    filename, offset, length = locations.pop()
    if not 1 <= length <= MAX_CAPTURE_BYTES:
        raise ValueError("archived response exceeds the pilot size limit")
    data = _bounded_get(
        session, CC_BASE_URL + filename, length, byte_range=(offset, offset + length - 1)
    )
    if len(data) != length:
        raise ValueError("archive range is incomplete")
    record = next(ArchiveIterator(io.BytesIO(data)))
    headers = record.rec_headers
    if (
        record.rec_type != "response" or record.http_headers is None
        or record.http_headers.get_statuscode() != "200"
        or (headers.get_header("WARC-Target-URI") or "").strip("<>") != address
        or _timestamp(headers.get_header("WARC-Date") or "") != timestamp
    ):
        raise ValueError("archived response identity differs from the accepted capture")
    payload = record.content_stream().read(MAX_CAPTURE_BYTES + 1)
    if len(payload) > MAX_CAPTURE_BYTES:
        raise ValueError("decoded response exceeds the pilot size limit")
    content_type = record.http_headers.get_header("Content-Type") or ""
    text = extract_visible_document(payload, content_type, normalize=False)
    return {
        "paragraphs": [value for value in text.split("\n\n") if value],
        "archive": {
            "filename": filename, "offset": offset, "length": length, "timestamp": timestamp,
            "raw_payload_sha256": hashlib.sha256(payload).hexdigest(),
        },
    }


def _normalized(value: str) -> str:
    return " ".join(normalize_extracted_text(value).split())


def preview_window(row: dict, document: dict) -> dict:
    source = document["paragraphs"]
    paragraphs = [_normalized(value) for value in source]
    seed = str(row.get("accepted_match_paragraph") or "")
    normalized_seed = _normalized(seed)
    document_text = " ".join(paragraphs)
    matches = list(re.finditer(
        rf"(?<!\w){re.escape(normalized_seed)}(?!\w)", document_text
    )) if normalized_seed else []
    if len(matches) != 1:
        return {"status": "seed_not_verified", "matching_occurrences": len(matches)}
    start, end = matches[0].span()
    indices = []
    offset = 0
    for index, text in enumerate(paragraphs):
        if start < offset + len(text) and end > offset:
            indices.append(index)
        offset += len(text) + 1
    first, last = indices[0], indices[-1]
    anchor = source[first:last + 1]
    if len(anchor) > MAX_SEED_PARAGRAPHS or len("\n\n".join(anchor)) > PASSAGE_MAX_CHARS:
        return {"status": "still_short", "reason": "seed exceeds whole-paragraph budget"}
    window = expand_story_window(
        paragraphs, first, source_paragraphs=source, seed_end_index=last,
        before=5, after=6, include_linked_context=False,
    ).payload
    if (
        not window["story_length_ready"] or window["paragraph_count"] < 2
        or window["normalized_character_count"] <= row["contiguous_characters"]
        or window["character_count"] > PASSAGE_MAX_CHARS
        or window["paragraph_count"] > PASSAGE_MAX_PARAGRAPHS
    ):
        return {"status": "still_short", "reason": "no longer bounded contiguous excerpt"}
    return {
        "status": "review_candidate",
        "seed_correspondence": (
            "exact" if first == last and source[first] == seed
            else "normalized" if first == last and paragraphs[first] == normalized_seed
            else "matched_span"
        ),
        "archive": document["archive"],
        "proposed_excerpt": window,
    }


def _fetch_selection(queue: list[dict], limit: int) -> set[str]:
    # Sample distinct crawls first, retaining the quality-queue order within each.
    leaders = {}
    for row in queue:
        leaders.setdefault(row["capture"]["crawl_id"], row["story_id"])
    return set(list(dict.fromkeys([*leaders.values(), *(row["story_id"] for row in queue)]))[:limit])


def build_context_preview(
    export_path: str | Path = DEFAULT_STORY_EXPORT,
    *,
    short_export_path: str | Path | None = None,
    reviews_path: str | Path = DEFAULT_STORY_REVIEWS,
    language: str = "",
    offset: int = 0,
    limit: int = 35,
    fetch_limit: int = 0,
) -> dict:
    if not 0 <= fetch_limit <= MAX_FETCHES:
        raise ValueError(f"fetch limit must be between 0 and {MAX_FETCHES}")
    quality = build_quality_review_report(
        export_path, short_export_path=short_export_path, reviews_path=reviews_path,
        language=language, issue="insufficient_context", offset=offset, limit=limit,
    )
    queue = quality["queue"]
    selected = _fetch_selection(queue, fetch_limit)
    rows = []
    counts = Counter()
    attempted = 0
    with requests.Session() as session:
        for row in queue:
            result = {"status": "not_fetched"}
            if row["story_id"] in selected:
                attempted += 1
                logger.info("Checking exact archived capture %d/%d", attempted, len(selected))
                try:
                    document = fetch_exact_document(session, row["capture"])
                    result = preview_window(row, document)
                except requests.HTTPError as exc:
                    status = exc.response.status_code if exc.response is not None else None
                    result = {"status": "archive_unavailable", "reason": f"HTTP {status}"}
                except (requests.RequestException, LookupError, ValueError, OSError,
                        ArchiveLoadFailed, StopIteration) as exc:
                    # Avoid repeating any request URL or untrusted index payload in diagnostics.
                    result = {"status": "archive_unavailable", "reason": type(exc).__name__}
            counts[result["status"]] += 1
            rows.append({
                "story_id": row["story_id"],
                "match_numbers": row["match_numbers"],
                "capture": row["capture"],
                "accepted_match_paragraph": row["accepted_match_paragraph"],
                "before": {
                    key: row[key] for key in (
                        "contiguous_paragraphs", "contiguous_characters", "contiguous_sentences"
                    )
                },
                **result,
            })
    return {
        "schema_version": 1,
        "read_only": True,
        "generated_text": False,
        "contains_source_text": True,
        "eligible": quality["queue_total"],
        "selected": len(rows),
        "fetch_attempts": len(selected),
        "status_counts": dict(sorted(counts.items())),
        "previews": rows,
    }
