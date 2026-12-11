import {useEffect, useState} from "react";
import AppShell from "../layouts/AppShell.jsx";
import {api} from "../api/client.js";
import {evalsOverviewApi, projectsApi} from "../api/paths.js";
import MetricCards from "../components/evals/MetricCards.jsx";
import ModelTable from "../components/evals/ModelTable.jsx";
import TraceList from "../components/evals/TraceList.jsx";
import GoldenSetPanel from "../components/evals/GoldenSetPanel.jsx";
import EvalRunsPanel from "../components/evals/EvalRunsPanel.jsx";

export default function EvalsDashboardPage({username, onLogout}) {
  const [projects, setProjects] = useState([]);
  const [projectId, setProjectId] = useState("");
  const [days, setDays] = useState("30");
  const [overview, setOverview] = useState(null);
  const [tab, setTab] = useState("traces");

  useEffect(() => {
    api(projectsApi()).then((d) => setProjects(d.projects || d || [])).catch(() => {});
  }, []);

  useEffect(() => {
    api(evalsOverviewApi(projectId || null, days || null))
      .then(setOverview)
      .catch(() => {});
  }, [projectId, days]);

  return (
    <AppShell username={username} onLogout={onLogout}>
      <div style={{maxWidth: "1040px", margin: "0 auto", padding: "20px"}}>
        <h1>Evaluation &amp; Tracing</h1>
        <div style={{display: "flex", gap: "10px", margin: "12px 0 18px", flexWrap: "wrap"}}>
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} aria-label="Project filter">
            <option value="">All projects</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
          </select>
          <select value={days} onChange={(e) => setDays(e.target.value)} aria-label="Window filter">
            <option value="7">Last 7 days</option>
            <option value="30">Last 30 days</option>
            <option value="90">Last 90 days</option>
          </select>
        </div>

        <MetricCards claims={overview?.claims} traces={overview?.traces} />
        <ModelTable rows={overview?.by_model} />

        <div style={{display: "flex", gap: "8px", marginBottom: "14px"}}>
          <button type="button" className={`btn ${tab === "traces" ? "primary" : ""}`} onClick={() => setTab("traces")}>Traces</button>
          <button type="button" className={`btn ${tab === "golden" ? "primary" : ""}`} onClick={() => setTab("golden")}>Golden set</button>
          <button type="button" className={`btn ${tab === "runs" ? "primary" : ""}`} onClick={() => setTab("runs")}>Eval runs</button>
        </div>

        {tab === "traces" ? <TraceList projectId={projectId} /> : null}
        {tab === "golden" ? <GoldenSetPanel projectId={projectId} /> : null}
        {tab === "runs" ? <EvalRunsPanel /> : null}
      </div>
    </AppShell>
  );
}
