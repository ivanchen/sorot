import {useEffect, useMemo, useState} from "react";
import {api} from "../../api/client.js";
import {projectRankingsApi} from "../../api/paths.js";

function soWhatHint(paper) {
  return (paper.closeness_rationale || paper.screening?.relevance_reason || "").trim();
}

export default function RankStage({projectId, papers, onPapersChange}) {
  const active = useMemo(
    () => papers.filter((p) => (p.screening?.decision || "") !== "discard"),
    [papers],
  );

  const sorted = useMemo(() => {
    return [...active].sort((a, b) => {
      const ra = a.review_rank ?? 9999;
      const rb = b.review_rank ?? 9999;
      if (ra !== rb) return ra - rb;
      return (a.title || a.filename).localeCompare(b.title || b.filename);
    });
  }, [active]);

  const [drafts, setDrafts] = useState({});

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
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [savedHint, setSavedHint] = useState("");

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
            review.
          </p>
          {error ? <div className="alert bad">{error}</div> : null}
          {savedHint ? <div className="alert ok">{savedHint}</div> : null}
          <div className="table-wrap">
            <table className="screening-table">
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Paper</th>
                  <th>Closeness %</th>
                  <th>Rationale (from So what)</th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((paper) => {
                  const d = drafts[paper.id] || {
                    review_rank: "",
                    closeness_pct: "",
                    closeness_rationale: "",
                  };
                  return (
                    <tr key={paper.id}>
                      <td>
                        <input
                          type="number"
                          min={1}
                          className="screening-select"
                          style={{width: 72}}
                          value={d.review_rank}
                          aria-label={`Rank for ${paper.title || paper.filename}`}
                          onChange={(e) => updateDraft(paper.id, {review_rank: e.target.value})}
                        />
                      </td>
                      <td className="title-cell">
                        <b>{paper.title || paper.filename}</b>
                        <div className="note">
                          {paper.year || "—"}
                          {paper.screening?.decision ? ` · ${paper.screening.decision}` : ""}
                        </div>
                      </td>
                      <td>
                        <input
                          type="number"
                          min={0}
                          max={100}
                          className="screening-select"
                          style={{width: 80}}
                          value={d.closeness_pct}
                          aria-label={`Closeness for ${paper.title || paper.filename}`}
                          onChange={(e) => updateDraft(paper.id, {closeness_pct: e.target.value})}
                        />
                      </td>
                      <td>
                        <textarea
                          rows={3}
                          value={d.closeness_rationale}
                          aria-label={`Rationale for ${paper.title || paper.filename}`}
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
