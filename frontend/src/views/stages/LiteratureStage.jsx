import {useRef, useState} from "react";
import {useNavigate} from "react-router-dom";
import {api} from "../../api/client.js";
import {projectPapersApi} from "../../api/paths.js";

const UPLOAD_CONCURRENCY = 3;

export default function LiteratureStage({projectId, llmConfigured, onPapersChange}) {
  const navigate = useNavigate();
  const fileInputRef = useRef(null);
  const [dropHover, setDropHover] = useState(false);
  const [uploadQueue, setUploadQueue] = useState([]);

  async function uploadOne(file, index) {
    setUploadQueue((q) =>
      q.map((item, i) =>
        i === index
          ? {...item, status: "… extracting text, DeepSeek notes + screening, checking quotes"}
          : item,
      ),
    );
    const form = new FormData();
    form.append("file", file);
    try {
      const paper = await api(`${projectPapersApi(projectId)}`, {method: "POST", body: form});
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
      return paper;
    } catch (error) {
      setUploadQueue((q) =>
        q.map((item, i) =>
          i === index ? {...item, className: "failed", status: `✗ ${file.name}: ${error.message}`} : item,
        ),
      );
      return null;
    }
  }

  async function uploadFiles(fileList) {
    const pdfs = [...fileList].filter((file) => file.name.toLowerCase().endsWith(".pdf"));
    if (!pdfs.length) return;
    const items = pdfs.map((file) => ({name: file.name, status: "waiting", className: ""}));
    setUploadQueue(items);

    let cursor = 0;
    async function worker() {
      while (cursor < pdfs.length) {
        const index = cursor++;
        await uploadOne(pdfs[index], index);
      }
    }
    const workers = Math.min(UPLOAD_CONCURRENCY, pdfs.length);
    await Promise.all(Array.from({length: workers}, () => worker()));
    await onPapersChange();
  }

  async function addSample() {
    const paper = await api(`${projectPapersApi(projectId)}/sample`, {method: "POST"});
    await onPapersChange();
    navigate(`/projects/${projectId}/papers/${paper.id}/audit`);
  }

  return (
    <>
      <header className="sh">
        <h2>Literature</h2>
        <p className="lead">Upload PDFs (several at once). Each paper gets AI notes with quotes checked against the text.</p>
      </header>
      {!llmConfigured ? (
        <div className="banner">
          DeepSeek API key was not found. Add <code>DEEPSEEK_API_KEY</code> to <code>.env</code>. You can still try
          the sample paper.
        </div>
      ) : null}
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
      <ul className="queue">
        {uploadQueue.map((item, i) => (
          <li key={i} className={item.className}>
            {item.status.startsWith("✓") || item.status.startsWith("✗") || item.status.startsWith("…")
              ? item.status
              : `○ ${item.name}: ${item.status}`}
          </li>
        ))}
      </ul>
    </>
  );
}
