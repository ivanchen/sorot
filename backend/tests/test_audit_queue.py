import csv
import io

from paper_audit import extract
from paper_audit.audit_queue import claim_risk, is_low_risk_for_bulk
from paper_audit.models import Claim
from tests.conftest import login
from tests.test_api import create_project, fake_run_extraction, upload


def _upload_two_papers(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)

    def supported(pairs):
        return ["supported"] * len(pairs)

    monkeypatch.setattr("paper_audit.claims.check_quote_support", supported)
    login(client)
    project = create_project(client)
    first = upload(client, project["id"]).json()
    second = upload(client, project["id"]).json()
    return project, first, second


def test_claim_risk_orders_not_found_highest():
    not_found = Claim(
        position=0,
        column_name="Finding",
        kind="extract",
        text="40% faster",
        verification_status="not_found",
        quote_support="unsupported",
        number_warnings=["40%"],
    )
    clean = Claim(
        position=1,
        column_name="Problem",
        kind="extract",
        text="Gap",
        verification_status="verified",
        quote_support="supported",
        number_warnings=[],
    )
    inference = Claim(
        position=2,
        column_name="Limitations",
        kind="inference",
        text="No baseline",
        verification_status="none",
        quote_support="unchecked",
        number_warnings=[],
    )
    assert claim_risk(not_found).score > claim_risk(inference).score > claim_risk(clean).score
    assert "quote_not_found" in claim_risk(not_found).reasons
    assert "inference" in claim_risk(inference).reasons


def test_audit_queue_riskiest_first(client, monkeypatch):
    project, first, _second = _upload_two_papers(client, monkeypatch)
    problem = first["claims"][0]
    client.put(
        f"/api/projects/{project['id']}/papers/{first['id']}/claims/{problem['id']}",
        json={"verdict": "correct"},
    )

    queue = client.get(f"/api/projects/{project['id']}/audit/queue").json()
    assert queue["count"] >= 1
    scores = [item["risk_score"] for item in queue["items"]]
    assert scores == sorted(scores, reverse=True)
    texts = [item["text"] for item in queue["items"]]
    finding = next(item for item in queue["items"] if "40%" in item["text"])
    method = next(item for item in queue["items"] if "12 participants" in item["text"])
    assert finding["risk_score"] > method["risk_score"]
    assert problem["id"] not in {item["id"] for item in queue["items"]}
    assert all(item["verdict"] is None for item in queue["items"])
    assert "paper_title" in queue["items"][0]
    assert texts


def test_bulk_accept_preview_and_confirm_and_undo(client, monkeypatch):
    project, first, second = _upload_two_papers(client, monkeypatch)
    preview = client.get(f"/api/projects/{project['id']}/audit/bulk-accept/preview").json()
    assert preview["count"] >= 1
    for claim in preview["claims"]:
        assert claim["kind"] == "extract"
        assert claim["verification_status"] in ("verified", "verified_loose")
        assert claim["quote_support"] == "supported"
        assert claim["number_warnings"] == []
        assert claim["verdict"] is None

    ids = [claim["id"] for claim in preview["claims"]]
    finding = next(c for c in first["claims"] if c["verification_status"] == "not_found")
    result = client.post(
        f"/api/projects/{project['id']}/audit/bulk-accept",
        json={"claim_ids": ids + [finding["id"]]},
    ).json()
    assert result["accepted_count"] == len(ids)
    assert any(skip["id"] == finding["id"] for skip in result["skipped"])
    assert all(item["verdict"] == "correct" and item["verdict_source"] == "bulk" for item in result["accepted"])
    assert result["progress"]["bulk_accepted_count"] == len(ids)

    human = client.put(
        f"/api/projects/{project['id']}/papers/{first['id']}/claims/{ids[0]}",
        json={"verdict": "correct"},
    ).json()
    assert human["verdict_source"] == "human"

    undo = client.post(
        f"/api/projects/{project['id']}/audit/bulk-accept/undo",
        json={},
    ).json()
    assert undo["undone_count"] == len(ids) - 1
    progress = client.get(f"/api/projects/{project['id']}/audit/progress").json()
    assert progress["bulk_accepted_count"] == 0
    assert progress["paper_count"] == 2
    assert any(p["paper_id"] == second["id"] for p in progress["papers"])


def test_bulk_accept_empty_ids_rejected(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    login(client)
    project = create_project(client)
    response = client.post(
        f"/api/projects/{project['id']}/audit/bulk-accept",
        json={"claim_ids": []},
    )
    assert response.status_code == 422


def test_export_labels_bulk_and_can_exclude(client, monkeypatch):
    monkeypatch.setattr(extract, "run_extraction", fake_run_extraction)
    monkeypatch.setattr(
        "paper_audit.claims.check_quote_support",
        lambda pairs: ["supported"] * len(pairs),
    )
    login(client)
    project = create_project(client)
    paper = upload(client, project["id"]).json()
    preview = client.get(f"/api/projects/{project['id']}/audit/bulk-accept/preview").json()
    bulk_ids = [c["id"] for c in preview["claims"]]
    client.post(
        f"/api/projects/{project['id']}/audit/bulk-accept",
        json={"claim_ids": bulk_ids},
    )

    draft = next(c for c in paper["claims"] if c["kind"] == "draft")
    client.put(
        f"/api/projects/{project['id']}/papers/{paper['id']}/claims/{draft['id']}",
        json={"verdict": "correct", "text": "Unlike them, I study X."},
    )

    labeled = client.get(f"/api/projects/{project['id']}/review.md").text
    assert "[bulk-accepted]" in labeled
    assert "Unlike them, I study X." in labeled
    assert "[unaudited]" not in labeled

    human_only = client.get(f"/api/projects/{project['id']}/review.md?exclude_bulk=true").text
    assert "[bulk-accepted]" not in human_only
    assert "Unlike them, I study X." in human_only

    with_unaudited = client.get(
        f"/api/projects/{project['id']}/review.md?include_unaudited=true"
    ).text
    assert "[unaudited]" in with_unaudited

    rows = list(
        csv.DictReader(io.StringIO(client.get(f"/api/projects/{project['id']}/review.csv").text))
    )
    assert "[bulk-accepted]" in rows[0]["Problem"] or "[bulk-accepted]" in rows[0]["Method"]

    paper_md = client.get(f"/api/projects/{project['id']}/papers/{paper['id']}/export.md").text
    assert "[bulk-accepted]" in paper_md


def test_is_low_risk_rejects_number_warnings():
    claim = Claim(
        position=0,
        column_name="Method",
        kind="extract",
        text="12 participants",
        verification_status="verified",
        quote_support="supported",
        number_warnings=["12"],
        verdict=None,
    )
    assert not is_low_risk_for_bulk(claim)
