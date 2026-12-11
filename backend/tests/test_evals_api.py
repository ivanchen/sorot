"""Integration tests for /api/evals/* endpoints."""

from dataclasses import replace

from app.auth import hash_password
from app.eval_runner import compare_runs
from app.models import EvalRun, LlmTrace, User, utc_now
from app.routers import evals as evals_router


def _login(client, session_factory, username="eval_user", password="secret"):
    with session_factory() as db:
        user = User(username=username, password_hash=hash_password(password), project_description="")
        db.add(user)
        db.commit()
        user_id = user.id
    res = client.post("/api/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return user_id


def test_overview_requires_login(client):
    res = client.get("/api/evals/overview")
    assert res.status_code == 401


def test_overview_and_traces_scoped_to_user(client, session_factory):
    user_id = _login(client, session_factory)
    with session_factory() as db:
        db.add(
            LlmTrace(
                trace_id="trace_alice_1",
                user_id=user_id,
                purpose="extraction",
                provider="deepseek",
                model="deepseek-chat",
                status="ok",
                latency_ms=120,
                input_tokens=50,
                output_tokens=20,
                created_at=utc_now(),
            )
        )
        db.commit()

    overview = client.get("/api/evals/overview?days=30")
    assert overview.status_code == 200
    assert overview.json()["traces"]["calls"] == 1

    traces = client.get("/api/evals/traces?purpose=extraction&status=ok")
    assert traces.status_code == 200
    assert traces.json()["total"] == 1

    detail = client.get("/api/evals/traces/trace_alice_1")
    assert detail.status_code == 200
    assert detail.json()["trace_id"] == "trace_alice_1"


def test_golden_snapshot_and_start_run_without_golden_409(client, session_factory, monkeypatch):
    _login(client, session_factory)
    snap = client.post(
        "/api/evals/golden/snapshot", json={"dataset": "claims_v1", "dev_ratio": 0.3}
    )
    assert snap.status_code == 201
    assert snap.json()["created"] == 0

    monkeypatch.setattr(
        evals_router, "settings", replace(evals_router.settings, deepseek_api_key="test-key")
    )
    run_res = client.post(
        "/api/evals/runs",
        json={"dataset": "claims_v1", "split": "test", "kind": "judge", "baseline_run_id": None},
    )
    assert run_res.status_code == 409


def test_compare_runs_marks_regressed():
    base = EvalRun(user_id=1, dataset="d", split="test", kind="judge", model="m", status="done", metrics={"agreement": 0.90})
    cand = EvalRun(user_id=1, dataset="d", split="test", kind="judge", model="m", status="done", metrics={"agreement": 0.80})
    verdict, detail = compare_runs(cand, base, threshold=0.03)
    assert verdict == "regressed"
    assert detail["delta"]["agreement"] == -0.1
