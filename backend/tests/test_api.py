import csv
import io
from dataclasses import replace
from types import SimpleNamespace

import pytest

from paper_audit import extract, gap_review
from paper_audit.gap_review import ColumnAssessment, CompletenessReview
from paper_audit.extract import ExtractedClaim, Extraction
from paper_audit import pdf_storage
from paper_audit.pdf import ParsedParagraph
from tests.conftest import login
from tests.test_pdf import make_pdf

UPLOADED_PDF = make_pdf([
    ["Introduction. Ranked lists hide how attributes combine."],
    ["Evaluation. We ran a qualitative study with 8 participants."],
])

FAKE_EXTRACTION = Extraction(
    title="Fake Paper",
    authors="Ada Lovelace, Alan Turing",
    year="2025",
    claims=[
        ExtractedClaim(column="Problem", kind="extract", text="Ranked lists hide attribute combinations.",
                       quote="Ranked lists hide how attributes combine", rationale=None),
        ExtractedClaim(column="Method", kind="extract", text="A study with 12 participants.",
                       quote="qualitative study with 8 participants", rationale=None),
        ExtractedClaim(column="Finding", kind="extract", text="It was 40% faster.",
                       quote="it was 40% faster than spreadsheets", rationale=None),
        ExtractedClaim(column="So what", kind="draft", text="Relates to my project.", quote=None, rationale=None),
    ],
)


def fake_run_extraction(paragraphs, project_description):
    fake_run_extraction.received_project = project_description
    return FAKE_EXTRACTION


def upload(client):
    return client.post("/api/papers", files={"file": ("fake.pdf", UPLOADED_PDF, "application/pdf")})


def test_upload_verifies_quotes(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    client.put("/api/project", json={"description": "I study rankings."})

    response = upload(client)
    assert response.status_code == 200
    paper = response.json()
    assert fake_run_extraction.received_project == "I study rankings."
    assert paper["title"] == "Fake Paper"
    assert [p["page_number"] for p in paper["paragraphs"]] == [1, 2]

    problem, method, finding, draft = paper["claims"]
    assert paper["has_pdf"] is True
    assert problem["verification_status"] == "verified"
    assert problem["highlight_segments"][0]["paragraph"] == 0
    assert len(problem["highlight_rects"]) >= 1
    file_response = client.get(f"/api/papers/{paper['id']}/file")
    assert file_response.status_code == 200
    assert file_response.content == UPLOADED_PDF
    assert method["verification_status"] == "verified"
    assert method["number_warnings"] == ["12"]
    assert finding["verification_status"] == "not_found"
    assert draft["verification_status"] == "none"
    # Without a live support API, verified quotes stay unchecked; not_found → unsupported.
    assert problem["quote_support"] == "unchecked"
    assert method["quote_support"] == "unchecked"
    assert finding["quote_support"] == "unsupported"
    assert draft["quote_support"] == "unchecked"
    assert paper["not_found_count"] == 1


def test_upload_rejects_non_pdf(client):
    login(client)
    response = client.post("/api/papers", files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert response.status_code == 422


def test_extraction_error_is_reported(client, monkeypatch):
    def failing(paragraphs, project_description):
        raise extract.ExtractionError("DeepSeek API key is missing.")

    monkeypatch.setattr(extract, "run_extraction", failing)
    login(client)
    response = upload(client)
    assert response.status_code == 502
    assert "API key" in response.json()["detail"]


def test_missing_api_key_becomes_extraction_error(monkeypatch):
    monkeypatch.setattr(extract, "settings", replace(extract.settings, deepseek_api_key=None))
    with pytest.raises(extract.ExtractionError, match="missing"):
        extract.run_extraction([], "")


class FakeCompletions:
    """Stands in for client.chat.completions; returns queued answers in order."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []

    def create(self, **request):
        self.requests.append(request)
        content, finish_reason = self.answers.pop(0)
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish_reason)])


def use_fake_deepseek(monkeypatch, answers) -> FakeCompletions:
    completions = FakeCompletions(answers)
    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    monkeypatch.setattr(extract, "settings", replace(extract.settings, deepseek_api_key="test-key"))
    monkeypatch.setattr(extract.openai, "OpenAI", lambda **kwargs: fake_client)
    return completions


def test_deepseek_json_is_validated(monkeypatch):
    completions = use_fake_deepseek(monkeypatch, [(FAKE_EXTRACTION.model_dump_json(), "stop")])
    paragraphs = [ParsedParagraph(1, "Ranked lists hide how attributes combine.")]
    assert extract.run_extraction(paragraphs, "My project") == FAKE_EXTRACTION
    request = completions.requests[0]
    assert request["response_format"] == {"type": "json_object"}
    assert "[p.1] Ranked lists hide" in request["messages"][1]["content"]
    assert "json" in request["messages"][0]["content"].lower()


def test_deepseek_bad_json_is_retried_once(monkeypatch):
    completions = use_fake_deepseek(
        monkeypatch, [('{"claims": [{"column": "Nope"}]}', "stop"), (FAKE_EXTRACTION.model_dump_json(), "stop")]
    )
    assert extract.run_extraction([], "") == FAKE_EXTRACTION
    retry_messages = completions.requests[1]["messages"]
    assert retry_messages[-2]["role"] == "assistant"
    assert "did not match" in retry_messages[-1]["content"]


def test_deepseek_gives_up_after_two_bad_answers(monkeypatch):
    use_fake_deepseek(monkeypatch, [("not json", "stop"), ("{}", "length")])
    with pytest.raises(extract.ExtractionError, match="twice"):
        extract.run_extraction([], "")


def test_audit_and_export_only_correct_claims(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    paper = upload(client).json()
    problem, method, finding, draft = paper["claims"]

    base = f"/api/papers/{paper['id']}/claims"
    assert client.put(f"{base}/{problem['id']}", json={"verdict": "correct"}).status_code == 200
    assert client.put(f"{base}/{method['id']}", json={"verdict": "unsure"}).status_code == 200
    assert client.put(f"{base}/{finding['id']}", json={"verdict": "wrong"}).status_code == 200
    edited = client.put(f"{base}/{draft['id']}", json={"verdict": "correct", "text": "Unlike them, I study X."})
    assert edited.json()["text"] == "Unlike them, I study X."
    assert client.put(f"{base}/{problem['id']}", json={"verdict": "maybe"}).status_code == 422
    assert client.put(f"{base}/{draft['id']}", json={"quote": "not allowed on draft"}).status_code == 422

    summary = client.get("/api/papers").json()[0]
    assert summary["audited_count"] == 4
    assert summary["correct_count"] == 2

    paper_md = client.get(f"/api/papers/{paper['id']}/export.md").text
    assert "Ranked lists hide attribute combinations. (p.1)" in paper_md
    assert "Unlike them, I study X. (own analysis)" in paper_md
    assert "12 participants" not in paper_md
    assert "40%" not in paper_md

    review_md = client.get("/api/review.md").text
    assert "| Paper | Problem | Method | Finding | Limitations | So what |" in review_md
    assert "Fake Paper - Ada Lovelace (2025)" in review_md

    rows = list(csv.DictReader(io.StringIO(client.get("/api/review.csv").text)))
    assert rows[0]["title"] == "Fake Paper"
    assert rows[0]["Problem"] == "Ranked lists hide attribute combinations. (p.1)"
    assert rows[0]["Method"] == ""


def test_wrong_claim_correction_reverifies_quote(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    paper = upload(client).json()
    problem = paper["claims"][0]
    assert client.put(f"/api/papers/{paper['id']}/claims/{problem['id']}", json={"verdict": "wrong"}).status_code == 200

    good_quote = "Ranked lists hide how attributes combine"
    updated = client.put(
        f"/api/papers/{paper['id']}/claims/{problem['id']}",
        json={
            "text": "Lists hide how attributes combine.",
            "quote": good_quote,
            "reverify": True,
        },
    ).json()
    assert updated["verification_status"] == "verified"
    assert updated["highlight_segments"]
    assert updated["highlight_rects"]
    assert updated["original_ai_text"] == "Ranked lists hide attribute combinations."
    assert updated["original_ai_quote"] == "Ranked lists hide how attributes combine"
    assert updated["text"] == "Lists hide how attributes combine."

    bad = client.put(
        f"/api/papers/{paper['id']}/claims/{problem['id']}",
        json={"quote": "this quote is not in the paper at all", "reverify": True},
    ).json()
    assert bad["verification_status"] == "not_found"
    assert bad["highlight_rects"] == []
    assert bad["original_ai_text"] == "Ranked lists hide attribute combinations."
    assert bad["original_ai_quote"] == "Ranked lists hide how attributes combine"


def test_correction_number_warnings(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    paper = upload(client).json()
    problem = paper["claims"][0]
    updated = client.put(
        f"/api/papers/{paper['id']}/claims/{problem['id']}",
        json={
            "text": "There were 99 participants in the study.",
            "quote": "Ranked lists hide how attributes combine",
            "reverify": True,
        },
    ).json()
    assert updated["verification_status"] == "verified"
    assert "99" in updated["number_warnings"]


def test_completeness_review_adds_gap_claims(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)

    def fake_review(paragraphs, project_description, paper, column_summaries):
        return CompletenessReview(
            overall_comment="Finding could be richer.",
            columns=[
                ColumnAssessment(column="Problem", adequacy="adequate", comment="OK"),
                ColumnAssessment(column="Method", adequacy="adequate", comment="OK"),
                ColumnAssessment(column="Finding", adequacy="partial", comment="Add evaluation detail"),
                ColumnAssessment(column="Limitations", adequacy="adequate", comment="OK"),
                ColumnAssessment(column="So what", adequacy="adequate", comment="OK"),
            ],
            additional_claims=[
                ExtractedClaim(
                    column="Finding",
                    kind="extract",
                    text="Eight people joined the study.",
                    quote="qualitative study with 8 participants",
                    rationale=None,
                ),
            ],
        )

    monkeypatch.setattr(gap_review, "run_completeness_review", fake_review)
    login(client)
    paper = upload(client).json()
    for claim in paper["claims"]:
        client.put(f"/api/papers/{paper['id']}/claims/{claim['id']}", json={"verdict": "correct"})

    summaries = {column: f"Summary for {column}." for column in ["Problem", "Method", "Finding", "Limitations", "So what"]}
    response = client.post(
        f"/api/papers/{paper['id']}/completeness-review",
        json={"summaries": summaries, "add_suggestions": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["review"]["overall_comment"] == "Finding could be richer."
    assert len(body["added_claim_ids"]) == 1
    added = next(c for c in body["paper"]["claims"] if c["id"] == body["added_claim_ids"][0])
    assert added["origin"] == "gap_review"
    assert added["verification_status"] == "verified"
    assert added["verdict"] is None


def test_completeness_review_requires_full_audit(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    paper = upload(client).json()
    summaries = {column: "Filled." for column in ["Problem", "Method", "Finding", "Limitations", "So what"]}
    response = client.post(
        f"/api/papers/{paper['id']}/completeness-review",
        json={"summaries": summaries},
    )
    assert response.status_code == 422


def test_column_summaries_override_export(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    paper = upload(client).json()
    problem = paper["claims"][0]
    client.put(f"/api/papers/{paper['id']}/claims/{problem['id']}", json={"verdict": "correct"})

    custom = "Custom problem paragraph for the matrix."
    client.put(f"/api/papers/{paper['id']}/summaries", json={"summaries": {"Problem": custom}})

    rows = list(csv.DictReader(io.StringIO(client.get("/api/review.csv").text)))
    assert rows[0]["Problem"] == custom


def test_sample_paper_flags_fabricated_quote(client):
    login(client)
    paper = client.post("/api/papers/sample").json()
    assert paper["has_pdf"] is False
    statuses = {claim["text"]: claim["verification_status"] for claim in paper["claims"]}
    support = {claim["text"]: claim["quote_support"] for claim in paper["claims"]}
    assert statuses["Users were 40% faster than with spreadsheets."] == "not_found"
    assert support["Users were 40% faster than with spreadsheets."] == "unsupported"
    assert statuses["It was evaluated in a qualitative study with 8 participants."] == "verified"
    assert sum(status == "not_found" for status in statuses.values()) == 1


def test_upload_records_quote_support_from_model(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)

    def fake_support(pairs):
        return ["supported" if "Ranked" in text else "partial" for text, _quote in pairs]

    monkeypatch.setattr("paper_audit.claims.check_quote_support", fake_support)
    login(client)
    paper = upload(client).json()
    problem, method, finding, draft = paper["claims"]
    assert problem["quote_support"] == "supported"
    assert method["quote_support"] == "partial"
    assert finding["quote_support"] == "unsupported"
    assert draft["quote_support"] == "unchecked"


def test_delete_paper(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    paper = upload(client).json()
    paper_id = paper["id"]
    assert pdf_storage.has_pdf(paper_id)
    assert client.delete(f"/api/papers/{paper_id}").status_code == 200
    assert not pdf_storage.has_pdf(paper_id)
    assert client.get("/api/papers").json() == []
