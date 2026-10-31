import {useEffect, useState} from "react";
import {Link, useNavigate, useParams} from "react-router-dom";
import {api} from "../api/client.js";
import {projectApi} from "../api/paths.js";
import ProjectShell from "../layouts/ProjectShell.jsx";
import AuditView from "../views/AuditView.jsx";
import SummaryView from "../views/SummaryView.jsx";

export default function PaperAuditPage({username, onLogout}) {
  const {projectId, paperId} = useParams();
  const navigate = useNavigate();
  const [project, setProject] = useState(null);
  const [summaryPaper, setSummaryPaper] = useState(null);
  const [papers, setPapers] = useState([]);
  const [headerSubtitle, setHeaderSubtitle] = useState("");

  useEffect(() => {
    Promise.all([api(projectApi(projectId)), api(`/api/projects/${projectId}/papers`)]).then(
      ([proj, paperList]) => {
        setProject(proj);
        setPapers(paperList);
      },
    );
  }, [projectId]);

  if (!project) return null;

  const stageStatus = {
    question: {done: Boolean(project.question?.locked_at), text: ""},
    literature: {done: papers.length > 0, text: ""},
    audit: {done: false, text: "Auditing paper"},
    rank: {done: false, text: ""},
    review: {done: false, text: ""},
  };

  return (
    <ProjectShell
      username={username}
      onLogout={onLogout}
      projectTitle={project.title}
      onTitleChange={async (title) => {
        setProject((p) => ({...p, title}));
        const updated = await api(projectApi(projectId), {method: "PUT", body: JSON.stringify({title})});
        setProject(updated);
      }}
      stage="audit"
      onStage={(s) => navigate(`/projects/${projectId}/${s}`)}
      stageStatus={stageStatus}
      headerExtra={headerSubtitle ? <span className="app-header-context">{headerSubtitle}</span> : null}
      mainLayout="wide"
    >
      <div className="row" style={{marginBottom: 12}}>
        <Link className="button" to={`/projects/${projectId}/audit`}>
          ← Back to audit list
        </Link>
      </div>
      {summaryPaper ? (
        <SummaryView
          paper={summaryPaper}
          projectId={projectId}
          onBackToAudit={() => setSummaryPaper(null)}
          onBackToLibrary={() => navigate(`/projects/${projectId}/audit`)}
        />
      ) : (
        <AuditView
          projectId={projectId}
          paperId={Number(paperId)}
          onBackToLibrary={() => navigate(`/projects/${projectId}/audit`)}
          onFinish={(paper) => setSummaryPaper(paper)}
          onPaperMeta={(paper) => setHeaderSubtitle(paper.title || paper.filename || "")}
        />
      )}
    </ProjectShell>
  );
}
