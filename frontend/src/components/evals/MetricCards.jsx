function pct(v) {
  return v == null ? "–" : `${(v * 100).toFixed(1)}%`;
}

export default function MetricCards({claims, traces}) {
  const cards = [
    {label: "Quote accuracy", value: pct(claims?.quote_accuracy), sub: `${claims?.extract_claims ?? 0} extract claims`},
    {label: "Audit pass rate", value: pct(claims?.audit_pass_rate), sub: `${claims?.human_audited ?? 0} human audited`},
    {label: "Hallucination rate", value: pct(claims?.hallucination_rate), sub: `Fabricated: ${pct(claims?.fabricated_quote_rate)}`},
    {label: "LLM cost", value: traces?.cost_usd == null ? "–" : `$${traces.cost_usd.toFixed(4)}`, sub: `${traces?.calls ?? 0} calls (${traces?.errors ?? 0} err)`},
    {label: "p95 latency", value: traces?.p95_latency_ms == null ? "–" : `${traces.p95_latency_ms} ms`, sub: `p50: ${traces?.p50_latency_ms ?? "–"} ms`},
  ];
  return (
    <div className="evals-cards" style={{display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: "12px", marginBottom: "18px"}}>
      {cards.map((c) => (
        <div key={c.label} className="card" style={{padding: "12px 14px"}}>
          <div style={{fontSize: "12px", opacity: 0.7}}>{c.label}</div>
          <div style={{fontSize: "22px", fontWeight: 600, margin: "4px 0"}}>{c.value}</div>
          <div style={{fontSize: "12px", opacity: 0.7}}>{c.sub}</div>
        </div>
      ))}
    </div>
  );
}
