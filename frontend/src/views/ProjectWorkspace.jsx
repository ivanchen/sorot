import {useCallback, useEffect, useRef, useState} from "react";
import {useParams, useSearchParams} from "react-router-dom";
import {api} from "../api/client.js";
import {projectApi, projectPapersApi} from "../api/paths.js";
import ProjectShell from "../layouts/ProjectShell.jsx";
import QuestionStage from "./stages/QuestionStage.jsx";
import LiteratureStage from "./stages/LiteratureStage.jsx";
import AuditStage from "./stages/AuditStage.jsx";
import RankStage from "./stages/RankStage.jsx";
import ReviewStage from "./stages/ReviewStage.jsx";

function defaultStage(project, papers) {
  const q = project.question || {};
  if (!(q.rq || "").trim()) return "question";
  if (!papers.length) return "literature";
  return "audit";
}

export default function ProjectWorkspace({username, onLogout}) {
  const {projectId} = useParams();
  const [searchParams] = useSearchParams();
  const [project, setProject] = useState(null);
  const [papers, setPapers] = useState([]);
  const [stage, setStage] = useState("question");
  const [llmConfigured, setLlmConfigured] = useState(true);
  const initialStageSet = useRef(false);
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
    if (!initialStageSet.current) {
      initialStageSet.current = true;
      setStage(defaultStage(proj, paperList));
    }
  }, [projectId]);

  useEffect(() => {
    initialStageSet.current = false;
    load();
  }, [load]);

  useEffect(() => {
    const fromUrl = searchParams.get("stage");
    if (fromUrl && ["question", "literature", "audit", "rank", "review"].includes(fromUrl)) {
      setStage(fromUrl);
    }
  }, [searchParams]);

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

  if (!project) return null;

  const q = project.question || {};
  const questionKeys = ["why", "rq", "plan", "hyp", "validation", "falsify"];
  const questionFilled = questionKeys.filter((key) => (q[key] ?? "").trim()).length;
  const activePapers = papers.filter((p) => (p.screening?.decision || "") !== "discard");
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
    review: {done: allAudited && activePapers.length > 0, text: "Export matrix"},
  };

  return (
    <ProjectShell
      username={username}
      onLogout={onLogout}
      projectTitle={project.title}
      onTitleChange={onTitleChange}
      stage={stage}
      onStage={setStage}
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
      {stage === "review" && <ReviewStage projectId={projectId} project={project} papers={papers} />}
    </ProjectShell>
  );
}
