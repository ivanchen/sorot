import {useEffect, useState} from "react";
import {apiText} from "../../api/client.js";
import {
  projectReviewCsv,
  projectReviewMd,
  projectReviewPreview,
  projectReviewRewriteApi,
} from "../../api/paths.js";

export default function ReviewStage({projectId, project, papers}) {
  const [preview, setPreview] = useState("");
  const [rewriting, setRewriting] = useState(false);
  const activePapers = papers.filter((p) => (p.screening?.decision || "") !== "discard");
  const allAudited =
    activePapers.length > 0 &&
    activePapers.every((p) => p.claim_count > 0 && p.audited_count === p.claim_count);

  useEffect(() => {
    if (!papers.length) {
      setPreview("");
      return;
    }
    apiText(projectReviewPreview(projectId)).then(setPreview);
  }, [projectId, papers.length]);

  async function rewriteFromAudit() {
    if (
      !confirm(
        "Replace saved column answers with notes marked Correct? Your edited paragraphs will be overwritten.",
      )
    ) {
      return;
    }
    setRewriting(true);
    try {
      const text = await apiText(projectReviewRewriteApi(projectId), {method: "POST"});
      setPreview(text);
    } finally {
      setRewriting(false);
    }
  }

  return (
    <>
      <header className="sh">
        <h2>Literature review</h2>
        <p className="lead">
          Preview uses saved column answers when you have them; otherwise notes marked <b>Correct</b>. It does
          not update by itself. Use <b>Rewrite from audit</b> to replace saved text with current Correct notes.
        </p>
      </header>
      {!project.question?.locked_at && (
        <div className="gate-banner wait">
          <b>Tip</b>
          <span>Lock your question when the review narrative is stable.</span>
        </div>
      )}
      {papers.length > 0 && !allAudited && (
        <div className="gate-banner wait">
          <b>Audit incomplete</b>
          <span>Some papers still have unaudited notes. Export only includes Correct notes.</span>
        </div>
      )}
      {papers.length === 0 ? (
        <div className="empty">
          <b>No papers to export</b>
          Add and audit papers first.
        </div>
      ) : (
        <>
          <div className="row" style={{marginBottom: 12, flexWrap: "wrap", gap: 8}}>
            <button type="button" className="primary" disabled={rewriting} onClick={rewriteFromAudit}>
              {rewriting ? "Rewriting…" : "Rewrite from audit"}
            </button>
            <a className="button" href={projectReviewMd(projectId)}>
              Download Markdown
            </a>
            <a className="button" href={projectReviewCsv(projectId)}>
              Download CSV
            </a>
          </div>
          <pre className="review-preview">{preview || "Loading preview…"}</pre>
        </>
      )}
    </>
  );
}
