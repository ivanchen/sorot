import {useEffect, useState} from "react";
import {apiText} from "../api/client.js";

export default function SummaryView({paper, projectId, onBackToAudit, onBackToLibrary}) {
  const [exportText, setExportText] = useState("");
  const [copyLabel, setCopyLabel] = useState("Copy as Markdown");

  useEffect(() => {
    apiText(`/api/projects/${projectId}/papers/${paper.id}/export.md`).then(setExportText);
  }, [projectId, paper.id]);

  const count = (verdict) => paper.claims.filter((c) => c.verdict === verdict).length;

  async function copyExport() {
    try {
      await navigator.clipboard.writeText(exportText);
      setCopyLabel("Copied");
    } catch {
      setCopyLabel("Select and copy manually");
    }
  }

  return (
    <section className="center card">
      <h2>Audit summary</h2>
      <div className="sum">
        <div>
          <b style={{color: "var(--ok)"}}>{count("correct")}</b>
          Correct
        </div>
        <div>
          <b style={{color: "var(--bad)"}}>{count("wrong")}</b>
          Wrong
        </div>
        <div>
          <b style={{color: "var(--warn)"}}>{count("unsure")}</b>
          Unsure
        </div>
      </div>
      <p className="note">
        Only notes you marked Correct are exported. Wrong and Unsure ones stay out until you fix or verify
        them yourself.
      </p>
      <pre>{exportText}</pre>
      <div className="row">
        <button type="button" className="primary" onClick={copyExport}>
          {copyLabel}
        </button>
        <button type="button" onClick={onBackToAudit}>
          Back to audit
        </button>
        <button type="button" onClick={onBackToLibrary}>
          Back to library
        </button>
      </div>
    </section>
  );
}
