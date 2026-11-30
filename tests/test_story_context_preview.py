import io
import json

import pytest
from warcio.statusandheaders import StatusAndHeaders
from warcio.warcwriter import WARCWriter

import story_context_preview as preview

CAPTURE = {
    "crawl_id": "CC-MAIN-2020-10",
    "url": "https://example.org/memoir",
    "warc_date": "2020-03-01T12:00:00Z",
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
        self.status_code = status
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        for index in range(0, len(self.body), chunk_size):
            yield self.body[index:index + chunk_size]


class _Session:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return next(self.responses)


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


def test_preview_offline_default_only_plans_the_short_context_queue(monkeypatch):
    rows = [
        {
            "story_id": "short", "match_numbers": [1], "capture": CAPTURE,
            "accepted_match_paragraph": SEED, "contiguous_paragraphs": 1,
            "contiguous_characters": len(SEED), "contiguous_sentences": 1,
        }
    ]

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
