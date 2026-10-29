"""Build LLM / export text from a project's question fields."""

from paper_audit.models import Project

QUESTION_SECTION_ORDER = ("why", "rq", "plan", "hyp", "validation", "falsify")

SECTION_PROMPT_LABELS = {
    "why": "Background and motivation",
    "rq": "Research question",
    "plan": "Project type and plan",
    "hyp": "Hypothesis",
    "validation": "Validation",
    "falsify": "What result would show you are wrong",
}


def blank_question() -> dict:
    return {
        "why": "",
        "rq": "",
        "plan": "",
        "hyp": "",
        "validation": "",
        "falsify": "",
        "locked_at": None,
        "amendments": [],
    }


def question_from_legacy_description(description: str) -> dict:
    q = blank_question()
    q["rq"] = (description or "").strip()
    return q


def compose_project_prompt(project: Project) -> str:
    q = project.question or blank_question()
    parts = []
    for key in QUESTION_SECTION_ORDER:
        text = (q.get(key) or "").strip()
        if text:
            parts.append(f"{SECTION_PROMPT_LABELS[key]}: {text}")
    return "\n".join(parts).strip()
