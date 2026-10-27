import csv
import os
import io

from paper_audit import extract
from paper_audit.extract import ExtractedClaim, Extraction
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
    assert problem["verification_status"] == "verified"
    assert problem["highlight_segments"][0]["paragraph"] == 0
    assert method["verification_status"] == "verified"
    assert method["number_warnings"] == ["12"]
    assert finding["verification_status"] == "not_found"
    assert draft["verification_status"] == "none"
    assert paper["not_found_count"] == 1


def test_upload_rejects_non_pdf(client):
    login(client)
    response = client.post("/api/papers", files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert response.status_code == 422


def test_extraction_error_is_reported(client, monkeypatch):
    def failing(paragraphs, project_description):
        raise extract.ExtractionError("Claude API credentials are missing or invalid.")

    monkeypatch.setattr(extract, "run_extraction", failing)
    login(client)
    response = upload(client)
    assert response.status_code == 502
    assert "credentials" in response.json()["detail"]


def test_missing_credentials_become_extraction_error(monkeypatch, tmp_path):
    for name in list(os.environ):
        if name.startswith("ANTHROPIC_") and name != "ANTHROPIC_MODEL":
            monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(tmp_path))
    try:
        extract.run_extraction([], "")
    except extract.ExtractionError as error:
        assert "missing" in str(error)
    else:
        raise AssertionError("expected ExtractionError")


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
    assert client.put(f"{base}/{problem['id']}", json={"text": "changed"}).status_code == 422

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


def test_sample_paper_flags_fabricated_quote(client):
    login(client)
    paper = client.post("/api/papers/sample").json()
    statuses = {claim["text"]: claim["verification_status"] for claim in paper["claims"]}
    assert statuses["Users were 40% faster than with spreadsheets."] == "not_found"
    assert statuses["It was evaluated in a qualitative study with 8 participants."] == "verified"
    assert sum(status == "not_found" for status in statuses.values()) == 1


def test_delete_paper(client):
    login(client)
    paper_id = client.post("/api/papers/sample").json()["id"]
    assert client.delete(f"/api/papers/{paper_id}").status_code == 200
    assert client.get("/api/papers").json() == []
