import {useEffect, useState} from "react";
import {Link} from "react-router-dom";
import {api} from "../api/client.js";

const API_KEY_PATH = "/api/integrations/grokbot/api-key";

export default function GrokbotApiSettingsPage({username, onLogout}) {
  const [activeKey, setActiveKey] = useState(null);
  const [newKey, setNewKey] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);

  async function loadKey() {
    try {
      const data = await api(API_KEY_PATH);
      setActiveKey(data.active_key);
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
      setActiveKey({prefix: data.prefix, created_at: data.created_at});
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
          <span className="brand-mark" aria-hidden="true">S</span>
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
            <li><code>GET /api/grokbot/v1/projects</code> — list your projects.</li>
            <li><code>GET /api/grokbot/v1/projects/&lt;id&gt;/papers</code> — read paper text, notes, and screening.</li>
            <li><code>POST /api/grokbot/v1/projects/&lt;id&gt;/papers</code> — upload a candidate PDF as multipart field <code>file</code>.</li>
          </ul>
          <p className="note">
            Keep the key private. Anyone who has it can access the papers in your account and add PDFs.
            Use HTTPS when connecting over a network.
          </p>
        </section>
      </main>
    </div>
  );
}
