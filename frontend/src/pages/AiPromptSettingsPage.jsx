import {useEffect, useState} from "react";
import {Link} from "react-router-dom";
import {api} from "../api/client.js";

function draftsFromPrompts(promptList) {
  const initial = {};
  promptList.forEach((p) => {
    initial[p.id] = p.value ?? "";
  });
  return initial;
}

export default function AiPromptSettingsPage({username, onLogout}) {
  const [prompts, setPrompts] = useState([]);
  const [drafts, setDrafts] = useState({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);

  useEffect(() => {
    api("/api/ai-prompts")
      .then((data) => {
        setPrompts(data.prompts);
        setDrafts(draftsFromPrompts(data.prompts));
      })
      .finally(() => setLoading(false));
  }, []);

  function onEdit(id, text) {
    setDrafts((d) => ({...d, [id]: text}));
  }

  function resetOne(id) {
    const p = prompts.find((item) => item.id === id);
    setDrafts((d) => ({...d, [id]: p?.default ?? ""}));
  }

  async function save() {
    setSaving(true);
    setNotice(null);
    try {
      const overrides = {};
      prompts.forEach((p) => {
        const text = (drafts[p.id] ?? "").trim();
        const defaultText = (p.default ?? "").trim();
        if (!text || text === defaultText) {
          if (p.customized) overrides[p.id] = null;
          return;
        }
        overrides[p.id] = text;
      });
      const data = await api("/api/ai-prompts", {
        method: "PUT",
        body: JSON.stringify({overrides}),
      });
      setPrompts(data.prompts);
      setDrafts(draftsFromPrompts(data.prompts));
      setNotice({kind: "ok", text: "AI prompts saved."});
    } catch (error) {
      setNotice({kind: "bad", text: error.message || "Save failed."});
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="app">
      <header className="app-header">
        <Link to="/projects" className="brand">
          <span className="brand-mark" aria-hidden="true">
            S
          </span>
          <span className="brand-name">Sorot</span>
        </Link>
        <span className="app-header-context">AI prompt settings</span>
        <div className="header-right">
          <span className="note">{username}</span>
          <Link to="/projects" className="button">
            Projects
          </Link>
          <Link to="/settings/grokbot-api" className="button">
            Grokbot API
          </Link>
          <button type="button" className="link" onClick={onLogout}>
            Sign out
          </button>
        </div>
      </header>
      <main className="wrap projects-home">
        <header className="sh">
          <h2>AI prompts</h2>
          <p className="lead">
            Each box shows the prompt in use (built-in default or your custom text). Edit and save to
            override; use Reset to default to clear a custom override. User messages (paper text, project
            question, etc.) are unchanged.
          </p>
        </header>
        {notice ? (
          <div className={`alert ${notice.kind === "ok" ? "ok" : "bad"}`}>{notice.text}</div>
        ) : null}
        {loading ? (
          <p className="note">Loading…</p>
        ) : (
          <>
            {prompts.map((p) => (
              <div key={p.id} className="card prompt-card">
                <h3>{p.label}</h3>
                <p className="note">{p.description}</p>
                {p.placeholders ? (
                  <p className="note">
                    Placeholders: <code>{p.placeholders}</code>
                  </p>
                ) : null}
                <label className="lbl" htmlFor={`prompt-${p.id}`}>
                  System prompt {p.customized ? <span className="badge b-inf">Custom</span> : null}
                </label>
                <textarea
                  id={`prompt-${p.id}`}
                  className="prompt-textarea"
                  rows={12}
                  placeholder="Prompt text…"
                  value={drafts[p.id] ?? ""}
                  onChange={(e) => onEdit(p.id, e.target.value)}
                />
                <div className="row">
                  <button type="button" className="small" onClick={() => resetOne(p.id)}>
                    Reset to default
                  </button>
                  <button
                    type="button"
                    className="small"
                    onClick={() => onEdit(p.id, p.default)}
                  >
                    Load default into editor
                  </button>
                </div>
              </div>
            ))}
            <div className="row">
              <button type="button" className="primary" disabled={saving} onClick={save}>
                {saving ? "Saving…" : "Save prompts"}
              </button>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
