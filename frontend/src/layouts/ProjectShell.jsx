import {Link} from "react-router-dom";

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
  return (
    <div className="app rb-app">
      <header className="app-header rb-top">
        <Link to="/projects" className="brand">
          <span className="brand-mark" aria-hidden="true">
            S
          </span>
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
        <nav className="rail" aria-label="Research stages">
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
