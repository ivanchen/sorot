import {useEffect, useState} from "react";
import {api} from "../../api/client.js";
import {evalsTraceApi, evalsTracesApi} from "../../api/paths.js";
import TraceDetail from "./TraceDetail.jsx";

export default function TraceList({projectId}) {
  const [purpose, setPurpose] = useState("");
  const [status, setStatus] = useState("");
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState(null);

  useEffect(() => {
    api(evalsTracesApi({project_id: projectId, purpose, status, limit: 50}))
      .then((data) => {
        setItems(data.items || []);
        setTotal(data.total || 0);
      })
      .catch(() => {});
  }, [projectId, purpose, status]);

  function openDetail(traceId) {
    api(evalsTraceApi(traceId)).then(setSelected).catch(() => {});
  }

  return (
    <div>
      <div style={{display: "flex", gap: "8px", marginBottom: "10px", flexWrap: "wrap"}}>
        <select value={purpose} onChange={(e) => setPurpose(e.target.value)} aria-label="Purpose filter">
          <option value="">All purposes</option>
          <option value="extraction">extraction</option>
          <option value="quote_support">quote_support</option>
          <option value="screening">screening</option>
          <option value="judge">judge</option>
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status filter">
          <option value="">All statuses</option>
          <option value="ok">ok</option>
          <option value="error">error</option>
          <option value="truncated">truncated</option>
        </select>
        <span style={{fontSize: "13px", opacity: 0.7}}>{total} total</span>
      </div>
      <div style={{overflowX: "auto"}}>
        <table style={{width: "100%", borderCollapse: "collapse", fontSize: "13px"}}>
          <thead>
            <tr>
              <th align="left">Time</th>
              <th align="left">Purpose</th>
              <th align="left">Model</th>
              <th align="left">Status</th>
              <th align="right">Latency</th>
              <th align="right">Tokens</th>
            </tr>
          </thead>
          <tbody>
            {items.map((t) => (
              <tr key={t.trace_id} onClick={() => openDetail(t.trace_id)} style={{cursor: "pointer"}}>
                <td>{t.created_at}</td>
                <td>{t.purpose}</td>
                <td>{t.model}</td>
                <td>{t.status}</td>
                <td align="right">{t.latency_ms} ms</td>
                <td align="right">{t.input_tokens ?? "–"}/{t.output_tokens ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <TraceDetail trace={selected} onClose={() => setSelected(null)} />
    </div>
  );
}
