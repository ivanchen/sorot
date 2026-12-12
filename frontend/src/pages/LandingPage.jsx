import {Link} from "react-router-dom";
import BrandMark from "../components/BrandMark.jsx";

const workflow = [
  {
    number: "01",
    stage: "Literature",
    title: "Collect and screen papers",
    text: "Upload PDFs, see paper details, and organize candidate studies around your project question.",
  },
  {
    number: "02",
    stage: "Audit",
    title: "Peer-review every claim",
    text: "Review notes beside their cited quotes and page numbers. Mark each claim Correct, Wrong, or Unsure.",
  },
  {
    number: "03",
    stage: "Rank & bibliography",
    title: "Choose what belongs",
    text: "Rank papers by usefulness, include the ones you want, and review your bibliography selection.",
  },
  {
    number: "04",
    stage: "Literature review",
    title: "Build your synthesis",
    text: "Preview a review built from selected papers and audited notes, then download Markdown or CSV.",
  },
];

function WorkflowScreen({stage}) {
  if (stage === "Literature") {
    return (
      <div className="landing-screen landing-screen-literature">
        <div className="landing-screen-toolbar"><span>Project papers</span><span className="landing-screen-action">+ Add PDFs</span></div>
        <div className="landing-paper-row"><i className="landing-file-icon">PDF</i><span><b>Ranked interfaces and choice</b><small>Research article · 2024</small></span><em>Review</em></div>
        <div className="landing-paper-row"><i className="landing-file-icon">PDF</i><span><b>How people compare options</b><small>Conference paper · 2023</small></span><em>Review</em></div>
        <div className="landing-paper-row landing-paper-muted"><i className="landing-file-icon">PDF</i><span><b>Visual search in large catalogs</b><small>Journal article · 2022</small></span><em>Queued</em></div>
      </div>
    );
  }
  if (stage === "Audit") {
    return (
      <div className="landing-screen landing-screen-audit">
        <div className="landing-screen-toolbar"><span>Audit · Finding</span><span>Claim 3 of 8</span></div>
        <div className="landing-audit-claim"><small>EXTRACTED NOTE</small><p>Participants relied on rank position when making choices.</p></div>
        <div className="landing-audit-quote"><small>QUOTE · PAGE 8</small><p>“Participants primarily attended to <mark>rank position</mark> when making their selections.”</p></div>
        <div className="landing-audit-actions"><span>Correct</span><span>Wrong</span><span>Unsure</span></div>
      </div>
    );
  }
  if (stage === "Rank & bibliography") {
    return (
      <div className="landing-screen landing-screen-rank">
        <div className="landing-screen-toolbar"><span>Rank papers</span><span>2 included</span></div>
        <div className="landing-rank-row landing-rank-head"><span>#</span><span>Paper</span><span>Include</span><span>Useful</span></div>
        <div className="landing-rank-row"><span>1</span><b>Ranked interfaces…</b><span className="landing-include">✓</span><span>92%</span></div>
        <div className="landing-rank-row"><span>2</span><b>How people compare…</b><span className="landing-include">✓</span><span>81%</span></div>
        <div className="landing-rank-row"><span>3</span><b>Visual search…</b><span className="landing-exclude">—</span><span>54%</span></div>
        <div className="landing-save-row"><span>Save rankings</span></div>
      </div>
    );
  }
  return (
    <div className="landing-screen landing-screen-review">
      <div className="landing-screen-toolbar"><span>Literature review</span><span>Preview</span></div>
      <div className="landing-review-lines">
        <b>How ranked presentation shapes choice</b>
        <p>Across the selected studies, rank position influenced how people compared available options.</p>
        <p>One study found that participants primarily attended to rank position when making selections <span>[1]</span>.</p>
        <i /><i /><i />
      </div>
      <div className="landing-review-actions"><span>Download Markdown</span><span>Download CSV</span></div>
    </div>
  );
}

export default function LandingPage() {
  function moveParallax(event) {
    if (event.pointerType !== "mouse" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - bounds.left) / bounds.width - 0.5) * 2;
    const y = ((event.clientY - bounds.top) / bounds.height - 0.5) * 2;
    const style = event.currentTarget.style;
    style.setProperty("--orbit-one-x", `${x * 9}px`);
    style.setProperty("--orbit-one-y", `${y * 8}px`);
    style.setProperty("--orbit-two-x", `${x * -13}px`);
    style.setProperty("--orbit-two-y", `${y * -11}px`);
    style.setProperty("--card-x", `${x * -11}px`);
    style.setProperty("--card-y", `${y * -9}px`);
    style.setProperty("--card-rotate-x", `${y * -3}deg`);
    style.setProperty("--card-rotate-y", `${x * 3}deg`);
    style.setProperty("--float-top-x", `${x * -17}px`);
    style.setProperty("--float-top-y", `${y * -13}px`);
    style.setProperty("--float-bottom-x", `${x * 14}px`);
    style.setProperty("--float-bottom-y", `${y * 12}px`);
  }

  function resetParallax(event) {
    const style = event.currentTarget.style;
    for (const property of [
      "--orbit-one-x",
      "--orbit-one-y",
      "--orbit-two-x",
      "--orbit-two-y",
      "--card-x",
      "--card-y",
      "--float-top-x",
      "--float-top-y",
      "--float-bottom-x",
      "--float-bottom-y",
    ]) {
      style.setProperty(property, "0px");
    }
    style.setProperty("--card-rotate-x", "0deg");
    style.setProperty("--card-rotate-y", "0deg");
  }

  return (
    <main className="landing-page">
      <nav className="landing-nav" aria-label="Main navigation">
        <Link className="landing-brand" to="/" aria-label="SOROT home">
          <BrandMark size={40} />
          <span>SOROT</span>
        </Link>
        <div style={{display: "flex", alignItems: "center", gap: "16px"}}>
          <Link className="landing-secondary" to="/documentations">
            Documentation
          </Link>
          <Link className="button landing-signin" to="/login">
            Sign in
            <span aria-hidden="true">→</span>
          </Link>
        </div>
      </nav>

      <section className="landing-hero">
        <div className="landing-hero-copy">
          <span className="landing-eyebrow">
            <span className="landing-eyebrow-dot" />
            Human peer review for your literature review
          </span>
          <h1>Read with focus.<br /><span>Write with evidence.</span></h1>
          <p className="landing-lead">
            SOROT gives you a structured space to review papers like a peer reviewer: inspect each claim,
            check its evidence, leave a decision, and build the synthesis yourself.
          </p>
          <div className="landing-actions">
            <Link className="button landing-primary" to="/login">
              Open your workspace <span aria-hidden="true">→</span>
            </Link>
            <a className="landing-secondary" href="#how-it-works">
              Explore the workflow
            </a>
          </div>
          <p className="landing-trust">
            Human review stays at the center. AI only helps prepare notes and cross-check evidence.
          </p>
        </div>

        <div
          className="landing-visual"
          aria-label="Preview of the SOROT paper audit interface"
          onPointerMove={moveParallax}
          onPointerLeave={resetParallax}
        >
          <div className="landing-orbit landing-orbit-one" />
          <div className="landing-orbit landing-orbit-two" />
          <article className="landing-app-window">
            <header className="landing-app-topbar">
              <span className="landing-app-brand"><BrandMark size={20} /> SOROT</span>
              <span className="landing-app-project">Ranked results study</span>
              <span className="landing-app-avatar">I</span>
            </header>
            <div className="landing-app-body">
              <nav className="landing-app-rail" aria-label="Illustrated project steps">
                {["Question", "Literature", "Audit", "Rank", "Bibliography", "Review"].map((item, index) => (
                  <span className={item === "Audit" ? "is-current" : ""} key={item}>
                    <i>{index + 1}</i>{item}
                  </span>
                ))}
              </nav>
              <div className="landing-app-content">
                <div className="landing-app-heading">
                  <div><small>HUMAN PEER REVIEW</small><h2>How people compare ranked results</h2><p>Finding · claim 3 of 8</p></div>
                  <span className="landing-app-page">Page 8</span>
                </div>
                <div className="landing-app-note">
                  <small>CLAIM TO REVIEW</small>
                  <p>Participants relied on rank position when making choices.</p>
                </div>
                <div className="landing-app-evidence">
                  <small>LINKED EVIDENCE · P. 8</small>
                  <p>“Participants primarily attended to <mark>rank position</mark> when making their selections.”</p>
                  <span><i /> Quote found in paper</span>
                </div>
                <div className="landing-app-verdicts">
                  <span className="is-correct">Correct</span><span>Wrong</span><span>Unsure</span>
                </div>
              </div>
            </div>
          </article>
          <div className="landing-float-tag landing-float-top">
            <span className="landing-tag-icon">✓</span>
            Evidence ready for review
          </div>
          <div className="landing-float-tag landing-float-bottom">
            <span className="landing-tag-lines"><i /><i /><i /></span>
            Your decision stays yours
          </div>
        </div>
      </section>

      <section className="landing-value" aria-label="What SOROT helps you do">
        <div>
          <span className="landing-value-icon">01</span>
          <div><strong>Keep claims traceable</strong><p>Connect research notes to passages and page numbers.</p></div>
        </div>
        <div>
          <span className="landing-value-icon">02</span>
          <div><strong>Human peer review</strong><p>Check, correct, or question each note in context.</p></div>
        </div>
        <div>
          <span className="landing-value-icon">03</span>
          <div><strong>Move toward synthesis</strong><p>Organize relevant papers and export your working review.</p></div>
        </div>
      </section>

      <section className="landing-explainer" aria-labelledby="landing-explainer-title">
        <div className="landing-section-heading">
          <span className="landing-eyebrow">The problem—and a practical solution</span>
          <h2 id="landing-explainer-title">Research needs a reviewer, not just a generator.</h2>
          <p>
            SOROT turns literature review into a traceable human review process, from the first paper to the final synthesis.
          </p>
        </div>
        <div className="landing-problem-solution">
          <article className="landing-problem">
            <span className="landing-story-label"><i /> THE PROBLEM</span>
            <h3>Research notes get scattered. Evidence gets hard to retrace.</h3>
            <ul>
              <li>Important findings are buried across dozens of papers and files.</li>
              <li>A summary can lose the exact passage and page it came from.</li>
              <li>It is difficult to see which claims are reliable and how studies connect to your question.</li>
            </ul>
          </article>
          <article className="landing-solution">
            <span className="landing-story-label"><i /> THE SOROT SOLUTION</span>
            <h3>Review every claim like a peer reviewer.</h3>
            <ul>
              <li>Organize papers and notes around your research question.</li>
              <li>Link factual notes to quotes and page references; check quotes against extracted paper text.</li>
              <li>Make the final call on every claim, rank relevant studies, select bibliography papers, and export a working synthesis.</li>
            </ul>
            <p className="landing-solution-note">
              AI can assist with drafts and cross-checks. The human reviewer inspects the evidence and decides what belongs.
            </p>
          </article>
        </div>
      </section>

      <section className="landing-workflow" id="how-it-works">
        <div className="landing-section-heading">
          <span className="landing-eyebrow">Take a look inside</span>
          <h2>One workspace for human peer review.</h2>
          <p>Here’s what you work with at each step. AI may help prepare notes, but you inspect sources and make the review decisions.</p>
        </div>
        <div className="landing-steps">
          {workflow.map((step) => (
            <article className="landing-step" key={step.number}>
              <WorkflowScreen stage={step.stage} />
              <div className="landing-step-copy">
                <span>{step.number} · {step.stage}</span>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="landing-cta">
        <div>
          <span className="landing-eyebrow">A more grounded literature review</span>
          <h2>Start with the evidence.</h2>
          <p>Bring your research question and papers into a workspace designed to keep the source in view.</p>
        </div>
        <Link className="button landing-primary" to="/login">
          Sign in to SOROT <span aria-hidden="true">→</span>
        </Link>
      </section>

      <footer className="landing-footer">
        <Link className="landing-brand" to="/" aria-label="SOROT home">
          <BrandMark size={28} />
          <span>SOROT</span>
        </Link>
        <span>Evidence in view. Your thinking at the center.</span>
      </footer>
    </main>
  );
}
