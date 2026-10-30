import {useEffect, useMemo, useState} from "react";
import {Link} from "react-router-dom";
import {api} from "../../api/client.js";
import {projectRankingsApi} from "../../api/paths.js";

function soWhatHint(paper) {
  return (paper.closeness_rationale || paper.screening?.relevance_reason || "").trim();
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
          };
        }
      }
      return map;
    });
  }, [active]);

  const sorted = useMemo(() => {
    const list = [...active];
    const dir = sortDir === "asc" ? 1 : -1;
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
        };
      });
      for (const item of items) {
        if (item.closeness_pct != null && (item.closeness_pct < 0 || item.closeness_pct > 100)) {
          throw new Error("Closeness % must be between 0 and 100.");
        }
      }
      await api(projectRankingsApi(projectId), {
        method: "PUT",
        body: JSON.stringify({items}),
      });
      setSavedHint("Rankings saved. Literature review export will follow this order.");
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

  return (
    <div className="rank-stage">
      <header className="sh">
        <h2>Rank</h2>
        <p className="lead">
          Order active papers by closeness to the paper you want to write. Rationale defaults from So what /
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
            {rankedCount} of {active.length} have both rank and closeness %. Save before opening Literature
            review. Click a paper title to open its audit.
          </p>
          {error ? <div className="alert bad">{error}</div> : null}
          {savedHint ? <div className="alert ok">{savedHint}</div> : null}
          <div className="table-wrap">
            <table className="screening-table rank-table">
              <colgroup>
                <col className="rank-col-rank" />
                <col className="rank-col-paper" />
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
                    columnKey="closeness"
                    label="%"
                    sortKey={sortKey}
                    sortDir={sortDir}
                    onSort={onSort}
                  />
                  <th scope="col">Rationale (from So what)</th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((paper) => {
                  const d = drafts[paper.id] || {
                    review_rank: "",
                    closeness_pct: "",
                    closeness_rationale: "",
                  };
                  const title = paper.title || paper.filename;
                  return (
                    <tr key={paper.id}>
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
                        <div className="note">
                          {paper.year || "—"}
                          {paper.screening?.decision ? ` · ${paper.screening.decision}` : ""}
                        </div>
                      </td>
                      <td className="rank-cell-pct">
                        <input
                          type="number"
                          min={0}
                          max={100}
                          className="screening-select"
                          value={d.closeness_pct}
                          aria-label={`Closeness for ${title}`}
                          onChange={(e) => updateDraft(paper.id, {closeness_pct: e.target.value})}
                        />
                      </td>
                      <td className="rank-cell-rationale">
                        <textarea
                          rows={4}
                          className="rank-rationale"
                          value={d.closeness_rationale}
                          aria-label={`Rationale for ${title}`}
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
