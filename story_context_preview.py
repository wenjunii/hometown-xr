"""Propose longer contiguous source excerpts without changing accepted matches."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import logging
import re
import zlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import HTTPError as StreamError
from warcio.archiveiterator import ArchiveIterator
from warcio.exceptions import ArchiveLoadFailed

from config import (
    CC_BASE_URL,
    PASSAGE_MAX_CHARS,
    PASSAGE_MAX_PARAGRAPHS,
    STORY_MIN_CHARS,
    STORY_MIN_SENTENCES,
)
from full_source_recovery import extract_visible_document
from story_context import expand_story_window, sentence_count
from story_context_review import (
    BASELINE_FIELDS,
    MAX_BRIDGE_CHARS,
    aligned_gaps,
    context_for_story,
    load_context_report,
)
from story_review import DEFAULT_STORY_EXPORT, DEFAULT_STORY_REVIEWS, build_quality_review_report
from text_normalization import normalize_extracted_text

MAX_FETCHES = 10
MAX_INDEX_BYTES = 256 * 1024
MAX_CAPTURE_BYTES = 2 * 1024 * 1024
MAX_SEED_PARAGRAPHS = 6
MAX_WET_FALLBACKS = 2
MAX_WET_BYTES = 256 * 1024**2
MAX_WET_DECODED_BYTES = 1024**3
MAX_WET_SECONDS = 45
logger = logging.getLogger(__name__)


class _WETUnavailable(ValueError):
    """A safe diagnostic about a bounded WET scan."""


_ARCHIVE_ERRORS = (
    OSError, EOFError, ValueError, LookupError, ArchiveLoadFailed, StopIteration, StreamError,
    zlib.error,
)


def _capture_time(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("capture timestamp has no timezone")
    return dt.astimezone(timezone.utc)


def _capture_identity(capture: dict) -> tuple[str, str, datetime]:
    crawl, address, warc_date = (
        str(capture.get(key) or "") for key in ("crawl_id", "url", "warc_date")
    )
    if not re.fullmatch(r"CC-MAIN-[0-9]{4}-[0-9]{2}", crawl):
        raise ValueError("capture does not have a supported indexed crawl")
    url = urlsplit(address)
    if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None:
        raise ValueError("capture URL is not a public HTTP address")
    return crawl, address, _capture_time(warc_date)


def _fetch_reason(exc: Exception) -> str:
    if isinstance(exc, requests.HTTPError):
        status = exc.response.status_code if exc.response is not None else None
        return f"HTTP {status}"
    if isinstance(exc, _WETUnavailable):
        return str(exc)
    # Never include a request URL, archive text, or untrusted index payload in diagnostics.
    return type(exc).__name__


def _retry_delay(exc: requests.RequestException) -> float | None:
    if isinstance(exc, requests.HTTPError):
        response = exc.response
        if response is None or response.status_code not in {502, 503, 504}:
            return None
        retry_after = response.headers.get("Retry-After", "")
        if retry_after:
            if not re.fullmatch(r"[0-2]", retry_after):
                return None
            return max(0.5, float(retry_after))
        return 0.5
    if isinstance(exc, requests.exceptions.SSLError):
        return None
    if isinstance(exc, (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)):
        return 0.5
    return None


def _throttled(exc: Exception) -> bool:
    response = exc.response if isinstance(exc, requests.RequestException) else None
    return response is not None and (response.status_code == 429 or bool(response.headers.get("Retry-After")))


def _can_fallback(exc: Exception) -> bool:
    if isinstance(exc, requests.exceptions.SSLError):
        return False
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return (
            exc.response.status_code not in {401, 403, 429}
            and not exc.response.headers.get("Retry-After")
        )
    return True


def _request_timeout(deadline: float) -> tuple[float, float]:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("archive lookup exceeded the pilot time budget")
    return min(5, remaining), min(10, remaining)


def _read_bounded_get(
    session: requests.Session,
    url: str,
    limit: int,
    *,
    deadline: float,
    params: dict | None,
    byte_range: tuple[int, int] | None,
) -> bytes:
    headers = {"Accept-Encoding": "identity"}
    if byte_range is not None:
        start, end = byte_range
        headers["Range"] = f"bytes={start}-{end}"
    with session.get(
        url, params=params, headers=headers, stream=True, allow_redirects=False,
        timeout=_request_timeout(deadline),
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


def _bounded_get(
    session: requests.Session,
    url: str,
    limit: int,
    *,
    params: dict | None = None,
    byte_range: tuple[int, int] | None = None,
) -> bytes:
    deadline = monotonic() + 25
    options = {"deadline": deadline, "params": params, "byte_range": byte_range}
    try:
        return _read_bounded_get(session, url, limit, **options)
    except requests.RequestException as exc:
        delay = _retry_delay(exc)
        if delay is None or monotonic() + delay >= deadline:
            raise
        logger.info("Retrying exact archive request once after %s", _fetch_reason(exc))
        sleep(delay)
    return _read_bounded_get(session, url, limit, **options)


def _location(row: dict, capture: dict) -> tuple[str, int, int] | None:
    crawl, address, captured = _capture_identity(capture)
    filename = str(row.get("filename") or "")
    offset, length = str(row.get("offset", "")), str(row.get("length", ""))
    if (
        row.get("url") != address or row.get("timestamp") != captured.strftime("%Y%m%d%H%M%S")
        or not re.fullmatch(rf"crawl-data/{crawl}/segments/[A-Za-z0-9_.-]+/warc/[A-Za-z0-9_.-]+\.warc\.gz", filename)
        or filename.split("/")[3] in {".", ".."}
        or not re.fullmatch(r"[0-9]{1,16}", offset) or not re.fullmatch(r"[0-9]{1,10}", length)
    ):
        return None
    return filename, int(offset), int(length)


def local_ranges(path: Path, queue: list[dict]) -> dict[str, dict]:
    """Use normalized documents as locators only, never as verbatim source paragraphs."""
    wanted = {row["story_id"]: row for row in queue}
    locations = {}
    with gzip.open(path, "rb") as stream:
        while line := stream.readline(16 * 1024**2 + 1):
            if len(line) > 16 * 1024**2:
                raise ValueError("full-export row exceeds the 16 MiB limit")
            item = json.loads(line)
            if not isinstance(item, dict):
                raise ValueError("invalid full-export record")
            key = item.get("bounded_story_id")
            if not isinstance(key, str) or key not in wanted:
                continue
            row = wanted[key]
            capture = row["capture"]
            if any(item.get(k) != v for k, v in capture.items()):
                continue
            indexed = item.get("indexed_capture")
            if not isinstance(indexed, dict) or not isinstance(item.get("document"), dict):
                raise ValueError("invalid full-export archive reference")
            location = _location(indexed, capture)
            if not location or not 1 <= location[2] <= MAX_CAPTURE_BYTES:
                continue
            document = item["document"]
            text = document.get("text")
            digest = document.get("raw_payload_sha256")
            if (
                not isinstance(text, str) or not text
                or hashlib.sha256(text.encode()).hexdigest() != document.get("text_sha256")
                or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
            ):
                raise ValueError("full-export document failed its integrity check")
            entry = {"location": location, "digest": digest}
            if key in locations and locations[key] != entry:
                raise ValueError("conflicting local archive locations for one capture")
            locations[key] = entry
    return locations


def fetch_exact_document(session: requests.Session, capture: dict) -> dict:
    """Fetch only a uniquely identified, bounded Common Crawl response."""
    crawl, address, captured = _capture_identity(capture)
    timestamp = captured.strftime("%Y%m%d%H%M%S")
    raw = _bounded_get(
        session, f"https://index.commoncrawl.org/{crawl}-index", MAX_INDEX_BYTES,
        params={"url": address, "output": "json", "from": timestamp, "to": timestamp},
    )
    locations = set()
    for line in raw.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or (
            row.get("timestamp") != timestamp or row.get("url") != address
            or str(row.get("status")) != "200"
        ):
            continue
        if location := _location(row, capture):
            locations.add(location)
    if len(locations) != 1:
        raise LookupError("no unique exact capture in the Common Crawl index")
    return _read_range(session, capture, locations.pop())


def _read_range(
    session: requests.Session, capture: dict, location: tuple[str, int, int],
    digest: str | None = None, *, local_file: Path | None = None,
) -> dict:
    _, address, captured = _capture_identity(capture)
    timestamp = captured.strftime("%Y%m%d%H%M%S")
    filename, offset, length = location
    if not 1 <= length <= MAX_CAPTURE_BYTES:
        raise ValueError("archived response exceeds the pilot size limit")
    if local_file is not None:
        with local_file.open("rb") as handle:
            handle.seek(offset)
            data = handle.read(length)
    else:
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
        or _capture_time(headers.get_header("WARC-Date") or "") != captured
    ):
        raise ValueError("archived response identity differs from the accepted capture")
    payload = record.content_stream().read(MAX_CAPTURE_BYTES + 1)
    if len(payload) > MAX_CAPTURE_BYTES:
        raise ValueError("decoded response exceeds the pilot size limit")
    payload_hash = hashlib.sha256(payload).hexdigest()
    if digest is not None and digest != payload_hash:
        raise ValueError("raw payload does not match the local archive reference")
    content_type = record.http_headers.get_header("Content-Type") or ""
    text = extract_visible_document(payload, content_type, normalize=False)
    return {
        "paragraphs": [value for value in text.split("\n\n") if value],
        "archive": {
            "kind": "warc_response",
            "filename": filename, "offset": offset, "length": length, "timestamp": timestamp,
            "raw_payload_sha256": payload_hash,
        },
    }


class _BudgetReader:
    def __init__(self, stream, limit: int, deadline: float, label: str):
        self.stream = stream
        self.limit = limit
        self.deadline = deadline
        self.label = label
        self.bytes_read = 0

    def read(self, size: int | None = -1) -> bytes:
        if monotonic() >= self.deadline:
            raise _WETUnavailable("WET scan exceeded its time budget")
        remaining = self.limit - self.bytes_read
        requested = remaining + 1 if size is None or size < 0 else min(size, remaining + 1)
        try:
            data = self.stream.read(requested)
        except (EOFError, gzip.BadGzipFile, zlib.error) as exc:
            # warcio can treat EOFError as normal archive completion.
            raise _WETUnavailable("WET gzip stream is incomplete or invalid") from exc
        self.bytes_read += len(data)
        if self.bytes_read > self.limit:
            raise _WETUnavailable(f"WET scan exceeded its {self.label} byte budget")
        if monotonic() >= self.deadline:
            raise _WETUnavailable("WET scan exceeded its time budget")
        return data

    def tell(self) -> int:
        return self.bytes_read


def _scan_wet(stream: _BudgetReader, address: str, captured: datetime) -> bytes:
    records = ArchiveIterator(stream, no_record_parse=True)
    records.INC_RECORD = "Invalid WET record separator.\n"
    matched = None
    for record in records:
        if record.format != "warc" or record.length is None:
            raise _WETUnavailable("invalid WET record")
        headers = record.rec_headers
        uri = (headers.get_header("WARC-Target-URI") or "").strip("<>")
        if (
            record.rec_type == "conversion" and uri == address
            and _capture_time(headers.get_header("WARC-Date") or "") == captured
        ):
            if matched is not None:
                raise _WETUnavailable("multiple exact conversion records in recorded WET file")
            if not 1 <= record.length <= MAX_CAPTURE_BYTES:
                raise _WETUnavailable("exact WET record exceeds the passage payload budget")
            matched = record.raw_stream.read(record.length)
        else:
            while record.raw_stream.read(64 * 1024):
                pass
        if record.raw_stream.tell() != record.length:
            raise _WETUnavailable("incomplete record in WET file")
    if records.err_count or stream.read(1):
        raise _WETUnavailable("recorded WET file could not be fully parsed")
    if matched is None:
        raise _WETUnavailable("no exact conversion record in recorded WET file")
    return matched


def fetch_recorded_wet_document(session: requests.Session, capture: dict) -> dict:
    """Scan the recorded WET file completely before trusting a unique match."""
    crawl, address, captured = _capture_identity(capture)
    filename = capture.get("source_file")
    pattern = rf"crawl-data/{crawl}/segments/[A-Za-z0-9_.-]+/wet/[A-Za-z0-9_.-]+\.warc\.wet\.gz"
    if not isinstance(filename, str) or not re.fullmatch(pattern, filename):
        raise _WETUnavailable("no supported recorded WET file")
    if filename.split("/")[3] in {".", ".."}:
        raise _WETUnavailable("no supported recorded WET file")

    deadline = monotonic() + MAX_WET_SECONDS
    with session.get(
        CC_BASE_URL + filename, headers={"Accept-Encoding": "identity"}, stream=True,
        allow_redirects=False, timeout=_request_timeout(deadline),
    ) as response:
        response.raise_for_status()
        if response.status_code != 200 or response.headers.get("Content-Encoding", "identity") != "identity":
            raise _WETUnavailable("WET fallback requires an unmodified full file")
        length = response.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,10}", length) or not 1 <= int(length) <= MAX_WET_BYTES:
            raise _WETUnavailable("WET file length is unavailable or exceeds the download budget")
        raw = _BudgetReader(response.raw, int(length), deadline, "compressed")
        with gzip.GzipFile(fileobj=raw) as unpacked:
            if not unpacked.peek(8).startswith(b"WARC/"):
                raise _WETUnavailable("recorded WET file is not a WARC conversion stream")
            decoded = _BudgetReader(unpacked, MAX_WET_DECODED_BYTES, deadline, "decoded")
            payload = _scan_wet(decoded, address, captured)
        if raw.tell() != int(length):
            raise _WETUnavailable("recorded WET file download is incomplete")

    return {
        "paragraphs": [
            part for part in re.split(r"\r?\n(?:[ \t]*\r?\n)+", payload.decode("utf-8"))
            if part.strip()
        ],
        "archive": {
            "kind": "wet_conversion",
            "filename": filename,
            "timestamp": captured.strftime("%Y%m%d%H%M%S"),
            "raw_payload_sha256": hashlib.sha256(payload).hexdigest(),
        },
    }


def _normalized(value: str) -> str:
    return " ".join(normalize_extracted_text(value).split())


def _bridge(row: dict, source: list[str], first: int) -> dict | None:
    bounds = aligned_gaps(row.get("saved_paragraphs", []), source, first)
    if not bounds:
        return None
    left, right = bounds["first"], bounds["last"]
    span = source[left:right + 1]
    text = "\n\n".join(span)
    normalized = _normalized(text)
    if (len(text) > MAX_BRIDGE_CHARS or max(map(len, span)) > PASSAGE_MAX_CHARS
            or len(normalized) < STORY_MIN_CHARS or sentence_count(normalized) < STORY_MIN_SENTENCES):
        return None
    return {
        "paragraphs": [
            {"paragraph_index": i, "text": value, "source_text_sha256": hashlib.sha256(value.encode()).hexdigest(),
             "role": "seed" if i == first else "context_before" if i < first else "context_after"}
            for i, value in enumerate(span, left)
        ],
        "paragraph_count": len(span), "character_count": len(text), "text": text,
        "source_text_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "start_paragraph_index": left, "end_paragraph_index": right, "seed_paragraph_index": first,
        "boundary_before": "document_start" if left == 0 else "context_limit",
        "boundary_after": "document_end" if right == len(source) - 1 else "context_limit",
        "omissions": [],
    }


def preview_window(row: dict, document: dict, *, recover_gaps: bool = False) -> dict:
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
    if recover_gaps and first == last:
        bridge = _bridge(row, source, first)
        if bridge:
            return {
                "status": "review_candidate", "gap_recovery": True,
                "seed_correspondence": "exact" if source[first] == seed else "normalized",
                "archive": document["archive"], "proposed_excerpt": bridge,
            }
    window = expand_story_window(
        paragraphs, first, source_paragraphs=source, seed_end_index=last,
        before=5, after=6, include_linked_context=False, review_boundaries=True,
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


def _resume(queue: list[dict], paths: tuple[str | Path, ...]) -> dict[str, dict]:
    """Carry forward checked rows only after rebinding them to the current exports."""
    by_id = {row["story_id"]: row for row in queue}
    previous = {}
    for path in paths:
        for story_id, item in load_context_report(path).items():
            if item["status"] == "not_fetched":
                continue
            row = by_id.get(story_id)
            if row is None:
                raise ValueError("checked story is outside this queue; reuse the report's filters and page")
            source = {**row["capture"], "captures": row["captures"],
                      "seed": {"paragraph": row["accepted_match_paragraph"]},
                      "story": {"paragraphs": row.get("saved_paragraphs", [])}}
            status = context_for_story(item, source, row)["status"]
            if status in {"stale_report", "invalid_excerpt"}:
                raise ValueError(f"cannot resume {status}; start a fresh preview")
            old = previous.get(story_id, {})
            if old.get("status") == "review_candidate":
                continue
            tried = list(old.get("tried_captures", []))
            history = item.get("tried_captures", [])
            if not isinstance(history, list) or len(history) > len(row["captures"]):
                raise ValueError("invalid capture history")
            for checked in [*history, item.get("checked_capture", item["capture"])]:
                if checked not in row["captures"]:
                    raise ValueError("capture history is not in the local export")
                if checked not in tried:
                    tried.append(checked)
            # A failed request should not hide an earlier verified capture.
            if item["status"] == "archive_unavailable" and old.get("status") in {"still_short", "seed_not_verified"}:
                item = old
            previous[story_id] = {**item, "tried_captures": tried}
    return previous


def build_context_preview(
    export_path: str | Path = DEFAULT_STORY_EXPORT,
    *,
    short_export_path: str | Path | None = None,
    reviews_path: str | Path = DEFAULT_STORY_REVIEWS,
    language: str = "",
    offset: int = 0,
    limit: int = 35,
    fetch_limit: int = 0,
    fetch_story_ids: tuple[str, ...] = (),
    fallback_limit: int = 0,
    resume_reports: tuple[str | Path, ...] = (),
    include_gaps: bool = False,
    alternate_captures: bool = False,
    full_export: Path | None = None,
    warc_directory: Path | None = None,
    retry_rounds: int = 0,
) -> dict:
    if retry_rounds not in (0, 1, 2) or (retry_rounds and not fetch_limit):
        raise ValueError("use 0-2 retry rounds with a positive fetch limit")
    if warc_directory is not None and (full_export is None or not warc_directory.is_dir()):
        raise ValueError("a local WARC directory requires an existing directory and a full export")
    if full_export is not None and (alternate_captures or fallback_limit):
        raise ValueError("full export mode only checks exact primary WARC locations")
    if not 0 <= fetch_limit <= MAX_FETCHES:
        raise ValueError(f"fetch limit must be between 0 and {MAX_FETCHES}")
    if not 0 <= fallback_limit <= min(MAX_WET_FALLBACKS, fetch_limit):
        raise ValueError(f"fallback limit must fit the fetch limit and be at most {MAX_WET_FALLBACKS}")
    quality = build_quality_review_report(
        export_path, short_export_path=short_export_path, reviews_path=reviews_path,
        language=language, issue="insufficient_context", offset=offset, limit=limit,
        include_gaps=include_gaps, include_captures=True,
    )
    queue = quality["queue"]
    requested = set(fetch_story_ids)
    if len(requested) > fetch_limit or not requested <= {row["story_id"] for row in queue}:
        raise ValueError("requested story IDs must be in the preview queue and fit the fetch limit")
    previous = _resume(queue, resume_reports)
    references = local_ranges(full_export, queue) if full_export is not None else {}
    if full_export is not None and not requested <= references.keys():
        raise ValueError("requested story has no matching local archive reference")
    pending = {}
    local = {}
    for row in queue:
        story_id = row["story_id"]
        prior = previous.get(story_id, {})
        if prior.get("status") == "review_candidate":
            if story_id in requested:
                raise ValueError("cannot retry an already recovered candidate")
            continue
        if full_export is not None:
            if requested and story_id not in requested:
                continue
            reference = references.get(story_id)
            if not reference:
                continue
            if warc_directory is not None:
                path = warc_directory / Path(reference["location"][0]).name
                if path.is_symlink():
                    raise ValueError("local archive must not be a link")
                if path.is_file():
                    local[story_id] = path
                    pending[story_id] = row["capture"]
                    continue
            if not prior or story_id in requested or (
                prior.get("status") == "archive_unavailable"
                and not prior.get("retrieval", {}).get("local_range")
            ):
                pending[story_id] = row["capture"]
            continue
        captures = row.get("captures", [row["capture"]])
        choices = captures if alternate_captures else captures[:1]
        target = next((c for c in choices if c not in prior.get("tried_captures", [])), None)
        if target or story_id in requested:
            pending[story_id] = target or row["capture"]
    # Do not spend a limited batch on duplicate dates before untried stories.
    remote = [row for row in queue if row["story_id"] in pending and row["story_id"] not in local]
    untried = [row for row in remote if row["story_id"] not in previous]
    selected = requested - local.keys() if requested else _fetch_selection(untried, fetch_limit)
    if not requested and len(selected) < fetch_limit:
        alternatives = [row for row in remote if row["story_id"] in previous]
        selected.update(_fetch_selection(alternatives, fetch_limit - len(selected)))
    rows = []
    counts = Counter()
    archive_kinds = Counter()
    attempted = 0
    alternate_attempts = 0
    fallback_attempts = 0
    retries = 0
    paused = False
    with requests.Session() as session:
        for row in queue:
            story_id = row["story_id"]
            result = previous.get(story_id, {"status": "not_fetched"})
            if story_id in local or (story_id in selected and not paused):
                capture = pending[story_id]
                alternate_attempts += capture != row["capture"]
                tried = list(result.get("tried_captures", []))
                if capture not in tried:
                    tried.append(capture)
                if story_id not in local:
                    attempted += 1
                    logger.info("Checking exact archived capture %d/%d", attempted, len(selected))
                document = None
                retrieval = {}
                reference = references.get(story_id)
                if reference:
                    retrieval["local_range"] = True
                    retrieval["local_file"] = story_id in local
                try:
                    for attempt in range(retry_rounds + 1):
                        try:
                            if reference:
                                document = _read_range(
                                    session, capture, reference["location"], reference["digest"],
                                    local_file=local.get(story_id),
                                )
                            else:
                                document = fetch_exact_document(session, capture)
                            break
                        except requests.RequestException as exc:
                            if _throttled(exc):
                                paused = True
                                raise
                            if attempt == retry_rounds or _retry_delay(exc) is None:
                                raise
                            wait = (5, 15)[attempt]
                            logger.info("Temporary archive failure. Retrying in %ds", wait)
                            sleep(wait)
                            retries += 1
                            retrieval["retry_rounds"] = attempt + 1
                except _ARCHIVE_ERRORS as exc:
                    retrieval["primary_error"] = _fetch_reason(exc)
                    result = {"status": "archive_unavailable", "reason": retrieval["primary_error"]}
                    if not paused and fallback_attempts < fallback_limit and _can_fallback(exc):
                        fallback_attempts += 1
                        logger.info("Checking recorded WET file %d/%d", fallback_attempts, fallback_limit)
                        try:
                            document = fetch_recorded_wet_document(session, capture)
                        except _ARCHIVE_ERRORS as fallback_exc:
                            paused = _throttled(fallback_exc)
                            retrieval["fallback_error"] = _fetch_reason(fallback_exc)
                if document is not None:
                    result = preview_window(row, document, recover_gaps=include_gaps and capture == row["capture"])
                    result["archive"] = document["archive"]
                result.update(checked_capture=capture, tried_captures=tried)
                if retrieval:
                    result["retrieval"] = retrieval
            if "archive" in result:
                archive_kinds[result["archive"]["kind"]] += 1
            counts[result["status"]] += 1
            rows.append({
                **result,
                "local_reference": story_id in references,
                "story_id": row["story_id"],
                "match_numbers": row["match_numbers"],
                "capture": row["capture"],
                "accepted_match_paragraph": row["accepted_match_paragraph"],
                "before": {key: row[key] for key in BASELINE_FIELDS},
                "largest_gap_paragraphs": row.get("largest_gap_paragraphs", 0),
            })
    return {
        "schema_version": 1,
        "read_only": True,
        "generated_text": False,
        "contains_source_text": True,
        "eligible": quality["queue_total"],
        "selected": len(rows),
        "resumed": len(previous),
        "unattempted": counts.get("not_fetched", 0),
        "with_gaps": sum(row["largest_gap_paragraphs"] > 0 for row in rows),
        "alternate_attempts": alternate_attempts,
        "fetch_attempts": attempted,
        "local_references": len(references),
        "local_files_checked": len(local),
        "recovered_gaps": sum(item.get("gap_recovery") is True for item in rows),
        "scheduled_retries": retries,
        "throttled": paused,
        "fallback_attempts": fallback_attempts,
        "verified_archive_kinds": dict(sorted(archive_kinds.items())),
        "status_counts": dict(sorted(counts.items())),
        "previews": rows,
    }
