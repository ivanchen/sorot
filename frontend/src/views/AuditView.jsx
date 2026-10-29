import {useCallback, useEffect, useState} from "react";
import {api} from "../api/client.js";
import ClaimCard from "../components/ClaimCard.jsx";
import ColumnNotesPanel from "../components/ColumnNotesPanel.jsx";
import PaperViewer from "../components/PaperViewer.jsx";
import {
  autoColumnSummary,
  columnsReadyForReview,
  initialColumnTexts,
  paperColumns,
} from "../utils/columns.js";

export default function AuditView({paperId, onBackToLibrary, onFinish, onPaperMeta}) {
  const [paper, setPaper] = useState(null);
  const [activeClaimId, setActiveClaimId] = useState(null);
  const [draftTexts, setDraftTexts] = useState({});
  const [tab, setTab] = useState("audit");
  const [columnTexts, setColumnTexts] = useState({});
  const [columnDirty, setColumnDirty] = useState({});
  const [savingColumns, setSavingColumns] = useState(false);
  const [columnSavedHint, setColumnSavedHint] = useState("");
  const [correctionDrafts, setCorrectionDrafts] = useState({});
  const [reverifyingId, setReverifyingId] = useState(null);
  const [llmConfigured, setLlmConfigured] = useState(true);
  const [reviewing, setReviewing] = useState(false);
  const [reviewResult, setReviewResult] = useState(null);
  const [reviewError, setReviewError] = useState("");

  const syncAutoColumns = useCallback((claims, dirty, currentTexts, savedSummaries) => {
    const next = {...currentTexts};
    for (const column of paperColumns(claims)) {
      if (dirty[column]) continue;
      next[column] = savedSummaries?.[column] ?? autoColumnSummary(claims, column);
    }
    return next;
  }, []);

  const loadPaper = useCallback(async () => {
    const data = await api(`/api/papers/${paperId}`);
    setPaper(data);
    onPaperMeta?.(data);
    const drafts = {};
    data.claims.forEach((c) => {
      if (c.kind === "draft") drafts[c.id] = c.text;
    });
    setDraftTexts(drafts);
    setColumnTexts(initialColumnTexts(data));
    setColumnDirty({});
    setCorrectionDrafts({});
    if (data.claims.length) setActiveClaimId(data.claims[0].id);
  }, [paperId, onPaperMeta]);

  useEffect(() => {
    loadPaper();
  }, [loadPaper]);

  useEffect(() => {
    api("/api/status")
      .then((s) => setLlmConfigured(Boolean(s.llm_configured)))
      .catch(() => setLlmConfigured(false));
  }, []);

  if (!paper) return null;

  const activeClaim = paper.claims.find((c) => c.id === activeClaimId) || null;
  const claimsForRender = paper.claims.map((c) =>
    c.kind === "draft" && draftTexts[c.id] !== undefined ? {...c, text: draftTexts[c.id]} : c,
  );
  const columns = paperColumns(paper.claims);
  const total = paper.claims.length;
  const audited = paper.claims.filter((c) => c.verdict).length;
  const progressPct = total ? (audited / total) * 100 : 0;
  const allAudited = total > 0 && audited === total;
  const reviewReady = columnsReadyForReview(columns, columnTexts);

  async function setVerdict(claimId, verdict) {
    const claim = paper.claims.find((c) => c.id === claimId);
    const body = {verdict};
    if (claim?.kind === "draft" && draftTexts[claimId] !== undefined) {
      body.text = draftTexts[claimId];
    }
    const updated = await api(`/api/papers/${paper.id}/claims/${claimId}`, {
      method: "PUT",
      body: JSON.stringify(body),
    });
    setPaper((prev) => {
      const claims = prev.claims.map((c) => (c.id === claimId ? {...c, ...updated} : c));
      const nextPaper = {...prev, claims};
      setColumnTexts((texts) => syncAutoColumns(claims, columnDirty, texts, prev.column_summaries));
      return nextPaper;
    });
    if (verdict === "wrong") {
      const claim = paper.claims.find((c) => c.id === claimId);
      setCorrectionDrafts((prev) => ({
        ...prev,
        [claimId]: prev[claimId] || {text: claim?.text ?? "", quote: claim?.quote ?? ""},
      }));
    }
    setActiveClaimId(claimId);
  }

  function onCorrectionChange(claimId, draft) {
    setCorrectionDrafts((prev) => ({...prev, [claimId]: draft}));
  }

  async function reverifyClaim(claimId, draft) {
    setReverifyingId(claimId);
    try {
      const updated = await api(`/api/papers/${paper.id}/claims/${claimId}`, {
        method: "PUT",
        body: JSON.stringify({
          text: draft.text,
          quote: draft.quote,
          reverify: true,
        }),
      });
      setPaper((prev) => {
        const claims = prev.claims.map((c) => (c.id === claimId ? {...c, ...updated} : c));
        setColumnTexts((texts) => syncAutoColumns(claims, columnDirty, texts, prev.column_summaries));
        return {...prev, claims};
      });
      setCorrectionDrafts((prev) => ({
        ...prev,
        [claimId]: {text: updated.text, quote: updated.quote || ""},
      }));
      setActiveClaimId(claimId);
    } finally {
      setReverifyingId(null);
    }
  }

  function onDraftChange(claimId, text) {
    setDraftTexts((prev) => ({...prev, [claimId]: text}));
  }

  function onColumnChange(column, text) {
    setColumnDirty((prev) => ({...prev, [column]: true}));
    setColumnTexts((prev) => ({...prev, [column]: text}));
    setColumnSavedHint("");
  }

  async function runCompletenessReview() {
    setReviewing(true);
    setReviewError("");
    try {
      const payload = await api(`/api/papers/${paper.id}/completeness-review`, {
        method: "POST",
        body: JSON.stringify({summaries: columnTexts, add_suggestions: true}),
      });
      setPaper(payload.paper);
      setReviewResult({
        ...payload.review,
        added_count: payload.added_claim_ids.length,
      });
      if (payload.added_claim_ids.length) {
        setTab("audit");
        setActiveClaimId(payload.added_claim_ids[0]);
      }
    } catch (error) {
      setReviewError(error.message || "Completeness review failed");
    } finally {
      setReviewing(false);
    }
  }

  async function saveColumnNotes() {
    setSavingColumns(true);
    setColumnSavedHint("");
    try {
      const updated = await api(`/api/papers/${paper.id}/summaries`, {
        method: "PUT",
        body: JSON.stringify({summaries: columnTexts}),
      });
      setPaper(updated);
      setColumnDirty({});
      setColumnSavedHint("Saved");
    } finally {
      setSavingColumns(false);
    }
  }

  const paperWithDrafts = {...paper, claims: claimsForRender};

  return (
    <section>
      <div className="audit-tabs row" style={{marginBottom: 16}}>
        <button
          type="button"
          className={tab === "notes" ? "primary" : ""}
          onClick={() => setTab("notes")}
        >
          Your notes
        </button>
        <button
          type="button"
          className={tab === "audit" ? "primary" : ""}
          onClick={() => setTab("audit")}
        >
          Audit
        </button>
      </div>

      {tab === "audit" && (
        <div className="card tips" style={{marginBottom: 16}}>
          <b>How to audit (about 5 minutes per paper):</b>
          <ol>
            <li>Click a note on the left. The paper on the right jumps to the quote and highlights it.</li>
            <li>
              Check that the note matches the highlighted quote. Pay extra attention to{" "}
              <span className="num">numbers</span>.
            </li>
            <li>
              Mark it <b>Correct</b>, <b>Wrong</b>, or <b>Unsure</b>. If <b>Wrong</b>, fix the note and quote,
              then <b>Check quote in paper</b> before marking Correct.
            </li>
          </ol>
        </div>
      )}

      {tab === "notes" && (
        <div className="card tips" style={{marginBottom: 16}}>
          <b>Your notes:</b> Each column is one paragraph for export. It updates from <b>Correct</b> notes as
          you audit; edit and save when ready.
        </div>
      )}

      <div className="grid">
        <div>
          {tab === "audit" ? (
            <>
              <p className="pane-title">Notes (click a note to audit)</p>
              <div className="card" style={{marginBottom: 12}}>
                <div className="note">
                  {audited} of {total} notes audited
                </div>
                <div className="progress">
                  <div style={{width: `${progressPct}%`}} />
                </div>
                <div className="row">
                  <button
                    type="button"
                    className="primary"
                    disabled={audited < total}
                    onClick={() => onFinish(paperWithDrafts)}
                  >
                    Finish audit
                  </button>
                  <button type="button" onClick={onBackToLibrary}>
                    Back to library
                  </button>
                </div>
              </div>
              <div>
                {columns.map((column) => (
                  <div key={column} className="col">
                    <h3>{column}</h3>
                    {claimsForRender
                      .filter((c) => c.column === column)
                      .map((claim) => (
                        <ClaimCard
                          key={claim.id}
                          claim={claim}
                          paper={paperWithDrafts}
                          active={activeClaimId === claim.id}
                          onSelect={setActiveClaimId}
                          onVerdict={setVerdict}
                          onDraftChange={onDraftChange}
                          correctionDraft={correctionDrafts[claim.id]}
                          onCorrectionChange={onCorrectionChange}
                          onReverifyClaim={reverifyClaim}
                          reverifying={reverifyingId === claim.id}
                        />
                      ))}
                  </div>
                ))}
              </div>
            </>
          ) : (
            <>
              <p className="pane-title">Column answers</p>
              <div className="card" style={{marginBottom: 12}}>
                <div className="row">
                  <button type="button" onClick={onBackToLibrary}>
                    Back to library
                  </button>
                  <button
                    type="button"
                    className="primary"
                    disabled={audited < total}
                    onClick={() => onFinish(paperWithDrafts)}
                  >
                    Finish audit
                  </button>
                </div>
              </div>
              <ColumnNotesPanel
                columns={columns}
                claims={claimsForRender}
                columnTexts={columnTexts}
                onChange={onColumnChange}
                onSave={saveColumnNotes}
                saving={savingColumns}
                savedHint={columnSavedHint}
                allAudited={allAudited}
                reviewReady={reviewReady}
                llmConfigured={llmConfigured}
                onCompletenessReview={runCompletenessReview}
                reviewing={reviewing}
                reviewResult={reviewResult}
                reviewError={reviewError}
              />
            </>
          )}
        </div>
        <PaperViewer
          paper={paperWithDrafts}
          activeClaim={tab === "audit" && activeClaim ? claimsForRender.find((c) => c.id === activeClaim.id) : null}
          title={paper.title || paper.filename}
          onPaperUpdate={(updated) => {
            setPaper(updated);
            const drafts = {};
            updated.claims.forEach((c) => {
              if (c.kind === "draft") drafts[c.id] = c.text;
            });
            setDraftTexts((prev) => ({...prev, ...drafts}));
            setColumnTexts((texts) => syncAutoColumns(updated.claims, columnDirty, texts, updated.column_summaries));
          }}
        />
      </div>
    </section>
  );
}
