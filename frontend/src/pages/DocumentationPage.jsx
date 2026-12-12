import {Link} from "react-router-dom";
import BrandMark from "../components/BrandMark.jsx";

const SECTIONS = [
  {id: "getting-started", label: "Getting started"},
  {id: "stage-question", label: "1. Question"},
  {id: "stage-literature", label: "2. Literature & screening"},
  {id: "stage-audit", label: "3. Audit & verification"},
  {id: "stage-rank", label: "4. Rank & bibliography"},
  {id: "stage-review", label: "5. Literature review & export"},
  {id: "ai-prompts", label: "Custom AI prompts"},
  {id: "integrations", label: "Grokbot API & evals"},
  {id: "faq", label: "Troubleshooting & FAQ"},
];

export default function DocumentationPage({username}) {
  return (
    <div className="docs-page">
      <header className="docs-topbar">
        <Link className="landing-brand" to="/" aria-label="SOROT home">
          <BrandMark size={34} />
          <span>SOROT</span>
        </Link>
        <div className="docs-topbar-actions">
          <Link className="docs-nav-link" to="/">
            Home
          </Link>
          <Link className="button landing-signin" to={username ? "/projects" : "/login"}>
            {username ? "Open workspace" : "Sign in"}
            <span aria-hidden="true">→</span>
          </Link>
        </div>
      </header>

      <div className="docs-shell">
        <aside className="docs-toc" aria-label="Documentation sections">
          <div className="docs-toc-title">Documentation</div>
          <nav>
            {SECTIONS.map((s) => (
              <a key={s.id} href={`#${s.id}`} className="docs-toc-link">
                {s.label}
              </a>
            ))}
          </nav>
        </aside>

        <main className="docs-content">
          <div className="docs-hero">
            <span className="docs-eyebrow">Complete User Guide</span>
            <h1>How to use Sorot</h1>
            <p className="docs-lead">
              Sorot helps you read research papers fast <strong>without trusting AI blindly</strong>.
              Every factual note is linked to an exact quote, checked programmatically against the PDF,
              and audited by you before it enters your literature review.
            </p>
          </div>

          <section id="getting-started" className="docs-section">
            <h2>Getting started</h2>
            <p>
              Sorot organizes your literature review into <strong>Projects</strong>. Each project walks
              through five structured stages: <strong>Question</strong>, <strong>Literature</strong>,{" "}
              <strong>Audit</strong>, <strong>Rank &amp; Bibliography</strong>, and{" "}
              <strong>Literature Review</strong>.
            </p>
            <ol className="docs-list">
              <li>Sign in at <Link to="/login">/login</Link> with your account.</li>
              <li>Create a new project from the <strong>Projects</strong> page.</li>
              <li>Write your research question and project description so AI notes stay tailored to your study.</li>
              <li>Upload candidate PDFs and audit their extracted claims before exporting.</li>
            </ol>
          </section>

          <section id="stage-question" className="docs-section">
            <h2>1. Question</h2>
            <p>
              Start by defining your <strong>Research Question</strong>, hypothesis, and project description.
              Sorot uses this context in two places:
            </p>
            <ul className="docs-list">
              <li><strong>“So what” notes:</strong> Every uploaded paper gets a drafted note explaining how it relates to your study and what gap remains.</li>
              <li><strong>Relevance screening:</strong> Papers are scored against your project question so you can prioritize what to read first.</li>
            </ul>
            <div className="docs-callout">
              <strong>Tip:</strong> Lock your research question once it stabilizes so later amendments are clearly tracked.
            </div>
          </section>

          <section id="stage-literature" className="docs-section">
            <h2>2. Literature &amp; screening</h2>
            <p>
              Upload candidate PDFs (up to <strong>50 MB</strong> per file). Sorot extracts text page by page
              using PyMuPDF, drafts structured notes across five columns, and runs a screening pass.
            </p>
            <ul className="docs-list">
              <li><strong>Screening decisions:</strong> Mark each paper as <code>core</code>, <code>supporting</code>, or <code>discard</code>.</li>
              <li><strong>Relevance rubric (0–3):</strong> Each paper receives a relevance score and rationale. If you update your project question, use <strong>Rescore relevance</strong> to re-evaluate papers while preserving your manual edits.</li>
              <li><strong>Metadata fixes:</strong> You can edit a paper’s publication year directly without resetting screening decisions.</li>
            </ul>
          </section>

          <section id="stage-audit" className="docs-section">
            <h2>3. Audit &amp; quote verification</h2>
            <p>
              AI drafts notes in five columns: <strong>Problem</strong>, <strong>Method</strong>,{" "}
              <strong>Finding</strong>, <strong>Limitations</strong>, and <strong>So what</strong>.
              A deterministic program—not the AI—checks every factual quote against the paper text:
            </p>
            <div className="docs-grid">
              <div className="docs-card">
                <span className="docs-badge docs-badge-ok">verified</span>
                <p>Quote found verbatim in the paper and highlighted in the PDF/text viewer.</p>
              </div>
              <div className="docs-card">
                <span className="docs-badge docs-badge-warn">verified_loose</span>
                <p>Quote found when punctuation and whitespace differences are ignored.</p>
              </div>
              <div className="docs-card">
                <span className="docs-badge docs-badge-bad">not_found</span>
                <p>Quote does not exist in the paper—treat the note as likely fabricated.</p>
              </div>
            </div>
            <ul className="docs-list">
              <li><strong>Number warnings:</strong> Any number appearing in a note that is missing from its quote is automatically flagged.</li>
              <li><strong>Quote support check:</strong> A secondary check labels whether the quote actually entails the note (<code>supported</code>, <code>partial</code>, <code>unsupported</code>, or <code>unchecked</code>).</li>
              <li><strong>Human verdicts:</strong> Mark each note <strong>Correct</strong>, <strong>Wrong</strong>, or <strong>Unsure</strong>, or edit the note directly (Sorot preserves the original AI draft for auditability).</li>
              <li><strong>Audit Queue &amp; Low-Risk Bulk Accept:</strong> Audit across all papers riskiest-first. For low-risk notes (verified quote + supported), you can preview and confirm a bulk accept batch—all bulk verdicts are tagged and can be undone.</li>
            </ul>
          </section>

          <section id="stage-rank" className="docs-section">
            <h2>4. Rank &amp; bibliography</h2>
            <p>
              Order your audited papers by usefulness and closeness to your research question, then choose
              which papers belong in your final bibliography using the <strong>Bibliography</strong> toggle.
            </p>
            <ul className="docs-list">
              <li>Only selected, non-discarded papers appear in the Literature Review synthesis and exports.</li>
              <li>Download your bibliography anytime as a standard BibTeX file (<code>bibliography.bib</code>).</li>
            </ul>
          </section>

          <section id="stage-review" className="docs-section">
            <h2>5. Literature review &amp; export</h2>
            <p>
              Preview your synthesis built from selected papers and audited notes, then export as{" "}
              <strong>Markdown</strong> or <strong>CSV</strong>. You can export even before every paper is finished:
            </p>
            <ul className="docs-list">
              <li><strong>Human-verified Correct notes</strong> export unmarked.</li>
              <li><strong>Bulk-accepted notes</strong> are tagged <code>[bulk-accepted]</code> (or can be excluded).</li>
              <li><strong>Unaudited notes</strong> are excluded by default or optionally included with an <code>[unaudited]</code> tag—nothing unreviewed ever passes as hand-verified.</li>
            </ul>
          </section>

          <section id="ai-prompts" className="docs-section">
            <h2>Custom AI prompts</h2>
            <p>
              Open <strong>AI prompts</strong> from the user menu (<code>/settings/ai-prompts</code>) to
              customize the system prompts used for extraction, screening, column refresh, and completeness
              review. You can reset any prompt back to its default at any time.
            </p>
          </section>

          <section id="integrations" className="docs-section">
            <h2>Grokbot API &amp; evals</h2>
            <p>
              Connect external agents or scripts using the versioned Grokbot API (<code>/api/grokbot/v1/*</code>):
            </p>
            <ul className="docs-list">
              <li>Generate or rotate your bearer key at <code>/settings/grokbot-api</code>. Full keys are shown once; rotating immediately revokes the previous key.</li>
              <li><strong>Human-in-the-loop safety:</strong> AI claim reviews, screening suggestions, and missing-claim suggestions are stored as <em>pending review</em> and never overwrite human or bulk verdicts. Every batch supports undo via <code>batch_id</code>.</li>
              <li><strong>Evals &amp; traces:</strong> Signed-in users can inspect LLM traces, latency, cost, golden sets, and regression runs at <code>/evals</code>.</li>
            </ul>
            <pre className="docs-code">
{`curl -H "Authorization: Bearer <YOUR_GROKBOT_API_KEY>" \\
  https://<your-sorot-host>/api/grokbot/v1/projects`}
            </pre>
          </section>

          <section id="faq" className="docs-section">
            <h2>Troubleshooting &amp; FAQ</h2>
            <dl className="docs-faq">
              <dt>My PDF upload was rejected as scanned / no text layer.</dt>
              <dd>Sorot requires selectable text to verify quotes. Run OCR on the PDF first, then re-upload.</dd>

              <dt>Why does a quote say “not_found” even though the paper discusses the topic?</dt>
              <dd>The model paraphrased instead of copying verbatim, or hallucinated the quote. Edit the note or mark it Wrong/Unsure.</dd>

              <dt>Can I use Sorot without an AI API key?</dt>
              <dd>You can explore the audit workflow with the built-in sample paper. Live PDF extraction and quote-support checks require a configured API key.</dd>
            </dl>
          </section>
        </main>
      </div>
    </div>
  );
}
