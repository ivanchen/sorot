import {useEffect, useMemo, useState} from "react";
import {api} from "../../api/client.js";
import {projectBibliographyExportApi, projectBibliographySelectionApi} from "../../api/paths.js";

function isDiscarded(paper) {
  return (paper.screening?.decision || "") === "discard";
}

function sortByRank(papers) {
  return [...papers].sort((a, b) => {
    if (a.review_rank == null && b.review_rank == null) return a.id - b.id;
    if (a.review_rank == null) return 1;
    if (b.review_rank == null) return -1;
    return a.review_rank - b.review_rank || a.id - b.id;
  });
}

export default function BibliographyStage({projectId, papers, onPapersChange}) {
  const [selection, setSelection] = useState({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const activePapers = useMemo(() => sortByRank(papers.filter((paper) => !isDiscarded(paper))), [papers]);
  const selectedCount = activePapers.filter((paper) => selection[paper.id] ?? paper.bib_selected).length;
  const changedPapers = activePapers.filter(
    (paper) => (selection[paper.id] ?? paper.bib_selected) !== paper.bib_selected,
  );

  useEffect(() => {
    setSelection({});
  }, [papers]);

  function setAllSelected(selected) {
    setSelection((current) => ({
      ...current,
      ...Object.fromEntries(activePapers.map((paper) => [paper.id, selected])),
    }));
  }

  async function saveSelection() {
    setSaving(true);
    setError("");
    try {
      await api(projectBibliographySelectionApi(projectId), {
        method: "PUT",
        body: JSON.stringify({
          items: changedPapers.map((paper) => ({
            paper_id: paper.id,
            selected: Boolean(selection[paper.id] ?? paper.bib_selected),
          })),
        }),
      });
      setSelection({});
      await onPapersChange?.();
    } catch (saveError) {
      setError(saveError.message || "Could not save bibliography selection.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="bibliography-stage">
      <header className="sh">
        <h2>Bibliography</h2>
        <p className="lead">
          Choose which papers belong in your paper. This selection controls the Literature review preview and exports.
          Papers are listed in Rank order; discarded papers are excluded.
        </p>
      </header>
      <div className="bibliography-toolbar">
        <span className="note">
          <b>{selectedCount}</b> of {activePapers.length} papers selected
        </span>
        <div className="row">
          <button type="button" className="small" onClick={() => setAllSelected(true)}>
            Select all
          </button>
          <button type="button" className="small" onClick={() => setAllSelected(false)}>
            Clear selection
          </button>
          <button
            type="button"
            className="primary small"
            disabled={saving || changedPapers.length === 0}
            onClick={saveSelection}
          >
            {saving ? "Saving…" : `Save selection${changedPapers.length ? ` (${changedPapers.length})` : ""}`}
          </button>
          <a
            className={`button small ${selectedCount && changedPapers.length === 0 ? "" : "disabled"}`}
            href={projectBibliographyExportApi(projectId)}
            aria-disabled={!selectedCount || changedPapers.length > 0}
            title={changedPapers.length ? "Save the selection before downloading." : undefined}
            onClick={(event) => {
              if (!selectedCount || changedPapers.length > 0) event.preventDefault();
            }}
          >
            Download .bib
          </a>
        </div>
      </div>
      {error ? <div className="alert bad">{error}</div> : null}
      {activePapers.length ? (
        <div className="table-wrap">
          <table className="screening-table bibliography-table">
            <thead>
              <tr>
                <th scope="col">Include</th>
                <th scope="col">#</th>
                <th scope="col">Paper</th>
                <th scope="col">Year</th>
                <th scope="col">Screening</th>
                <th scope="col">Usefulness</th>
              </tr>
            </thead>
            <tbody>
              {activePapers.map((paper) => {
                const checked = Boolean(selection[paper.id] ?? paper.bib_selected);
                return (
                  <tr key={paper.id} className={checked ? "bibliography-selected" : ""}>
                    <td>
                      <input
                        type="checkbox"
                        checked={checked}
                        aria-label={`Include ${paper.title || paper.filename} in bibliography`}
                        onChange={(event) =>
                          setSelection((current) => ({...current, [paper.id]: event.target.checked}))
                        }
                      />
                    </td>
                    <td>{paper.review_rank ?? "—"}</td>
                    <td className="title-cell">
                      <b>{paper.title || paper.filename}</b>
                      <div className="note">{paper.authors || "Unknown author"}</div>
                    </td>
                    <td>{paper.year || "—"}</td>
                    <td>{paper.screening?.decision || "Undecided"}</td>
                    <td>{paper.closeness_pct == null ? "—" : `${paper.closeness_pct}%`}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="empty">
          <b>No active papers</b>
          Add papers in Literature and keep them out of Discard first.
        </div>
      )}
    </div>
  );
}
