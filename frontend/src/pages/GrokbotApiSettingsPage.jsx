import {useEffect, useState} from "react";
import {Link} from "react-router-dom";
import {api} from "../api/client.js";
import BrandMark from "../components/BrandMark.jsx";

const API_KEY_PATH = "/api/integrations/grokbot/api-key";

export default function GrokbotApiSettingsPage({username, onLogout}) {
  const [activeKey, setActiveKey] = useState(null);
  const [recentActivity, setRecentActivity] = useState([]);
  const [newKey, setNewKey] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);

  async function loadKey() {
    try {
      const data = await api(API_KEY_PATH);
      setActiveKey(data.active_key);
      setRecentActivity(data.recent_activity || []);
    } catch (error) {
      setNotice({kind: "bad", text: error.message || "Could not load API key status."});
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadKey();
  }, []);

  async function generateKey() {
    if (activeKey && !window.confirm("Generate a new key? This immediately revokes the current key.")) return;
    setSaving(true);
    setNotice(null);
    try {
      const data = await api(API_KEY_PATH, {method: "POST"});
      setActiveKey({prefix: data.prefix, created_at: data.created_at, last_used_at: null});
      setNewKey(data.api_key);
      setNotice({kind: "ok", text: "API key created. Copy it now; it will not be shown again."});
    } catch (error) {
      setNotice({kind: "bad", text: error.message || "Could not create API key."});
    } finally {
      setSaving(false);
    }
  }

  async function revokeKey() {
    if (!window.confirm("Revoke the Grokbot API key? Integrations using it will stop working.")) return;
    setSaving(true);
    setNotice(null);
    try {
      await api(API_KEY_PATH, {method: "DELETE"});
      setActiveKey(null);
      setNewKey("");
      setNotice({kind: "ok", text: "API key revoked."});
    } catch (error) {
      setNotice({kind: "bad", text: error.message || "Could not revoke API key."});
    } finally {
      setSaving(false);
    }
  }

  async function copyKey() {
    try {
      await navigator.clipboard.writeText(newKey);
      setNotice({kind: "ok", text: "API key copied to clipboard."});
    } catch {
      setNotice({kind: "bad", text: "Clipboard access failed. Select and copy the key manually."});
    }
  }

  return (
    <div className="app">
      <header className="app-header">
        <Link to="/projects" className="brand">
          <BrandMark />
          <span className="brand-name">Sorot</span>
        </Link>
        <span className="app-header-context">Grokbot API settings</span>
        <div className="header-right">
          <span className="note">{username}</span>
          <Link to="/projects" className="button">Projects</Link>
          <button type="button" className="link" onClick={onLogout}>Sign out</button>
        </div>
      </header>
      <main className="wrap projects-home">
        <header className="sh">
          <h2>Grokbot API key</h2>
          <p className="lead">
            Create a bearer key for Grokbot to read your Sorot papers and upload relevant PDFs.
          </p>
        </header>
        {notice ? <div className={`alert ${notice.kind}`}>{notice.text}</div> : null}
        <section className="card stack">
          <h3>Key status</h3>
          {loading ? (
            <p className="note">Loading…</p>
          ) : activeKey ? (
            <>
              <p>
                Active key: <code>{activeKey.prefix}…</code>
                {activeKey.created_at ? ` · created ${new Date(activeKey.created_at).toLocaleString()}` : ""}
              </p>
              <p className="note">
                Last used: {activeKey.last_used_at ? new Date(activeKey.last_used_at).toLocaleString() : "Never"}
              </p>
              <p className="note">For security, Sorot stores only a hash. The full key is shown once when generated.</p>
            </>
          ) : (
            <p className="note">No active key. Generate one to connect Grokbot.</p>
          )}
          {newKey ? (
            <div className="stack">
              <label htmlFor="grokbot-api-key">Copy this key now</label>
              <input id="grokbot-api-key" type="text" readOnly value={newKey} />
              <div className="row">
                <button type="button" onClick={copyKey}>Copy key</button>
              </div>
            </div>
          ) : null}
          <div className="row">
            <button type="button" className="primary" disabled={loading || saving} onClick={generateKey}>
              {saving ? "Please wait…" : activeKey ? "Rotate API key" : "Generate API key"}
            </button>
            {activeKey ? (
              <button type="button" className="danger" disabled={saving} onClick={revokeKey}>
                Revoke key
              </button>
            ) : null}
          </div>
        </section>
        <section className="card stack" style={{marginTop: 16}}>
          <h3>Connect Grokbot</h3>
          <p>Send the key using the <code>Authorization: Bearer &lt;key&gt;</code> header.</p>
          <ul>
            <li><code>GET /api/grokbot/v1/projects</code> — list projects.</li>
            <li><code>GET .../papers?fields=summary</code> — light paper list with relevance score, reason, basis, and rubric version; omit <code>fields</code> for full text.</li>
            <li><code>GET .../papers/&lt;paper_id&gt;</code> — one full paper.</li>
            <li><code>GET .../audit/progress</code> — audit counts and relevance rescore progress.</li>
            <li><code>POST .../papers</code> — upload PDF (<code>file</code> multipart).</li>
            <li><code>PATCH .../papers/&lt;paper_id&gt;/claims/&lt;claim_id&gt;/ai-review</code> — pending AI claim review.</li>
            <li><code>POST .../claims/ai-review/bulk</code> and <code>.../ai-review/bulk/undo</code>.</li>
            <li><code>PUT</code>/<code>DELETE .../papers/&lt;paper_id&gt;/screening-suggestion</code> (+ bulk / undo).</li>
            <li><code>PUT .../rankings</code> — usefulness order for Literature review.</li>
            <li><code>GET .../completeness-checklist</code> — per-column missing-claim checklist.</li>
            <li><code>POST .../papers/&lt;paper_id&gt;/claim-suggestions</code> and <code>POST .../claim-suggestions/undo</code>.</li>
          </ul>
          <p className="note">
            Writes are AI suggestions only. Students Accept or Reject them in Sorot. Evidence quotes must
            match the paper text exactly. New claim suggestions use origin <code>grokbot_suggestion</code> and
            are not counted until Accepted.
          </p>
          <p className="note">
            Keep the key private. Anyone who has it can access the papers in your account and add PDFs.
            Use HTTPS when connecting over a network.
          </p>
          <h3>Recent Grokbot activity</h3>
          {recentActivity.length ? (
            <ul>
              {recentActivity.map((event, index) => (
                <li key={`${event.created_at}-${event.entity_id}-${index}`}>
                  {event.action} · {event.entity_type} #{event.entity_id}
                  {event.created_at ? ` · ${new Date(event.created_at).toLocaleString()}` : ""}
                </li>
              ))}
            </ul>
          ) : (
            <p className="note">No Grokbot activity yet.</p>
          )}
        </section>
      </main>
    </div>
  );
}
