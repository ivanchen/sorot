import {useEffect, useMemo, useState} from "react";
import {Link} from "react-router-dom";
import {api} from "../../api/client.js";
import {
  projectPaperApi,
  projectPaperMetadataApi,
  projectPaperScreeningApi,
  projectPaperScreeningSuggestApi,
  projectRelevanceRescoreApi,
  projectRelevanceRescoreStatusApi,
  projectScreeningSuggestionAcceptApi,
  projectScreeningSuggestionRejectApi,
} from "../../api/paths.js";
import BulkAuditView from "../BulkAuditView.jsx";

function isDiscarded(paper) {
  return (paper.screening?.decision || "") === "discard";
}

function isAudited(paper) {
  return paper.claim_count > 0 && paper.audited_count === paper.claim_count;
}

const DECISION_SORT_ORDER = {core: 0, backup: 1, "": 2, discard: 3};
const TRUST_SORT_ORDER = {yes: 0, ask_staff: 1, no: 2, "": 3};
const RELEVANCE_LABELS = {0: "Exclude", 1: "Peripheral", 2: "Supporting", 3: "Core"};
const RELEVANCE_BASES = ["method", "measure", "task", "encoding", "population", "theory", "context", "none"];

function relevanceTooltip(screening) {
  const lines = [screening.relevance_reason || ""];
  const previous = screening.relevance_history?.at(-1);
  if (
    screening.relevance_source !== "human" &&
    previous &&
    previous.version < screening.relevance_rubric_version &&
    previous.relevance !== screening.relevance
  ) {
    lines.push(
      `Changed from ${previous.relevance} → ${screening.relevance} (rubric v${screening.relevance_rubric_version})`,
    );
  }
  return lines.filter(Boolean).join("\n");
}

function venueSortLabel(paper, options) {
  const s = paper.screening || {};
  if (s.venue === "other") return (s.venue_other || "zzz").toLowerCase();
  const match = options?.venues?.find((v) => v.id === s.venue);
  return (match?.label || s.venue || "").toLowerCase();
}

function compareText(a, b, dir) {
  const r = String(a ?? "").localeCompare(String(b ?? ""), undefined, {sensitivity: "base", numeric: true});
  return dir === "asc" ? r : -r;
}

function compareNum(a, b, dir) {
  const na = a ?? -Infinity;
  const nb = b ?? -Infinity;
  return dir === "asc" ? na - nb : nb - na;
}

function sortPapers(list, sortKey, dir, options) {
  const out = [...list];
  out.sort((a, b) => {
    const sa = a.screening || {};
    const sb = b.screening || {};
    switch (sortKey) {
      case "paper":
        return compareText(a.title || a.filename, b.title || b.filename, dir);
      case "year":
        return compareNum(parseInt(a.year, 10) || 0, parseInt(b.year, 10) || 0, dir);
      case "venue":
        return compareText(venueSortLabel(a, options), venueSortLabel(b, options), dir);
      case "venue_trusted":
        return compareNum(TRUST_SORT_ORDER[sa.venue_trusted] ?? 3, TRUST_SORT_ORDER[sb.venue_trusted] ?? 3, dir);
      case "peer_reviewed":
        return compareNum(TRUST_SORT_ORDER[sa.peer_reviewed] ?? 3, TRUST_SORT_ORDER[sb.peer_reviewed] ?? 3, dir);
      case "categories": {
        const ca = (sa.categories || []).slice().sort().join(",");
        const cb = (sb.categories || []).slice().sort().join(",");
        return compareText(ca, cb, dir);
      }
      case "relevance":
        return compareNum(sa.relevance, sb.relevance, dir);
      case "relevance_basis":
        return compareText(sa.relevance_basis, sb.relevance_basis, dir);
      case "relevance_reason":
        return compareText(sa.relevance_reason, sb.relevance_reason, dir);
      case "decision":
        return compareNum(DECISION_SORT_ORDER[sa.decision] ?? 2, DECISION_SORT_ORDER[sb.decision] ?? 2, dir);
      case "audit": {
        const score = (p) => {
          if (!p.claim_count) return -1;
          return p.audited_count / p.claim_count - (p.not_found_count || 0) * 0.01;
        };
        return compareNum(score(a), score(b), dir);
      }
      default:
        return 0;
    }
  });
  return out;
}

const TABLE_COLUMNS = [
  {key: "paper", label: "Paper"},
  {key: "year", label: "Year"},
  {key: "venue", label: "Venue"},
  {key: "venue_trusted", label: "Trusted vis venue?"},
  {key: "peer_reviewed", label: "Peer-reviewed?"},
  {key: "categories", label: "Category"},
  {key: "relevance", label: "Relevance"},
  {key: "relevance_basis", label: "Basis"},
  {key: "relevance_reason", label: "Relevance to your question", sortable: false},
  {key: "decision", label: "Decision"},
  {key: "audit", label: "Actions"},
];

function SortableTh({column, sortKey, sortDir, onSort}) {
  if (column.sortable === false) {
    return <th scope="col">{column.label}</th>;
  }
  const active = sortKey === column.key;
  const indicator = active ? (sortDir === "asc" ? " ▲" : " ▼") : "";
  return (
    <th scope="col" aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" className="th-sort" onClick={() => onSort(column.key)}>
        {column.label}
        {indicator}
      </button>
    </th>
  );
}

function ScreeningRow({projectId, paper, options, llmConfigured, onUpdated, onDelete}) {
  const s = paper.screening || {};
  const complete = paper.claim_count > 0 && paper.audited_count === paper.claim_count;
  const [suggesting, setSuggesting] = useState(false);
  const [reason, setReason] = useState(s.relevance_reason || "");
  const [year, setYear] = useState(paper.year || "");
  const [yearError, setYearError] = useState("");
  const [savingYear, setSavingYear] = useState(false);

  useEffect(() => {
    setReason(s.relevance_reason || "");
  }, [s.relevance_reason]);

  useEffect(() => {
    setYear(paper.year || "");
  }, [paper.year]);

  async function saveYear() {
    const value = year.trim();
    if (value === (paper.year || "")) return;
    setSavingYear(true);
    setYearError("");
    try {
      const updated = await api(projectPaperMetadataApi(projectId, paper.id), {
        method: "PATCH",
        body: JSON.stringify({year: value}),
      });
      setYear(updated.year || "");
      onUpdated(updated);
    } catch (error) {
      setYearError(error.message || "Could not update publication year.");
      setYear(paper.year || "");
    } finally {
      setSavingYear(false);
    }
  }

  async function patchScreening(body) {
    const updated = await api(projectPaperScreeningApi(projectId, paper.id), {
      method: "PATCH",
      body: JSON.stringify(body),
    });
    onUpdated(updated);
  }

  function onVenueChange(event) {
    const venue = event.target.value;
    patchScreening({venue, apply_venue_defaults: Boolean(venue)});
  }

  function toggleCategory(catId) {
    const current = s.categories || [];
    const categories = current.includes(catId) ? current.filter((c) => c !== catId) : [...current, catId];
    patchScreening({categories});
  }

  async function suggestWithAi() {
    setSuggesting(true);
    try {
      const updated = await api(projectPaperScreeningSuggestApi(projectId, paper.id), {method: "POST"});
      onUpdated(updated);
    } finally {
      setSuggesting(false);
    }
  }

  async function acceptScreeningAi() {
    const updated = await api(projectScreeningSuggestionAcceptApi(projectId, paper.id), {
      method: "POST",
    });
    onUpdated(updated);
  }

  async function rejectScreeningAi() {
    const updated = await api(projectScreeningSuggestionRejectApi(projectId, paper.id), {
      method: "POST",
    });
    onUpdated(updated);
  }

  const aiScreen = s.ai_suggestion;

  return (
    <tr>
      <td className="title-cell">
        <b>{paper.title || paper.filename}</b>
        {s.ai_filled ? (
          <span className="badge b-inf" title={s.ai_note || "AI suggested screening"}>
            AI suggested
          </span>
        ) : null}
        {aiScreen?.decision && aiScreen?.status === "pending" ? (
          <span className="badge b-warn" title={aiScreen.reason || ""}>
            AI suggests: {aiScreen.decision} ({aiScreen.confidence ? `${aiScreen.confidence[0].toUpperCase()}${aiScreen.confidence.slice(1)}` : "—"})
          </span>
        ) : null}
        <div className="screening-progress note">
          {complete ? <span className="badge b-ok">Audited</span> : null}{" "}
          {paper.audited_count}/{paper.claim_count} notes
          {paper.not_found_count ? (
            <>
              {" "}
              · <span className="badge b-bad">{paper.not_found_count} quote issues</span>
            </>
          ) : null}
        </div>
      </td>
      <td className="screening-year">
        <input
          type="text"
          className="screening-year-input"
          value={year}
          maxLength={16}
          aria-label={`Publication year for ${paper.title || paper.filename}`}
          placeholder="Year"
          disabled={savingYear}
          onChange={(event) => {
            setYear(event.target.value);
            setYearError("");
          }}
          onBlur={saveYear}
          onKeyDown={(event) => {
            if (event.key === "Enter") event.currentTarget.blur();
          }}
        />
        {savingYear ? <span className="note">Saving…</span> : null}
        {yearError ? <span className="screening-year-error">{yearError}</span> : null}
      </td>
      <td>
        <select className="screening-select" value={s.venue || ""} onChange={onVenueChange} aria-label="Venue">
          <option value="">—</option>
          {options.venues.map((v) => (
            <option key={v.id} value={v.id}>
              {v.label}
            </option>
          ))}
        </select>
        {s.venue === "other" ? (
          <input
            type="text"
            className="screening-other"
            placeholder="Venue name"
            defaultValue={s.venue_other || ""}
            onBlur={(e) => {
              const value = e.target.value.trim();
              if (value !== (s.venue_other || "")) patchScreening({venue_other: value});
            }}
          />
        ) : null}
      </td>
      <td>
        <select
          className="screening-select"
          value={s.venue_trusted || ""}
          onChange={(e) => patchScreening({venue_trusted: e.target.value})}
          aria-label="Trusted vis venue"
        >
          <option value="">—</option>
          {options.venue_trusted.map((v) => (
            <option key={v.id} value={v.id}>
              {v.label}
            </option>
          ))}
        </select>
      </td>
      <td>
        <select
          className="screening-select"
          value={s.peer_reviewed || ""}
          onChange={(e) => patchScreening({peer_reviewed: e.target.value})}
          aria-label="Peer reviewed"
        >
          <option value="">—</option>
          {options.peer_reviewed.map((v) => (
            <option key={v.id} value={v.id}>
              {v.label}
            </option>
          ))}
        </select>
      </td>
      <td>
        <div className="screening-cats">
          {options.categories.map((cat) => (
            <label key={cat.id} className="screening-cat">
              <input
                type="checkbox"
                checked={(s.categories || []).includes(cat.id)}
                onChange={() => toggleCategory(cat.id)}
              />
              {cat.label}
            </label>
          ))}
        </div>
      </td>
      <td>
        <div className="screening-relevance-badges">
          <span className="badge b-inf" title={relevanceTooltip(s)}>
            {s.relevance == null ? "Unscored" : RELEVANCE_LABELS[s.relevance] || s.relevance}
          </span>
          <span className="screening-basis-tag">{s.relevance_basis || "none"}</span>
        </div>
        {s.relevance_suggestion ? (
          <div className="screening-relevance-suggestion" title={s.relevance_suggestion.reason || ""}>
            AI suggests: {RELEVANCE_LABELS[s.relevance_suggestion.relevance] || "Unscored"} ·{" "}
            {s.relevance_suggestion.basis || "none"}
          </div>
        ) : null}
        <select
          className="screening-select screening-rel"
          value={s.relevance ?? ""}
          onChange={(e) => {
            const raw = e.target.value;
            patchScreening({relevance: raw === "" ? null : Number(raw)});
          }}
          aria-label="Relevance"
        >
          <option value="">—</option>
          {options.relevance.map((r) => (
            <option key={r.id} value={r.id}>
              {r.label}
            </option>
          ))}
        </select>
        {options.relevance.find((r) => r.id === s.relevance)?.detail ? (
          <div className="screening-rel-detail">
            {options.relevance.find((r) => r.id === s.relevance).detail}
          </div>
        ) : null}
      </td>
      <td>
        <span className="screening-basis-tag">{s.relevance_basis || "none"}</span>
      </td>
      <td>
        <textarea
          className="screening-reason"
          aria-label="Relevance to your question"
          placeholder="How this paper connects to your research question (overlap or gap)"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          onBlur={() => {
            const value = reason.trim();
            if (value !== (s.relevance_reason || "")) patchScreening({relevance_reason: value});
          }}
        />
      </td>
      <td>
        <select
          className="screening-select"
          value={s.decision || ""}
          onChange={(e) => patchScreening({decision: e.target.value})}
          aria-label="Decision"
        >
          {options.decision.map((d) => (
            <option key={d.id || "none"} value={d.id}>
              {d.label}
            </option>
          ))}
        </select>
        {aiScreen?.decision && aiScreen?.status === "pending" ? (
          <div className="row" style={{marginTop: 6, gap: 4, flexWrap: "wrap"}}>
            <button
              type="button"
              className="small primary"
              disabled={Boolean(s.decision)}
              title={s.decision ? "A human screening decision already exists." : ""}
              onClick={acceptScreeningAi}
            >
              Accept AI
            </button>
            <button type="button" className="small" onClick={rejectScreeningAi}>
              Reject
            </button>
          </div>
        ) : null}
      </td>
      <td className="screening-actions">
        {llmConfigured ? (
          <button type="button" className="small" disabled={suggesting} onClick={suggestWithAi}>
            {suggesting ? "AI…" : "Suggest with AI"}
          </button>
        ) : null}{" "}
        <Link className="button primary small" to={`/projects/${projectId}/papers/${paper.id}/audit`}>
          Open audit
        </Link>{" "}
        <button type="button" className="danger small" onClick={onDelete}>
          Delete
        </button>
      </td>
    </tr>
  );
}

export default function AuditStage({projectId, project, papers, llmConfigured, onPapersChange}) {
  const locked = Boolean(project.question?.locked_at);
  const [tab, setTab] = useState("active");
  const [options, setOptions] = useState(null);
  const [sortKey, setSortKey] = useState("paper");
  const [sortDir, setSortDir] = useState("asc");
  const [relevanceFilter, setRelevanceFilter] = useState("");
  const [basisFilter, setBasisFilter] = useState("");
  const [rescoreStatus, setRescoreStatus] = useState(null);
  const [rescoreError, setRescoreError] = useState("");

  function onSort(key) {
    if (sortKey === key) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortKey(key);
      setSortDir(
        key === "relevance" || key === "audit" || key === "year" ? "desc" : "asc",
      );
    }
  }

  useEffect(() => {
    api("/api/screening-options").then(setOptions).catch(() => setOptions(null));
  }, []);

  useEffect(() => {
    let active = true;
    let lastFinishedAt = null;
    async function refreshRescoreStatus() {
      try {
        const status = await api(projectRelevanceRescoreStatusApi(projectId));
        if (!active) return;
        if (status.finished_at && status.finished_at !== lastFinishedAt) {
          lastFinishedAt = status.finished_at;
          await onPapersChange();
        }
        setRescoreStatus(status);
        setRescoreError("");
      } catch (error) {
        // Status poll is background-only; don't spam the page with raw 404/"Not Found".
        if (active) {
          const message = error.message || "";
          if (message === "Not Found" || message.includes("(404)")) {
            setRescoreError("");
            setRescoreStatus(null);
          } else {
            setRescoreError(message || "Could not load relevance rescore status.");
          }
        }
      }
    }
    refreshRescoreStatus();
    const timer = setInterval(refreshRescoreStatus, 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [projectId, onPapersChange]);

  async function rescoreRelevance() {
    setRescoreError("");
    try {
      const status = await api(projectRelevanceRescoreApi(projectId), {method: "POST"});
      setRescoreStatus(status);
      if (!status.running) await onPapersChange();
    } catch (error) {
      setRescoreError(error.message || "Could not start relevance rescoring.");
    }
  }

  const keptPapers = useMemo(() => papers.filter((p) => !isDiscarded(p)), [papers]);
  const discardPapers = useMemo(() => papers.filter((p) => isDiscarded(p)), [papers]);
  const auditedPapers = useMemo(() => keptPapers.filter(isAudited), [keptPapers]);
  const activePapers = useMemo(() => keptPapers.filter((p) => !isAudited(p)), [keptPapers]);
  const visibleRaw =
    tab === "discard" ? discardPapers : tab === "audited" ? auditedPapers : activePapers;
  const filteredRaw = useMemo(
    () =>
      visibleRaw.filter((paper) => {
        const screening = paper.screening || {};
        return (
          (relevanceFilter === "" || String(screening.relevance ?? "") === relevanceFilter) &&
          (basisFilter === "" || (screening.relevance_basis || "none") === basisFilter)
        );
      }),
    [visibleRaw, relevanceFilter, basisFilter],
  );
  const visible = useMemo(
    () => (options ? sortPapers(filteredRaw, sortKey, sortDir, options) : filteredRaw),
    [filteredRaw, sortKey, sortDir, options],
  );

  const allAudited = keptPapers.length > 0 && keptPapers.every(isAudited);

  async function onPaperUpdated() {
    await onPapersChange();
  }

  async function deletePaper(id) {
    if (!confirm("Delete this paper and its notes?")) return;
    await api(projectPaperApi(projectId, id), {method: "DELETE"});
    await onPapersChange();
  }

  return (
    <div className="audit-stage">
      <header className="sh">
        <h2>Audit</h2>
        <p className="lead">
          Screen each paper, then open audit to mark notes Correct, Wrong, or Unsure against the PDF.
        </p>
      </header>
      {!locked && (
        <div className="gate-banner wait">
          <b>Gate</b>
          <span>Question is not locked yet. You can still audit papers.</span>
        </div>
      )}
      {locked && allAudited && activePapers.length > 0 && (
        <div className="gate-banner pass">
          <b>Gate passed</b>
          <span>Every active paper has a verdict on every note.</span>
        </div>
      )}
      <div className="row relevance-rescore-controls">
        <button
          type="button"
          className="small"
          disabled={Boolean(rescoreStatus?.running)}
          onClick={rescoreRelevance}
        >
          {rescoreStatus?.running ? "Rescoring…" : "Rescore relevance"}
        </button>
        {rescoreStatus?.running ? (
          <span className="note">
            {rescoreStatus.completed}/{rescoreStatus.total} completed · {rescoreStatus.failed} failed
          </span>
        ) : rescoreStatus?.finished_at ? (
          <span className="note">
            Last rescore: {rescoreStatus.done} done, {rescoreStatus.failed} failed · moved up{" "}
            {rescoreStatus.moved_up}, down {rescoreStatus.moved_down}, newly scored{" "}
            {rescoreStatus.newly_scored}, unchanged {rescoreStatus.unchanged}
          </span>
        ) : rescoreStatus?.total ? (
          <span className="note">{rescoreStatus.total} papers need relevance scoring.</span>
        ) : (
          <span className="note">All papers use the current relevance rubric.</span>
        )}
      </div>
      {rescoreStatus?.failed ? (
        <p className="note">Failed papers remain on their prior rubric version; trigger a rescore to retry.</p>
      ) : null}
      {rescoreError ? <p className="error">{rescoreError}</p> : null}
      {papers.length === 0 ? (
        <div className="empty">
          <b>No papers yet</b>
          Add PDFs in Literature first.
        </div>
      ) : (
        <>
          <div className="row screening-tabs">
            <button
              type="button"
              className={tab === "active" ? "primary" : ""}
              onClick={() => setTab("active")}
            >
              Active ({activePapers.length})
            </button>
            <button
              type="button"
              className={tab === "audited" ? "primary" : ""}
              onClick={() => setTab("audited")}
            >
              Audited ({auditedPapers.length})
            </button>
            <button
              type="button"
              className={tab === "discard" ? "primary" : ""}
              onClick={() => setTab("discard")}
            >
              Discard ({discardPapers.length})
            </button>
            <button
              type="button"
              className={tab === "queue" ? "primary" : ""}
              onClick={() => setTab("queue")}
            >
              Audit queue
            </button>
          </div>
          {tab === "queue" ? (
            <BulkAuditView projectId={projectId} onPapersChange={onPapersChange} />
          ) : (
            <>
              <p className="note screening-hint">
                Venue, trust, peer review, categories, and relevance are suggested by AI on upload. Relevance uses the
                project question and description; confirm venue on the paper or DOI. Decision stays yours.
              </p>
              <div className="row screening-filters">
                <label>
                  Relevance
                  <select value={relevanceFilter} onChange={(event) => setRelevanceFilter(event.target.value)}>
                    <option value="">All scores</option>
                    {[3, 2, 1, 0].map((score) => (
                      <option key={score} value={score}>
                        {score} — {RELEVANCE_LABELS[score]}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Basis
                  <select value={basisFilter} onChange={(event) => setBasisFilter(event.target.value)}>
                    <option value="">All bases</option>
                    {RELEVANCE_BASES.map((basis) => (
                      <option key={basis} value={basis}>
                        {basis}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              {!options ? (
                <p className="note">Loading screening options…</p>
              ) : visible.length === 0 ? (
                <div className="empty">
                  <b>
                    {filteredRaw.length === 0 && visibleRaw.length > 0
                      ? "No papers match these filters"
                      : tab === "discard"
                      ? "No discarded papers"
                      : tab === "audited"
                        ? "No audited papers"
                        : "No active papers"}
                  </b>
                  {tab === "discard"
                    ? "Set Decision to Discard to move a paper here."
                    : tab === "audited"
                      ? "A paper moves here after every note has a verdict."
                      : "Papers you are still auditing appear here."}
                </div>
              ) : (
                <div className="table-wrap screening-table-wrap">
                  <table className="screening-table">
                    <thead>
                      <tr>
                        {TABLE_COLUMNS.map((col) => (
                          <SortableTh
                            key={col.key}
                            column={col}
                            sortKey={sortKey}
                            sortDir={sortDir}
                            onSort={onSort}
                          />
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {visible.map((paper) => (
                        <ScreeningRow
                          key={paper.id}
                          projectId={projectId}
                          paper={paper}
                          options={options}
                          llmConfigured={llmConfigured}
                          onUpdated={onPaperUpdated}
                          onDelete={() => deletePaper(paper.id)}
                        />
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
