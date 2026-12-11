export default function TraceDetail({trace, onClose}) {
  if (!trace) return null;
  return (
    <div className="card" style={{padding: "14px", marginTop: "12px"}}>
      <div style={{display: "flex", justifyContent: "space-between", alignItems: "center"}}>
        <strong>Trace {trace.trace_id}</strong>
        <button type="button" className="btn small" onClick={onClose}>Close</button>
      </div>
      <div style={{fontSize: "13px", marginTop: "8px"}}>
        <div>Purpose: {trace.purpose} · Model: {trace.model} · Status: {trace.status}</div>
        <div>Latency: {trace.latency_ms} ms · Attempt: {trace.attempt} · Tokens: {trace.input_tokens ?? "–"} / {trace.output_tokens ?? "–"}</div>
        {trace.error_type ? <div>Error: {trace.error_type}</div> : null}
        {trace.request_text ? <pre style={{maxHeight: "180px", overflow: "auto", fontSize: "12px"}}>{trace.request_text}</pre> : null}
        {trace.response_text ? <pre style={{maxHeight: "180px", overflow: "auto", fontSize: "12px"}}>{trace.response_text}</pre> : null}
      </div>
    </div>
  );
}
