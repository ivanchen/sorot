import pytest

from app import relevance_rescore
from app.extract import ExtractionError
from app.models import Claim, Paragraph, Paper, Project, User
from app.screening_extract import ScreeningSuggestion


def create_old_paper(session_factory, *, screening):
    with session_factory() as db:
        user = User(username="rescore-user", password_hash="unused")
        db.add(user)
        db.flush()
        project = Project(
            user_id=user.id,
            title="Rescore project",
            question={"rq": "How do ranking encodings affect task performance?"},
        )
        db.add(project)
        db.flush()
        paper = Paper(
            user_id=user.id,
            project_id=project.id,
            filename="paper.pdf",
            title="Paper",
            screening=screening,
        )
        paper.paragraphs = [
            Paragraph(position=0, page_number=1, text="A study comparing ranking encodings.")
        ]
        paper.claims = [
            Claim(
                position=0,
                column_name="Finding",
                kind="extract",
                text="Human-reviewed note",
                quote="A study comparing ranking encodings.",
                verdict="correct",
                verdict_source="human",
            )
        ]
        db.add(paper)
        db.commit()
        return project.id, paper.id, paper.user_id


def fake_suggestion(score=3):
    return ScreeningSuggestion(
        relevance=score,
        relevance_reason="This informs the study's task design through a direct comparison.",
        relevance_basis="task",
    )


def test_rescore_command_is_idempotent_and_preserves_audit_data(
    session_factory, monkeypatch
):
    project_id, paper_id, user_id = create_old_paper(
        session_factory,
        screening={
            "relevance": 2,
            "relevance_reason": "Human-authored screening note.",
            "relevance_reason_source": "human",
            "relevance_basis": "context",
            "relevance_rubric_version": 1,
            "relevance_scored_at": "2025-01-01T00:00:00+00:00",
            "decision": "core",
            "ai_filled": True,
            "human_note": "Do not replace.",
        },
    )
    monkeypatch.setattr(relevance_rescore, "SessionLocal", session_factory)
    calls = []

    def score(*args, **kwargs):
        calls.append((args, kwargs))
        return fake_suggestion()

    monkeypatch.setattr(relevance_rescore, "run_screening_suggestion", score)
    first = relevance_rescore.run_rescore_command(project_id)
    second = relevance_rescore.run_rescore_command(project_id)

    assert first["total"] == 1
    assert first["done"] == 1
    assert first["moved_up"] == 1
    assert second["total"] == 0
    assert len(calls) == 1
    with session_factory() as db:
        paper = db.get(Paper, paper_id)
        claim = db.query(Claim).filter_by(paper_id=paper_id).one()
        assert paper.user_id == user_id
        assert paper.screening["relevance"] == 3
        assert paper.screening["relevance_basis"] == "task"
        assert paper.screening["relevance_rubric_version"] == 2
        assert paper.screening["relevance_reason"] == "Human-authored screening note."
        assert paper.screening["decision"] == "core"
        assert paper.screening["human_note"] == "Do not replace."
        assert paper.screening["relevance_history"] == [
            {
                "version": 1,
                "relevance": 2,
                "reason": "Human-authored screening note.",
                "basis": "context",
                "scored_at": "2025-01-01T00:00:00+00:00",
            }
        ]
        assert claim.verdict == "correct"
        assert claim.text == "Human-reviewed note"


def test_rescore_keeps_human_relevance_as_ai_suggestion(session_factory, monkeypatch):
    project_id, paper_id, _ = create_old_paper(
        session_factory,
        screening={
            "relevance": 2,
            "relevance_reason": "Keep my relevance and note.",
            "relevance_source": "human",
            "relevance_reason_source": "human",
            "relevance_rubric_version": 1,
            "decision": "backup",
            "ai_filled": False,
        },
    )
    monkeypatch.setattr(relevance_rescore, "SessionLocal", session_factory)
    monkeypatch.setattr(
        relevance_rescore, "run_screening_suggestion", lambda *args, **kwargs: fake_suggestion(3)
    )

    assert relevance_rescore.rescore_paper(paper_id) == "unchanged"
    with session_factory() as db:
        screening = db.get(Paper, paper_id).screening
        assert screening["relevance"] == 2
        assert screening["relevance_reason"] == "Keep my relevance and note."
        assert screening["relevance_suggestion"]["relevance"] == 3
        assert screening["relevance_suggestion"]["basis"] == "task"
        assert screening["relevance_rubric_version"] == 2
        assert screening["decision"] == "backup"


def test_deepseek_failure_keeps_old_version_and_later_run_retries(
    session_factory, monkeypatch
):
    project_id, paper_id, _ = create_old_paper(
        session_factory,
        screening={
            "relevance": 1,
            "relevance_reason": "Thin context.",
            "relevance_rubric_version": 1,
            "ai_filled": True,
        },
    )
    monkeypatch.setattr(relevance_rescore, "SessionLocal", session_factory)
    monkeypatch.setattr(relevance_rescore, "RESCORE_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(relevance_rescore.time, "sleep", lambda _seconds: None)
    attempts = []

    def fail(*args, **kwargs):
        attempts.append(1)
        raise ExtractionError("DeepSeek unavailable")

    monkeypatch.setattr(relevance_rescore, "run_screening_suggestion", fail)
    with pytest.raises(ExtractionError, match="DeepSeek unavailable"):
        relevance_rescore.rescore_paper(paper_id)
    assert len(attempts) == 2
    with session_factory() as db:
        assert db.get(Paper, paper_id).screening["relevance_rubric_version"] == 1

    monkeypatch.setattr(
        relevance_rescore, "run_screening_suggestion", lambda *args, **kwargs: fake_suggestion()
    )
    assert relevance_rescore.run_rescore_command(project_id)["done"] == 1
    with session_factory() as db:
        assert db.get(Paper, paper_id).screening["relevance_rubric_version"] == 2
