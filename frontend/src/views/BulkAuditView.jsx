import {useCallback, useEffect, useMemo, useRef, useState} from "react";
import {Link} from "react-router-dom";
import {api} from "../api/client.js";
import {
  projectAuditProgressApi,
  projectAuditQueueApi,
  projectBulkAcceptApi,
  projectBulkAcceptPreviewApi,
  projectBulkAcceptUndoApi,
  projectClaimAiAcceptApi,
  projectClaimAiReviewEditApi,
  projectClaimAiRejectApi,
  projectPaperClaimApi,
  projectReviewCsv,
  projectReviewMd,
} from "../api/paths.js";
import {VERDICT_LABELS, highlightNumbers} from "../utils/highlight.js";

const RISK_LABELS = {
  quote_not_found: "Quote not found",
  unsupported: "Quote does not support note",
  partial_support: "Partial quote support",
  inference: "AI inference",
  number_warnings: "Numbers missing from quote",
  loose_quote: "Loose quote match",
  low_risk: "Low risk",
  new_claim_suggestion: "Missing claim suggestion",
  ai_review: "AI cross-check",
};

function ProgressPanel({progress}) {
  if (!progress) return null;
  const pct = progress.claim_count
    ? Math.round((progress.audited_count / progress.claim_count) * 100)
    : 0;
  return (
    <div className="card" style={{marginBottom: 16}}>
      <h2 style={{marginTop: 0}}>Audit progress</h2>
      <div className="sum">
        <div>
          <b>{progress.papers_complete}</b>/ {progress.paper_count} papers done
        </div>
        <div>
          <b>{progress.audited_count}</b>/ {progress.claim_count} notes audited
        </div>
        <div>
          <b>{progress.unaudited_count}</b>
          Remaining
        </div>
        <div>
          <b style={{color: "var(--ok)"}}>{progress.human_correct_count}</b>
          Reviewer-marked correct
        </div>
        <div>
          <b style={{color: "var(--inf)"}}>{progress.bulk_accepted_count}</b>
          Bulk-accepted
        </div>
        <div>
          <b>{progress.low_risk_pending_count}</b>
          Low-risk pending
        </div>
        <div>
          <b style={{color: "var(--warn, #b45309)"}}>{progress.ai_pending_review_count || 0}</b>
          Open AI cross-checks
        </div>
        <div>
          <b>{progress.ai_accepted_count || 0}</b>
          Recommendations accepted
        </div>
        <div>
          <b>{progress.ai_rejected_count || 0}</b>
          Recommendations rejected
        </div>
      </div>
      <div className="progress" style={{marginTop: 8}}>
        <div style={{width: `${pct}%`}} />
      </div>
      {progress.papers?.length ? (
        <div className="table-wrap" style={{marginTop: 12}}>
          <table>
            <thead>
              <tr>
                <th>Paper</th>
                <th>Progress</th>
                <th>Human ✓</th>
                <th>Bulk ✓</th>
                <th>Left</th>
              </tr>
            </thead>
            <tbody>
              {progress.papers.map((paper) => (
                <tr key={paper.paper_id}>
                  <td className="title-cell">
                    <b>{paper.title}</b>
                    {paper.complete ? (
                      <>
                        {" "}
                        <span className="badge b-ok">Done</span>
                      </>
                    ) : null}
                  </td>
                  <td>
                    {paper.audited_count} / {paper.claim_count}
                  </td>
                  <td>{paper.human_correct_count}</td>
                  <td>{paper.bulk_accepted_count}</td>
                  <td>{paper.unaudited_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}

export default function BulkAuditView({projectId, onPapersChange}) {
  const [progress, setProgress] = useState(null);
  const [queue, setQueue] = useState([]);
  const [index, setIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState(null);
  const [aiReviewPreview, setAiReviewPreview] = useState(null);
  const [aiBulkBatch, setAiBulkBatch] = useState(null);
  const [confirming, setConfirming] = useState(false);
  const [excludeBulk, setExcludeBulk] = useState(false);
  const [includeUnaudited, setIncludeUnaudited] = useState(false);
  const [filter, setFilter] = useState("all"); // all | ai_pending | unaudited
  const [confidenceFilter, setConfidenceFilter] = useState("all");
  const [verdictFilter, setVerdictFilter] = useState("all");
  const [failedSignalsOnly, setFailedSignalsOnly] = useState(false);
  const [editingAiReview, setEditingAiReview] = useState(false);
  const [reviewEditText, setReviewEditText] = useState("");

  const reload = useCallback(async () => {
    const [queueBody, progressBody] = await Promise.all([
      api(projectAuditQueueApi(projectId)),
      api(projectAuditProgressApi(projectId)),
    ]);
    setQueue(queueBody.items);
    setProgress(progressBody);
    setIndex((i) => Math.min(i, Math.max(0, queueBody.items.length - 1)));
  }, [projectId]);

  useEffect(() => {
    reload().catch((err) => setError(err.message || "Failed to load queue"));
  }, [reload]);

  const filteredQueue = useMemo(() => {
    return queue.filter((item) => {
      const review = item.ai_review || {};
      if (filter === "ai_pending" && !review.status && item.origin !== "grokbot_suggestion" && item.verdict_source !== "grokbot") return false;
      if (filter === "unaudited" && (item.verdict || item.origin === "grokbot_suggestion")) return false;
      if (confidenceFilter !== "all" && review.confidence !== confidenceFilter) return false;
      if (verdictFilter !== "all" && review.verdict !== verdictFilter) return false;
      if (
        failedSignalsOnly &&
        !["quote_exact", "numbers_found", "hedge_missing"].some((signal) => review.signals?.[signal] === false || (signal === "hedge_missing" && review.signals?.[signal] === true))
      ) return false;
      return true;
    });
  }, [queue, filter, confidenceFilter, verdictFilter, failedSignalsOnly]);

  const safeIndex = Math.min(index, Math.max(0, filteredQueue.length - 1));
  const current = filteredQueue[safeIndex] || null;
  useEffect(() => {
    setEditingAiReview(false);
    setReviewEditText(current?.ai_review?.suggested_fix || current?.text || "");
  }, [current?.id, current?.ai_review?.suggested_fix, current?.text]);
  const live = useRef({current, queue: filteredQueue, busy, confirming, index: safeIndex});
  live.current = {current, queue: filteredQueue, busy, confirming, index: safeIndex};

  const riskBadges = useMemo(() => {
    if (!current) return null;
    return (current.risk_reasons || []).map((reason) => (
      <span
        key={reason}
        className={`badge ${reason === "quote_not_found" || reason === "unsupported" ? "b-bad" : "b-warn"}`}
      >
        {RISK_LABELS[reason] || reason}
      </span>
    ));
  }, [current]);

  const setVerdict = useCallback(
    async (verdict) => {
      const {current: claim, busy: isBusy, queue: items} = live.current;
      if (!claim || isBusy) return;
      setBusy(true);
      setError("");
      try {
        await api(projectPaperClaimApi(projectId, claim.paper_id, claim.id), {
          method: "PUT",
          body: JSON.stringify({verdict}),
        });
        const nextQueue = items.filter((item) => item.id !== claim.id);
        setQueue(nextQueue);
        setIndex((i) => Math.min(i, Math.max(0, nextQueue.length - 1)));
        setProgress(await api(projectAuditProgressApi(projectId)));
        onPapersChange?.();
      } catch (err) {
        setError(err.message || "Could not save verdict");
      } finally {
        setBusy(false);
      }
    },
    [projectId, onPapersChange],
  );

  useEffect(() => {
    function onKey(event) {
      const state = live.current;
      if (event.target.matches("input, textarea, select, button")) return;
      if (state.confirming) return;
      const key = event.key.toLowerCase();
      if (key === "c") {
        event.preventDefault();
        setVerdict("correct");
      } else if (key === "w") {
        event.preventDefault();
        setVerdict("wrong");
      } else if (key === "u") {
        event.preventDefault();
        setVerdict("unsure");
      } else if (key === "j" || key === "arrowdown") {
        event.preventDefault();
        setIndex((i) => Math.min(i + 1, Math.max(0, state.queue.length - 1)));
      } else if (key === "k" || key === "arrowup") {
        event.preventDefault();
        setIndex((i) => Math.max(i - 1, 0));
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setVerdict]);

  async function loadPreview() {
    setError("");
    setConfirming(true);
    try {
      setPreview(await api(projectBulkAcceptPreviewApi(projectId)));
    } catch (err) {
      setError(err.message || "Preview failed");
      setConfirming(false);
    }
  }

  async function loadAiReviewPreview() {
    setError("");
    try {
      setAiReviewPreview(await api(`/api/projects/${projectId}/ai-reviews/bulk-accept/preview`));
    } catch (err) {
      setError(err.message || "AI review preview failed");
    }
  }

  async function confirmAiReviewBulkAccept() {
    if (!aiReviewPreview?.claims?.length || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await api(`/api/projects/${projectId}/ai-reviews/bulk-accept`, {
        method: "POST",
        body: JSON.stringify({claim_ids: aiReviewPreview.claims.map((claim) => claim.id)}),
      });
      setAiBulkBatch(result.batch_id);
      setAiReviewPreview(null);
      await reload();
      onPapersChange?.();
    } catch (err) {
      setError(err.message || "Bulk AI review acceptance failed");
    } finally {
      setBusy(false);
    }
  }

  async function undoAiReviewBulkAccept() {
    if (!aiBulkBatch || busy) return;
    setBusy(true);
    setError("");
    try {
      await api(`/api/projects/${projectId}/ai-reviews/bulk-accept/undo`, {
        method: "POST",
        body: JSON.stringify({batch_id: aiBulkBatch}),
      });
      setAiBulkBatch(null);
      await reload();
      onPapersChange?.();
    } catch (err) {
      setError(err.message || "Bulk AI review undo failed");
    } finally {
      setBusy(false);
    }
  }

  async function confirmBulkAccept() {
    if (!preview?.claims?.length) {
      setConfirming(false);
      setPreview(null);
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api(projectBulkAcceptApi(projectId), {
        method: "POST",
        body: JSON.stringify({claim_ids: preview.claims.map((c) => c.id)}),
      });
      setConfirming(false);
      setPreview(null);
      await reload();
      onPapersChange?.();
    } catch (err) {
      setError(err.message || "Bulk accept failed");
    } finally {
      setBusy(false);
    }
  }

  async function acceptAi(applySuggestedText = false) {
    const claim = live.current.current;
    if (!claim || busy) return;
    setBusy(true);
    setError("");
    try {
      await api(projectClaimAiAcceptApi(projectId, claim.id), {
        method: "POST",
        body: JSON.stringify({apply_suggested_text: applySuggestedText}),
      });
      await reload();
      onPapersChange?.();
    } catch (err) {
      setError(err.message || "Accept failed");
    } finally {
      setBusy(false);
    }
  }

  async function rejectAi() {
    const claim = live.current.current;
    if (!claim || busy) return;
    setBusy(true);
    setError("");
    try {
      await api(projectClaimAiRejectApi(projectId, claim.id), {method: "POST"});
      await reload();
      onPapersChange?.();
    } catch (err) {
      setError(err.message || "Reject failed");
    } finally {
      setBusy(false);
    }
  }

  const currentIsNewSuggestion = current?.origin === "grokbot_suggestion";
  const currentIsAiAudit = current?.ai_review?.status === "pending" || current?.verdict_source === "grokbot";

  async function saveAiReviewEdit() {
    if (!current || busy) return;
    setBusy(true);
    setError("");
    try {
      await api(projectClaimAiReviewEditApi(projectId, current.id), {
        method: "POST",
        body: JSON.stringify({text: reviewEditText}),
      });
      setEditingAiReview(false);
      await reload();
      onPapersChange?.();
    } catch (err) {
      setError(err.message || "Could not save AI review edit");
    } finally {
      setBusy(false);
    }
  }

  async function undoBulk() {
    if (!progress?.bulk_accepted_count) return;
    if (!confirm(`Undo ${progress.bulk_accepted_count} bulk-accepted note(s)?`)) return;
    setBusy(true);
    setError("");
    try {
      await api(projectBulkAcceptUndoApi(projectId), {
        method: "POST",
        body: JSON.stringify({}),
      });
      await reload();
      onPapersChange?.();
    } catch (err) {
      setError(err.message || "Undo failed");
    } finally {
      setBusy(false);
    }
  }

  const exportQuery = [
    excludeBulk ? "exclude_bulk=true" : "",
    includeUnaudited ? "include_unaudited=true" : "",
  ]
    .filter(Boolean)
    .join("&");
  const exportSuffix = exportQuery ? `?${exportQuery}` : "";

  return (
    <section className="stack">
      <ProgressPanel progress={progress} />

      <div className="card">
        <div className="row" style={{justifyContent: "space-between", alignItems: "flex-start"}}>
          <div>
            <h2 style={{marginTop: 0}}>Audit queue</h2>
            <p className="note" style={{marginTop: 0}}>
              Unaudited notes across all papers, riskiest first. Keys:{" "}
              <kbd>C</kbd> Correct · <kbd>W</kbd> Wrong · <kbd>U</kbd> Unsure · <kbd>J</kbd>/<kbd>K</kbd>{" "}
              next/prev
            </p>
          </div>
          <div className="row">
            <button type="button" className="primary" disabled={busy} onClick={loadPreview}>
              Propose low-risk accept…
            </button>
            <button type="button" disabled={busy} onClick={loadAiReviewPreview}>
              Review high-confidence recommendations…
            </button>
            {aiBulkBatch ? (
              <button type="button" disabled={busy} onClick={undoAiReviewBulkAccept}>
                Undo accepted recommendations
              </button>
            ) : null}
            <button
              type="button"
              disabled={busy || !progress?.bulk_accepted_count}
              onClick={undoBulk}
            >
              Undo bulk-accepted
            </button>
          </div>
        </div>

        {error ? <div className="error">{error}</div> : null}

        <div className="row" style={{gap: 8, marginBottom: 12, flexWrap: "wrap"}}>
          <button type="button" className={filter === "all" ? "primary" : ""} onClick={() => setFilter("all")}>
            All ({queue.length})
          </button>
          <button
            type="button"
            className={filter === "ai_pending" ? "primary" : ""}
            onClick={() => setFilter("ai_pending")}
          >
            Open review threads (
            {queue.filter((i) => i.ai_review?.status === "pending" || i.verdict_source === "grokbot" || i.origin === "grokbot_suggestion").length})
          </button>
          <button
            type="button"
            className={filter === "unaudited" ? "primary" : ""}
            onClick={() => setFilter("unaudited")}
          >
            Unaudited ({queue.filter((i) => !i.verdict && i.origin !== "grokbot_suggestion").length})
          </button>
          <label className="row note" style={{gap: 4}}>
            Confidence
            <select value={confidenceFilter} onChange={(event) => setConfidenceFilter(event.target.value)}>
              <option value="all">All</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </label>
          <label className="row note" style={{gap: 4}}>
            Cross-check result
            <select value={verdictFilter} onChange={(event) => setVerdictFilter(event.target.value)}>
              <option value="all">All</option>
              <option value="incorrect">Incorrect</option>
              <option value="not_found">Not found</option>
              <option value="partly_correct">Partly correct</option>
              <option value="correct">Correct</option>
            </select>
          </label>
          <label className="row note" style={{gap: 4}}>
            <input type="checkbox" checked={failedSignalsOnly} onChange={(event) => setFailedSignalsOnly(event.target.checked)} />
            Failed signals
          </label>
        </div>

        {aiReviewPreview ? (
          <div className="card" style={{marginTop: 12, background: "var(--bg)"}}>
            <h3 style={{marginTop: 0}}>Review recommendations</h3>
            <p className="note">
              Review the high-confidence recommendations with exact evidence and all claim numbers present.
              Accepting them records your decision as Correct; this action is reversible.
            </p>
            <p>{aiReviewPreview.count} eligible review(s)</p>
            {aiReviewPreview.claims.map((claim) => (
              <p key={claim.id} className="note">{claim.paper_title} · {claim.column}: {claim.text}</p>
            ))}
            <div className="row">
              <button type="button" className="primary" disabled={busy || !aiReviewPreview.count} onClick={confirmAiReviewBulkAccept}>
                Accept {aiReviewPreview.count} recommendations
              </button>
              <button type="button" disabled={busy} onClick={() => setAiReviewPreview(null)}>Cancel</button>
            </div>
          </div>
        ) : null}

        {confirming && preview ? (
          <div className="card" style={{marginTop: 12, background: "var(--bg)"}}>
            <h3 style={{marginTop: 0}}>Confirm bulk accept</h3>
            <p className="note">
              These {preview.count} notes have a verified quote and a <b>supported</b> support check (no number
              warnings). Nothing is saved until you confirm. They will be marked Correct as{" "}
              <b>bulk-accepted</b> (distinct from a per-claim human verdict) and can be undone later.
            </p>
            {preview.count === 0 ? (
              <p className="note">No low-risk notes right now.</p>
            ) : (
              <ul className="bulk-preview-list">
                {preview.claims.map((claim) => (
                  <li key={claim.id}>
                    <span className="note">
                      {claim.paper_title} · {claim.column}
                    </span>
                    <br />
                    {claim.text}
                  </li>
                ))}
              </ul>
            )}
            <div className="row" style={{marginTop: 12}}>
              <button
                type="button"
                className="primary"
                disabled={busy || preview.count === 0}
                onClick={confirmBulkAccept}
              >
                {busy ? "Saving…" : `Accept ${preview.count} as Correct`}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setConfirming(false);
                  setPreview(null);
                }}
              >
                Cancel
              </button>
            </div>
          </div>
        ) : null}

        {!filteredQueue.length ? (
          <p className="note" style={{marginBottom: 0}}>
            Queue empty for this filter — all matching notes are reviewed (or there are no papers yet).
          </p>
        ) : (
          <div className="queue-layout">
            <div className="queue-list" role="listbox" aria-label="Unaudited notes">
              {filteredQueue.map((item, i) => (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={i === safeIndex}
                  className={`queue-item ${i === safeIndex ? "active" : ""}`}
                  onClick={() => setIndex(i)}
                >
                  <span className="note">
                    {item.paper_title} · {item.column}
                    {item.ai_review?.status === "pending" || item.verdict_source === "grokbot" || item.origin === "grokbot_suggestion"
                      ? " · Open review thread"
                      : ""}
                    {item.risk_score ? ` · risk ${item.risk_score}` : ""}
                  </span>
                  <span className="queue-item-text">{item.text}</span>
                </button>
              ))}
            </div>
            {current ? (
              <div className={`queue-detail claim verdict-${current.verdict || "pending"} active`}>
                <div className="row" style={{justifyContent: "space-between"}}>
                  <div>
                    <span className="badge b-inf">{current.column}</span>
                    <span className="badge b-muted">{current.kind}</span>
                    {currentIsNewSuggestion ? (
                      <span className="badge b-warn">AI revision · needs review</span>
                    ) : null}
                    {currentIsAiAudit ? (
                      <span className="badge b-warn">
                        AI cross-check: {current.ai_review?.verdict?.replaceAll("_", " ") || "pending"} · {current.ai_review?.confidence || "—"}
                      </span>
                    ) : null}
                    {current.verdict_source === "grokbot_accepted" ? (
                      <span className="badge b-ok">Accepted by reviewer</span>
                    ) : current.verdict_source === "human" ? (
                      <span className="badge b-ok">Human verdict</span>
                    ) : null}
                    {current.origin === "initial" ? <span className="badge b-muted">DeepSeek extracted</span> : null}
                    {current.verdict_source === "human" ? (
                      <span className="badge b-ok">Human</span>
                    ) : null}
                    {riskBadges}
                  </div>
                  <Link className="link button" to={`/projects/${projectId}/papers/${current.paper_id}/audit`}>
                    Open paper / Edit
                  </Link>
                </div>
                <p className="note" style={{margin: "4px 0 8px"}}>
                  {current.paper_title}
                  {current.suggested_at ? ` · suggested ${current.suggested_at}` : ""}
                </p>
                <p dangerouslySetInnerHTML={{__html: highlightNumbers(current.text)}} />
                {current.quote ? <div className="quote">“{current.quote}”</div> : null}
                {currentIsAiAudit || currentIsNewSuggestion ? (
                  <section className="review-thread" aria-label="Review thread">
                    <header className="review-thread-header">
                      <div>
                        <strong>Review thread</strong>
                        <span>{currentIsAiAudit ? "AI cross-check" : "AI revision suggestion"}</span>
                      </div>
                      <span className="badge b-warn">Open · needs your decision</span>
                    </header>
                    {current.ai_review?.note ? (
                      <div className="alert inf">{current.ai_review.note}</div>
                    ) : null}
                    {current.ai_review?.confidence_reason ? (
                      <p className="note">{current.ai_review.confidence_reason}</p>
                    ) : null}
                    {current.ai_review?.signals ? (
                      <p className="note">
                        Checks: quote exact {String(current.ai_review.signals.quote_exact)} · numbers present {String(current.ai_review.signals.numbers_found)} · hedge missing {String(current.ai_review.signals.hedge_missing)}
                      </p>
                    ) : null}
                    {current.ai_review?.suggested_fix ? (
                      <div className="alert warn">
                        <b>Proposed revision</b>
                        <div><del>{current.text}</del></div>
                        <div><ins>{current.ai_review.suggested_fix}</ins></div>
                      </div>
                    ) : null}
                    {current.ai_suggestion?.note ? (
                      <div className="alert inf">{current.ai_suggestion.note}</div>
                    ) : null}
                    {current.ai_suggestion?.reason ? (
                      <div className="alert inf">
                        {current.ai_suggestion.checklist_item
                          ? `${current.ai_suggestion.checklist_item}: `
                          : ""}
                        {current.ai_suggestion.reason}
                      </div>
                    ) : null}
                    {current.ai_suggestion?.suggested_text ? (
                      <div className="alert warn">
                        Proposed note: {current.ai_suggestion.suggested_text}
                      </div>
                    ) : null}
                    {(current.ai_review?.evidence || current.ai_suggestion?.evidence)?.length
                      ? (current.ai_review?.evidence || current.ai_suggestion.evidence).map((ev, i) => (
                          <div key={i} className="quote">
                            Evidence p.{ev.page}: “{ev.quote}”
                          </div>
                        ))
                      : null}
                    <div className="review-thread-actions">
                      {currentIsNewSuggestion ? (
                        <>
                          <button type="button" className="primary" disabled={busy} onClick={() => acceptAi(false)}>
                            Accept revision
                          </button>
                          <button type="button" className="danger" disabled={busy} onClick={rejectAi}>
                            Reject revision
                          </button>
                          <Link className="link button" to={`/projects/${projectId}/papers/${current.paper_id}/audit`}>
                            Edit on paper
                          </Link>
                        </>
                      ) : (
                        <>
                          <button type="button" className="primary" disabled={busy} onClick={() => acceptAi(false)}>
                            Accept recommendation
                          </button>
                          {current.ai_suggestion?.suggested_text ? (
                            <button type="button" disabled={busy} onClick={() => acceptAi(true)}>
                              Accept and apply revision
                            </button>
                          ) : null}
                          <button type="button" className="danger" disabled={busy} onClick={rejectAi}>
                            Reject recommendation
                          </button>
                          <button type="button" disabled={busy} onClick={() => setEditingAiReview((value) => !value)}>
                            Edit note
                          </button>
                          {editingAiReview ? (
                            <div className="stack" style={{width: "100%"}}>
                              <textarea
                                aria-label="Edited AI review claim"
                                rows={3}
                                value={reviewEditText}
                                onChange={(event) => setReviewEditText(event.target.value)}
                              />
                              <button type="button" className="primary" disabled={busy || !reviewEditText.trim()} onClick={saveAiReviewEdit}>
                                Save revision
                              </button>
                            </div>
                          ) : null}
                        </>
                      )}
                    </div>
                  </section>
                ) : null}
                {current.rationale ? <div className="alert inf">{current.rationale}</div> : null}
                {current.number_warnings?.length ? (
                  <div className="alert warn">
                    Numbers {current.number_warnings.join(", ")} missing from quote.
                  </div>
                ) : null}
                {!currentIsNewSuggestion && !currentIsAiAudit ? (
                  <div className="verdicts">
                    {Object.entries(VERDICT_LABELS).map(([value, label]) => (
                      <button
                        key={value}
                        type="button"
                        disabled={busy}
                        className={current.verdict === value ? `sel-${value}` : ""}
                        onClick={() => setVerdict(value)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                ) : null}
                <p className="note" style={{marginBottom: 0}}>
                  {safeIndex + 1} of {filteredQueue.length}
                </p>
              </div>
            ) : null}
          </div>
        )}
      </div>

      <div className="card">
        <h2 style={{marginTop: 0}}>Export while unfinished</h2>
        <p className="note">
          Human Correct notes export unmarked. Bulk-accepted notes are tagged{" "}
          <code>[bulk-accepted]</code> so they never look hand-verified. Optionally exclude them, or include
          unaudited notes as <code>[unaudited]</code>.
        </p>
        <label className="row" style={{gap: 8, marginTop: 8}}>
          <input
            type="checkbox"
            checked={excludeBulk}
            onChange={(e) => setExcludeBulk(e.target.checked)}
          />
          Exclude bulk-accepted
        </label>
        <label className="row" style={{gap: 8}}>
          <input
            type="checkbox"
            checked={includeUnaudited}
            onChange={(e) => setIncludeUnaudited(e.target.checked)}
          />
          Include unaudited (labeled)
        </label>
        <div className="row" style={{marginTop: 12}}>
          <a className="button" href={`${projectReviewMd(projectId)}${exportSuffix}`}>
            Download review (Markdown)
          </a>
          <a className="button" href={`${projectReviewCsv(projectId)}${exportSuffix}`}>
            Download review (CSV)
          </a>
        </div>
      </div>
    </section>
  );
}
