import {useEffect, useState} from "react";
import {VERDICT_LABELS, highlightNumbers, pagesOf} from "../utils/highlight.js";

export default function ClaimCard({
  claim,
  paper,
  active,
  onSelect,
  onVerdict,
  onDraftChange,
  correctionDraft,
  onCorrectionChange,
  onReverifyClaim,
  onDeleteWrongClaim,
  deletingClaim,
  reverifying,
  onAcceptAi,
  onRejectAi,
  onEditAiReview,
  onEvidenceClick,
  aiBusy,
}) {
  const pendingNewClaim = claim.origin === "grokbot_suggestion";
  const aiReview = claim.ai_review;
  const pendingAiReview = aiReview?.status === "pending";
  const [reviewEditText, setReviewEditText] = useState(aiReview?.suggested_fix || claim.text);
  useEffect(() => {
    setReviewEditText(aiReview?.suggested_fix || claim.text);
  }, [claim.id, aiReview?.suggested_fix, claim.text]);
  const addonBadge =
    claim.origin === "gap_review" ? (
      <span className="badge b-inf">Suggested add-on</span>
    ) : claim.origin === "column_refresh" ? (
      <span className="badge b-inf">AI revision</span>
    ) : null;
  const bulkBadge =
    claim.verdict_source === "bulk" ? <span className="badge b-inf">Bulk-accepted</span> : null;
  const grokbotBadge = pendingNewClaim ? (
    <span className="badge b-warn">AI revision · needs review</span>
  ) : pendingAiReview ? (
    <span className="badge b-warn">
      AI cross-check: {(aiReview.verdict || "pending").replaceAll("_", " ")} · {aiReview.confidence || "—"}
    </span>
  ) : aiReview ? (
    <span className="badge b-warn">
      AI cross-check: {(aiReview.verdict || "—").replaceAll("_", " ")} · {aiReview.confidence || "—"} ({aiReview.status})
    </span>
  ) : claim.verdict_source === "grokbot" ? (
    <span className="badge b-warn">AI cross-check · needs review</span>
  ) : null;
  let badge = null;
  let extra = null;

  if (claim.kind === "extract") {
    let supportBadge = null;
    const support = claim.quote_support || "unchecked";
    if (support === "supported") {
      supportBadge = <span className="badge b-ok">Quote supports note</span>;
    } else if (support === "partial") {
      supportBadge = <span className="badge b-warn">Quote partially supports note</span>;
    } else if (support === "unsupported") {
      supportBadge = <span className="badge b-bad">Quote does not support note</span>;
    }

    if (claim.verification_status === "not_found") {
      badge = (
        <>
          <span className="badge b-bad">Quote not found</span>
          {supportBadge}
        </>
      );
      extra = (
        <div className="alert bad">
          The AI cited “{claim.quote}”, but this text isn't in the paper. Suggested verdict: Wrong.
        </div>
      );
    } else {
      const loose = claim.verification_status === "verified_loose";
      badge = (
        <>
          <span className={`badge ${loose ? "b-warn" : "b-ok"}`}>
            Quote {loose ? "found (loose)" : "verified"} · p.{pagesOf(claim, paper).join(", ")}
          </span>
          {supportBadge}
        </>
      );
      extra = claim.quote ? <div className="quote">“{claim.quote}”</div> : null;
      if (support === "unsupported") {
        extra = (
          <>
            {extra}
            <div className="alert bad">
              The quote appears in the paper, but it does not support this note. Suggested verdict: Wrong
              or edit the note.
            </div>
          </>
        );
      } else if (support === "partial") {
        extra = (
          <>
            {extra}
            <div className="alert warn">
              The quote only partially supports this note — check numbers, comparisons, and hedges.
            </div>
          </>
        );
      }
    }
    if (claim.number_warnings?.length) {
      extra = (
        <>
          {extra}
          <div className="alert warn">
            Number{claim.number_warnings.length > 1 ? "s" : ""}{" "}
            {claim.number_warnings.join(", ")} in the note{" "}
            {claim.number_warnings.length > 1 ? "do" : "does"} not appear in the quote. Check it against
            the paper.
          </div>
        </>
      );
    }
  } else if (claim.kind === "inference") {
    badge = <span className="badge b-inf">AI inference</span>;
    extra = <div className="alert inf">{claim.rationale || ""}</div>;
  } else {
    badge = <span className="badge b-inf">Draft from your project</span>;
    extra = (
      <>
        <textarea
          aria-label="Edit draft"
          rows={10}
          value={claim.text}
          onClick={(e) => e.stopPropagation()}
          onChange={(e) => onDraftChange(claim.id, e.target.value)}
        />
        {claim.rationale ? (
          <div className="alert inf draft-rationale">{claim.rationale}</div>
        ) : null}
      </>
    );
  }

  const humanCorrected = Boolean(claim.original_ai_text);

  const body =
    claim.kind === "draft" ? null : (
      <>
        {humanCorrected && (
          <div className="ai-original">
            <span className="badge b-muted">Original (AI — wrong)</span>
            <p className="ai-original-text">{claim.original_ai_text}</p>
            {claim.original_ai_quote ? (
              <div className="quote muted">“{claim.original_ai_quote}”</div>
            ) : null}
          </div>
        )}
        {humanCorrected ? <span className="badge b-ok">Your correction</span> : null}
        <p dangerouslySetInnerHTML={{__html: highlightNumbers(claim.text)}} />
      </>
    );

  const showCorrection =
    claim.verdict === "wrong" && (claim.kind === "extract" || claim.kind === "inference");
  const draft = correctionDraft || {text: claim.text, quote: claim.quote || ""};

  return (
    <div
      className={`claim verdict-${claim.verdict || "pending"} ${active ? "active" : ""}`}
      role="button"
      tabIndex={0}
      onClick={() => onSelect(claim.id)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") onSelect(claim.id);
      }}
    >
      {addonBadge}
      {bulkBadge}
      {grokbotBadge}
      {claim.verdict_source === "grokbot_accepted" ? (
        <span className="badge b-ok">Accepted by reviewer</span>
      ) : claim.verdict_source === "human" ? (
        <span className="badge b-ok">Human verdict</span>
      ) : null}
      {claim.origin === "initial" ? <span className="badge b-muted">DeepSeek extracted</span> : null}
      {badge}
      {body}
      {extra}
      {aiReview ? (
        <section className="review-thread" aria-label="Review thread" onClick={(e) => e.stopPropagation()}>
          <header className="review-thread-header">
            <div>
              <strong>Review thread</strong>
              <span>AI cross-check</span>
            </div>
            <span className={`badge ${pendingAiReview ? "b-warn" : "b-muted"}`}>
              {pendingAiReview ? "Open · needs your decision" : aiReview.status}
            </span>
          </header>
          {aiReview.note ? <div className="alert inf">{aiReview.note}</div> : null}
          {aiReview.confidence_reason ? (
            <p className="note" style={{margin: 0}}>
              {aiReview.confidence_reason}
            </p>
          ) : null}
          {aiReview.evidence?.length ? (
            <div className="stack" style={{gap: 6}}>
              {aiReview.evidence.map((evidence, index) => (
                <button
                  type="button"
                  key={`${evidence.paragraph}-${index}`}
                  className="quote evidence-quote-btn"
                  onClick={() => {
                    onSelect(claim.id);
                    onEvidenceClick?.(claim.id, evidence);
                  }}
                >
                  Evidence · p.{evidence.page}, paragraph {(evidence.paragraph ?? 0) + 1}: “
                  {evidence.quote}”
                </button>
              ))}
            </div>
          ) : null}
          {aiReview.suggested_fix ? (
            <div className="alert warn">
              <b>Proposed revision</b>
              <div>
                <del>{claim.text}</del>
              </div>
              <div>
                <ins>{aiReview.suggested_fix}</ins>
              </div>
            </div>
          ) : null}
          {pendingAiReview ? (
            <>
              <label className="note" htmlFor={`ai-review-edit-${claim.id}`}>
                Edit note
              </label>
              <textarea
                id={`ai-review-edit-${claim.id}`}
                value={reviewEditText}
                onChange={(event) => setReviewEditText(event.target.value)}
                rows={3}
              />
              <div className="review-thread-actions">
                {onAcceptAi ? (
                  <button type="button" className="primary" disabled={aiBusy} onClick={() => onAcceptAi(claim.id)}>
                    Accept recommendation
                  </button>
                ) : null}
                {onRejectAi ? (
                  <button type="button" className="danger" disabled={aiBusy} onClick={() => onRejectAi(claim.id)}>
                    Reject recommendation
                  </button>
                ) : null}
                {onEditAiReview ? (
                  <button
                    type="button"
                    disabled={aiBusy || !reviewEditText.trim()}
                    onClick={() => onEditAiReview(claim.id, {text: reviewEditText})}
                  >
                    Save revision
                  </button>
                ) : null}
              </div>
            </>
          ) : (
            <span className="note">This recommendation has been {aiReview.status}.</span>
          )}
        </section>
      ) : null}
      {showCorrection && (
        <div className="correction" onClick={(e) => e.stopPropagation()}>
          <p className="note" style={{margin: "8px 0 6px"}}>
            Fix the note and paste an <b>exact quote</b> from the paper (use <b>Find quote</b> on the PDF).
          </p>
          <label className="note">Corrected note</label>
          <textarea
            aria-label="Corrected note"
            value={draft.text}
            onChange={(e) => onCorrectionChange(claim.id, {text: e.target.value, quote: draft.quote})}
            rows={3}
          />
          {claim.kind === "extract" && (
            <>
              <label className="note">Exact quote from paper</label>
              <textarea
                aria-label="Exact quote from paper"
                value={draft.quote}
                onChange={(e) => onCorrectionChange(claim.id, {text: draft.text, quote: e.target.value})}
                rows={3}
              />
            </>
          )}
          <div className="row" style={{marginTop: 8}}>
            <button
              type="button"
              className="primary"
              disabled={reverifying || (claim.kind === "extract" && !draft.quote.trim())}
              onClick={() => onReverifyClaim(claim.id, draft)}
            >
              {reverifying ? "Checking…" : "Check quote in paper"}
            </button>
          </div>
          {claim.verdict === "wrong" && claim.verification_status === "not_found" && claim.quote && (
            <div className="alert bad" style={{marginTop: 8}}>
              Quote still not found. Adjust the quote or mark Correct only if you accept the risk.
            </div>
          )}
        </div>
      )}
      {pendingNewClaim && (onAcceptAi || onRejectAi) ? (
        <section className="review-thread" aria-label="Review thread" onClick={(e) => e.stopPropagation()}>
          <header className="review-thread-header">
            <div>
              <strong>Review thread</strong>
              <span>AI revision suggestion</span>
            </div>
            <span className="badge b-warn">Open · needs your decision</span>
          </header>
          {claim.ai_suggestion?.reason ? (
            <div className="alert inf" style={{width: "100%"}}>
              {claim.ai_suggestion.checklist_item
                ? `${claim.ai_suggestion.checklist_item}: `
                : ""}
              {claim.ai_suggestion.reason}
            </div>
          ) : null}
          {(claim.ai_suggestion?.evidence || []).map((evidence, index) => (
            <button
              type="button"
              key={`${evidence.paragraph}-${index}`}
              className="quote evidence-quote-btn"
              style={{width: "100%", textAlign: "left"}}
              onClick={() => {
                onSelect(claim.id);
                onEvidenceClick?.(claim.id, evidence);
              }}
            >
              Evidence · p.{evidence.page}: “{evidence.quote}”
            </button>
          ))}
          {onAcceptAi ? (
            <button type="button" className="primary" disabled={aiBusy} onClick={() => onAcceptAi(claim.id)}>
              Accept revision
            </button>
          ) : null}
          {onRejectAi ? (
            <button type="button" className="danger" disabled={aiBusy} onClick={() => onRejectAi(claim.id)}>
              Reject revision
            </button>
          ) : null}
          <span className="note">Or edit the note and quote, then record your verdict below.</span>
        </section>
      ) : null}
      <div className="verdicts">
        {Object.entries(VERDICT_LABELS).map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={claim.verdict === value ? `sel-${value}` : ""}
            onClick={(e) => {
              e.stopPropagation();
              onVerdict(claim.id, value);
            }}
          >
            {label}
          </button>
        ))}
        {claim.verdict === "wrong" && onDeleteWrongClaim ? (
          <button
            type="button"
            className="danger"
            disabled={deletingClaim}
            onClick={(event) => {
              event.stopPropagation();
              onDeleteWrongClaim(claim.id);
            }}
          >
            {deletingClaim ? "Deleting…" : "Delete claim"}
          </button>
        ) : null}
      </div>
    </div>
  );
}
