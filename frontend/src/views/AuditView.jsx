import {useCallback, useEffect, useMemo, useState} from "react";
import {api} from "../api/client.js";
import ClaimCard from "../components/ClaimCard.jsx";
import ColumnNotesPanel from "../components/ColumnNotesPanel.jsx";
import PaperScreeningPanel from "../components/PaperScreeningPanel.jsx";
import PaperViewer from "../components/PaperViewer.jsx";
import {
  autoColumnSummary,
  columnsReadyForReview,
  initialColumnTexts,
  paperColumns,
} from "../utils/columns.js";

import {
  projectClaimAiAcceptApi,
  projectClaimAiReviewEditApi,
  projectClaimAiRejectApi,
  projectPaperApi,
  projectPaperClaimApi,
  projectPaperColumnRefreshApi,
} from "../api/paths.js";

const AI_VERDICT_RISK = {
  incorrect: 0,
  not_found: 1,
  partly_correct: 2,
  correct: 3,
};

const CONFIDENCE_RISK = {
  low: 0,
  medium: 1,
  high: 2,
};

function isAiPendingClaim(claim) {
  return (
    claim.ai_review?.status === "pending" ||
    claim.origin === "grokbot_suggestion" ||
    claim.verdict_source === "grokbot"
  );
}

function claimRiskRank(claim) {
  const verdict = claim.ai_review?.verdict || (claim.origin === "grokbot_suggestion" ? "not_found" : "");
  const confidence = claim.ai_review?.confidence || "medium";
  const verdictRank = AI_VERDICT_RISK[verdict] ?? 99;
  const confidenceRank = CONFIDENCE_RISK[confidence] ?? 1;
  return verdictRank * 10 + confidenceRank;
}

function sortClaimsForAudit(claims) {
  return [...claims].sort((a, b) => {
    const aPending = isAiPendingClaim(a);
    const bPending = isAiPendingClaim(b);
    if (aPending && bPending) return claimRiskRank(a) - claimRiskRank(b);
    if (aPending !== bPending) return aPending ? -1 : 1;
    return 0;
  });
}

function claimMatchesFilters(claim, {filter, confidenceFilter, verdictFilter}) {
  if (filter === "ai_pending" && !isAiPendingClaim(claim)) return false;
  if (confidenceFilter !== "all") {
    if (claim.ai_review?.confidence !== confidenceFilter) return false;
  }
  if (verdictFilter !== "all") {
    if (claim.ai_review?.verdict !== verdictFilter) return false;
  }
  return true;
}

export default function AuditView({projectId, paperId, onBackToLibrary, onFinish, onPaperMeta}) {
  const [paper, setPaper] = useState(null);
  const [activeClaimId, setActiveClaimId] = useState(null);
  const [evidenceFocusQuote, setEvidenceFocusQuote] = useState(null);
  const [draftTexts, setDraftTexts] = useState({});
  const [tab, setTab] = useState("audit");
  const [columnTexts, setColumnTexts] = useState({});
  const [columnDirty, setColumnDirty] = useState({});
  const [savingColumns, setSavingColumns] = useState(false);
  const [columnSavedHint, setColumnSavedHint] = useState("");
  const [correctionDrafts, setCorrectionDrafts] = useState({});
  const [reverifyingId, setReverifyingId] = useState(null);
  const [deletingClaimId, setDeletingClaimId] = useState(null);
  const [claimActionError, setClaimActionError] = useState("");
  const [llmConfigured, setLlmConfigured] = useState(true);
  const [reviewing, setReviewing] = useState(false);
  const [reviewResult, setReviewResult] = useState(null);
  const [reviewError, setReviewError] = useState("");
  const [refreshingColumn, setRefreshingColumn] = useState(null);
  const [columnRefreshError, setColumnRefreshError] = useState("");
  const [aiBusyId, setAiBusyId] = useState(null);
  const [filter, setFilter] = useState("all");
  const [confidenceFilter, setConfidenceFilter] = useState("all");
  const [verdictFilter, setVerdictFilter] = useState("all");

  const syncAutoColumns = useCallback((claims, dirty, currentTexts, savedSummaries) => {
    const next = {...currentTexts};
    for (const column of paperColumns(claims)) {
      if (dirty[column]) continue;
      next[column] = savedSummaries?.[column] ?? autoColumnSummary(claims, column);
    }
    return next;
  }, []);

  const applyPaperPayload = useCallback(
    (data, {resetSelection = false} = {}) => {
      setPaper(data);
      onPaperMeta?.(data);
      const drafts = {};
      const reason = (data.screening?.relevance_reason || "").trim();
      data.claims.forEach((c) => {
        if (c.kind === "draft") drafts[c.id] = reason || c.text;
      });
      setDraftTexts(drafts);
      setColumnTexts(initialColumnTexts(data));
      setColumnDirty({});
      setCorrectionDrafts({});
      setActiveClaimId((prev) => {
        if (!resetSelection && prev && data.claims.some((c) => c.id === prev)) return prev;
        return data.claims[0]?.id ?? null;
      });
    },
    [onPaperMeta],
  );

  const loadPaper = useCallback(
    async ({resetSelection = false} = {}) => {
      const data = await api(projectPaperApi(projectId, paperId));
      applyPaperPayload(data, {resetSelection});
    },
    [projectId, paperId, applyPaperPayload],
  );

  useEffect(() => {
    loadPaper({resetSelection: true});
  }, [loadPaper]);

  useEffect(() => {
    function refetchIfVisible() {
      if (document.visibilityState === "hidden") return;
      loadPaper({resetSelection: false});
    }
    function onFocus() {
      loadPaper({resetSelection: false});
    }
    document.addEventListener("visibilitychange", refetchIfVisible);
    window.addEventListener("focus", onFocus);
    return () => {
      document.removeEventListener("visibilitychange", refetchIfVisible);
      window.removeEventListener("focus", onFocus);
    };
  }, [loadPaper]);

  useEffect(() => {
    api("/api/status")
      .then((s) => setLlmConfigured(Boolean(s.llm_configured)))
      .catch(() => setLlmConfigured(false));
  }, []);

  const filterState = useMemo(
    () => ({filter, confidenceFilter, verdictFilter}),
    [filter, confidenceFilter, verdictFilter],
  );

  const claimsForRender = useMemo(() => {
    if (!paper) return [];
    return paper.claims.map((c) =>
      c.kind === "draft" && draftTexts[c.id] !== undefined ? {...c, text: draftTexts[c.id]} : c,
    );
  }, [paper, draftTexts]);

  const filteredClaims = useMemo(() => {
    return sortClaimsForAudit(claimsForRender.filter((c) => claimMatchesFilters(c, filterState)));
  }, [claimsForRender, filterState]);

  const aiPendingCount = useMemo(
    () => claimsForRender.filter(isAiPendingClaim).length,
    [claimsForRender],
  );

  if (!paper) return null;

  const activeClaim = paper.claims.find((c) => c.id === activeClaimId) || null;
  const columns = paperColumns(paper.claims);
  const countable = paper.claims.filter((c) => c.origin !== "grokbot_suggestion");
  const total = countable.length;
  const audited = countable.filter((c) => c.verdict).length;
  const progressPct = total ? (audited / total) * 100 : 0;
  const allAudited = total > 0 && audited === total;
  const reviewReady = columnsReadyForReview(columns, columnTexts);

  function selectClaim(claimId) {
    setActiveClaimId(claimId);
    setEvidenceFocusQuote(null);
  }

  function onEvidenceClick(claimId, evidence) {
    setActiveClaimId(claimId);
    setEvidenceFocusQuote(evidence?.quote || null);
  }

  async function refreshColumn(column) {
    setColumnRefreshError("");
    setRefreshingColumn(column);
    try {
      const updated = await api(projectPaperColumnRefreshApi(projectId, paper.id, column), {
        method: "POST",
      });
      setPaper(updated);
      setCorrectionDrafts({});
      setColumnTexts(initialColumnTexts(updated));
      setColumnDirty({});
      const firstNew = updated.claims.find((c) => c.column === column);
      if (firstNew) selectClaim(firstNew.id);
    } catch (error) {
      setColumnRefreshError(error.message || "Could not refresh this column.");
    } finally {
      setRefreshingColumn(null);
    }
  }

  async function setVerdict(claimId, verdict) {
    const claim = paper.claims.find((c) => c.id === claimId);
    const body = {verdict};
    if (claim?.kind === "draft" && draftTexts[claimId] !== undefined) {
      body.text = draftTexts[claimId];
    }
    const updated = await api(projectPaperClaimApi(projectId, paper.id, claimId), {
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
    selectClaim(claimId);
  }

  async function acceptAiSuggestion(claimId) {
    setAiBusyId(claimId);
    try {
      const updated = await api(projectClaimAiAcceptApi(projectId, claimId), {
        method: "POST",
        body: JSON.stringify({}),
      });
      setPaper((prev) => {
        const claims = prev.claims.map((c) => (c.id === claimId ? {...c, ...updated} : c));
        setColumnTexts((texts) => syncAutoColumns(claims, columnDirty, texts, prev.column_summaries));
        return {...prev, claims};
      });
    } finally {
      setAiBusyId(null);
    }
  }

  async function rejectAiSuggestion(claimId) {
    setAiBusyId(claimId);
    try {
      const result = await api(projectClaimAiRejectApi(projectId, claimId), {method: "POST"});
      setPaper((prev) => {
        const claims = result.deleted
          ? prev.claims.filter((c) => c.id !== claimId)
          : prev.claims.map((c) => (c.id === claimId ? {...c, ...result} : c));
        setColumnTexts((texts) => syncAutoColumns(claims, columnDirty, texts, prev.column_summaries));
        return {...prev, claims};
      });
      if (result.deleted && activeClaimId === claimId) {
        setActiveClaimId(null);
        setEvidenceFocusQuote(null);
      }
    } finally {
      setAiBusyId(null);
    }
  }

  async function editAiReview(claimId, changes) {
    setAiBusyId(claimId);
    try {
      const updated = await api(projectClaimAiReviewEditApi(projectId, claimId), {
        method: "POST",
        body: JSON.stringify(changes),
      });
      setPaper((prev) => ({
        ...prev,
        claims: prev.claims.map((claim) => (claim.id === claimId ? {...claim, ...updated} : claim)),
      }));
    } finally {
      setAiBusyId(null);
    }
  }

  function onCorrectionChange(claimId, draft) {
    setCorrectionDrafts((prev) => ({...prev, [claimId]: draft}));
  }

  async function reverifyClaim(claimId, draft) {
    setReverifyingId(claimId);
    try {
      const updated = await api(projectPaperClaimApi(projectId, paper.id, claimId), {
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
      selectClaim(claimId);
    } finally {
      setReverifyingId(null);
    }
  }

  async function deleteWrongClaim(claimId) {
    if (!window.confirm("Delete this claim marked Wrong? This cannot be undone.")) return;
    setDeletingClaimId(claimId);
    setClaimActionError("");
    try {
      const result = await api(projectPaperClaimApi(projectId, paper.id, claimId), {
        method: "DELETE",
      });
      setPaper((prev) => {
        const claims = prev.claims.filter((claim) => claim.id !== claimId);
        setColumnTexts((texts) => syncAutoColumns(claims, columnDirty, texts, prev.column_summaries));
        return {...prev, claims};
      });
      setActiveClaimId((activeId) => {
        if (activeId !== claimId) return activeId;
        const nextClaim = paper.claims.find((claim) => claim.id !== claimId);
        return nextClaim?.id ?? null;
      });
      onPaperMeta?.({...paper, ...result.paper});
      setCorrectionDrafts((drafts) => {
        const next = {...drafts};
        delete next[claimId];
        return next;
      });
    } catch (error) {
      setClaimActionError(error.message || "Could not delete claim.");
    } finally {
      setDeletingClaimId(null);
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
      const payload = await api(`${projectPaperApi(projectId, paper.id)}/completeness-review`, {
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
        selectClaim(payload.added_claim_ids[0]);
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
      const updated = await api(`${projectPaperApi(projectId, paper.id)}/summaries`, {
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
  const displayColumns =
    filter === "all" && confidenceFilter === "all" && verdictFilter === "all"
      ? columns
      : columns.filter((column) => filteredClaims.some((c) => c.column === column));

  return (
    <section className="audit-view">
      <div className="audit-toolbar card">
        <div className="audit-tabs row">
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
        <div className="audit-toolbar-meta">
          <span className="note">
            {audited} / {total} audited
            {aiPendingCount ? ` · ${aiPendingCount} AI pending` : ""}
          </span>
          <div className="progress audit-progress">
            <div style={{width: `${progressPct}%`}} />
          </div>
        </div>
        <div className="row audit-toolbar-actions">
          <button type="button" onClick={onBackToLibrary}>
            Back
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

      <PaperScreeningPanel
        projectId={projectId}
        paper={paper}
        llmConfigured={llmConfigured}
        onPaperUpdate={async (updated) => {
          // Screening endpoints return paper_summary (no claims). Reload detail,
          // and keep So what draft in sync if only screening changed.
          onPaperMeta?.(updated);
          await loadPaper({resetSelection: false});
        }}
      />

      <details className="audit-tips">
        <summary>{tab === "audit" ? "How to audit" : "About column notes"}</summary>
        {tab === "audit" ? (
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
        ) : (
          <p className="note" style={{margin: "8px 0 0"}}>
            Each column is one paragraph for export. Text updates from <b>Correct</b> notes; edit and save when
            ready. The PDF stays open on the right for reference.
          </p>
        )}
      </details>

      <div className="grid audit-grid">
        <div className="audit-pane">
          {tab === "audit" ? (
            <>
              <p className="pane-title">Notes (click a note to audit)</p>
              <div className="audit-claim-filters">
                <button
                  type="button"
                  className={filter === "all" ? "primary small" : "small"}
                  onClick={() => setFilter("all")}
                >
                  All
                </button>
                <button
                  type="button"
                  className={filter === "ai_pending" ? "primary small" : "small"}
                  onClick={() => setFilter("ai_pending")}
                >
                  AI pending ({aiPendingCount})
                </button>
                <label className="note">
                  Confidence
                  <select
                    value={confidenceFilter}
                    onChange={(event) => setConfidenceFilter(event.target.value)}
                  >
                    <option value="all">All</option>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                </label>
                <label className="note">
                  Grokbot verdict
                  <select
                    value={verdictFilter}
                    onChange={(event) => setVerdictFilter(event.target.value)}
                  >
                    <option value="all">All</option>
                    <option value="incorrect">Incorrect</option>
                    <option value="not_found">Not found</option>
                    <option value="partly_correct">Partly correct</option>
                    <option value="correct">Correct</option>
                  </select>
                </label>
              </div>
              {columnRefreshError ? <div className="alert bad">{columnRefreshError}</div> : null}
              {claimActionError ? <div className="alert bad">{claimActionError}</div> : null}
              <div>
                {displayColumns.map((column) => {
                  const columnClaims = sortClaimsForAudit(
                    filteredClaims.filter((c) => c.column === column),
                  );
                  return (
                    <div key={column} className="col">
                      <div className="col-head">
                        <h3>{column}</h3>
                        {llmConfigured ? (
                          <button
                            type="button"
                            className="small"
                            disabled={Boolean(refreshingColumn)}
                            onClick={() => refreshColumn(column)}
                          >
                            {refreshingColumn === column ? "Asking AI…" : "Suggest again with AI"}
                          </button>
                        ) : null}
                      </div>
                      {columnClaims.map((claim) => (
                        <ClaimCard
                          key={claim.id}
                          claim={claim}
                          paper={paperWithDrafts}
                          active={activeClaimId === claim.id}
                          onSelect={selectClaim}
                          onVerdict={setVerdict}
                          onDraftChange={onDraftChange}
                          correctionDraft={correctionDrafts[claim.id]}
                          onCorrectionChange={onCorrectionChange}
                          onReverifyClaim={reverifyClaim}
                          onDeleteWrongClaim={claim.verdict === "wrong" ? deleteWrongClaim : null}
                          deletingClaim={deletingClaimId === claim.id}
                          reverifying={reverifyingId === claim.id}
                          onAcceptAi={acceptAiSuggestion}
                          onRejectAi={rejectAiSuggestion}
                          onEditAiReview={editAiReview}
                          onEvidenceClick={onEvidenceClick}
                          aiBusy={aiBusyId === claim.id}
                        />
                      ))}
                    </div>
                  );
                })}
                {!filteredClaims.length ? (
                  <p className="note">No notes match these filters.</p>
                ) : null}
              </div>
            </>
          ) : (
            <>
              <p className="pane-title">Column answers</p>
              <ColumnNotesPanel
                paperTitle={paper.title || paper.filename}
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
          projectId={projectId}
          paper={paperWithDrafts}
          activeClaim={
            tab === "audit" && activeClaim
              ? claimsForRender.find((c) => c.id === activeClaim.id)
              : null
          }
          evidenceFocusQuote={tab === "audit" ? evidenceFocusQuote : null}
          title={paper.title || paper.filename}
          onPaperUpdate={(updated) => {
            setPaper(updated);
            const drafts = {};
            updated.claims.forEach((c) => {
              if (c.kind === "draft") drafts[c.id] = c.text;
            });
            setDraftTexts((prev) => ({...prev, ...drafts}));
            setColumnTexts((texts) =>
              syncAutoColumns(updated.claims, columnDirty, texts, updated.column_summaries),
            );
          }}
        />
      </div>
    </section>
  );
}
