import gzip
import json
import threading
from contextlib import contextmanager
from copy import deepcopy
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from story_context_preview import preview_window
from story_context_review import BASELINE_FIELDS, CAPTURE_FIELDS, load_context_report
from story_curation import inspect_story_quality
from story_review import StoryReviewIndex, load_story_reviews
from story_workbench import _StoryWorkbenchHandler, serve_story_workbench


def _write_export(path, *rows):
    rows = rows or ({
        "story_id": "story-one",
        "record_id": "record-one",
        "match_numbers": [1],
        "language": "en",
        "url": "https://example.test/story",
        "capture_count": 1,
        "seed": {
            "paragraph": "I remembered my hometown.",
            "concept_match": "memories of home",
            "matched_keywords": ["hometown"],
            "semantic_score": 0.8,
        },
        "story": {
            "text": "The exact source story.",
            "character_count": 23,
            "paragraph_count": 1,
            "paragraphs": [{"role": "seed", "text": "The exact source story."}],
        },
    },)
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")


def _json_request(url, payload=None, headers=None):
    data = None if payload is None else json.dumps(payload).encode()
    request = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST" if data is not None else "GET",
    )
    with urlopen(request, timeout=5) as response:
        return json.loads(response.read())


@contextmanager
def _local_workbench(index):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StoryWorkbenchHandler)
    server.story_index = index
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_story_workbench_http_search_detail_and_review(tmp_path):
    export_path = tmp_path / "stories.jsonl.gz"
    reviews_path = tmp_path / "reviews.jsonl"
    _write_export(export_path)
    with _local_workbench(StoryReviewIndex(export_path, reviews_path)) as base:
        status = _json_request(f"{base}/api/status")
        search = _json_request(f"{base}/api/stories?search=hometown")
        detail = _json_request(f"{base}/api/stories/story-one")
        flagged = _json_request(f"{base}/api/stories?quality_issue=insufficient_context")
        unrelated = _json_request(f"{base}/api/stories?quality_issue=large_gap")
        with pytest.raises(HTTPError) as invalid:
            _json_request(f"{base}/api/stories?quality_issue=unknown")
        saved = _json_request(
            f"{base}/api/review",
            {
                "story_id": "story-one",
                "decision": "selected",
                "notes": "Keep exact source",
                "reviewer": "tester",
            },
        )
    assert status["stories"] == 1
    assert search["stories"][0]["story_id"] == "story-one"
    assert detail["story"]["text"] == "The exact source story."
    assert "insufficient_context" in status["quality_issues"]
    assert flagged["total"] == 1 and unrelated["total"] == 0
    assert invalid.value.code == 400
    assert detail["quality_review"]["source_seed_paragraph"] == "The exact source story."
    assert saved["decision"] == "selected"
    assert load_story_reviews(reviews_path)["story-one"]["notes"] == "Keep exact source"


def _report_row(row):
    quality = inspect_story_quality(row)
    return {
        "story_id": row["story_id"],
        "accepted_match_paragraph": row["seed"]["paragraph"],
        "capture": {key: row.get(key) for key in CAPTURE_FIELDS},
        "before": {key: quality[key] for key in BASELINE_FIELDS},
    }


@pytest.fixture
def comparison(tmp_path):
    export = tmp_path / "stories_complete.jsonl.gz"
    short_export = tmp_path / "stories_short.jsonl.gz"
    reviews = tmp_path / "reviews.jsonl"
    report = tmp_path / "preview.json"
    accepted = {
        "story_id": "short-excerpt",
        "url": "https://example.test/story",
        "crawl_id": "CC-MAIN-2025-05",
        "source_file": "crawl-data/CC-MAIN-2025-05/segments/one/wet/example.warc.wet.gz",
        "warc_date": "2025-02-01T10:00:00Z",
        "match_numbers": [7],
        "language": "en",
        "seed": {"paragraph": "I remembered my hometown."},
        "story": {
            "text": "I remembered my hometown.",
            "paragraphs": [{"role": "seed", "paragraph_index": 2, "text": "I remembered my hometown."}],
        },
    }
    pending = {**accepted, "story_id": "pending", "match_numbers": [1]}
    unrelated = {**accepted, "story_id": "unrelated", "match_numbers": [2]}
    _write_export(export, pending, unrelated)
    _write_export(short_export, accepted)
    source = [
        "When our train pulled in, I looked for the old entrance. I could still see the station sign. " * 4,
        "I remembered my",
        "hometown. The entrance still had the old clock, with hands that never moved after the storm.",
        "The shop across the street had a <sign> in the window. My sister took a picture of it. " * 4,
    ]
    candidate = _report_row(accepted)
    candidate.update(preview_window(candidate | candidate["before"], {
        "paragraphs": source,
        "archive": {
            "kind": "wet_conversion",
            "filename": accepted["source_file"],
            "timestamp": "20250201100000",
            "raw_payload_sha256": "1" * 64,
        },
    }))
    assert candidate["status"] == "review_candidate"
    payload = {
        "schema_version": 1,
        "read_only": True,
        "generated_text": False,
        "previews": [
            {**_report_row(pending), "status": "archive_unavailable", "reason": "HTTP 503"},
            candidate,
            {**_report_row({**accepted, "story_id": "missing"}), "status": "not_fetched"},
        ],
    }
    report.write_text(json.dumps(payload), encoding="utf-8")
    return export, short_export, reviews, report, payload, source


def test_context_comparison_reads_short_export_and_rejects_writes(comparison):
    export, short_export, reviews, report, _, source = comparison
    originals = {path: path.read_bytes() for path in (export, short_export, report)}
    with _local_workbench(StoryReviewIndex(export, reviews, context_report_path=report)) as base:
        status = _json_request(f"{base}/api/status")
        assert status["read_only"] is True
        assert status["context_report"] == {
            "counts": {"review_candidate": 1, "archive_unavailable": 1}, "missing_stories": 1,
        }
        stories = _json_request(f"{base}/api/stories")["stories"]
        assert [row["story_id"] for row in stories] == ["short-excerpt", "pending"]
        preview = _json_request(f"{base}/api/stories/short-excerpt")["context_preview"]
        assert [row["text"] for row in preview["excerpt"]["paragraphs"]] == source
        assert [row["role"] for row in preview["excerpt"]["paragraphs"]] == [
            "context_before", "seed", "seed_continuation", "context_after",
        ]
        assert _json_request(f"{base}/api/stories/pending")["context_preview"] == {
            "status": "archive_unavailable", "reason": "HTTP 503",
        }
        for endpoint in ("review", "export"):
            with pytest.raises(HTTPError) as denied:
                _json_request(f"{base}/api/{endpoint}", {
                    "story_id": "short-excerpt", "decision": "selected", "notes": "x" * 32768,
                })
            assert denied.value.code == 403
            assert json.loads(denied.value.read()) == {"error": "context comparison is read-only"}
        with pytest.raises(HTTPError) as external:
            _json_request(f"{base}/api/status", headers={"Host": "outside.example.test"})
        assert external.value.code == 403
    assert not reviews.exists()
    assert all(path.read_bytes() == original for path, original in originals.items())


@pytest.mark.parametrize("change", ["seed", "capture", "baseline", "archive", "text", "gap"])
def test_context_comparison_hides_stale_or_invalid_excerpt(comparison, change):
    export, _, reviews, report, payload, _ = comparison
    preview = payload["previews"][1]
    if change == "seed":
        preview["accepted_match_paragraph"] = "Different passage."
    elif change == "capture":
        preview["capture"]["warc_date"] = "2025-02-01T11:00:00Z"
    elif change == "baseline":
        preview["before"]["contiguous_characters"] += 1
    elif change == "archive":
        preview["archive"]["timestamp"] = "20250201110000"
    elif change == "text":
        preview["proposed_excerpt"]["paragraphs"][0]["text"] = "Rewritten context."
    elif change == "gap":
        preview["proposed_excerpt"]["paragraphs"][-1]["paragraph_index"] += 1
    report.write_text(json.dumps(payload), encoding="utf-8")
    detail = StoryReviewIndex(export, reviews, context_report_path=report).detail("short-excerpt")
    expected = "stale_report" if change in {"seed", "capture", "baseline"} else "invalid_excerpt"
    assert detail["context_preview"] == {"status": expected}


def test_context_comparison_rejects_duplicate_ids_and_nonlocal_binding(comparison):
    _, _, _, report, payload, _ = comparison
    payload["previews"].append(deepcopy(payload["previews"][1]))
    report.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate story ID"):
        load_context_report(report)
    with pytest.raises(ValueError, match="must bind to 127.0.0.1"):
        serve_story_workbench(host="0.0.0.0", context_report_path=report)


def test_private_reading_copy_is_not_an_approval(comparison, tmp_path):
    from context_approvals import write_reading_copy

    export, _, reviews, report, _, _ = comparison
    index = StoryReviewIndex(export, reviews, context_report_path=report)
    path = tmp_path / "draft.md"
    assert write_reading_copy(path, index) == 1
    draft = path.read_text(encoding="utf-8")
    assert "Not approved" in draft and "## Matches 7" in draft and "&lt;sign&gt;" in draft
    assert "## Matches 1" not in draft and not (tmp_path / "context-decisions.jsonl").exists()
    with pytest.raises(FileExistsError):
        write_reading_copy(path, index)
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".git").write_text("gitdir: other")
    with pytest.raises(ValueError, match="outside Git"):
        write_reading_copy(checkout / "draft.md", index)


def test_explicit_context_approvals_preserve_inputs_and_recheck_content(comparison, tmp_path):
    export, short, reviews, report, payload, source = comparison
    directory = tmp_path / "approvals"
    directory.mkdir()
    paths = [export, short, report]
    before = [p.read_bytes() for p in paths]

    def reopen():
        return StoryReviewIndex(export, reviews, context_report_path=report, approval_dir=directory)

    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".git").write_text("gitdir: other")
    with pytest.raises(ValueError, match="outside Git"):
        StoryReviewIndex(export, reviews, context_report_path=report, approval_dir=checkout)

    with _local_workbench(reopen()) as base:
        headers = {"Origin": base}
        row = _json_request(base + "/api/stories/short-excerpt")
        decision = {"story_id": row["story_id"], "evidence_sha256": row["evidence_sha256"], "approved": True}
        endpoint = base + "/api/context-decision"
        for bad in ({}, {"Origin": "https://other.test"}, {"Origin": base, "Host": "outside.test"}):
            with pytest.raises(HTTPError) as denied:
                _json_request(endpoint, decision, bad)
            assert denied.value.code == 403
        for bad in ({"approved": "yes"}, {"story_id": "pending"}, {"evidence_sha256": "old"}):
            with pytest.raises(HTTPError):
                _json_request(endpoint, {**decision, **bad}, headers)
        assert not list(directory.iterdir())
        assert _json_request(endpoint, decision, headers)["approved"]
        assert reopen().status()["context_approvals"] == ["short-excerpt"]
        with pytest.raises(HTTPError):
            _json_request(base + "/api/export", {}, headers)
        result = _json_request(base + "/api/context-export", {}, headers)
        folder = directory / result["folder"]
        recovered = json.loads((folder / "recovered.jsonl").read_text(encoding="utf-8"))
        assert recovered["story"]["text"] == "\n\n".join(source)
        assert recovered["match_numbers"] == [7]
        assert recovered["recovered_capture"] == payload["previews"][1]["capture"]
        assert "## Matches 7" in (folder / "recovered.md").read_text(encoding="utf-8")
        assert (folder / "story-0001.txt").read_bytes() == "\n\n".join(source).encode()
        collection = (folder / "collection.md").read_text(encoding="utf-8")
        assert "story-0001.txt" in collection and "&lt;sign&gt;" in collection
        assert "Approved story collection" in collection
        _json_request(endpoint, {**decision, "approved": False}, headers)
        with pytest.raises(HTTPError):
            _json_request(base + "/api/context-export", {}, headers)
        _json_request(endpoint, decision, headers)
        assert [p.read_bytes() for p in paths] == before and not reviews.exists()
        payload["previews"][1]["archive"]["raw_payload_sha256"] = "a" * 64
        report.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(HTTPError):
            _json_request(base + "/api/context-export", {}, headers)
        assert reopen().status()["context_approvals"] == []


def test_offline_resume_retries_only_recorded_alternate_dates(comparison, monkeypatch):
    import story_context_preview as preview

    export, short, reviews, report, payload, source = comparison
    with gzip.open(short, "rt", encoding="utf-8") as handle:
        row = json.loads(next(handle))
    other = {**payload["previews"][1]["capture"], "warc_date": "2025-02-02T10:00:00Z"}
    row["captures"] = [{**other, "url": "https://unrelated.test/"}, other]
    _write_export(short, row)
    _write_export(export, {**row, "story_id": "pending"})
    calls = []

    def fetch(session, capture):
        calls.append(capture)
        return {"paragraphs": source, "archive": {
            **payload["previews"][1]["archive"], "timestamp": "20250202100000",
        }}

    monkeypatch.setattr(preview, "fetch_exact_document", fetch)
    options = dict(export_path=export, reviews_path=reviews, resume_reports=(report,), fetch_limit=10)
    result = preview.build_context_preview(**options)
    assert calls == [] and result["resumed"] == 2
    result = preview.build_context_preview(**options, alternate_captures=True)
    assert calls == [other] and result["alternate_attempts"] == 1
    assert result["status_counts"] == {"review_candidate": 2}
    report.write_text(json.dumps(result), encoding="utf-8")
    assert preview.build_context_preview(**options, alternate_captures=True)["fetch_attempts"] == 0
    detail = StoryReviewIndex(export, reviews, context_report_path=report).detail("pending")
    assert detail["context_preview"]["capture"] == other and detail["context_preview"]["alternate"]
    row.pop("captures")
    _write_export(export, {**row, "story_id": "pending"})
    with pytest.raises(ValueError, match="stale_report"):
        preview.build_context_preview(**options, alternate_captures=True)
    assert calls == [other]


def test_gap_preview_includes_small_gaps_only_on_request(comparison):
    from story_context_preview import build_context_preview

    export, short, reviews, _, _, source = comparison
    with gzip.open(short, "rt", encoding="utf-8") as handle:
        row = json.loads(next(handle))
    row["story"] = {
        "story_length_ready": True,
        "paragraphs": [
            {"role": "referenced_event", "text": "Earlier.", "paragraph_index": 1},
            {"role": "seed", "text": row["seed"]["paragraph"], "paragraph_index": 3},
            {"role": "context_after", "text": source[0], "paragraph_index": 4},
            {"role": "context_after", "text": source[-1], "paragraph_index": 5},
        ],
    }
    _write_export(export, row)
    assert build_context_preview(export, reviews_path=reviews)["eligible"] == 0
    result = build_context_preview(export, reviews_path=reviews, include_gaps=True)
    assert result["with_gaps"] == result["unattempted"] == 1


def test_serve_cli_passes_comparison_paths_without_accessing_story_packs(tmp_path, monkeypatch):
    import sys

    import main
    import story_packing
    import story_workbench

    def pack_access():
        pytest.fail("starting the explorer must not hydrate story packs")

    received = {}
    report, export = tmp_path / "report.json", tmp_path / "stories.jsonl.gz"
    monkeypatch.setattr(story_packing, "story_pack_catalog_path", pack_access)
    monkeypatch.setattr(story_workbench, "serve_story_workbench", lambda **kwargs: received.update(kwargs))
    monkeypatch.setattr(sys, "argv", ["main.py", "stories", "serve", "--context-report", str(report), "--export", str(export)])
    main.main()
    assert received["port"] == 8771
    assert received["context_report_path"] == report
    assert received["export_path"] == export
