import {useEffect, useState} from "react";
import {api} from "../../api/client.js";
import {evalsRunApi, evalsRunsApi} from "../../api/paths.js";
import RunCompare from "./RunCompare.jsx";

export default function EvalRunsPanel() {
  const [runs, setRuns] = useState([]);
  const [error, setError] = useState("");

  function load() {
    api(evalsRunsApi()).then((d) => setRuns(d.items || [])).catch(() => {});
  }

  useEffect(load, []);

  async function startRun() {
    setError("");
    try {
      const res = await api(evalsRunsApi(), {
        method: "POST",
        body: JSON.stringify({dataset: "claims_v1", split: "test", kind: "judge", baseline_run_id: null}),
      });
      load();
      const timer = setInterval(async () => {
        const detail = await api(evalsRunApi(res.id));
        if (detail.status === "done" || detail.status === "failed") {
          clearInterval(timer);
          load();
        }
      }, 3000);
    } catch (err) {
      setError(err.message || "Failed to start eval run");
    }
  }

  return (
    <div>
      <div style={{display: "flex", gap: "10px", alignItems: "center", marginBottom: "10px"}}>
        <button type="button" className="btn primary" onClick={startRun}>Start judge eval run</button>
        {error ? <span style={{color: "var(--bad)", fontSize: "13px"}}>{error}</span> : null}
      </div>
      <table style={{width: "100%", borderCollapse: "collapse", fontSize: "13px"}}>
        <thead>
          <tr>
            <th align="left">Run</th>
            <th align="left">Kind</th>
            <th align="left">Model</th>
            <th align="left">Status</th>
            <th align="left">Regression</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id}>
              <td>#{r.id}</td>
              <td>{r.kind}</td>
              <td>{r.model}</td>
              <td>{r.status}</td>
              <td>{r.regression ?? "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <RunCompare runs={runs} />
    </div>
  );
}
