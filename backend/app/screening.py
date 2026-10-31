"""Paper screening metadata (venue, relevance, inclusion decision)."""

from typing import Any

RELEVANCE_RUBRIC_VERSION = 2
RELEVANCE_BASIS_VALUES = frozenset(
    {"method", "measure", "task", "encoding", "population", "theory", "context", "none"}
)
RELEVANCE_RUBRIC = """Score how useful this paper is for designing, justifying, or interpreting the project's study, given its RQ, method, and context. Do NOT require the paper to answer the RQ; no existing paper is expected to.
- 3 = Core: directly usable for the study's design or argument — same/near task, method, measure, encoding, population, or a direct comparison the study builds on.
- 2 = Supporting: relevant theme or context that supports the argument but is not used to design the study.
- 1 = Peripheral: loosely related; at most a passing citation.
- 0 = Exclude: off-topic.
Return: relevance (0–3), relevance_reason (1–3 sentences naming what part of the study it informs: design / measure / task / encoding / population / theory), and relevance_basis (one of: method, measure, task, encoding, population, theory, context, none)."""

TRUSTED_VENUES: list[tuple[str, str]] = [
    ("ieee_vis", "IEEE VIS (full and short papers)"),
    ("ieee_tvcg", "IEEE TVCG"),
    ("eurovis", "EuroVis (full and short papers)"),
    ("ieee_pacificvis", "IEEE PacificVis (journal and conference)"),
    ("beliv", "BELIV Workshop"),
    ("ieee_cga", "IEEE CG&A"),
    ("infovis_journal", "Information Visualization (journal)"),
    ("gd", "Graph Drawing and Network Visualization (International Symposium)"),
    ("ldav", "LDAV"),
    ("topoinvis", "TopoInVis"),
    ("vizsec", "IEEE VizSec"),
    ("vissoft", "IEEE VISSOFT"),
    ("vds", "Symposium on Visualization in Data Science (VDS)"),
    ("vis_x_vision", "Vis x Vision"),
    ("vis_x_ai", "Vis x AI"),
    ("acm_chi", "ACM CHI (visualization topics only)"),
]

VENUE_IDS = {venue_id for venue_id, _ in TRUSTED_VENUES}
VENUE_LABELS = dict(TRUSTED_VENUES)

SCREENING_CATEGORIES: list[tuple[str, str]] = [
    ("domain", "Domain"),
    ("technique", "Technique"),
    ("data", "Data"),
    ("metric", "Metric"),
    ("task", "Task"),
    ("methodology", "Methodology"),
    ("perception", "Perception"),
    ("similar_studies", "Similar studies"),
]

CATEGORY_IDS = {cat_id for cat_id, _ in SCREENING_CATEGORIES}

VENUE_TRUSTED_VALUES = frozenset({"yes", "no", "ask_staff"})
PEER_REVIEWED_VALUES = frozenset({"yes", "no"})
DECISION_VALUES = frozenset({"", "core", "backup", "discard"})
RELEVANCE_VALUES = frozenset({0, 1, 2, 3})
RELEVANCE_REASON_MAX = 800


def blank_screening() -> dict[str, Any]:
    return {
        "venue": "",
        "venue_other": "",
        "venue_trusted": "",
        "peer_reviewed": "",
        "categories": [],
        "relevance": None,
        "relevance_reason": "",
        "relevance_basis": "none",
        "relevance_rubric_version": 0,
        "relevance_scored_at": None,
        "relevance_history": [],
        "relevance_suggestion": None,
        "relevance_source": "",
        "relevance_reason_source": "",
        "decision": "",
        "ai_filled": False,
        "ai_note": "",
        "ai_suggestion": None,
    }


def normalize_screening(raw: dict | None) -> dict[str, Any]:
    base = blank_screening()
    if not raw:
        return base
    venue = raw.get("venue") if isinstance(raw.get("venue"), str) else ""
    if venue not in VENUE_IDS and venue != "other":
        venue = ""
    base["venue"] = venue
    base["venue_other"] = (raw.get("venue_other") or "")[:512] if isinstance(raw.get("venue_other"), str) else ""
    vt = raw.get("venue_trusted") if isinstance(raw.get("venue_trusted"), str) else ""
    base["venue_trusted"] = vt if vt in VENUE_TRUSTED_VALUES else ""
    pr = raw.get("peer_reviewed") if isinstance(raw.get("peer_reviewed"), str) else ""
    base["peer_reviewed"] = pr if pr in PEER_REVIEWED_VALUES else ""
    cats = raw.get("categories")
    if isinstance(cats, list):
        base["categories"] = [c for c in cats if isinstance(c, str) and c in CATEGORY_IDS]
    rel = raw.get("relevance")
    if isinstance(rel, int) and not isinstance(rel, bool) and rel in RELEVANCE_VALUES:
        base["relevance"] = rel
    elif isinstance(rel, str) and rel.isdigit() and int(rel) in RELEVANCE_VALUES:
        base["relevance"] = int(rel)
    if isinstance(raw.get("relevance_reason"), str):
        base["relevance_reason"] = raw["relevance_reason"][:RELEVANCE_REASON_MAX]
    elif isinstance(raw.get("ai_note"), str):
        # Older suggestions stored the explanation only on the AI badge.
        base["relevance_reason"] = raw["ai_note"][:RELEVANCE_REASON_MAX]
    basis = raw.get("relevance_basis")
    base["relevance_basis"] = (
        basis if isinstance(basis, str) and basis in RELEVANCE_BASIS_VALUES else "none"
    )
    version = raw.get("relevance_rubric_version")
    if isinstance(version, int) and version >= 0:
        base["relevance_rubric_version"] = version
    elif base["relevance"] is not None:
        base["relevance_rubric_version"] = 1
    scored_at = raw.get("relevance_scored_at")
    base["relevance_scored_at"] = scored_at if isinstance(scored_at, str) else None
    history = raw.get("relevance_history")
    if isinstance(history, list):
        base["relevance_history"] = [entry for entry in history if isinstance(entry, dict)]
    suggestion = raw.get("relevance_suggestion")
    if isinstance(suggestion, dict):
        base["relevance_suggestion"] = suggestion
    for key in ("relevance_source", "relevance_reason_source"):
        source = raw.get(key)
        base[key] = source if isinstance(source, str) and source in {"ai", "human"} else ""
    dec = raw.get("decision") if isinstance(raw.get("decision"), str) else ""
    base["decision"] = dec if dec in DECISION_VALUES else ""
    base["ai_filled"] = bool(raw.get("ai_filled"))
    note = raw.get("ai_note")
    base["ai_note"] = note[:RELEVANCE_REASON_MAX] if isinstance(note, str) else ""
    suggestion = raw.get("ai_suggestion")
    if isinstance(suggestion, dict):
        base["ai_suggestion"] = suggestion
    else:
        base["ai_suggestion"] = None
    return base


def relevance_is_manually_overridden(raw: dict | None, screening: dict | None = None) -> bool:
    current = screening or normalize_screening(raw)
    return current["relevance_source"] == "human"


def apply_relevance_result(
    raw: dict | None,
    *,
    relevance: int,
    reason: str,
    basis: str,
    scored_at: str,
    previous_scored_at: str | None = None,
    preserve_manual_relevance: bool = False,
    preserve_manual_reason: bool = False,
) -> dict[str, Any]:
    """Apply a rubric result without replacing human-edited relevance or reason."""
    screening = normalize_screening(raw)
    updated = dict(raw or {})
    updated.update(screening)
    prior_relevance = screening["relevance"]
    prior_version = screening["relevance_rubric_version"]
    history = list(screening["relevance_history"])

    if prior_relevance is not None and prior_version < RELEVANCE_RUBRIC_VERSION:
        history.append(
            {
                "version": prior_version or 1,
                "relevance": prior_relevance,
                "reason": screening["relevance_reason"],
                "basis": screening["relevance_basis"],
                "scored_at": screening["relevance_scored_at"] or previous_scored_at or scored_at,
            }
        )

    result = {
        "relevance": relevance,
        "reason": reason[:RELEVANCE_REASON_MAX],
        "basis": basis if basis in RELEVANCE_BASIS_VALUES else "none",
        "version": RELEVANCE_RUBRIC_VERSION,
        "scored_at": scored_at,
    }
    if preserve_manual_relevance or relevance_is_manually_overridden(raw, screening):
        updated["relevance_suggestion"] = result
    else:
        updated["relevance"] = relevance
        updated["relevance_basis"] = result["basis"]
        if (
            screening["relevance_reason_source"] != "human"
            and not preserve_manual_reason
        ):
            updated["relevance_reason"] = result["reason"]
            updated["relevance_reason_source"] = "ai"
        updated["relevance_source"] = "ai"
        updated["relevance_suggestion"] = None

    updated["relevance_rubric_version"] = RELEVANCE_RUBRIC_VERSION
    updated["relevance_scored_at"] = scored_at
    updated["relevance_history"] = history
    return updated


def defaults_for_venue(venue_id: str) -> tuple[str, str]:
    """Return (venue_trusted, peer_reviewed) suggestions when venue id is chosen."""
    if venue_id == "other":
        return "no", ""
    if venue_id == "acm_chi":
        return "ask_staff", "yes"
    if venue_id in VENUE_IDS:
        return "yes", "yes"
    return "", ""


def display_venue(screening: dict) -> str:
    venue = screening.get("venue") or ""
    if venue == "other":
        other = (screening.get("venue_other") or "").strip()
        return other or "Other"
    return VENUE_LABELS.get(venue, "")


def is_discarded(screening: dict) -> bool:
    return normalize_screening(screening).get("decision") == "discard"


def merge_screening_update(current: dict | None, patch: dict) -> dict[str, Any]:
    prior_suggestion = None
    if isinstance(current, dict) and isinstance(current.get("ai_suggestion"), dict):
        prior_suggestion = current["ai_suggestion"]
    merged = normalize_screening(current)
    if "venue" in patch and patch["venue"] is not None:
        venue = patch["venue"]
        if venue in VENUE_IDS or venue == "other" or venue == "":
            merged["venue"] = venue
    if "venue_other" in patch and patch["venue_other"] is not None:
        merged["venue_other"] = str(patch["venue_other"])[:512]
    if "venue_trusted" in patch and patch["venue_trusted"] is not None:
        vt = patch["venue_trusted"]
        if vt in VENUE_TRUSTED_VALUES or vt == "":
            merged["venue_trusted"] = vt
    if "peer_reviewed" in patch and patch["peer_reviewed"] is not None:
        pr = patch["peer_reviewed"]
        if pr in PEER_REVIEWED_VALUES or pr == "":
            merged["peer_reviewed"] = pr
    if "categories" in patch and patch["categories"] is not None:
        merged["categories"] = [c for c in patch["categories"] if c in CATEGORY_IDS]
    if "relevance" in patch:
        rel = patch["relevance"]
        if rel is None or rel == "":
            merged["relevance"] = None
            merged["relevance_source"] = ""
            merged["relevance_basis"] = "none"
        elif rel in RELEVANCE_VALUES:
            merged["relevance"] = rel
            merged["relevance_source"] = "human"
            merged["relevance_basis"] = "none"
        elif isinstance(rel, int) and rel in RELEVANCE_VALUES:
            merged["relevance"] = rel
            merged["relevance_source"] = "human"
            merged["relevance_basis"] = "none"
    if "relevance_reason" in patch and patch["relevance_reason"] is not None:
        merged["relevance_reason"] = str(patch["relevance_reason"])[:RELEVANCE_REASON_MAX]
        merged["relevance_reason_source"] = "human"
    if "decision" in patch and patch["decision"] is not None:
        dec = patch["decision"]
        if dec in DECISION_VALUES:
            merged["decision"] = dec
    if patch.get("apply_venue_defaults") and merged["venue"]:
        vt, pr = defaults_for_venue(merged["venue"])
        if "venue_trusted" not in patch and vt:
            merged["venue_trusted"] = vt
        if "peer_reviewed" not in patch and pr:
            merged["peer_reviewed"] = pr
    if {"venue", "venue_other", "venue_trusted", "peer_reviewed", "categories", "relevance"} & patch.keys():
        merged["ai_filled"] = False
        merged["ai_note"] = ""
    if prior_suggestion is not None:
        merged["ai_suggestion"] = prior_suggestion
    # Persist without None ai_suggestion key if absent
    if merged.get("ai_suggestion") is None:
        merged.pop("ai_suggestion", None)
    return merged


def screening_options() -> dict:
    return {
        "venues": [{"id": vid, "label": label} for vid, label in TRUSTED_VENUES]
        + [{"id": "other", "label": "Other"}],
        "categories": [{"id": cid, "label": label} for cid, label in SCREENING_CATEGORIES],
        "venue_trusted": [
            {"id": "yes", "label": "Yes"},
            {"id": "no", "label": "No"},
            {"id": "ask_staff", "label": "Ask staff"},
        ],
        "peer_reviewed": [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}],
        "relevance": [
            {"id": 3, "label": "3 — Core", "detail": "Directly usable for the study's design or argument."},
            {"id": 2, "label": "2 — Supporting", "detail": "Supports the argument but does not design the study."},
            {"id": 1, "label": "1 — Peripheral", "detail": "Loosely related; at most a passing citation."},
            {"id": 0, "label": "0 — Exclude", "detail": "Off-topic for this study."},
        ],
        "decision": [
            {"id": "", "label": "—"},
            {"id": "core", "label": "Core"},
            {"id": "backup", "label": "Backup"},
            {"id": "discard", "label": "Discard"},
        ],
    }
