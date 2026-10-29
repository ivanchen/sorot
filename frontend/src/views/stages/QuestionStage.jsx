import {useEffect, useMemo, useState} from "react";
import {api} from "../../api/client.js";
import {projectLockQuestionApi, projectQuestionApi} from "../../api/paths.js";

const QUESTION_SECTIONS = [
  {
    key: "why",
    label: "Background and Motivation",
    hint: "Who is affected, and what is missing today.",
    rows: 6,
  },
  {
    key: "rq",
    label: "Research Question",
    hint: "One question a result could answer.",
    rows: 5,
  },
  {
    key: "plan",
    label: "Project Type and Plan",
    hint: "Design, task, IVs/DVs, sample, platform.",
    rows: 7,
  },
  {
    key: "hyp",
    label: "Hypothesis",
    hint: "What direction do you expect?",
    rows: 4,
  },
  {
    key: "validation",
    label: "Validation",
    hint: "Pilot, main study, and what counts as success this semester.",
    rows: 6,
  },
  {
    key: "falsify",
    label: "What result would show you are wrong?",
    hint: "Decide before you see data.",
    rows: 4,
  },
];

const KEY_LABELS = Object.fromEntries(QUESTION_SECTIONS.map((s) => [s.key, s.label]));

function emptyDraft(q) {
  return {
    why: q?.why ?? "",
    rq: q?.rq ?? "",
    plan: q?.plan ?? "",
    hyp: q?.hyp ?? "",
    validation: q?.validation ?? "",
    falsify: q?.falsify ?? "",
  };
}

export default function QuestionStage({project, onProjectUpdate}) {
  const q = project.question;
  const locked = Boolean(q.locked_at);
  const [editing, setEditing] = useState(false);
  const [reason, setReason] = useState("");
  const [draft, setDraft] = useState(() => emptyDraft(q));
  const [busyAction, setBusyAction] = useState(null);
  const [notice, setNotice] = useState(null);

  function showNotice(kind, text) {
    setNotice({kind, text});
    if (kind === "ok") {
      window.clearTimeout(showNotice._hideTimer);
      showNotice._hideTimer = window.setTimeout(() => setNotice(null), 5000);
    }
  }

  useEffect(() => {
    setDraft(emptyDraft(project.question));
  }, [project.id, project.question]);

  const filledCount = useMemo(
    () => QUESTION_SECTIONS.filter((s) => (draft[s.key] ?? "").trim()).length,
    [draft],
  );

  const disabled = locked && !editing;

  async function saveFields(amend = false) {
    setBusyAction(amend ? "amend" : "save");
    setNotice(null);
    try {
      const updated = await api(projectQuestionApi(project.id), {
        method: "PUT",
        body: JSON.stringify({...draft, amend, reason: amend ? reason : ""}),
      });
      onProjectUpdate(updated);
      setEditing(false);
      setReason("");
      showNotice("ok", amend ? "Amendment saved." : "Draft saved.");
    } catch (error) {
      showNotice("bad", error.message || "Save failed.");
    } finally {
      setBusyAction(null);
    }
  }

  async function lock() {
    setBusyAction("lock");
    setNotice(null);
    try {
      onProjectUpdate(await api(projectLockQuestionApi(project.id), {method: "POST"}));
      showNotice("ok", "Question locked. You can move on to Literature.");
    } catch (error) {
      showNotice("bad", error.message || "Could not lock. Fill all six sections and save first.");
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="question-stage">
      <header className="sh">
        <h2>Question</h2>
        <p className="lead">
          Fill all six sections, then lock. Later changes need an amendment reason. ({filledCount}/6 filled)
        </p>
      </header>
      {locked ? (
        <div className="gate-banner pass">
          <b>Gate passed</b>
          <span>Question locked. Amendments are logged with a reason.</span>
        </div>
      ) : (
        <div className="gate-banner wait">
          <b>Gate</b>
          <span>All six sections must be filled before you can lock.</span>
        </div>
      )}

      {QUESTION_SECTIONS.map((section) => (
        <div key={section.key}>
          <label className="lbl">
            {section.label}
            <span className="hint">{section.hint}</span>
          </label>
          <textarea
            className="question-textarea"
            rows={section.rows}
            disabled={disabled}
            value={draft[section.key]}
            onChange={(e) => setDraft({...draft, [section.key]: e.target.value})}
          />
        </div>
      ))}

      {notice ? (
        <div
          className={`alert ${notice.kind === "ok" ? "ok" : "bad"}`}
          role={notice.kind === "ok" ? "status" : "alert"}
          style={{marginTop: 16}}
        >
          {notice.text}
        </div>
      ) : null}

      {!locked && (
        <div className="row lockbar">
          <button type="button" disabled={Boolean(busyAction)} onClick={() => saveFields(false)}>
            {busyAction === "save" ? "Saving…" : "Save"}
          </button>
          <button
            type="button"
            className="primary"
            disabled={Boolean(busyAction) || filledCount < 6}
            onClick={lock}
            title={filledCount < 6 ? "Fill all six sections first" : ""}
          >
            {busyAction === "lock" ? "Locking…" : "Lock this version"}
          </button>
        </div>
      )}

      {locked && !editing && (
        <div className="lockbar">
          <p className="okline">Locked {new Date(q.locked_at).toLocaleString()}</p>
          <button type="button" onClick={() => setEditing(true)}>
            Amend…
          </button>
          {q.amendments?.length ? (
            <ul className="hist">
              {q.amendments.map((a, i) => (
                <li key={i}>
                  {new Date(a.at).toLocaleString()}: {a.reason} (changed{" "}
                  {a.changed.map((k) => KEY_LABELS[k] || k).join(", ")})
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      )}

      {locked && editing && (
        <div className="lockbar">
          <label className="lbl">Why are you changing this?</label>
          <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
          <div className="row">
            <button type="button" className="primary" disabled={Boolean(busyAction)} onClick={() => saveFields(true)}>
              {busyAction === "amend" ? "Saving…" : "Save amendment"}
            </button>
            <button
              type="button"
              onClick={() => {
                setEditing(false);
                setDraft(emptyDraft(q));
                setReason("");
              }}
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
