import {useState} from "react";
import {columnFullyAudited} from "../utils/columns.js";

const ADEQUACY_LABELS = {adequate: "Adequate", partial: "Partial", weak: "Weak"};

function buildColumnNotesCopyText(paperTitle, columns, columnTexts) {
  const title = (paperTitle || "Untitled paper").trim();
  const blocks = columns.map((column) => {
    const body = (columnTexts[column] ?? "").trim();
    return `${column}\n${body}`;
  });
  return [title, "", ...blocks].join("\n\n");
}

export default function ColumnNotesPanel({
  paperTitle,
  columns,
  claims,
  columnTexts,
  onChange,
  onSave,
  saving,
  savedHint,
  allAudited,
  reviewReady,
  llmConfigured,
  onCompletenessReview,
  reviewing,
  reviewResult,
  reviewError,
}) {
  const [copyLabel, setCopyLabel] = useState("Copy all");

  async function copyAllColumnNotes() {
    const text = buildColumnNotesCopyText(paperTitle, columns, columnTexts);
    try {
      await navigator.clipboard.writeText(text);
      setCopyLabel("Copied");
    } catch {
      setCopyLabel("Copy failed");
    }
  }

  return (
    <div>
      <p className="note" style={{marginTop: 0}}>
        One answer per column for your literature review. Text is built from notes you marked{" "}
        <b>Correct</b>; edit it anytime. Saved text here replaces the default bullet list in export.
      </p>
      <div className="card" style={{marginBottom: 16, padding: 12}}>
        <b>AI completeness check</b>
        <p className="note" style={{margin: "6px 0 8px"}}>
          After every column has text and you finished the first audit pass, DeepSeek can suggest missing
          points. New suggestions appear in the <b>Audit</b> tab for you to verify.
        </p>
        {!llmConfigured && (
          <div className="alert warn">Set <code>DEEPSEEK_API_KEY</code> in <code>.env</code> to use this.</div>
        )}
        {reviewError && <div className="alert bad">{reviewError}</div>}
        <div className="row" style={{marginTop: 8}}>
          <button
            type="button"
            className="primary"
            disabled={reviewing || !llmConfigured || !reviewReady || !allAudited}
            onClick={onCompletenessReview}
            title={
              !allAudited
                ? "Audit all notes in the Audit tab first"
                : !reviewReady
                  ? "Fill every column summary"
                  : ""
            }
          >
            {reviewing ? "Checking…" : "Check completeness & add suggestions"}
          </button>
        </div>
        {reviewResult && (
          <div style={{marginTop: 12}}>
            <p className="note">{reviewResult.overall_comment}</p>
            <ul className="review-columns">
              {reviewResult.columns.map((col) => (
                <li key={col.column}>
                  <b>{col.column}</b> — {ADEQUACY_LABELS[col.adequacy] || col.adequacy}: {col.comment}
                </li>
              ))}
            </ul>
            {reviewResult.added_count > 0 ? (
              <div className="alert inf">
                Added {reviewResult.added_count} note{reviewResult.added_count > 1 ? "s" : ""} to Audit — review
                them there, then update column text if needed.
              </div>
            ) : (
              <div className="alert inf">No extra notes suggested. Your summaries look complete.</div>
            )}
          </div>
        )}
      </div>
      <div className="column-notes-grid">
        {columns.map((column) => {
          const done = columnFullyAudited(claims, column);
          return (
            <div key={column} className="col column-note-block">
              <div className="row" style={{justifyContent: "space-between", marginBottom: 6}}>
                <h3 style={{margin: 0}}>{column}</h3>
                {done ? <span className="badge b-ok">Audited</span> : <span className="badge b-warn">In progress</span>}
              </div>
              <textarea
                className="column-note-textarea"
                aria-label={`${column} summary`}
                value={columnTexts[column] ?? ""}
                onChange={(event) => onChange(column, event.target.value)}
                rows={6}
                placeholder="Mark notes Correct in the Audit tab, or write your own summary here."
              />
            </div>
          );
        })}
      </div>
      <div className="row" style={{marginTop: 8, flexWrap: "wrap", gap: 8}}>
        <button type="button" className="primary" disabled={saving} onClick={onSave}>
          {saving ? "Saving…" : "Save column notes"}
        </button>
        <button type="button" onClick={copyAllColumnNotes}>
          {copyLabel}
        </button>
        {savedHint && <span className="note">{savedHint}</span>}
      </div>
    </div>
  );
}
