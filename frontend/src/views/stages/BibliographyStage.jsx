import {useMemo} from "react";
import {Link} from "react-router-dom";
import {projectBibliographyExportApi} from "../../api/paths";

export default function BibliographyStage({projectId, papers}) {
  const activePapers = useMemo(
    () =>
      [...papers]
        .filter((paper) => (paper.screening?.decision || "") !== "discard")
        .sort(
          (a, b) =>
            (a.review_rank ?? Number.MAX_SAFE_INTEGER) -
              (b.review_rank ?? Number.MAX_SAFE_INTEGER) ||
            a.id - b.id,
        ),
    [papers],
  );
  const selectedCount = activePapers.filter((paper) => paper.bib_selected !== false).length;

  return (
    <section className="stage-panel">
      <header className="stage-header">
        <div>
          <h1>Bibliography</h1>
          <p>
            {selectedCount} of {activePapers.length} active papers included. Change selections in{" "}
            <Link to={`/projects/${projectId}/rank`}>Rank</Link>, then save your rankings.
          </p>
        </div>
        <a
          className={`button${selectedCount === 0 ? " disabled" : ""}`}
          href={selectedCount ? projectBibliographyExportApi(projectId) : undefined}
          aria-disabled={selectedCount === 0}
        >
          Download .bib
        </a>
      </header>

      {activePapers.length === 0 ? (
        <p className="empty-state">No active papers are available for the bibliography.</p>
      ) : (
        <div className="table-wrap">
          <table className="screening-table">
            <thead>
              <tr>
                <th scope="col">Paper</th>
                <th scope="col">Year</th>
                <th scope="col">Bibliography</th>
              </tr>
            </thead>
            <tbody>
              {activePapers.map((paper) => (
                <tr key={paper.id}>
                  <td>{paper.title || "Untitled paper"}</td>
                  <td>{paper.year || "—"}</td>
                  <td>
                    <span
                      className={`badge ${paper.bib_selected === false ? "b-muted" : "b-ok"}`}
                    >
                      {paper.bib_selected === false ? "Excluded" : "Included"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
