import {useCallback, useEffect, useRef, useState} from "react";
import {Navigate, useNavigate, useParams, useSearchParams} from "react-router-dom";
import {api} from "../api/client.js";
import {projectApi, projectPapersApi} from "../api/paths.js";
import ProjectShell, {PROJECT_STAGES} from "../layouts/ProjectShell.jsx";
import QuestionStage from "./stages/QuestionStage.jsx";
import LiteratureStage from "./stages/LiteratureStage.jsx";
import AuditStage from "./stages/AuditStage.jsx";
import RankStage from "./stages/RankStage.jsx";
import BibliographyStage from "./stages/BibliographyStage.jsx";
import ReviewStage from "./stages/ReviewStage.jsx";

const STAGE_IDS = PROJECT_STAGES.map((item) => item.id);

function defaultStage(project, papers) {
  const q = project.question || {};
  if (!(q.rq || "").trim()) return "question";
  if (!papers.length) return "literature";
  return "audit";
}

function isStageId(value) {
  return STAGE_IDS.includes(value);
}

export default function ProjectWorkspace({username, onLogout}) {
  const {projectId, stage: stageParam} = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [project, setProject] = useState(null);
  const [papers, setPapers] = useState([]);
  const [llmConfigured, setLlmConfigured] = useState(true);
  const titleTimer = useRef(null);

  const loadPapers = useCallback(async () => {
    setPapers(await api(projectPapersApi(projectId)));
  }, [projectId]);

  const load = useCallback(async () => {
    const [proj, paperList, status] = await Promise.all([
      api(projectApi(projectId)),
      api(projectPapersApi(projectId)),
      api("/api/status"),
    ]);
    setProject(proj);
    setPapers(paperList);
    setLlmConfigured(status.llm_configured);
  }, [projectId]);

  useEffect(() => {
    load();
  }, [load]);

  // Legacy ?stage=rank → /projects/:id/rank
  useEffect(() => {
    const legacy = searchParams.get("stage");
    if (legacy && isStageId(legacy) && !isStageId(stageParam)) {
      navigate(`/projects/${projectId}/${legacy}`, {replace: true});
    }
  }, [searchParams, stageParam, projectId, navigate]);

  // Bare /projects/:id → pick a sensible default stage and put it in the URL
  useEffect(() => {
    if (!project || isStageId(stageParam)) return;
    if (searchParams.get("stage")) return; // wait for legacy redirect
    navigate(`/projects/${projectId}/${defaultStage(project, papers)}`, {replace: true});
  }, [project, papers, stageParam, projectId, navigate, searchParams]);

  function onTitleChange(title) {
    setProject((p) => ({...p, title}));
    clearTimeout(titleTimer.current);
    titleTimer.current = setTimeout(async () => {
      const updated = await api(projectApi(projectId), {
        method: "PUT",
        body: JSON.stringify({title}),
      });
      setProject(updated);
    }, 500);
  }

  function goStage(nextStage) {
    if (!isStageId(nextStage) || nextStage === stageParam) return;
    navigate(`/projects/${projectId}/${nextStage}`);
  }

  if (!project) return null;

  if (stageParam && !isStageId(stageParam)) {
    return <Navigate to={`/projects/${projectId}/${defaultStage(project, papers)}`} replace />;
  }

  if (!isStageId(stageParam)) return null;

  const stage = stageParam;
  const q = project.question || {};
  const questionKeys = ["why", "rq", "plan", "hyp", "validation", "falsify"];
  const questionFilled = questionKeys.filter((key) => (q[key] ?? "").trim()).length;
  const activePapers = papers.filter((p) => (p.screening?.decision || "") !== "discard");
  const bibliographyPapers = activePapers.filter((paper) => paper.bib_selected);
  const allAudited =
    activePapers.length > 0 &&
    activePapers.every((p) => p.claim_count > 0 && p.audited_count === p.claim_count);

  const stageStatus = {
    question: {
      done: Boolean(q.locked_at),
      text: q.locked_at ? "Locked" : `${questionFilled}/6 filled`,
    },
    literature: {done: papers.length > 0, text: `${papers.length} paper${papers.length === 1 ? "" : "s"}`},
    audit: {
      done: allAudited && activePapers.length > 0,
      text: activePapers.length
        ? `${activePapers.filter((p) => p.claim_count && p.audited_count === p.claim_count).length} of ${activePapers.length} done`
        : papers.length
          ? `${papers.length - activePapers.length} discarded`
          : "No papers",
    },
    rank: {
      done:
        activePapers.length > 0 &&
        activePapers.every((p) => p.review_rank != null && p.closeness_pct != null),
      text: activePapers.length
        ? `${activePapers.filter((p) => p.review_rank != null && p.closeness_pct != null).length} of ${activePapers.length} ranked`
        : "No papers",
    },
    bibliography: {
      done: bibliographyPapers.length > 0,
      text: `${bibliographyPapers.length} selected`,
    },
    review: {
      done:
        bibliographyPapers.length > 0 &&
        bibliographyPapers.every((paper) => paper.claim_count > 0 && paper.audited_count === paper.claim_count),
      text: bibliographyPapers.length ? `${bibliographyPapers.length} selected` : "Select papers first",
    },
  };

  return (
    <ProjectShell
      username={username}
      onLogout={onLogout}
      projectTitle={project.title}
      onTitleChange={onTitleChange}
      stage={stage}
      onStage={goStage}
      stageStatus={stageStatus}
      mainLayout="wide"
    >
      {stage === "question" && <QuestionStage project={project} onProjectUpdate={setProject} />}
      {stage === "literature" && (
        <LiteratureStage projectId={projectId} llmConfigured={llmConfigured} onPapersChange={loadPapers} />
      )}
      {stage === "audit" && (
        <AuditStage
          projectId={projectId}
          project={project}
          papers={papers}
          llmConfigured={llmConfigured}
          onPapersChange={loadPapers}
        />
      )}
      {stage === "rank" && (
        <RankStage projectId={projectId} papers={papers} onPapersChange={loadPapers} />
      )}
      {stage === "bibliography" && (
        <BibliographyStage projectId={projectId} papers={papers} onPapersChange={loadPapers} />
      )}
      {stage === "review" && <ReviewStage projectId={projectId} project={project} papers={papers} />}
    </ProjectShell>
  );
}
