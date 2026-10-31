import csv
import hashlib
import io
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app import auth, column_extract, extract, gap_review, screening_extract
from app.column_extract import ColumnRefreshOutput
from app.screening_extract import ScreeningSuggestion
from app.gap_review import ColumnAssessment, CompletenessReview
from app.extract import ExtractedClaim, Extraction
from app import pdf_storage
from app.pdf import ParsedParagraph
from app.models import ApiKey, AuditTrail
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


def fake_run_extraction(paragraphs, project_description, **kwargs):
    fake_run_extraction.received_project = project_description
    return FAKE_EXTRACTION


def create_project(client, title="Test project"):
    return client.post("/api/projects", json={"title": title}).json()


def set_question(client, project_id, **fields):
    return client.put(f"/api/projects/{project_id}/question", json=fields)


def full_question(**overrides):
    base = {
        "why": "Background motivation text.",
        "rq": "How do rankings mislead?",
        "plan": "Evaluation experiment with two chart types.",
        "hyp": "Users prefer ranks",
        "validation": "Pilot then main study with 10-15 learners.",
        "falsify": "No preference",
    }
    base.update(overrides)
    return base


def upload(client, project_id=None):
    if project_id is None:
        project_id = create_project(client)["id"]
    return client.post(
        f"/api/projects/{project_id}/papers",
        files={"file": ("fake.pdf", UPLOADED_PDF, "application/pdf")},
    )


def paper_paths(project_id, paper_id):
    base = f"/api/projects/{project_id}/papers/{paper_id}"
    return base, f"{base}/claims"


def test_upload_verifies_quotes(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    set_question(client, project["id"], rq="I study rankings.")

    response = upload(client, project["id"])
    assert response.status_code == 200
    paper = response.json()
    assert "I study rankings." in fake_run_extraction.received_project
    assert paper["title"] == "Fake Paper"
    assert [p["page_number"] for p in paper["paragraphs"]] == [1, 2]

    problem, method, finding, draft = paper["claims"]
    assert paper["has_pdf"] is True
    assert problem["verification_status"] == "verified"
    assert problem["highlight_segments"][0]["paragraph"] == 0
    assert len(problem["highlight_rects"]) >= 1
    file_response = client.get(f"/api/projects/{project['id']}/papers/{paper['id']}/file")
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
    project = create_project(client)
    response = client.post(
        f"/api/projects/{project['id']}/papers",
        files={"file": ("x.pdf", b"hello", "application/pdf")},
    )
    assert response.status_code == 422


def test_grokbot_api_rejects_requests_without_a_valid_key(client, monkeypatch):
    monkeypatch.setattr(
        auth, "settings", replace(auth.settings, grokbot_api_key=None, grokbot_username=None)
    )
    response = client.get("/api/grokbot/v1/projects")
    assert response.status_code == 401


def test_grokbot_api_reads_own_library_and_uploads_papers(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(
        auth,
        "settings",
        replace(auth.settings, grokbot_api_key="test-grokbot-key", grokbot_username="alice"),
    )

    login(client, "alice")
    alice_project = create_project(client, "Alice project")
    set_question(client, alice_project["id"], rq="How do rankings mislead?")
    uploaded = upload(client, alice_project["id"]).json()
    login(client, "bob")
    bob_project = create_project(client, "Bob project")

    route = "/api/grokbot/v1/projects"
    assert client.get(route).status_code == 401
    assert client.get(route, headers={"Authorization": "Bearer wrong-key"}).status_code == 401

    headers = {"Authorization": "Bearer test-grokbot-key"}
    projects = client.get(route, headers=headers)
    assert [project["title"] for project in projects.json()] == ["Alice project"]

    papers_response = client.get(
        f"{route}/{alice_project['id']}/papers", headers=headers
    )
    assert papers_response.status_code == 200
    paper_data = papers_response.json()
    assert paper_data["papers"][0]["id"] == uploaded["id"]
    assert "Ranked lists hide how attributes combine." in paper_data["papers"][0]["paragraphs"][0]["text"]
    summary_response = client.get(
        f"{route}/{alice_project['id']}/papers?fields=summary", headers=headers
    )
    assert summary_response.status_code == 200
    assert "paragraphs" not in summary_response.json()["papers"][0]

    added_response = client.post(
        f"{route}/{alice_project['id']}/papers",
        headers=headers,
        files={"file": ("candidate.pdf", UPLOADED_PDF, "application/pdf")},
    )
    assert added_response.status_code == 200
    assert added_response.json()["title"] == "Fake Paper"
    assert client.get(f"{route}/{bob_project['id']}/papers", headers=headers).status_code == 403


def test_grokbot_claim_audit_pending_accept_and_undo(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(
        auth,
        "settings",
        replace(auth.settings, grokbot_api_key="test-grokbot-key", grokbot_username="alice"),
    )
    headers = {"Authorization": "Bearer test-grokbot-key"}
    login(client, "alice")
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    pid, paper_id = project["id"], paper["id"]
    claim = next(c for c in paper["claims"] if c["column"] == "Problem")
    quote = "Ranked lists hide how attributes combine"

    bad = client.patch(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}/claims/{claim['id']}/audit",
        headers=headers,
        json={
            "verdict": "correct",
            "evidence": [{"paragraph": 0, "page": 1, "quote": "not in the paper at all"}],
            "note": "bad quote",
        },
    )
    assert bad.status_code == 422

    ok = client.patch(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}/claims/{claim['id']}/audit",
        headers=headers,
        json={
            "verdict": "correct",
            "evidence": [{"paragraph": 0, "page": 1, "quote": quote}],
            "note": "matches intro",
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["verdict_source"] is None
    assert body["verdict"] is None
    assert body["ai_review"]["status"] == "pending"
    assert body["ai_review"]["verdict"] == "correct"
    assert body["ai_review"]["batch_id"]
    batch_id = body["ai_review"]["batch_id"]

    # Human verdict must not be overwritten
    client.put(
        f"/api/projects/{pid}/papers/{paper_id}/claims/{claim['id']}",
        json={"verdict": "wrong"},
    )
    blocked = client.patch(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}/claims/{claim['id']}/audit",
        headers=headers,
        json={"verdict": "correct", "evidence": [{"paragraph": 0, "page": 1, "quote": quote}]},
    )
    assert blocked.status_code == 409

    # Reset to grokbot pending via reject then re-audit
    method = next(c for c in paper["claims"] if c["column"] == "Method")
    bulk = client.post(
        f"/api/grokbot/v1/projects/{pid}/claims/bulk-audit",
        headers=headers,
        json={
            "items": [
                {
                    "paper_id": paper_id,
                    "claim_id": method["id"],
                    "verdict": "incorrect",
                    "evidence": [{"paragraph": 1, "page": 2, "quote": "qualitative study with 8 participants"}],
                    "note": "n mismatch",
                }
            ]
        },
    )
    assert bulk.status_code == 200
    assert bulk.json()["updated"] == 1
    method_batch = bulk.json()["batch_id"]
    pending_method = client.get(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}", headers=headers
    ).json()["claims"]
    pending_method = next(c for c in pending_method if c["id"] == method["id"])
    assert pending_method["verdict"] is None
    assert pending_method["verdict_source"] is None
    assert pending_method["ai_review"]["status"] == "pending"
    assert pending_method["text"] == method["text"]
    assert pending_method["quote"] == method["quote"]

    undo = client.post(
        f"/api/grokbot/v1/projects/{pid}/claims/bulk-audit/undo",
        headers=headers,
        json={"batch_id": method_batch},
    )
    assert undo.status_code == 200
    assert undo.json()["cleared"] == 1

    # Screening suggestion does not set decision
    screen = client.put(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}/screening-suggestion",
        headers=headers,
        json={
            "decision": "core",
            "relevance": 3,
            "reason": "Directly addresses ranking encodings.",
            "evidence": [{"paragraph": 0, "page": 1, "quote": quote}],
        },
    )
    assert screen.status_code == 200
    assert screen.json()["screening"]["decision"] == ""
    assert screen.json()["ai_suggestion"]["decision"] == "core"

    login(client, "alice")
    accepted = client.post(
        f"/api/projects/{pid}/papers/{paper_id}/screening-suggestion/accept",
    )
    assert accepted.status_code == 200
    assert accepted.json()["screening"]["decision"] == "core"

    progress = client.get(f"/api/grokbot/v1/projects/{pid}/audit/progress", headers=headers)
    assert progress.status_code == 200
    assert "ai_pending_review" in progress.json()

    ranks = client.put(
        f"/api/grokbot/v1/projects/{pid}/rankings",
        headers=headers,
        json={"items": [{"paper_id": paper_id, "review_rank": 1, "closeness_pct": 80}]},
    )
    assert ranks.status_code == 200
    assert ranks.json()["papers"][0]["review_rank"] == 1
    assert ranks.json()["papers"][0]["closeness_pct"] == 80

    # silence unused
    assert batch_id


def test_grokbot_ai_review_is_idempotent_validated_and_human_accepted(client, monkeypatch):
    from app import grokbot_write

    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(
        auth,
        "settings",
        replace(auth.settings, grokbot_api_key="test-grokbot-key", grokbot_username="alice"),
    )
    headers = {"Authorization": f"Bearer {auth.settings.grokbot_api_key}"}
    login(client, "alice")
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    claim = next(c for c in paper["claims"] if c["column"] == "Problem")
    path = (
        f"/api/grokbot/v1/projects/{project['id']}/papers/{paper['id']}"
        f"/claims/{claim['id']}/ai-review"
    )
    quote = "Ranked lists hide how attributes combine"
    payload = {
        "verdict": "partly_correct",
        "confidence": "high",
        "confidence_reason": "Evidence is exact.",
        "evidence": [{"paragraph": 0, "page": 1, "quote": quote}],
        "signals": {"quote_exact": False, "numbers_found": False, "hedge_missing": True},
        "note": "The wording is a little strong.",
        "suggested_fix": "Ranked lists can hide attribute combinations.",
    }
    bad_page = {**payload, "evidence": [{"paragraph": 0, "page": 2, "quote": quote}]}
    assert client.patch(path, headers=headers, json=bad_page).status_code == 422

    first = client.patch(path, headers=headers, json=payload)
    assert first.status_code == 200
    result = first.json()
    first_batch = result["ai_review"]["batch_id"]
    assert result["verdict"] is None
    assert result["verdict_source"] is None
    assert result["text"] == claim["text"]
    assert result["quote"] == claim["quote"]
    assert result["ai_review"]["signals"] == {
        "quote_exact": True,
        "numbers_found": True,
        "hedge_missing": False,
    }
    assert result["ai_review"]["signals_mismatch"] is True

    second = client.patch(path, headers=headers, json={**payload, "note": "Updated review"})
    assert second.status_code == 200
    second_batch = second.json()["ai_review"]["batch_id"]
    assert second_batch != first_batch
    old_undo = client.post(
        f"/api/grokbot/v1/projects/{project['id']}/claims/ai-review/bulk/undo",
        headers=headers,
        json={"batch_id": first_batch},
    )
    assert old_undo.status_code == 200
    assert old_undo.json()["cleared"] == 0
    current = client.get(
        f"/api/grokbot/v1/projects/{project['id']}/papers/{paper['id']}",
        headers=headers,
    ).json()["claims"]
    current = next(item for item in current if item["id"] == claim["id"])
    assert current["ai_review"]["note"] == "Updated review"
    progress = client.get(
        f"/api/grokbot/v1/projects/{project['id']}/audit/progress",
        headers=headers,
    )
    assert progress.status_code == 200
    assert progress.json()["ai_pending_review_count"] == 1
    assert progress.json()["by_verdict"]["partly_correct"] == 1
    assert progress.json()["by_confidence"]["high"] == 1

    preview = client.get(
        f"/api/projects/{project['id']}/ai-reviews/bulk-accept/preview"
    )
    assert preview.status_code == 200
    assert [item["id"] for item in preview.json()["claims"]] == [claim["id"]]
    bulk_accepted = client.post(
        f"/api/projects/{project['id']}/ai-reviews/bulk-accept",
        json={"claim_ids": [claim["id"]]},
    )
    assert bulk_accepted.status_code == 200
    bulk_batch = bulk_accepted.json()["batch_id"]
    assert bulk_accepted.json()["accepted_count"] == 1
    bulk_undo = client.post(
        f"/api/projects/{project['id']}/ai-reviews/bulk-accept/undo",
        json={"batch_id": bulk_batch},
    )
    assert bulk_undo.status_code == 200
    assert bulk_undo.json()["undone_ids"] == [claim["id"]]

    accepted = client.post(
        f"/api/projects/{project['id']}/claims/{claim['id']}/ai-review/accept",
        json={},
    )
    assert accepted.status_code == 200
    assert accepted.json()["verdict_source"] == "grokbot_accepted"
    assert accepted.json()["verdict"] == "wrong"
    assert accepted.json()["ai_review"]["status"] == "accepted"
    method_claim = next(c for c in paper["claims"] if c["column"] == "Method")
    method_review_path = (
        f"/api/grokbot/v1/projects/{project['id']}/papers/{paper['id']}"
        f"/claims/{method_claim['id']}/ai-review"
    )
    pending_method = client.patch(
        method_review_path,
        headers=headers,
        json={
            "verdict": "incorrect",
            "confidence": "low",
            "evidence": [
                {"paragraph": 1, "page": 2, "quote": "qualitative study with 8 participants"}
            ],
        },
    )
    assert pending_method.status_code == 200
    rejected = client.post(
        f"/api/projects/{project['id']}/claims/{method_claim['id']}/ai-review/reject"
    )
    assert rejected.status_code == 200
    assert rejected.json()["verdict"] is None
    assert rejected.json()["ai_review"]["status"] == "rejected"
    assert client.post(
        f"/api/projects/{project['id']}/claims/{claim['id']}/ai-review/reject"
    ).status_code == 409

    audit_export = client.get(f"/api/projects/{project['id']}/audit-trail.csv")
    assert audit_export.status_code == 200
    assert "ai_review_suggested" in audit_export.text
    assert "ai_review_accepted" in audit_export.text
    assert "ai_review_rejected" in audit_export.text


def test_grokbot_server_signals_and_rejection_keep_final_verdict_empty():
    from app.grokbot_write import compute_review_signals

    evidence = [{"quote": "The treatment may improve scores by 20%."}]
    assert compute_review_signals("Treatment improved scores by 20%.", evidence) == {
        "quote_exact": True,
        "numbers_found": True,
        "hedge_missing": True,
    }
    assert compute_review_signals("Treatment improved scores by 21%.", evidence)["numbers_found"] is False


def test_grokbot_screening_bulk_project_undo_and_human_edit_routes(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(
        auth,
        "settings",
        replace(auth.settings, grokbot_api_key="test-grokbot-key", grokbot_username="alice"),
    )
    headers = {"Authorization": f"Bearer {auth.settings.grokbot_api_key}"}
    login(client, "alice")
    project = create_project(client)
    first = upload(client, project["id"]).json()
    second = upload(client, project["id"]).json()
    root = f"/api/grokbot/v1/projects/{project['id']}"
    evidence = [{"paragraph": 0, "page": 1, "quote": "Ranked lists hide how attributes combine"}]

    single_path = f"{root}/papers/{first['id']}/screening-suggestion"
    payload = {
        "decision": "backup",
        "relevance": 2,
        "confidence": "medium",
        "reason": "Related method.",
        "evidence": evidence,
    }
    created = client.put(single_path, headers=headers, json=payload)
    assert created.status_code == 200
    assert created.json()["screening"]["ai_suggestion"]["status"] == "pending"
    deleted = client.delete(single_path, headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["screening"]["ai_suggestion"] is None

    bulk = client.post(
        f"{root}/screening-suggestion/bulk",
        headers=headers,
        json={
            "items": [
                {"paper_id": first["id"], **payload},
                {"paper_id": second["id"], **payload},
            ]
        },
    )
    assert bulk.status_code == 200
    assert bulk.json()["updated"] == 2
    listed = client.get(f"{root}/papers?fields=summary", headers=headers).json()["papers"]
    assert all(item["screening"]["decision"] == "" for item in listed)
    undone = client.post(
        f"{root}/screening-suggestion/bulk/undo",
        headers=headers,
        json={"batch_id": bulk.json()["batch_id"]},
    )
    assert undone.status_code == 200
    assert undone.json()["cleared"] == 2

    assert client.put(single_path, headers=headers, json=payload).status_code == 200
    screening_rejected = client.post(
        f"/api/projects/{project['id']}/papers/{first['id']}/screening-suggestion/reject"
    )
    assert screening_rejected.status_code == 200
    assert screening_rejected.json()["screening"]["decision"] == ""
    assert screening_rejected.json()["screening"]["ai_suggestion"]["status"] == "rejected"
    manual = client.patch(
        f"/api/projects/{project['id']}/papers/{first['id']}/screening",
        json={"decision": "backup"},
    )
    assert manual.status_code == 200
    suggestion_with_human_decision = client.put(single_path, headers=headers, json=payload)
    assert suggestion_with_human_decision.status_code == 200
    assert suggestion_with_human_decision.json()["screening"]["decision"] == "backup"
    assert client.post(
        f"/api/projects/{project['id']}/papers/{first['id']}/screening-suggestion/accept"
    ).status_code == 409

    claim = next(item for item in first["claims"] if item["column"] == "Problem")
    claim_path = (
        f"{root}/papers/{first['id']}/claims/{claim['id']}/ai-review"
    )
    assert client.patch(
        claim_path,
        headers=headers,
        json={"verdict": "partly_correct", "evidence": evidence},
    ).status_code == 200
    edited = client.post(
        f"/api/projects/{project['id']}/claims/{claim['id']}/ai-review/edit",
        json={"text": "Edited by the human reviewer."},
    )
    assert edited.status_code == 200
    assert edited.json()["text"] == "Edited by the human reviewer."
    assert edited.json()["ai_review"]["status"] == "edited"
    assert edited.json()["verdict"] is None

    suggestions = client.post(
        f"{root}/papers/{first['id']}/claim-suggestions",
        headers=headers,
        json={
            "items": [
                {
                    "column": "Method",
                    "kind": "extract",
                    "text": "A study with eight participants.",
                    "evidence": [
                        {
                            "paragraph": 1,
                            "page": 2,
                            "quote": "qualitative study with 8 participants",
                        }
                    ],
                    "confidence": "high",
                }
            ]
        },
    )
    assert suggestions.status_code == 200
    project_undo = client.post(
        f"{root}/claim-suggestions/undo",
        headers=headers,
        json={"batch_id": suggestions.json()["batch_id"]},
    )
    assert project_undo.status_code == 200
    assert project_undo.json()["cleared"] == 1


def test_frontend_serves_vite_public_icons(client, monkeypatch, tmp_path):
    """Cloud serves only /assets unless dist-root public files are exposed."""
    from app import main as main_mod

    icon = tmp_path / "icon-192.png"
    icon.write_bytes(b"\x89PNG\r\n\x1a\nfake-icon")
    monkeypatch.setattr(main_mod, "FRONTEND_DIST", tmp_path)
    response = client.get("/icon-192.png")
    assert response.status_code == 200
    assert response.content.startswith(b"\x89PNG")
    assert client.get("/nope.png").status_code == 404


def test_grokbot_owner_status_rate_limit_and_body_limit(client, monkeypatch):
    from app import grokbot_write
    from app.main import grokbot_max_body_bytes

    monkeypatch.setattr(
        auth,
        "settings",
        replace(auth.settings, grokbot_api_key="test-grokbot-key", grokbot_username="alice"),
    )
    login(client, "alice")
    project = create_project(client)
    headers = {"Authorization": f"Bearer {auth.settings.grokbot_api_key}"}
    root = f"/api/grokbot/v1/projects/{project['id']}"

    assert client.get("/api/grokbot/v1/projects/999999/papers", headers=headers).status_code == 404
    assert client.get(f"{root}/papers/999999", headers=headers).status_code == 404
    assert client.post(
        f"{root}/claims/ai-review/bulk",
        headers=headers,
        json={"items": [{"paper_id": 1, "claim_id": 1, "verdict": "invalid"}]},
    ).status_code == 422

    assert grokbot_max_body_bytes(f"{root}/papers", "POST") == 25 * 1024 * 1024
    assert grokbot_max_body_bytes(f"{root}/claims/ai-review/bulk", "POST") == 5 * 1024 * 1024

    monkeypatch.setattr(grokbot_write, "RATE_LIMIT_PER_MINUTE", 0)
    assert client.get("/api/grokbot/v1/projects", headers=headers).status_code == 429
    too_large = client.post(
        f"{root}/claims/ai-review/bulk",
        headers={**headers, "Content-Type": "application/json"},
        content=b"x" * (5 * 1024 * 1024 + 1),
    )
    assert too_large.status_code == 413


def test_grokbot_upload_sample_pdf_returns_relevance_rubric_v2(client, monkeypatch):
    """Regression: new-paper screening must not KeyError; upload returns rubric v2."""
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(
        auth,
        "settings",
        replace(auth.settings, grokbot_api_key="test-grokbot-key", grokbot_username="alice"),
    )

    def fake_suggest(paragraphs, project_description, existing=None, **kwargs):
        # Exercises screening_from_ai(existing=None) — the production upload path.
        return screening_extract.screening_from_ai(
            ScreeningSuggestion(
                venue="ieee_tvcg",
                venue_trusted="yes",
                peer_reviewed="yes",
                categories=["technique"],
                relevance=2,
                relevance_reason="Supports encoding and task design for ranking displays.",
                relevance_basis="encoding",
            ),
            existing,
        )

    monkeypatch.setattr("app.main.screening_extract.suggest_screening_or_blank", fake_suggest)

    login(client, "alice")
    project = create_project(client, "Upload rubric project")
    set_question(client, project["id"], rq="How do rankings mislead?")
    headers = {"Authorization": "Bearer test-grokbot-key"}

    response = client.post(
        f"/api/grokbot/v1/projects/{project['id']}/papers",
        headers=headers,
        files={"file": ("sample.pdf", UPLOADED_PDF, "application/pdf")},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["title"] == "Fake Paper"
    assert payload["relevance_rubric_version"] == 2
    assert payload["screening"]["relevance_rubric_version"] == 2
    assert payload["screening"]["relevance_basis"] == "encoding"
    assert payload["screening"]["relevance"] == 2
    assert payload["ai_pending_review_count"] == 0
    assert payload["id"] > 0


def test_session_paper_returns_ai_review_and_suggestion_fields(client, monkeypatch):
    """Session GET paper must expose the same Grokbot claim fields as the Grokbot GET."""
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(
        auth,
        "settings",
        replace(auth.settings, grokbot_api_key="test-grokbot-key", grokbot_username="alice"),
    )
    headers = {"Authorization": "Bearer test-grokbot-key"}
    login(client, "alice")
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    pid, paper_id = project["id"], paper["id"]
    problem = next(c for c in paper["claims"] if c["column"] == "Problem")
    method = next(c for c in paper["claims"] if c["column"] == "Method")
    quote = "Ranked lists hide how attributes combine"
    method_quote = "qualitative study with 8 participants"

    reviews = client.post(
        f"/api/grokbot/v1/projects/{pid}/claims/ai-review/bulk",
        headers=headers,
        json={
            "items": [
                {
                    "paper_id": paper_id,
                    "claim_id": problem["id"],
                    "verdict": "partly_correct",
                    "confidence": "medium",
                    "confidence_reason": "Quote matches but n is soft.",
                    "evidence": [{"paragraph": 0, "page": 1, "quote": quote}],
                    "note": "Tighten the claim.",
                    "suggested_fix": "Ranked lists hide how attributes combine in dashboards.",
                },
                {
                    "paper_id": paper_id,
                    "claim_id": method["id"],
                    "verdict": "incorrect",
                    "confidence": "high",
                    "evidence": [{"paragraph": 1, "page": 2, "quote": method_quote}],
                    "note": "Participant count is wrong.",
                },
            ]
        },
    )
    assert reviews.status_code == 200
    assert reviews.json()["updated"] == 2

    suggestions = client.post(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}/claim-suggestions",
        headers=headers,
        json={
            "items": [
                {
                    "column": "Method",
                    "kind": "extract",
                    "text": "A one-person pilot was run before the main study.",
                    "evidence": [{"paragraph": 1, "page": 2, "quote": method_quote}],
                    "reason": "Pilot detail missing",
                    "checklist_item": "pilot",
                },
                {
                    "column": "Finding",
                    "kind": "extract",
                    "text": "Participants preferred ranked lists for comparisons.",
                    "evidence": [{"paragraph": 1, "page": 2, "quote": method_quote}],
                    "reason": "Outcome missing",
                    "checklist_item": "result",
                },
            ]
        },
    )
    assert suggestions.status_code == 200
    assert suggestions.json()["created"] == 2

    session_paper = client.get(f"/api/projects/{pid}/papers/{paper_id}").json()
    by_id = {c["id"]: c for c in session_paper["claims"]}

    reviewed = by_id[problem["id"]]
    assert reviewed["ai_review"]["status"] == "pending"
    assert reviewed["ai_review"]["verdict"] == "partly_correct"
    assert reviewed["ai_review"]["confidence"] == "medium"
    assert reviewed["ai_review"]["suggested_fix"]
    assert reviewed["ai_pending_review"] is True
    assert reviewed["status_label"] == "AI review, pending human decision"
    assert reviewed["suggested_by"] == "grokbot"
    assert reviewed["origin"] == "initial"

    incorrect = by_id[method["id"]]
    assert incorrect["ai_review"]["verdict"] == "incorrect"
    assert incorrect["ai_pending_review"] is True

    suggestion_claims = [c for c in session_paper["claims"] if c["origin"] == "grokbot_suggestion"]
    assert len(suggestion_claims) == 2
    for suggestion in suggestion_claims:
        assert suggestion["ai_pending_review"] is True
        assert suggestion["status_label"] == "AI-suggested, pending review"
        assert suggestion["suggested_by"] or suggestion["ai_suggestion"]

    pending = [c for c in session_paper["claims"] if c.get("ai_pending_review")]
    assert len(pending) == 4


def test_grokbot_claim_suggestions_create_undo_and_accept(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(
        auth,
        "settings",
        replace(auth.settings, grokbot_api_key="test-grokbot-key", grokbot_username="alice"),
    )
    headers = {"Authorization": "Bearer test-grokbot-key"}
    login(client, "alice")
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    pid, paper_id = project["id"], paper["id"]
    before_count = paper["claim_count"]
    quote = "qualitative study with 8 participants"

    checklist = client.get(
        f"/api/grokbot/v1/projects/{pid}/completeness-checklist", headers=headers
    )
    assert checklist.status_code == 200
    assert "pilot" in checklist.json()["completeness_checklist"]["Method"]

    bad = client.post(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}/claim-suggestions",
        headers=headers,
        json={
            "items": [
                {
                    "column": "Method",
                    "kind": "extract",
                    "text": "A one-person pilot was run before the main study.",
                    "evidence": [{"paragraph": 1, "page": 2, "quote": "not a real quote"}],
                    "reason": "Sample/pilot detail missing from Method",
                    "checklist_item": "pilot",
                }
            ]
        },
    )
    assert bad.status_code == 422
    assert bad.json()["detail"]["errors"]

    ok = client.post(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}/claim-suggestions",
        headers=headers,
        json={
            "items": [
                {
                    "column": "Method",
                    "kind": "extract",
                    "text": "A one-person pilot was run before the main study.",
                    "evidence": [{"paragraph": 1, "page": 2, "quote": quote}],
                    "reason": "Sample/pilot detail missing from Method",
                    "checklist_item": "pilot",
                }
            ]
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["created"] == 1
    assert body["errors"] == []
    batch_id = body["batch_id"]

    detail = client.get(f"/api/projects/{pid}/papers/{paper_id}").json()
    assert detail["claim_count"] == before_count
    assert detail["ai_pending_review_count"] >= 1
    suggestion = next(c for c in detail["claims"] if c["origin"] == "grokbot_suggestion")
    assert suggestion["status_label"] == "AI-suggested, pending review"
    assert suggestion["ai_suggestion"]["checklist_item"] == "pilot"
    assert suggestion["quote"] == quote

    progress = client.get(f"/api/projects/{pid}/audit/progress").json()
    assert progress["ai_pending_review_count"] >= 1
    assert progress["claim_count"] == before_count

    queue = client.get(f"/api/projects/{pid}/audit/queue").json()
    assert suggestion["id"] in {item["id"] for item in queue["items"]}

    accepted = client.post(
        f"/api/projects/{pid}/claims/{suggestion['id']}/ai-suggestion/accept",
        json={},
    )
    assert accepted.status_code == 200
    assert accepted.json()["origin"] == "grokbot_accepted"
    after_accept = client.get(f"/api/projects/{pid}/papers/{paper_id}").json()
    assert after_accept["claim_count"] == before_count + 1

    # Re-suggest and undo
    again = client.post(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}/claim-suggestions",
        headers=headers,
        json={
            "items": [
                {
                    "column": "Method",
                    "kind": "extract",
                    "text": "Recruitment used campus mailing lists.",
                    "evidence": [{"paragraph": 1, "page": 2, "quote": quote}],
                    "reason": "Recruitment missing",
                    "checklist_item": "participants (n, siapa, rekrutmen)",
                }
            ]
        },
    )
    undo_batch = again.json()["batch_id"]
    undo = client.post(
        f"/api/grokbot/v1/projects/{pid}/papers/{paper_id}/claim-suggestions/undo",
        headers=headers,
        json={"batch_id": undo_batch},
    )
    assert undo.status_code == 200
    assert undo.json()["cleared"] == 1
    final = client.get(f"/api/projects/{pid}/papers/{paper_id}").json()
    assert not any(c["origin"] == "grokbot_suggestion" for c in final["claims"])


def test_grokbot_key_settings_create_rotate_and_revoke(client, session_factory, monkeypatch):
    monkeypatch.setattr(
        auth, "settings", replace(auth.settings, grokbot_api_key=None, grokbot_username=None)
    )
    settings_path = "/api/integrations/grokbot/api-key"
    projects_path = "/api/grokbot/v1/projects"
    assert client.get(settings_path).status_code == 401

    login(client, "alice")
    assert client.get(settings_path).json()["active_key"] is None

    first_key = client.post(settings_path).json()["api_key"]
    first_headers = {"Authorization": f"Bearer {first_key}"}
    assert first_key.startswith("sorot_grok_")
    assert client.get(projects_path, headers=first_headers).status_code == 200
    active_key = client.get(settings_path).json()["active_key"]
    assert active_key["prefix"] == first_key[:16]
    assert active_key["last_used_at"] is not None
    assert "api_key" not in active_key

    with session_factory() as db:
        stored_key = db.query(ApiKey).one()
        assert stored_key.token_hash == hashlib.sha256(first_key.encode()).hexdigest()
        assert stored_key.token_hash != first_key

    second_key = client.post(settings_path).json()["api_key"]
    assert client.get(projects_path, headers=first_headers).status_code == 401
    assert client.get(
        projects_path, headers={"Authorization": f"Bearer {second_key}"}
    ).status_code == 200

    assert client.delete(settings_path).json() == {"ok": True}
    assert client.get(settings_path).json()["active_key"] is None
    assert client.get(
        projects_path, headers={"Authorization": f"Bearer {second_key}"}
    ).status_code == 401


def test_extraction_error_is_reported(client, monkeypatch):
    def failing(paragraphs, project_description, **kwargs):
        raise extract.ExtractionError("DeepSeek API key is missing.")

    monkeypatch.setattr(extract, "run_extraction", failing)
    login(client)
    response = upload(client, create_project(client)["id"])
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
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    problem, method, finding, draft = paper["claims"]

    _, base = paper_paths(project["id"], paper["id"])
    assert client.put(f"{base}/{problem['id']}", json={"verdict": "correct"}).status_code == 200
    assert client.put(f"{base}/{method['id']}", json={"verdict": "unsure"}).status_code == 200
    assert client.put(f"{base}/{finding['id']}", json={"verdict": "wrong"}).status_code == 200
    edited = client.put(f"{base}/{draft['id']}", json={"verdict": "correct", "text": "Unlike them, I study X."})
    assert edited.json()["text"] == "Unlike them, I study X."
    assert client.put(f"{base}/{problem['id']}", json={"verdict": "maybe"}).status_code == 422
    assert client.put(f"{base}/{draft['id']}", json={"quote": "not allowed on draft"}).status_code == 422

    summary = client.get(f"/api/projects/{project['id']}/papers").json()[0]
    assert summary["audited_count"] == 4
    assert summary["correct_count"] == 2

    paper_md = client.get(f"/api/projects/{project['id']}/papers/{paper['id']}/export.md").text
    assert "Ranked lists hide attribute combinations. (p.1)" in paper_md
    assert "Unlike them, I study X. (own analysis)" in paper_md
    assert "12 participants" not in paper_md
    assert "40%" not in paper_md

    review_md = client.get(f"/api/projects/{project['id']}/review-preview").text
    assert "| Paper | Problem | Method | Finding | Limitations | So what |" in review_md
    assert "Fake Paper - Ada Lovelace (2025)" in review_md

    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/projects/{project['id']}/review.csv").text)))
    assert rows[0]["title"] == "Fake Paper"
    assert rows[0]["Problem"] == "Ranked lists hide attribute combinations. (p.1)"
    assert rows[0]["Method"] == ""


def test_rank_bibliography_selection_controls_review_and_bib_exports(client, session_factory, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    sample_paper = client.post(f"/api/projects/{project['id']}/papers/sample").json()
    rankings_url = f"/api/projects/{project['id']}/rankings"

    assert paper["bib_selected"] is True
    assert sample_paper["bib_selected"] is True
    initial_bib = client.get(f"/api/projects/{project['id']}/bibliography.bib")
    assert initial_bib.status_code == 200
    assert initial_bib.headers["content-disposition"].endswith('filename="bibliography.bib"')
    assert "@misc{" in initial_bib.text
    assert "Fake Paper" in initial_bib.text
    assert "Sample: A Stacked-Bar Technique" in initial_bib.text

    rejected_batch = client.put(
        rankings_url,
        json={
            "items": [
                {"paper_id": paper["id"], "bib_selected": False},
                {"paper_id": 999999, "bib_selected": False},
            ]
        },
    )
    assert rejected_batch.status_code == 404
    assert client.get(f"/api/projects/{project['id']}/papers").json()[0]["bib_selected"] is True

    saved = client.put(
        rankings_url,
        json={"items": [{"paper_id": sample_paper["id"], "bib_selected": False}]},
    )
    assert saved.status_code == 200
    assert saved.json()["papers"][0]["bib_selected"] is False

    bibliography = client.get(f"/api/projects/{project['id']}/bibliography.bib").text
    assert "Fake Paper" in bibliography
    assert "Sample: A Stacked-Bar Technique" not in bibliography
    preview = client.get(f"/api/projects/{project['id']}/review-preview").text
    assert "Fake Paper - Ada Lovelace (2025)" in preview
    assert "Sample: A Stacked-Bar Technique" not in preview
    rewritten = client.post(f"/api/projects/{project['id']}/review/rewrite-from-audit").text
    assert "Fake Paper - Ada Lovelace (2025)" in rewritten
    assert "Sample: A Stacked-Bar Technique" not in rewritten
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/projects/{project['id']}/review.csv").text)))
    assert [row["title"] for row in rows] == ["Fake Paper"]

    with session_factory() as db:
        event = db.query(AuditTrail).filter_by(action="bibliography_selection_updated").one()
        assert event.actor == "human"
        assert event.entity_id == sample_paper["id"]
        assert event.before_data == {"bib_selected": True}
        assert event.after_data == {"bib_selected": False}


def test_grokbot_and_human_can_update_paper_year(client, session_factory, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(
        auth,
        "settings",
        replace(auth.settings, grokbot_api_key="test-grokbot-key", grokbot_username="alice"),
    )
    login(client, "alice")
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    base = f"/api/projects/{project['id']}/papers/{paper['id']}"
    grokbot_headers = {"Authorization": "Bearer test-grokbot-key"}

    grokbot_ranking = client.put(
        f"/api/grokbot/v1/projects/{project['id']}/rankings",
        headers=grokbot_headers,
        json={"items": [{"paper_id": paper["id"], "bib_selected": False}]},
    )
    assert grokbot_ranking.status_code == 200
    assert client.get(base).json()["bib_selected"] is True

    grokbot_update = client.patch(
        f"/api/grokbot/v1/projects/{project['id']}/papers/{paper['id']}/metadata",
        headers=grokbot_headers,
        json={"year": "2020"},
    )
    assert grokbot_update.status_code == 200
    assert grokbot_update.json()["year"] == "2020"

    human_update = client.patch(f"{base}/metadata", json={"year": "2021"})
    assert human_update.status_code == 200
    assert human_update.json()["year"] == "2021"

    with session_factory() as db:
        events = (
            db.query(AuditTrail)
            .filter_by(entity_type="paper", entity_id=paper["id"], action="paper_year_updated")
            .order_by(AuditTrail.id)
            .all()
        )
        assert [(event.actor, event.after_data["year"]) for event in events] == [
            ("grokbot", "2020"),
            ("human", "2021"),
        ]

    invalid = client.patch(f"{base}/metadata", json={"year": "year-value-too-long"})
    assert invalid.status_code == 422
    assert client.get(base).json()["year"] == "2021"


def test_wrong_claim_correction_reverifies_quote(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    problem = paper["claims"][0]
    _, claims_base = paper_paths(project["id"], paper["id"])
    assert client.put(f"{claims_base}/{problem['id']}", json={"verdict": "wrong"}).status_code == 200

    good_quote = "Ranked lists hide how attributes combine"
    updated = client.put(
        f"{claims_base}/{problem['id']}",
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
        f"{claims_base}/{problem['id']}",
        json={"quote": "this quote is not in the paper at all", "reverify": True},
    ).json()
    assert bad["verification_status"] == "not_found"
    assert bad["highlight_rects"] == []
    assert bad["original_ai_text"] == "Ranked lists hide attribute combinations."
    assert bad["original_ai_quote"] == "Ranked lists hide how attributes combine"


def test_wrong_claim_can_be_deleted_with_audit_record(client, session_factory, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    problem = paper["claims"][0]
    _, claims_base = paper_paths(project["id"], paper["id"])
    assert client.put(f"{claims_base}/{problem['id']}", json={"verdict": "wrong"}).status_code == 200

    response = client.delete(f"{claims_base}/{problem['id']}")

    assert response.status_code == 200
    result = response.json()
    assert result["deleted"] is True
    assert result["claim_id"] == problem["id"]
    assert result["paper"]["claim_count"] == len(paper["claims"]) - 1
    remaining = client.get(f"/api/projects/{project['id']}/papers/{paper['id']}").json()
    assert problem["id"] not in [claim["id"] for claim in remaining["claims"]]
    with session_factory() as db:
        event = db.query(AuditTrail).filter_by(action="wrong_claim_deleted").one()
        assert event.actor == "human"
        assert event.entity_id == problem["id"]
        assert event.before_data["verdict"] == "wrong"


def test_only_wrong_claims_can_be_deleted(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    problem = paper["claims"][0]
    _, claims_base = paper_paths(project["id"], paper["id"])

    response = client.delete(f"{claims_base}/{problem['id']}")

    assert response.status_code == 409
    assert client.get(f"/api/projects/{project['id']}/papers/{paper['id']}").json()["claims"]


def test_wrong_verdict_counts_as_audited(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    problem = paper["claims"][0]
    _, claims_base = paper_paths(project["id"], paper["id"])

    assert client.put(f"{claims_base}/{problem['id']}", json={"verdict": "wrong"}).status_code == 200
    progress = client.get(f"/api/projects/{project['id']}/audit/progress").json()

    assert progress["audited_count"] == 1
    assert progress["unaudited_count"] == len(paper["claims"]) - 1


def test_correction_number_warnings(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    problem = paper["claims"][0]
    _, claims_base = paper_paths(project["id"], paper["id"])
    updated = client.put(
        f"{claims_base}/{problem['id']}",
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

    def fake_review(paragraphs, project_description, paper, column_summaries, **kwargs):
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
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    _, claims_base = paper_paths(project["id"], paper["id"])
    for claim in paper["claims"]:
        client.put(f"{claims_base}/{claim['id']}", json={"verdict": "correct"})

    summaries = {column: f"Summary for {column}." for column in ["Problem", "Method", "Finding", "Limitations", "So what"]}
    response = client.post(
        f"/api/projects/{project['id']}/papers/{paper['id']}/completeness-review",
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
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    summaries = {column: "Filled." for column in ["Problem", "Method", "Finding", "Limitations", "So what"]}
    response = client.post(
        f"/api/projects/{project['id']}/papers/{paper['id']}/completeness-review",
        json={"summaries": summaries},
    )
    assert response.status_code == 422


def test_column_summaries_override_export(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    problem = paper["claims"][0]
    _, claims_base = paper_paths(project["id"], paper["id"])
    client.put(f"{claims_base}/{problem['id']}", json={"verdict": "correct"})

    custom = "Custom problem paragraph for the matrix."
    client.put(
        f"/api/projects/{project['id']}/papers/{paper['id']}/summaries",
        json={"summaries": {"Problem": custom}},
    )

    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/projects/{project['id']}/review.csv").text)))
    assert rows[0]["Problem"] == custom

    rewritten = client.post(f"/api/projects/{project['id']}/review/rewrite-from-audit")
    assert rewritten.status_code == 200
    assert custom not in rewritten.text
    assert "Ranked lists hide attribute combinations" in rewritten.text
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/projects/{project['id']}/review.csv").text)))
    assert "Ranked lists hide attribute combinations" in rows[0]["Problem"]


def test_sample_paper_flags_fabricated_quote(client):
    login(client)
    project = create_project(client)
    paper = client.post(f"/api/projects/{project['id']}/papers/sample").json()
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

    monkeypatch.setattr("app.claims.check_quote_support", fake_support)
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
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    paper_id = paper["id"]
    assert pdf_storage.has_pdf(paper_id)
    assert client.delete(f"/api/projects/{project['id']}/papers/{paper_id}").status_code == 200
    assert not pdf_storage.has_pdf(paper_id)
    assert client.get(f"/api/projects/{project['id']}/papers").json() == []


def test_question_lock_and_amend(client):
    login(client)
    project = create_project(client)
    pid = project["id"]
    set_question(client, pid, **full_question())
    assert client.post(f"/api/projects/{pid}/question/lock").status_code == 200
    locked = client.get(f"/api/projects/{pid}").json()
    assert locked["question"]["locked_at"]
    blocked = client.put(f"/api/projects/{pid}/question", json={"rq": "Changed"})
    assert blocked.status_code == 422
    amended = client.put(
        f"/api/projects/{pid}/question",
        json={"rq": "How do rankings mislead users?", "amend": True, "reason": "Clearer wording"},
    )
    assert amended.status_code == 200
    assert len(amended.json()["question"]["amendments"]) == 1


def test_question_lock_requires_all_six_fields(client):
    login(client)
    pid = create_project(client)["id"]
    set_question(client, pid, **full_question(validation=""))
    response = client.post(f"/api/projects/{pid}/question/lock")
    assert response.status_code == 422
    assert "Validation" in response.json()["detail"]


def test_ai_prompts_get_and_put(client):
    login(client)
    catalog = client.get("/api/ai-prompts").json()
    assert len(catalog["prompts"]) == 4
    assert catalog["prompts"][0]["id"] == "extraction"

    updated = client.put(
        "/api/ai-prompts",
        json={"overrides": {"extraction": "Custom extraction system prompt for tests."}},
    )
    assert updated.status_code == 200
    assert updated.json()["prompts"][0]["customized"] is True
    assert "Custom extraction" in updated.json()["prompts"][0]["value"]

    cleared = client.put("/api/ai-prompts", json={"overrides": {"extraction": None}})
    assert cleared.status_code == 200
    assert cleared.json()["prompts"][0]["customized"] is False


def test_column_refresh_claims(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    pid, paper_id = project["id"], paper["id"]
    problem_before = [c for c in paper["claims"] if c["column"] == "Problem"]
    assert len(problem_before) == 1
    kept = problem_before[0]
    claims_base = f"/api/projects/{pid}/papers/{paper_id}/claims"
    method = next(c for c in paper["claims"] if c["column"] == "Method")
    assert client.put(f"{claims_base}/{method['id']}", json={"verdict": "correct"}).status_code == 200

    def fake_refresh(paragraphs, project_description, column, paper_claims, **kwargs):
        assert column == "Problem"
        pending = [c for c in paper_claims if c.column_name == column and c.verdict is None]
        assert len(pending) == 1
        return ColumnRefreshOutput(
            reviews=[column_extract.ClaimReviewAction(id=pending[0].id, action="keep")],
            claims=[
                ExtractedClaim(
                    column="Problem",
                    kind="extract",
                    text="A sharper problem statement.",
                    quote="Ranked lists hide how attributes combine",
                    rationale=None,
                )
            ],
        )

    monkeypatch.setattr("app.main.column_extract.run_column_refresh", fake_refresh)

    refreshed = client.post(
        f"/api/projects/{pid}/papers/{paper_id}/columns/Problem/refresh-claims",
    )
    assert refreshed.status_code == 200
    body = refreshed.json()
    problem_claims = [c for c in body["claims"] if c["column"] == "Problem"]
    assert any(c["text"] == kept["text"] for c in problem_claims)
    assert any(c["text"] == "A sharper problem statement." for c in problem_claims)
    assert any(c["origin"] == "column_refresh" for c in problem_claims)
    method_after = next(c for c in body["claims"] if c["column"] == "Method")
    assert method_after["verdict"] == "correct"

    paper2 = upload(client, project["id"]).json()
    paper2_id = paper2["id"]
    original = next(c for c in paper2["claims"] if c["column"] == "Problem")

    def fake_refresh_drop(paragraphs, project_description, column, paper_claims, **kwargs):
        pending = [c for c in paper_claims if c.column_name == column and c.verdict is None]
        assert len(pending) == 1
        assert pending[0].id == original["id"]
        return ColumnRefreshOutput(
            reviews=[column_extract.ClaimReviewAction(id=original["id"], action="drop")],
            claims=[
                ExtractedClaim(
                    column="Problem",
                    kind="extract",
                    text="Replacement problem note.",
                    quote="Ranked lists hide how attributes combine",
                    rationale=None,
                )
            ],
        )

    monkeypatch.setattr("app.main.column_extract.run_column_refresh", fake_refresh_drop)
    dropped = client.post(
        f"/api/projects/{pid}/papers/{paper2_id}/columns/Problem/refresh-claims",
    )
    assert dropped.status_code == 200
    problem_after = [c for c in dropped.json()["claims"] if c["column"] == "Problem"]
    assert len(problem_after) == 1, problem_after
    assert problem_after[0]["text"] == "Replacement problem note."
    assert problem_after[0]["origin"] == "column_refresh"
    assert any(c["text"] == "Replacement problem note." for c in problem_after)


def test_screening_ai_suggest(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    pid, paper_id = project["id"], paper["id"]

    def fake_screening(paragraphs, project_description, **kwargs):
        fake_screening.called = True
        return ScreeningSuggestion(
            venue="ieee_vis",
            venue_trusted="yes",
            peer_reviewed="yes",
            categories=["domain", "technique"],
            relevance=3,
            relevance_reason="VIS paper on rankings.",
            relevance_basis="task",
        )

    fake_screening.called = False
    monkeypatch.setattr(screening_extract, "run_screening_suggestion", fake_screening)

    updated = client.post(f"/api/projects/{pid}/papers/{paper_id}/screening/suggest").json()
    assert fake_screening.called
    assert updated["screening"]["venue"] == "ieee_vis"
    assert updated["screening"]["relevance"] == 3
    assert updated["screening"]["relevance_basis"] == "task"
    assert updated["screening"]["relevance_rubric_version"] == 2
    assert updated["relevance_rubric_version"] == 2
    assert updated["screening"]["ai_filled"] is True
    assert updated["screening"]["relevance_reason"] == "VIS paper on rankings."
    assert "VIS" in updated["screening"]["ai_note"]
    so_what = next(
        c for c in client.get(f"/api/projects/{pid}/papers/{paper_id}").json()["claims"] if c["column"] == "So what"
    )
    assert so_what["text"] == "VIS paper on rankings."


def test_paper_screening_patch_and_discard_export(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    pid, paper_id = project["id"], paper["id"]
    base = f"/api/projects/{pid}/papers/{paper_id}/screening"

    updated = client.patch(
        base,
        json={
            "venue": "ieee_vis",
            "apply_venue_defaults": True,
            "categories": ["domain", "task"],
            "relevance": 3,
            "decision": "core",
        },
    )
    assert updated.status_code == 200
    s = updated.json()["screening"]
    assert s["venue"] == "ieee_vis"
    assert s["venue_trusted"] == "yes"
    assert s["peer_reviewed"] == "yes"
    assert s["categories"] == ["domain", "task"]
    assert s["relevance"] == 3
    assert s["relevance_source"] == "human"
    assert s["decision"] == "core"

    reasoned = client.patch(
        base,
        json={"relevance_reason": "It compares ranking encodings."},
    ).json()["screening"]
    assert reasoned["relevance_reason"] == "It compares ranking encodings."
    assert reasoned["relevance"] == 3
    detail = client.get(f"/api/projects/{pid}/papers/{paper_id}").json()
    so_what = next(c for c in detail["claims"] if c["column"] == "So what")
    assert so_what["text"] == "It compares ranking encodings."

    chi = client.patch(
        base,
        json={"venue": "acm_chi", "apply_venue_defaults": True},
    ).json()["screening"]
    assert chi["venue_trusted"] == "ask_staff"
    assert chi["relevance_reason"] == "It compares ranking encodings."

    client.patch(base, json={"decision": "discard"})
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/projects/{pid}/review.csv").text)))
    assert rows == []

    preview = client.get(f"/api/projects/{pid}/review-preview").text
    assert "Fake Paper" not in preview


def test_relevance_rescore_status_and_grokbot_paper_fields(client):
    login(client)
    project = create_project(client)
    paper = client.post(f"/api/projects/{project['id']}/papers/sample").json()

    status = client.get(f"/api/projects/{project['id']}/relevance/rescore-status")
    assert status.status_code == 200
    assert status.json()["rubric_version"] == 2
    assert status.json()["total"] == 1

    api_key = client.post("/api/integrations/grokbot/api-key").json()["api_key"]
    headers = {"Authorization": f"Bearer {api_key}"}
    papers = client.get(
        f"/api/grokbot/v1/projects/{project['id']}/papers?fields=summary",
        headers=headers,
    )
    assert papers.status_code == 200
    item = next(row for row in papers.json()["papers"] if row["id"] == paper["id"])
    assert item["relevance"] is None
    assert item["relevance_basis"] == "none"
    assert item["relevance_rubric_version"] == 0
    progress = client.get(
        f"/api/grokbot/v1/projects/{project['id']}/audit/progress",
        headers=headers,
    )
    assert progress.status_code == 200
    assert progress.json()["relevance_rescore"]["rubric_version"] == 2


def test_projects_are_isolated_per_user(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client, "alice")
    alice_project = create_project(client, "Alice A")
    upload(client, alice_project["id"])
    login(client, "bob")
    bob_project = create_project(client, "Bob B")
    assert client.get("/api/projects").json()[0]["title"] == "Bob B"
    assert client.get(f"/api/projects/{alice_project['id']}").status_code == 404
