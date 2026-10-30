import {useCallback, useEffect, useState} from "react";
import {Link} from "react-router-dom";
import {api} from "../api/client.js";
import {projectsApi} from "../api/paths.js";

export default function ProjectsView({username, onLogout}) {
  const [projects, setProjects] = useState([]);
  const [creating, setCreating] = useState(false);

  const load = useCallback(async () => {
    setProjects(await api(projectsApi()));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function createProject() {
    setCreating(true);
    try {
      await api(projectsApi(), {method: "POST", body: JSON.stringify({title: "Untitled project"})});
      await load();
    } finally {
      setCreating(false);
    }
  }

  async function deleteProject(id, title) {
    if (!confirm(`Delete “${title}” and all its papers?`)) return;
    await api(`${projectsApi()}/${id}`, {method: "DELETE"});
    await load();
  }

  return (
    <div className="app">
      <header className="app-header">
        <span className="brand">
          <span className="brand-mark" aria-hidden="true">
            S
          </span>
          <span className="brand-name">Sorot</span>
        </span>
        <div className="header-right">
          <span className="note">{username}</span>
          <Link to="/settings/ai-prompts" className="button small">
            AI prompts
          </Link>
          <Link to="/settings/grokbot-api" className="button small">
            Grokbot API
          </Link>
          <button type="button" className="link" onClick={onLogout}>
            Sign out
          </button>
        </div>
      </header>
      <main className="app-main projects-home">
        <header className="sh">
          <h2>Your projects</h2>
          <p className="lead">Each project is one literature review: question, papers, audit, export.</p>
        </header>
        <div className="row" style={{marginBottom: 16}}>
          <button type="button" className="primary" disabled={creating} onClick={createProject}>
            {creating ? "Creating…" : "New project"}
          </button>
        </div>
        {projects.length === 0 ? (
          <div className="empty">
            <b>No projects yet</b>
            Create one to start.
          </div>
        ) : (
          <div className="project-grid">
            {projects.map((project) => (
              <div key={project.id} className="card project-card">
                <h3>{project.title}</h3>
                <p className="note">
                  {project.paper_count} paper{project.paper_count === 1 ? "" : "s"} · {project.papers_fully_audited}{" "}
                  fully audited
                  {project.question_locked ? " · Question locked" : ""}
                </p>
                <div className="row">
                  <Link className="button primary" to={`/projects/${project.id}`}>
                    Open
                  </Link>
                  <button type="button" className="danger" onClick={() => deleteProject(project.id, project.title)}>
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
