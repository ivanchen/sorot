import {useCallback, useEffect, useMemo, useRef, useState} from "react";
import {Link} from "react-router-dom";
import {api} from "../api/client.js";
import {
  projectAuditProgressApi,
  projectAuditQueueApi,
  projectBulkAcceptApi,
  projectBulkAcceptPreviewApi,
  projectBulkAcceptUndoApi,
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
          Human correct
        </div>
        <div>
          <b style={{color: "var(--inf)"}}>{progress.bulk_accepted_count}</b>
          Bulk-accepted
        </div>
        <div>
          <b>{progress.low_risk_pending_count}</b>
          Low-risk pending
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
  const [confirming, setConfirming] = useState(false);
  const [excludeBulk, setExcludeBulk] = useState(false);
  const [includeUnaudited, setIncludeUnaudited] = useState(false);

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

  const current = queue[index] || null;
  const live = useRef({current, queue, busy, confirming, index});
  live.current = {current, queue, busy, confirming, index};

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

        {!queue.length ? (
          <p className="note" style={{marginBottom: 0}}>
            Queue empty — every note has a verdict (or you have no papers yet).
          </p>
        ) : (
          <div className="queue-layout">
            <div className="queue-list" role="listbox" aria-label="Unaudited notes">
              {queue.map((item, i) => (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={i === index}
                  className={`queue-item ${i === index ? "active" : ""}`}
                  onClick={() => setIndex(i)}
                >
                  <span className="note">
                    {item.paper_title} · {item.column}
                    {item.risk_score ? ` · risk ${item.risk_score}` : ""}
                  </span>
                  <span className="queue-item-text">{item.text}</span>
                </button>
              ))}
            </div>
            {current ? (
              <div className="queue-detail claim active">
                <div className="row" style={{justifyContent: "space-between"}}>
                  <div>
                    <span className="badge b-inf">{current.column}</span>
                    <span className="badge b-muted">{current.kind}</span>
                    {riskBadges}
                  </div>
                  <Link className="link button" to={`/projects/${projectId}/papers/${current.paper_id}/audit`}>
                    Open paper
                  </Link>
                </div>
                <p className="note" style={{margin: "4px 0 8px"}}>
                  {current.paper_title}
                </p>
                <p dangerouslySetInnerHTML={{__html: highlightNumbers(current.text)}} />
                {current.quote ? <div className="quote">“{current.quote}”</div> : null}
                {current.rationale ? <div className="alert inf">{current.rationale}</div> : null}
                {current.number_warnings?.length ? (
                  <div className="alert warn">
                    Numbers {current.number_warnings.join(", ")} missing from quote.
                  </div>
                ) : null}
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
                <p className="note" style={{marginBottom: 0}}>
                  {index + 1} of {queue.length}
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
