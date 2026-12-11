import {useState} from "react";
import {api} from "../../api/client.js";
import {evalsCompareApi} from "../../api/paths.js";

export default function RunCompare({runs = []}) {
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [result, setResult] = useState(null);

  if (runs.length < 2) return null;

  async function runCompare() {
    if (!a || !b) return;
    const data = await api(evalsCompareApi(a, b));
    setResult(data);
  }

  return (
    <div className="card" style={{padding: "12px", marginTop: "12px"}}>
      <strong>Compare runs</strong>
      <div style={{display: "flex", gap: "8px", marginTop: "8px", flexWrap: "wrap"}}>
        <select value={a} onChange={(e) => setA(e.target.value)}>
          <option value="">Baseline run</option>
          {runs.map((r) => <option key={r.id} value={r.id}>#{r.id} ({r.kind})</option>)}
        </select>
        <select value={b} onChange={(e) => setB(e.target.value)}>
          <option value="">Candidate run</option>
          {runs.map((r) => <option key={r.id} value={r.id}>#{r.id} ({r.kind})</option>)}
        </select>
        <button type="button" className="btn small" onClick={runCompare}>Compare</button>
      </div>
      {result ? (
        <div style={{fontSize: "13px", marginTop: "8px"}}>
          Verdict: <strong>{result.verdict}</strong> · Delta: {JSON.stringify(result.delta)}
        </div>
      ) : null}
    </div>
  );
}
