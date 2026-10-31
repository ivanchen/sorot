import {useEffect, useMemo, useState} from "react";
import {Link} from "react-router-dom";
import {api} from "../../api/client.js";
import {projectRankingsApi} from "../../api/paths.js";

const DECISION_LABELS = {
  core: "Core",
  backup: "Backup",
};

function soWhatHint(paper) {
  return (paper.closeness_rationale || paper.screening?.relevance_reason || "").trim();
}

function isAudited(paper) {
  return paper.claim_count > 0 && paper.audited_count === paper.claim_count;
}

function paperStatus(paper) {
  const decision = paper.screening?.decision || "";
  const selected = decision === "core" || decision === "backup";
  const audited = isAudited(paper);
  const aiPending = paper.ai_pending_review_count || 0;
  const remaining = Math.max(0, (paper.claim_count || 0) - (paper.audited_count || 0));
  return {decision, selected, audited, aiPending, remaining};
}

function SortableTh({columnKey, label, sortKey, sortDir, onSort}) {
  const active = sortKey === columnKey;
  const indicator = active ? (sortDir === "asc" ? " ▲" : " ▼") : "";
  return (
    <th scope="col" aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" className="th-sort" onClick={() => onSort(columnKey)}>
        {label}
        {indicator}
      </button>
    </th>
  );
}

function draftPct(drafts, paper) {
  const raw = drafts[paper.id]?.closeness_pct;
  if (raw === "" || raw == null) return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

function draftRank(drafts, paper) {
  const raw = drafts[paper.id]?.review_rank;
  if (raw === "" || raw == null) return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

export default function RankStage({projectId, papers, onPapersChange}) {
  const active = useMemo(
    () => papers.filter((p) => (p.screening?.decision || "") !== "discard"),
    [papers],
  );

  const [drafts, setDrafts] = useState({});
  const [sortKey, setSortKey] = useState("rank");
  const [sortDir, setSortDir] = useState("asc");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [savedHint, setSavedHint] = useState("");

  useEffect(() => {
    setDrafts((prev) => {
      const map = {...prev};
      for (const paper of active) {
        if (!map[paper.id]) {
          map[paper.id] = {
            review_rank: paper.review_rank ?? "",
            closeness_pct: paper.closeness_pct ?? "",
            closeness_rationale: soWhatHint(paper),
            bib_selected: paper.bib_selected !== false,
          };
        }
      }
      return map;
    });
  }, [active]);

  const sorted = useMemo(() => {
    const list = [...active];
    const dir = sortDir === "asc" ? 1 : -1;
    const decisionOrder = {core: 0, backup: 1, "": 2};
    list.sort((a, b) => {
      if (sortKey === "closeness") {
        const ca = draftPct(drafts, a);
        const cb = draftPct(drafts, b);
        if (ca == null && cb == null) {
          return (a.title || a.filename).localeCompare(b.title || b.filename);
        }
        if (ca == null) return 1;
        if (cb == null) return -1;
        if (ca !== cb) return (ca - cb) * dir;
        return (a.title || a.filename).localeCompare(b.title || b.filename);
      }
      if (sortKey === "paper") {
        return (a.title || a.filename).localeCompare(b.title || b.filename) * dir;
      }
      if (sortKey === "status") {
        const sa = paperStatus(a);
        const sb = paperStatus(b);
        // Incomplete audits first when ascending (default for status).
        const auditA = sa.audited ? 1 : 0;
        const auditB = sb.audited ? 1 : 0;
        if (auditA !== auditB) return (auditA - auditB) * dir;
        const decA = decisionOrder[sa.decision] ?? 2;
        const decB = decisionOrder[sb.decision] ?? 2;
        if (decA !== decB) return (decA - decB) * dir;
        return (a.title || a.filename).localeCompare(b.title || b.filename);
      }
      // default: rank
      const ra = draftRank(drafts, a);
      const rb = draftRank(drafts, b);
      const na = ra ?? 9999;
      const nb = rb ?? 9999;
      if (na !== nb) return (na - nb) * dir;
      return (a.title || a.filename).localeCompare(b.title || b.filename);
    });
    return list;
  }, [active, drafts, sortKey, sortDir]);

  function onSort(key) {
    if (sortKey === key) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortKey(key);
      setSortDir(key === "closeness" ? "desc" : "asc");
    }
  }

  function updateDraft(paperId, patch) {
    setDrafts((prev) => ({...prev, [paperId]: {...prev[paperId], ...patch}}));
  }

  async function saveAll() {
    setSaving(true);
    setError("");
    setSavedHint("");
    try {
      const items = active.map((paper) => {
        const d = drafts[paper.id] || {};
        const rank = d.review_rank === "" || d.review_rank == null ? null : Number(d.review_rank);
        const pct = d.closeness_pct === "" || d.closeness_pct == null ? null : Number(d.closeness_pct);
        return {
          paper_id: paper.id,
          review_rank: Number.isFinite(rank) ? rank : null,
          closeness_pct: Number.isFinite(pct) ? pct : null,
          closeness_rationale: (d.closeness_rationale || "").trim() || null,
          bib_selected: d.bib_selected ?? paper.bib_selected !== false,
        };
      });
      for (const item of items) {
        if (item.closeness_pct != null && (item.closeness_pct < 0 || item.closeness_pct > 100)) {
          throw new Error("Usefulness % must be between 0 and 100.");
        }
      }
      await api(projectRankingsApi(projectId), {
        method: "PUT",
        body: JSON.stringify({items}),
      });
      setSavedHint("Rankings and bibliography selection saved.");
      await onPapersChange?.();
    } catch (err) {
      setError(err.message || "Could not save rankings");
    } finally {
      setSaving(false);
    }
  }

  const rankedCount = active.filter((p) => {
    const d = drafts[p.id];
    return d && d.review_rank !== "" && d.closeness_pct !== "";
  }).length;

  const bibliographyCount = active.filter(
    (paper) => drafts[paper.id]?.bib_selected ?? paper.bib_selected !== false,
  ).length;
  const auditedCount = active.filter(isAudited).length;
  const auditIncomplete = active.filter((p) => !isAudited(p));
  const undecidedCount = active.filter((p) => !(p.screening?.decision || "")).length;

  return (
    <div className="rank-stage">
      <header className="sh">
        <h2>Rank</h2>
        <p className="lead">
          Order active papers by usefulness for the paper you want to write. Rationale defaults from So what /
          relevance reason. Grokbot can also write rankings via API; you can edit here.
        </p>
      </header>
      {active.length === 0 ? (
        <div className="empty">
          <b>No active papers</b>
          Add papers and keep them out of Discard first.
        </div>
      ) : (
        <>
          <p className="note">
            {rankedCount} of {active.length} have both rank and usefulness %.{" "}
            {bibliographyCount} selected for Bibliography
            {undecidedCount ? ` · ${undecidedCount} with no decision yet` : ""}.{" "}
            {auditedCount} of {active.length} fully audited
            {auditIncomplete.length
              ? ` · ${auditIncomplete.length} still need audit`
              : " · all audits done"}
            . Choose papers for Bibliography in the dropdown, then save. Click a paper title to open its audit.
          </p>
          {auditIncomplete.length ? (
            <div className="alert warn">
              Audit not finished:{" "}
              {auditIncomplete.map((paper, index) => (
                <span key={paper.id}>
                  {index ? ", " : ""}
                  <Link to={`/projects/${projectId}/papers/${paper.id}/audit`}>
                    {paper.title || paper.filename}
                  </Link>
                  <span className="note">
                    {" "}
                    ({paper.audited_count || 0}/{paper.claim_count || 0})
                  </span>
                </span>
              ))}
            </div>
          ) : null}
          {error ? <div className="alert bad">{error}</div> : null}
          {savedHint ? <div className="alert ok">{savedHint}</div> : null}
          <div className="table-wrap">
            <table className="screening-table rank-table">
              <colgroup>
                <col className="rank-col-rank" />
                <col className="rank-col-paper" />
                <col className="rank-col-status" />
                <col className="rank-col-bibliography" />
                <col className="rank-col-pct" />
                <col className="rank-col-rationale" />
              </colgroup>
              <thead>
                <tr>
                  <SortableTh
                    columnKey="rank"
                    label="#"
                    sortKey={sortKey}
                    sortDir={sortDir}
                    onSort={onSort}
                  />
                  <SortableTh
                    columnKey="paper"
                    label="Paper"
                    sortKey={sortKey}
                    sortDir={sortDir}
                    onSort={onSort}
                  />
                  <SortableTh
                    columnKey="status"
                    label="Status"
                    sortKey={sortKey}
                    sortDir={sortDir}
                    onSort={onSort}
                  />
                  <th scope="col">Bibliography</th>
                  <SortableTh
                    columnKey="closeness"
                    label="Usefulness %"
                    sortKey={sortKey}
                    sortDir={sortDir}
                    onSort={onSort}
                  />
                  <th scope="col">Why useful (from So what)</th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((paper) => {
                  const d = drafts[paper.id] || {
                    review_rank: "",
                    closeness_pct: "",
                    closeness_rationale: "",
                    bib_selected: paper.bib_selected !== false,
                  };
                  const title = paper.title || paper.filename;
                  const status = paperStatus(paper);
                  return (
                    <tr
                      key={paper.id}
                      className={status.audited ? "rank-row-audited" : "rank-row-audit-incomplete"}
                    >
                      <td className="rank-cell-rank">
                        <input
                          type="number"
                          min={1}
                          className="screening-select"
                          value={d.review_rank}
                          aria-label={`Rank for ${title}`}
                          onChange={(e) => updateDraft(paper.id, {review_rank: e.target.value})}
                        />
                      </td>
                      <td className="title-cell rank-title-cell">
                        <Link
                          className="rank-title-link"
                          to={`/projects/${projectId}/papers/${paper.id}/audit`}
                        >
                          {title}
                        </Link>
                        <div className="note">{paper.year || "—"}</div>
                      </td>
                      <td className="rank-cell-status">
                        {status.selected ? (
                          <span className="badge b-ok">{DECISION_LABELS[status.decision]}</span>
                        ) : (
                          <span className="badge b-warn">No decision</span>
                        )}
                        {status.audited ? (
                          <span className="badge b-ok">Audited</span>
                        ) : (
                          <span className="badge b-bad">
                            Audit incomplete · {paper.audited_count || 0}/{paper.claim_count || 0}
                          </span>
                        )}
                        {status.aiPending ? (
                          <span className="badge b-warn">{status.aiPending} AI pending</span>
                        ) : null}
                      </td>
                      <td className="rank-cell-bibliography">
                        <select
                          className="screening-select"
                          value={d.bib_selected ? "include" : "exclude"}
                          aria-label={`Include ${title} in bibliography`}
                          onChange={(event) =>
                            updateDraft(paper.id, {bib_selected: event.target.value === "include"})
                          }
                        >
                          <option value="include">Include</option>
                          <option value="exclude">Exclude</option>
                        </select>
                      </td>
                      <td className="rank-cell-pct">
                        <input
                          type="number"
                          min={0}
                          max={100}
                          className="screening-select"
                          value={d.closeness_pct}
                          aria-label={`Usefulness % for ${title}`}
                          onChange={(e) => updateDraft(paper.id, {closeness_pct: e.target.value})}
                        />
                      </td>
                      <td className="rank-cell-rationale">
                        <textarea
                          rows={4}
                          className="rank-rationale"
                          value={d.closeness_rationale}
                          aria-label={`Why useful for ${title}`}
                          onChange={(e) => updateDraft(paper.id, {closeness_rationale: e.target.value})}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="row" style={{marginTop: 12}}>
            <button type="button" className="primary" disabled={saving} onClick={saveAll}>
              {saving ? "Saving…" : "Save rankings"}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
