function pct(v) {
  return v == null ? "–" : `${(v * 100).toFixed(1)}%`;
}

export default function ModelTable({rows = []}) {
  if (!rows.length) return <p className="muted">No model metrics in this window.</p>;
  return (
    <div style={{overflowX: "auto", marginBottom: "18px"}}>
      <table className="evals-table" style={{width: "100%", borderCollapse: "collapse", fontSize: "13px"}}>
        <thead>
          <tr>
            <th align="left">Model</th>
            <th align="left">Prompt</th>
            <th align="right">Papers</th>
            <th align="right">Claims</th>
            <th align="right">Quote acc</th>
            <th align="right">Hallucination</th>
            <th align="right">Audit pass</th>
            <th align="right">Cost</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.model}-${r.prompt_version}`}>
              <td>{r.model}</td>
              <td>{r.prompt_version}</td>
              <td align="right">{r.papers}</td>
              <td align="right">{r.extract_claims}</td>
              <td align="right">{pct(r.quote_accuracy)}</td>
              <td align="right">{pct(r.hallucination_rate)}</td>
              <td align="right">{pct(r.audit_pass_rate)}</td>
              <td align="right">{r.cost_usd == null ? "–" : `$${r.cost_usd.toFixed(4)}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
