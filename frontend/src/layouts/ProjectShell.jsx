import {useState} from "react";
import {Link} from "react-router-dom";
import BrandMark from "../components/BrandMark.jsx";

export const PROJECT_STAGES = [
  {id: "question", label: "Question", gate: true},
  {id: "literature", label: "Literature", gate: false},
  {id: "audit", label: "Audit", gate: true},
  {id: "rank", label: "Rank", gate: false},
  {id: "review", label: "Literature review", gate: false},
];

export default function ProjectShell({
  username,
  onLogout,
  projectTitle,
  onTitleChange,
  stage,
  onStage,
  stageStatus,
  headerExtra,
  mainLayout = "default",
  children,
}) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => window.localStorage.getItem("sorot-stage-sidebar-collapsed") === "true",
  );

  function toggleSidebar() {
    setSidebarCollapsed((collapsed) => {
      const next = !collapsed;
      window.localStorage.setItem("sorot-stage-sidebar-collapsed", String(next));
      return next;
    });
  }

  return (
    <div className="app rb-app">
      <header className="app-header rb-top">
        <Link to="/projects" className="brand">
          <BrandMark />
          <span className="brand-name">Sorot</span>
        </Link>
        <input
          className="title-in"
          type="text"
          aria-label="Project title"
          value={projectTitle}
          onChange={(e) => onTitleChange(e.target.value)}
          placeholder="Name your project"
        />
        {headerExtra}
        <div className="header-right">
          <span className="note">{username}</span>
          <Link to="/settings/ai-prompts" className="button small">
            AI prompts
          </Link>
          <button type="button" className="link" onClick={onLogout}>
            Sign out
          </button>
        </div>
      </header>
      <div className="app-body rb-body">
        <nav className={`rail ${sidebarCollapsed ? "is-collapsed" : ""}`} aria-label="Research stages">
          <div className="rail-head">
            <span className="rail-title">Research path</span>
            <button
              type="button"
              className="sidebar-toggle"
              onClick={toggleSidebar}
              aria-label={sidebarCollapsed ? "Expand research navigation" : "Collapse research navigation"}
              aria-expanded={!sidebarCollapsed}
              title={sidebarCollapsed ? "Expand navigation" : "Collapse navigation"}
            >
              <span aria-hidden="true">{sidebarCollapsed ? "›" : "‹"}</span>
            </button>
          </div>
          <div className="rail-in">
            {PROJECT_STAGES.map((item, index) => {
              const done = stageStatus?.[item.id]?.done;
              const status = stageStatus?.[item.id]?.text || "";
              const cur = stage === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`st ${cur ? "cur" : ""}`}
                  onClick={() => onStage(item.id)}
                  title={sidebarCollapsed ? `${item.label}${status ? ` · ${status}` : ""}` : undefined}
                  aria-current={cur ? "step" : undefined}
                >
                  <span className={`node ${item.gate ? "gate" : ""} ${done ? "done" : ""}`}>{index + 1}</span>
                  <span className="stx">
                    <span className="stn">{item.label}</span>
                    <span className="sts">{status}</span>
                  </span>
                </button>
              );
            })}
          </div>
          <p className="legend">
            <span>
              <i className="c" aria-hidden="true" /> work step
            </span>
            <span>
              <i className="g" aria-hidden="true" /> gate
            </span>
          </p>
        </nav>
        <main className={`app-main rb-main ${mainLayout === "wide" ? "rb-main--wide" : ""}`}>{children}</main>
      </div>
    </div>
  );
}
