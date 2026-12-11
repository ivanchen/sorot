import {useEffect, useState} from "react";
import {api} from "../../api/client.js";
import {evalsGoldenApi} from "../../api/paths.js";

export default function GoldenSetPanel({projectId}) {
  const [items, setItems] = useState([]);
  const [message, setMessage] = useState("");

  function load() {
    api(evalsGoldenApi("claims_v1"))
      .then((d) => setItems(d.items || []))
      .catch(() => {});
  }

  useEffect(load, []);

  async function takeSnapshot() {
    setMessage("");
    const res = await api("/api/evals/golden/snapshot", {
      method: "POST",
      body: JSON.stringify({dataset: "claims_v1", project_id: projectId ? Number(projectId) : null, dev_ratio: 0.3}),
    });
    setMessage(`Created ${res.created}, skipped ${res.skipped} (dev: ${res.dev}, test: ${res.test})`);
    load();
  }

  const devCount = items.filter((i) => i.split === "dev").length;
  const testCount = items.filter((i) => i.split === "test").length;

  return (
    <div>
      <div style={{display: "flex", gap: "10px", alignItems: "center", marginBottom: "10px"}}>
        <button type="button" className="btn primary" onClick={takeSnapshot}>Snapshot human-audited claims</button>
        <span style={{fontSize: "13px"}}>Total: {items.length} (dev: {devCount}, test: {testCount})</span>
      </div>
      {message ? <p style={{fontSize: "13px"}}>{message}</p> : null}
    </div>
  );
}
