import {useEffect, useState} from "react";
import {api} from "../api/client.js";
import {
  projectPaperScreeningApi,
  projectPaperScreeningSuggestApi,
  projectScreeningSuggestionAcceptApi,
  projectScreeningSuggestionRejectApi,
} from "../api/paths.js";

const RELEVANCE_LABELS = {0: "Exclude", 1: "Peripheral", 2: "Supporting", 3: "Core"};

export default function PaperScreeningPanel({projectId, paper, llmConfigured, onPaperUpdate}) {
  const s = paper?.screening || {};
  const [options, setOptions] = useState(null);
  const [reason, setReason] = useState(s.relevance_reason || "");
  const [saving, setSaving] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/api/screening-options").then(setOptions).catch(() => setOptions(null));
  }, []);

  useEffect(() => {
    setReason(s.relevance_reason || "");
  }, [s.relevance_reason, paper?.id]);

  if (!paper || !options) return null;

  async function patchScreening(body) {
    setSaving(true);
    setError("");
    try {
      const updated = await api(projectPaperScreeningApi(projectId, paper.id), {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      onPaperUpdate?.(updated);
    } catch (err) {
      setError(err.message || "Could not save screening");
    } finally {
      setSaving(false);
    }
  }

  function onVenueChange(event) {
    const venue = event.target.value;
    patchScreening({venue, apply_venue_defaults: Boolean(venue)});
  }

  function toggleCategory(catId) {
    const current = s.categories || [];
    const categories = current.includes(catId) ? current.filter((c) => c !== catId) : [...current, catId];
    patchScreening({categories});
  }

  async function suggestWithAi() {
    setSuggesting(true);
    setError("");
    try {
      const updated = await api(projectPaperScreeningSuggestApi(projectId, paper.id), {method: "POST"});
      onPaperUpdate?.(updated);
    } catch (err) {
      setError(err.message || "AI screening failed");
    } finally {
      setSuggesting(false);
    }
  }

  async function acceptScreeningAi() {
    setSaving(true);
    setError("");
    try {
      const updated = await api(projectScreeningSuggestionAcceptApi(projectId, paper.id), {
        method: "POST",
      });
      onPaperUpdate?.(updated);
    } catch (err) {
      setError(err.message || "Could not accept AI suggestion");
    } finally {
      setSaving(false);
    }
  }

  async function rejectScreeningAi() {
    setSaving(true);
    setError("");
    try {
      const updated = await api(projectScreeningSuggestionRejectApi(projectId, paper.id), {
        method: "POST",
      });
      onPaperUpdate?.(updated);
    } catch (err) {
      setError(err.message || "Could not reject AI suggestion");
    } finally {
      setSaving(false);
    }
  }

  const aiScreen = s.ai_suggestion;
  const busy = saving || suggesting;

  return (
    <details className="paper-screening-panel card" open>
      <summary>
        Screening
        <span className="note">
          {s.decision
            ? ` · ${s.decision}`
            : " · no decision yet"}
          {s.relevance != null ? ` · relevance ${s.relevance}` : ""}
          {busy ? " · saving…" : ""}
        </span>
      </summary>
      <p className="note" style={{margin: "8px 0 10px"}}>
        Same fields as the audit list — edit Core / Backup here so you do not have to bounce back.
      </p>
      {error ? <div className="alert bad">{error}</div> : null}
      {aiScreen?.decision && aiScreen?.status === "pending" ? (
        <div className="row" style={{marginBottom: 8, gap: 8, flexWrap: "wrap"}}>
          <span className="badge b-warn">
            AI suggests: {aiScreen.decision}
            {aiScreen.confidence ? ` (${aiScreen.confidence})` : ""}
          </span>
          <button
            type="button"
            className="small primary"
            disabled={busy || Boolean(s.decision)}
            title={s.decision ? "A human screening decision already exists." : ""}
            onClick={acceptScreeningAi}
          >
            Accept AI
          </button>
          <button type="button" className="small" disabled={busy} onClick={rejectScreeningAi}>
            Reject
          </button>
        </div>
      ) : null}
      <div className="paper-screening-grid">
        <label className="note">
          Decision
          <select
            className="screening-select"
            value={s.decision || ""}
            disabled={busy}
            onChange={(e) => patchScreening({decision: e.target.value})}
          >
            {options.decision.map((d) => (
              <option key={d.id || "none"} value={d.id}>
                {d.label}
              </option>
            ))}
          </select>
        </label>
        <label className="note">
          Relevance
          <select
            className="screening-select"
            value={s.relevance ?? ""}
            disabled={busy}
            onChange={(e) => {
              const raw = e.target.value;
              patchScreening({relevance: raw === "" ? null : Number(raw)});
            }}
          >
            <option value="">—</option>
            {options.relevance.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </select>
        </label>
        <label className="note">
          Venue
          <select
            className="screening-select"
            value={s.venue || ""}
            disabled={busy}
            onChange={onVenueChange}
          >
            <option value="">—</option>
            {options.venues.map((v) => (
              <option key={v.id} value={v.id}>
                {v.label}
              </option>
            ))}
          </select>
        </label>
        <label className="note">
          Trusted vis venue?
          <select
            className="screening-select"
            value={s.venue_trusted || ""}
            disabled={busy}
            onChange={(e) => patchScreening({venue_trusted: e.target.value})}
          >
            <option value="">—</option>
            {options.venue_trusted.map((v) => (
              <option key={v.id} value={v.id}>
                {v.label}
              </option>
            ))}
          </select>
        </label>
        <label className="note">
          Peer-reviewed?
          <select
            className="screening-select"
            value={s.peer_reviewed || ""}
            disabled={busy}
            onChange={(e) => patchScreening({peer_reviewed: e.target.value})}
          >
            <option value="">—</option>
            {options.peer_reviewed.map((v) => (
              <option key={v.id} value={v.id}>
                {v.label}
              </option>
            ))}
          </select>
        </label>
        <div className="note">
          Basis
          <div className="screening-basis-tag" style={{marginTop: 6}}>
            {s.relevance_basis || "none"}
          </div>
          {s.relevance != null ? (
            <div className="note" style={{marginTop: 4}}>
              {RELEVANCE_LABELS[s.relevance] || s.relevance}
            </div>
          ) : null}
        </div>
      </div>
      {s.venue === "other" ? (
        <label className="note" style={{display: "block", marginTop: 8}}>
          Venue name
          <input
            type="text"
            className="screening-other"
            placeholder="Venue name"
            defaultValue={s.venue_other || ""}
            disabled={busy}
            onBlur={(e) => {
              const value = e.target.value.trim();
              if (value !== (s.venue_other || "")) patchScreening({venue_other: value});
            }}
          />
        </label>
      ) : null}
      <div className="note" style={{marginTop: 10}}>
        Categories
        <div className="screening-cats" style={{maxWidth: "none", marginTop: 6}}>
          {options.categories.map((cat) => (
            <label key={cat.id} className="screening-cat">
              <input
                type="checkbox"
                checked={(s.categories || []).includes(cat.id)}
                disabled={busy}
                onChange={() => toggleCategory(cat.id)}
              />
              {cat.label}
            </label>
          ))}
        </div>
      </div>
      <label className="note" style={{display: "block", marginTop: 10}}>
        Relevance to your question
        <textarea
          className="screening-reason"
          style={{width: "100%", minWidth: 0, marginTop: 6}}
          rows={3}
          value={reason}
          disabled={busy}
          placeholder="How this paper connects to your research question"
          onChange={(e) => setReason(e.target.value)}
          onBlur={() => {
            const value = reason.trim();
            if (value !== (s.relevance_reason || "")) patchScreening({relevance_reason: value});
          }}
        />
      </label>
      {llmConfigured ? (
        <div className="row" style={{marginTop: 10}}>
          <button type="button" className="small" disabled={busy} onClick={suggestWithAi}>
            {suggesting ? "AI…" : "Suggest with AI"}
          </button>
        </div>
      ) : null}
    </details>
  );
}
