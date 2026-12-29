import gzip
import hashlib
import io
import json

import pytest
import requests
from warcio.statusandheaders import StatusAndHeaders
from warcio.warcwriter import WARCWriter

import story_context_preview as preview
from story_context_review import context_for_story

CAPTURE = {
    "crawl_id": "CC-MAIN-2020-10",
    "url": "https://example.org/memoir",
    "warc_date": "2020-03-01T12:00:00Z",
    "source_file": "crawl-data/CC-MAIN-2020-10/segments/1.2/wet/document.warc.wet.gz",
}
SEED = "I finally returned to the street where my family lived, after being away for years."
BEFORE = (
    "On the last morning of my visit, I took the long road through the familiar "
    "neighborhood even though almost every storefront had changed since childhood."
)
AFTER = (
    "My sister was there to meet me at the old corner. She took me around the side "
    "of the building where we could still see the garden we had planted as children. "
    "It reminded us both of the evenings that we used to spend together outside."
)


def test_preview_preserves_whole_source_paragraphs_and_stops_at_a_heading():
    row = {"accepted_match_paragraph": SEED, "contiguous_characters": len(SEED)}
    original = [BEFORE, SEED, AFTER]
    result = preview.preview_window(row, {
        "paragraphs": ["Unrelated earlier material.", "CHAPTER IV", *original, "CHAPTER V"],
        "archive": {"timestamp": "20200301120000"},
    })
    assert result["status"] == "review_candidate"
    assert result["seed_correspondence"] == "exact"
    window = result["proposed_excerpt"]
    assert window["text"] == "\n\n".join(original)
    assert [row["paragraph_index"] for row in window["paragraphs"]] == [2, 3, 4]
    assert window["omissions"] == [] and window["linked_context"] is None


@pytest.mark.parametrize("paragraphs, matches", [([BEFORE, AFTER], 0), ([SEED, SEED], 2)])
def test_preview_rejects_missing_or_ambiguous_match(paragraphs, matches):
    result = preview.preview_window(
        {"accepted_match_paragraph": SEED, "contiguous_characters": 0},
        {"paragraphs": paragraphs},
    )
    assert result == {"status": "seed_not_verified", "matching_occurrences": matches}


def test_preview_accepts_one_exact_span_across_original_paragraph_breaks():
    parts = SEED.split(", ", maxsplit=1)
    original = [BEFORE, parts[0] + ",", parts[1], AFTER]
    result = preview.preview_window(
        {"accepted_match_paragraph": SEED, "contiguous_characters": len(SEED)},
        {"paragraphs": original, "archive": {}},
    )
    assert result["status"] == "review_candidate"
    assert result["seed_correspondence"] == "matched_span"
    assert result["proposed_excerpt"]["text"] == "\n\n".join(original)
    assert [row["role"] for row in result["proposed_excerpt"]["paragraphs"]] == [
        "context_before", "seed", "seed_continuation", "context_after",
    ]


def test_preview_leaves_a_short_exact_capture_short():
    result = preview.preview_window(
        {"accepted_match_paragraph": SEED, "contiguous_characters": len(SEED)},
        {"paragraphs": [SEED], "archive": {}},
    )
    assert result["status"] == "still_short"
    assert "proposed_excerpt" not in result


class _Response:
    def __init__(self, body, status=200, headers=None):
        self.body = body
        self.raw = io.BytesIO(body)
        self.status_code = status
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def iter_content(self, chunk_size):
        for index in range(0, len(self.body), chunk_size):
            yield self.body[index:index + chunk_size]


class _Session:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        result = next(self.responses)
        if isinstance(result, Exception):
            raise result
        return result


def _archive_response(date=CAPTURE["warc_date"], address=CAPTURE["url"]):
    buffer = io.BytesIO()
    writer = WARCWriter(buffer, gzip=True)
    original = "This was my sibling\u2019s caf\u00e9."
    html = f"<html><body><p>{SEED}</p><p>{original}</p></body></html>"
    writer.write_record(writer.create_warc_record(
        address, "response", payload=io.BytesIO(html.encode("utf-8")),
        http_headers=StatusAndHeaders(
            "200 OK", [("Content-Type", "text/html; charset=utf-8")], protocol="HTTP/1.1"
        ),
        warc_headers_dict={"WARC-Date": date},
    ))
    return buffer.getvalue(), original


def _index_row(length, **overrides):
    return {
        "url": CAPTURE["url"], "timestamp": "20200301120000", "status": "200",
        "filename": "crawl-data/CC-MAIN-2020-10/segments/1.2/warc/document.warc.gz",
        "offset": "100", "length": str(length), **overrides,
    }


def _index_response(*rows):
    return _Response("\n".join(json.dumps(row) for row in rows).encode())


def test_fetch_reads_only_the_exact_partial_archive_and_preserves_visible_words():
    data, original = _archive_response()
    session = _Session([
        _index_response(_index_row(len(data))),
        _Response(data, 206, {"Content-Range": f"bytes 100-{99 + len(data)}/99999"}),
    ])
    result = preview.fetch_exact_document(session, CAPTURE)
    assert result["paragraphs"] == [SEED, original]
    assert result["archive"]["timestamp"] == "20200301120000"
    assert session.calls[0][1]["params"]["from"] == session.calls[0][1]["params"]["to"]
    assert session.calls[1][1]["headers"]["Range"] == f"bytes=100-{99 + len(data)}"
    assert not session.calls[1][1]["allow_redirects"]


def test_fetch_rejects_nearby_timestamp_or_duplicate_index_location():
    for rows in (
        [_index_row(100, timestamp="20200301120001")],
        [_index_row(100), _index_row(100, offset="900")],
    ):
        session = _Session([_index_response(*rows)])
        with pytest.raises(LookupError, match="no unique exact capture"):
            preview.fetch_exact_document(session, CAPTURE)
        assert len(session.calls) == 1


def test_fetch_does_not_accept_range_fallback_or_mismatched_payload_identity():
    data, _ = _archive_response(date="2020-03-01T12:00:01Z")
    for response, message in (
        (_Response(data, 200), "requested byte range"),
        (_Response(data, 206, {"Content-Range": f"bytes 100-{99 + len(data)}/99999"}), "identity differs"),
    ):
        session = _Session([_index_response(_index_row(len(data))), response])
        with pytest.raises(ValueError, match=message):
            preview.fetch_exact_document(session, CAPTURE)


class _DroppedResponse(_Response):
    def iter_content(self, chunk_size):
        yield b"incomplete"
        raise requests.exceptions.ChunkedEncodingError


@pytest.mark.parametrize("initial", [
    _Response(b"", 503), requests.ReadTimeout(), _DroppedResponse(b""),
])
def test_bounded_get_retries_a_transient_request_once_without_reusing_partial_bytes(
    initial, monkeypatch,
):
    monkeypatch.setattr(preview, "sleep", lambda _: None)
    session = _Session([initial, _Response(b"complete")])
    assert preview._bounded_get(session, "https://index.commoncrawl.org/", 32) == b"complete"
    assert len(session.calls) == 2


def test_bounded_get_stops_after_the_retry(monkeypatch):
    monkeypatch.setattr(preview, "sleep", lambda _: None)
    session = _Session([requests.ReadTimeout(), requests.ReadTimeout(), _Response(b"unused")])
    with pytest.raises(requests.ReadTimeout):
        preview._bounded_get(session, "https://index.commoncrawl.org/", 32)
    assert len(session.calls) == 2


@pytest.mark.parametrize("status, headers", [
    (404, {}), (429, {}), (503, {"Retry-After": "120"}),
])
def test_bounded_get_does_not_retry_permanent_or_throttled_errors(status, headers):
    session = _Session([_Response(b"", status, headers)])
    with pytest.raises(requests.HTTPError):
        preview._bounded_get(session, "https://index.commoncrawl.org/", 32)
    assert len(session.calls) == 1


def _wet_file(*rows):
    buffer = io.BytesIO()
    writer = WARCWriter(buffer, gzip=True)
    for address, date, text in rows:
        writer.write_record(writer.create_warc_record(
            address, "conversion", payload=io.BytesIO(text.encode("utf-8")),
            warc_headers_dict={"WARC-Date": date},
        ))
    return buffer.getvalue()


def _wet_response(data, *, length=None):
    return _Response(data, headers={"Content-Length": str(len(data) if length is None else length)})


def test_recorded_wet_preserves_paragraph_text_after_a_complete_exact_scan():
    original = [BEFORE + "  ", SEED, AFTER]
    data = _wet_file(
        (CAPTURE["url"], "2020-03-01T12:00:00.250Z", "Different capture in the same second."),
        (CAPTURE["url"], "2020-03-01T13:00:00+01:00", "\r\n\r\n".join(original)),
        ("https://example.org/another", CAPTURE["warc_date"], "Different address."),
    )
    response = _wet_response(data)
    session = _Session([response])
    result = preview.fetch_recorded_wet_document(session, CAPTURE)
    assert result["paragraphs"] == original
    assert result["archive"]["kind"] == "wet_conversion"
    assert result["archive"]["filename"] == CAPTURE["source_file"]
    assert response.raw.tell() == len(data)
    assert session.calls[0][0] == preview.CC_BASE_URL + CAPTURE["source_file"]
    assert session.calls[0][1]["allow_redirects"] is False


@pytest.mark.parametrize("path", [
    "https://example.org/other.warc.wet.gz",
    "crawl-data/CC-MAIN-2030-01/segments/1/wet/other.warc.wet.gz",
    "crawl-data/CC-MAIN-2020-10/segments/../wet/other.warc.wet.gz",
])
def test_recorded_wet_rejects_untrusted_paths_before_requesting_them(path):
    session = _Session([])
    with pytest.raises(ValueError, match="no supported recorded WET file"):
        preview.fetch_recorded_wet_document(session, {**CAPTURE, "source_file": path})
    assert session.calls == []


def test_recorded_wet_requires_one_exact_record_and_rejects_a_duplicate():
    row = (CAPTURE["url"], CAPTURE["warc_date"], SEED)
    for data, reason in (
        (_wet_file((CAPTURE["url"], "2020-03-01T12:00:01Z", SEED)), "no exact conversion"),
        (_wet_file(row, row), "multiple exact conversion"),
    ):
        with pytest.raises(ValueError, match=reason):
            preview.fetch_recorded_wet_document(_Session([_wet_response(data)]), CAPTURE)


def test_recorded_wet_rejects_incomplete_downloads_even_after_a_matching_record():
    row = (CAPTURE["url"], CAPTURE["warc_date"], SEED)
    first = _wet_file(row)
    other = _wet_file(("https://example.org/other", CAPTURE["warc_date"], AFTER))
    for response, reason in (
        (_wet_response(first + other[:-8]), "gzip stream is incomplete"),
        (_wet_response(first, length=len(first) + 1), "download is incomplete"),
    ):
        with pytest.raises(ValueError, match=reason):
            preview.fetch_recorded_wet_document(_Session([response]), CAPTURE)


def test_recorded_wet_enforces_compressed_and_decoded_budgets(monkeypatch):
    data = _wet_file((CAPTURE["url"], CAPTURE["warc_date"], SEED))
    response = _wet_response(data)
    with monkeypatch.context() as patch:
        patch.setattr(preview, "MAX_WET_BYTES", 1)
        with pytest.raises(ValueError, match="download budget"):
            preview.fetch_recorded_wet_document(_Session([response]), CAPTURE)
    assert response.raw.tell() == 0
    monkeypatch.setattr(preview, "MAX_WET_DECODED_BYTES", 32)
    with pytest.raises(ValueError, match="decoded byte budget"):
        preview.fetch_recorded_wet_document(_Session([_wet_response(data)]), CAPTURE)


def _queued_row(story_id):
    return {
        "story_id": story_id, "match_numbers": [1], "capture": CAPTURE,
        "accepted_match_paragraph": SEED, "contiguous_paragraphs": 1,
        "contiguous_characters": len(SEED), "contiguous_sentences": 1,
    }


def test_same_capture_bridge_rechecks_every_anchor_and_keeps_source_text():
    paragraphs = [BEFORE, *[f"  Paragraph {i}. " for i in range(34)], SEED, AFTER]
    saved = [
        {"paragraph_index": 90 + i, "text": paragraphs[i], "role": role}
        for i, role in ((0, "referenced_event"), (35, "seed"), (36, "context_after"))
    ]
    quality = _queued_row("one")
    row = {**quality, "saved_paragraphs": saved}
    archive = {"kind": "wet_conversion", "filename": CAPTURE["source_file"],
               "timestamp": "20200301120000", "raw_payload_sha256": "0" * 64}
    document = {"paragraphs": paragraphs, "archive": archive}
    candidate = preview.preview_window(row, document, recover_gaps=True)
    assert candidate["gap_recovery"]
    assert candidate["proposed_excerpt"]["text"] == "\n\n".join(paragraphs)
    baseline = {key: quality[key] for key in preview.BASELINE_FIELDS}
    item = {**candidate, "accepted_match_paragraph": SEED, "before": baseline, "capture": CAPTURE}
    source = {**CAPTURE, "story": {"paragraphs": saved}, "seed": {"paragraph": SEED}}
    result = context_for_story(item, source, quality)
    assert result["excerpt"]["recovered_gaps"] == [{"first": 1, "last": 34, "paragraphs": 34}]
    assert not preview.preview_window(row, document).get("gap_recovery")
    other = {**CAPTURE, "warc_date": "2020-03-02T12:00:00Z"}
    alternate = {**item, "checked_capture": other, "archive": {**archive, "timestamp": "20200302120000"}}
    assert context_for_story(alternate, {**source, "captures": [other]}, quality)["status"] == "invalid_excerpt"
    saved[0]["text"] = "A different source paragraph."
    assert context_for_story(item, source, quality)["status"] == "invalid_excerpt"
    assert not preview.preview_window(row, document, recover_gaps=True).get("gap_recovery")


def test_preview_stops_at_comments_without_rewriting_source():
    assert preview.expand_story_window(
        [SEED, "Part of me still lives in the house on that street."], 0, review_boundaries=True,
    ).payload["boundary_after"] != "structural_boundary"
    result = preview.preview_window(_queued_row("one"), {
        "paragraphs": [BEFORE, SEED, AFTER, "leave a reply", "I disagree."], "archive": {},
    })
    assert result["proposed_excerpt"]["boundary_after"] == "structural_boundary"
    assert result["proposed_excerpt"]["paragraph_count"] == 3


def test_local_archive_without_index_or_network(tmp_path, monkeypatch):
    row = _queued_row("one")
    monkeypatch.setattr(preview, "build_quality_review_report", lambda *a, **k: {"queue": [row], "queue_total": 1})
    data, original = _archive_response()
    response = _Response(data, 206, {"Content-Range": f"bytes 100-{99 + len(data)}/99999"})
    session = _Session([_index_response(_index_row(len(data))), response])
    digest = preview.fetch_exact_document(session, CAPTURE)["archive"]["raw_payload_sha256"]
    normalized = "Not a verbatim source."
    item = {
        **CAPTURE, "bounded_story_id": "one", "indexed_capture": _index_row(len(data)),
        "document": {"text": normalized, "text_sha256": hashlib.sha256(normalized.encode()).hexdigest(),
                     "raw_payload_sha256": digest},
    }
    full = tmp_path / "stories_full.jsonl.gz"

    def publish():
        full.write_bytes(gzip.compress(json.dumps(item).encode()))

    publish()
    monkeypatch.setattr(preview, "_bounded_get", lambda *a, **k: pytest.fail("unexpected archive request"))
    report = preview.build_context_preview(full_export=full)
    assert report["local_references"] == 1 and report["unattempted"] == 1
    assert normalized not in json.dumps(report)
    (tmp_path / "document.warc.gz").write_bytes(b" " * 100 + data)
    result = preview.build_context_preview(full_export=full, warc_directory=tmp_path, fetch_limit=1)
    assert result["local_files_checked"] == 1 and result["fetch_attempts"] == 0
    assert result["previews"][0]["archive"]["raw_payload_sha256"] == digest
    assert result["status_counts"] == {"still_short": 1}
    item["document"]["raw_payload_sha256"] = "0" * 64
    publish()
    assert preview.build_context_preview(full_export=full, warc_directory=tmp_path)["status_counts"] == {
        "archive_unavailable": 1
    }
    item["indexed_capture"]["timestamp"] = "20200301120001"
    publish()
    assert preview.build_context_preview(full_export=full)["local_references"] == 0
    item["indexed_capture"]["timestamp"] = "20200301120000"
    item["document"]["text"] = original
    publish()
    with pytest.raises(ValueError, match="integrity"):
        preview.build_context_preview(full_export=full)


def test_scheduled_retries_are_bounded_and_stop_on_throttling(monkeypatch):
    rows = [_queued_row("first"), _queued_row("next")]
    monkeypatch.setattr(preview, "build_quality_review_report", lambda *a, **k: {"queue": rows, "queue_total": 2})
    waits = []
    monkeypatch.setattr(preview, "sleep", waits.append)
    errors = iter([requests.ReadTimeout(), requests.ReadTimeout(), requests.HTTPError(response=_Response(b"", 429))])

    def failed(*args):
        raise next(errors)

    monkeypatch.setattr(preview, "fetch_exact_document", failed)
    with pytest.raises(ValueError, match="positive fetch"):
        preview.build_context_preview(retry_rounds=1)
    report = preview.build_context_preview(fetch_limit=2, retry_rounds=2)
    assert waits == [5, 15] and report["scheduled_retries"] == 2
    assert report["throttled"] and report["fetch_attempts"] == 1 and report["unattempted"] == 1


def test_fallback_throttling_also_pauses_the_batch(monkeypatch):
    rows = [_queued_row("first"), _queued_row("next")]
    monkeypatch.setattr(preview, "build_quality_review_report", lambda *a, **k: {"queue": rows, "queue_total": 2})

    def missing(*args):
        raise LookupError

    def throttled(*args):
        raise requests.HTTPError(response=_Response(b"", 429))

    monkeypatch.setattr(preview, "fetch_exact_document", missing)
    monkeypatch.setattr(preview, "fetch_recorded_wet_document", throttled)
    report = preview.build_context_preview(fetch_limit=2, fallback_limit=1)
    assert report["throttled"] and report["fetch_attempts"] == 1 and report["unattempted"] == 1


def test_preview_offline_default_only_plans_the_short_context_queue(monkeypatch):
    rows = [_queued_row("short")]

    def quality(*args, **kwargs):
        assert kwargs["issue"] == "insufficient_context"
        return {"queue": rows, "queue_total": 1}

    def reject(*args, **kwargs):
        pytest.fail("offline preview made a network request")

    monkeypatch.setattr(preview, "build_quality_review_report", quality)
    monkeypatch.setattr(preview, "fetch_exact_document", reject)
    report = preview.build_context_preview()
    assert report["read_only"] and not report["generated_text"]
    assert report["fetch_attempts"] == 0 and report["status_counts"] == {"not_fetched": 1}


def test_preview_retries_only_requested_rows_and_caps_wet_scans(monkeypatch):
    queue = [_queued_row(story_id) for story_id in ("other", "first", "second")]
    monkeypatch.setattr(preview, "build_quality_review_report", lambda *a, **k: {
        "queue": queue, "queue_total": len(queue),
    })
    calls = []

    def unavailable(session, capture):
        calls.append("index")
        raise requests.ReadTimeout

    def wet(session, capture):
        calls.append("wet")
        return {"paragraphs": [BEFORE, SEED, AFTER], "archive": {"kind": "wet_conversion"}}

    monkeypatch.setattr(preview, "fetch_exact_document", unavailable)
    monkeypatch.setattr(preview, "fetch_recorded_wet_document", wet)
    with pytest.raises(ValueError, match="IDs must be in the preview queue"):
        preview.build_context_preview(fetch_limit=2, fetch_story_ids=("unknown",), fallback_limit=1)
    with pytest.raises(ValueError, match="fallback limit must fit"):
        preview.build_context_preview(fetch_limit=0, fallback_limit=1)
    assert calls == []

    report = preview.build_context_preview(
        fetch_limit=2, fetch_story_ids=("first", "second"), fallback_limit=1,
    )
    assert calls == ["index", "wet", "index"]
    assert report["fallback_attempts"] == 1
    assert report["verified_archive_kinds"] == {"wet_conversion": 1}
    assert report["status_counts"] == {
        "archive_unavailable": 1, "not_fetched": 1, "review_candidate": 1,
    }
    candidate = report["previews"][1]
    assert candidate["retrieval"]["primary_error"] == "ReadTimeout"
    assert candidate["proposed_excerpt"]["text"] == "\n\n".join([BEFORE, SEED, AFTER])


@pytest.mark.parametrize("primary_status", ["verified", "throttled"])
def test_preview_does_not_try_wet_after_a_verified_capture_or_explicit_throttle(
    primary_status, monkeypatch,
):
    monkeypatch.setattr(preview, "build_quality_review_report", lambda *a, **k: {
        "queue": [_queued_row("short")], "queue_total": 1,
    })

    def primary(session, capture):
        if primary_status == "throttled":
            raise requests.HTTPError(response=_Response(b"", 429))
        return {"paragraphs": [SEED], "archive": {"kind": "warc_response"}}

    def reject(*args):
        pytest.fail("fallback should not run")

    monkeypatch.setattr(preview, "fetch_exact_document", primary)
    monkeypatch.setattr(preview, "fetch_recorded_wet_document", reject)
    report = preview.build_context_preview(fetch_limit=1, fallback_limit=1)
    expected = "still_short" if primary_status == "verified" else "archive_unavailable"
    assert report["status_counts"] == {expected: 1}
    assert report["fallback_attempts"] == 0
