import {useCallback, useEffect, useRef, useState} from "react";
import {api} from "../api/client.js";

function defaultLibraryPage(projectDescription, papers) {
  if (!projectDescription.trim()) return "project";
  if (!papers.length) return "add";
  return "papers";
}

export default function LibraryView({page, onPageChange, onInitialNav, onOpenPaper}) {
  const [llmConfigured, setLlmConfigured] = useState(true);
  const [projectDescription, setProjectDescription] = useState("");
  const [projectSaved, setProjectSaved] = useState("");
  const [papers, setPapers] = useState([]);
  const [uploadQueue, setUploadQueue] = useState([]);
  const [dropHover, setDropHover] = useState(false);
  const fileInputRef = useRef(null);

  const load = useCallback(async () => {
    const [, status, project, paperList] = await Promise.all([
      api("/api/me"),
      api("/api/status"),
      api("/api/project"),
      api("/api/papers"),
    ]);
    setLlmConfigured(status.llm_configured);
    setProjectDescription(project.description);
    setPapers(paperList);
    return {description: project.description, paperList};
  }, []);

  useEffect(() => {
    load().then(({description, paperList}) => {
      onInitialNav?.(defaultLibraryPage(description, paperList));
    });
  }, [load, onInitialNav]);

  async function saveProject() {
    await api("/api/project", {
      method: "PUT",
      body: JSON.stringify({description: projectDescription}),
    });
    setProjectSaved("Saved");
    setTimeout(() => setProjectSaved(""), 2000);
  }

  async function saveProjectAndContinue() {
    await saveProject();
    onPageChange("add");
  }

  async function uploadFiles(files) {
    const pdfs = [...files].filter((file) => file.name.toLowerCase().endsWith(".pdf"));
    if (!pdfs.length) return;
    await saveProject();
    const items = pdfs.map((file) => ({name: file.name, status: "waiting", className: ""}));
    setUploadQueue(items);

    for (let index = 0; index < pdfs.length; index++) {
      const file = pdfs[index];
      setUploadQueue((q) =>
        q.map((item, i) =>
          i === index ? {...item, status: "… extracting text, asking DeepSeek, checking quotes"} : item,
        ),
      );
      const form = new FormData();
      form.append("file", file);
      try {
        const paper = await api("/api/papers", {method: "POST", body: form});
        setUploadQueue((q) =>
          q.map((item, i) =>
            i === index
              ? {
                  ...item,
                  className: "done",
                  status: `✓ ${file.name}: ${paper.claim_count} notes, ${paper.not_found_count} quotes not found`,
                }
              : item,
          ),
        );
      } catch (error) {
        setUploadQueue((q) =>
          q.map((item, i) =>
            i === index ? {...item, className: "failed", status: `✗ ${file.name}: ${error.message}`} : item,
          ),
        );
      }
      setPapers(await api("/api/papers"));
    }
  }

  async function addSample() {
    const paper = await api("/api/papers/sample", {method: "POST"});
    setPapers(await api("/api/papers"));
    onOpenPaper(paper.id);
  }

  async function deletePaper(id) {
    if (!confirm("Delete this paper and its notes?")) return;
    await api(`/api/papers/${id}`, {method: "DELETE"});
    setPapers(await api("/api/papers"));
  }

  const auditedPaperCount = papers.filter(
    (p) => p.claim_count > 0 && p.audited_count === p.claim_count,
  ).length;

  const llmBanner = !llmConfigured ? (
    <div className="banner">
      DeepSeek API key was not found, so PDF uploads will fail. Add <code>DEEPSEEK_API_KEY</code> to{" "}
      <code>.env</code> and restart the server. You can still try the sample paper.
    </div>
  ) : null;

  if (page === "project") {
    return (
      <section className="page stack">
        {llmBanner}
        <div className="card page-card">
          <h2>Your project</h2>
          <p className="note" style={{marginTop: 0}}>
            Describe your research in 2-4 sentences. The AI uses it to draft the "So what" note for every
            paper: how the paper relates to your work and what gap remains.
          </p>
          <textarea
            value={projectDescription}
            onChange={(e) => setProjectDescription(e.target.value)}
            placeholder="e.g. We study how users judge whether an LLM answer has the right amount of detail for a task..."
          />
          <div className="row" style={{marginTop: 8}}>
            <button type="button" onClick={saveProject}>
              Save
            </button>
            <button type="button" className="primary" onClick={saveProjectAndContinue}>
              Save and add papers
            </button>
            <span className="note">{projectSaved}</span>
          </div>
        </div>
      </section>
    );
  }

  if (page === "add") {
    return (
      <section className="page stack">
        {llmBanner}
        <div className="card page-card">
          <h2>Add papers</h2>
          <div
            className={`drop ${dropHover ? "hover" : ""}`}
            onDragEnter={(e) => {
              e.preventDefault();
              setDropHover(true);
            }}
            onDragOver={(e) => {
              e.preventDefault();
              setDropHover(true);
            }}
            onDragLeave={(e) => {
              e.preventDefault();
              setDropHover(false);
            }}
            onDrop={(e) => {
              e.preventDefault();
              setDropHover(false);
              uploadFiles(e.dataTransfer.files);
            }}
          >
            <p style={{margin: "0 0 10px"}}>Drop one or more PDFs here, or</p>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,application/pdf"
              multiple
              className="hidden"
              onChange={(e) => {
                uploadFiles(e.target.files);
                e.target.value = "";
              }}
            />
            <button type="button" className="primary" onClick={() => fileInputRef.current?.click()}>
              Choose PDFs
            </button>{" "}
            <button type="button" onClick={addSample}>
              Add sample paper
            </button>
          </div>
          <p className="note" style={{marginBottom: 0}}>
            Each PDF takes about a minute: the text is extracted, the AI writes notes with exact quotes, then a
            program checks every quote against the paper.
          </p>
          <ul className="queue">
            {uploadQueue.map((item, i) => (
              <li key={i} className={item.className}>
                {item.status.startsWith("✓") || item.status.startsWith("✗") || item.status.startsWith("…")
                  ? item.status
                  : `○ ${item.name}: ${item.status}`}
              </li>
            ))}
          </ul>
          {papers.length > 0 ? (
            <div className="row" style={{marginTop: 12}}>
              <button type="button" onClick={() => onPageChange("papers")}>
                Go to your papers
              </button>
            </div>
          ) : null}
        </div>
      </section>
    );
  }

  return (
    <section className="page stack">
      <div className="card page-card">
        <div className="row" style={{justifyContent: "space-between"}}>
          <h2 style={{margin: 0}}>Papers</h2>
          <div className="counter">
            <b>{auditedPaperCount}</b> / 20 papers fully audited
          </div>
        </div>
        {papers.length === 0 ? (
          <p className="note">
            No papers yet.{" "}
            <button type="button" className="link" onClick={() => onPageChange("add")}>
              Add papers
            </button>
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Paper</th>
                  <th>Audit</th>
                  <th>Quotes not found</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {papers.map((paper) => {
                  const complete = paper.claim_count > 0 && paper.audited_count === paper.claim_count;
                  const byline = [paper.authors, paper.year].filter(Boolean).join(" · ");
                  return (
                    <tr key={paper.id}>
                      <td className="title-cell">
                        <b>{paper.title || paper.filename}</b>
                        <br />
                        <span className="note">{byline || paper.filename}</span>
                      </td>
                      <td>
                        {complete ? <span className="badge b-ok">✓ Done</span> : null}
                        {paper.audited_count} / {paper.claim_count}
                        <br />
                        <span className="note">{paper.correct_count} correct</span>
                      </td>
                      <td>
                        {paper.not_found_count ? (
                          <span className="badge b-bad">{paper.not_found_count}</span>
                        ) : (
                          <span className="note">0</span>
                        )}
                      </td>
                      <td style={{whiteSpace: "nowrap"}}>
                        <button type="button" onClick={() => onOpenPaper(paper.id)}>
                          Audit
                        </button>{" "}
                        <button type="button" className="danger" onClick={() => deletePaper(paper.id)}>
                          Delete
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <div className="row" style={{marginTop: 12}}>
          <button type="button" className="primary" onClick={() => onPageChange("queue")}>
            Open audit queue
          </button>
          <a className="button" href="/api/review.md">
            Download review (Markdown)
          </a>
          <a className="button" href="/api/review.csv">
            Download review (CSV)
          </a>
          <span className="note">
            Correct notes export; bulk-accepted ones are tagged. Use Audit queue for unfinished reviews.
          </span>
        </div>
      </div>
    </section>
  );
}
