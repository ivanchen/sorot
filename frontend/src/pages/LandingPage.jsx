import {Link} from "react-router-dom";
import BrandMark from "../components/BrandMark.jsx";

const workflow = [
  {
    number: "01",
    title: "Gather the literature",
    text: "Bring papers into one workspace and keep your research question close to the evidence.",
  },
  {
    number: "02",
    title: "Check every claim",
    text: "Review notes alongside exact paper quotes, page references, and flags for claims that need attention.",
  },
  {
    number: "03",
    title: "Build your synthesis",
    text: "Rank relevant papers, choose what belongs in your bibliography, and export a review you can keep refining.",
  },
];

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
        <Link className="button landing-signin" to="/login">
          Sign in
          <span aria-hidden="true">→</span>
        </Link>
      </nav>

      <section className="landing-hero">
        <div className="landing-hero-copy">
          <span className="landing-eyebrow">
            <span className="landing-eyebrow-dot" />
            A clearer way to review research
          </span>
          <h1>Read with focus.<br /><span>Write with evidence.</span></h1>
          <p className="landing-lead">
            SOROT turns a growing pile of papers into an organized, evidence-linked literature review
            workflow—so you can see what each study says, check the source, and shape the synthesis yourself.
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
            AI can help draft and cross-check notes. You verify the evidence and make the review decisions.
          </p>
        </div>

        <div
          className="landing-visual"
          aria-label="Illustration of evidence-linked research notes"
          onPointerMove={moveParallax}
          onPointerLeave={resetParallax}
        >
          <div className="landing-orbit landing-orbit-one" />
          <div className="landing-orbit landing-orbit-two" />
          <article className="landing-preview-card">
            <div className="landing-preview-top">
              <span className="landing-preview-mark"><BrandMark size={24} /></span>
              <span>Paper notes</span>
              <span className="landing-preview-page">p. 08</span>
            </div>
            <div className="landing-preview-title">How people compare ranked results</div>
            <div className="landing-preview-meta">Research article · 2024</div>
            <div className="landing-preview-section">
              <span>FINDING</span>
              <p>Participants relied on position, even when item attributes told a different story.</p>
            </div>
            <blockquote>
              “Participants primarily attended to rank position when making their selections.”
            </blockquote>
            <div className="landing-preview-footer">
              <span><i /> Quote found in paper</span>
              <span className="landing-review-pill">Review note</span>
            </div>
          </article>
          <div className="landing-float-tag landing-float-top">
            <span className="landing-tag-icon">✓</span>
            Evidence linked
          </div>
          <div className="landing-float-tag landing-float-bottom">
            <span className="landing-tag-lines"><i /><i /><i /></span>
            Your synthesis, in progress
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
          <div><strong>Make review decisions</strong><p>Check, correct, or question each note in context.</p></div>
        </div>
        <div>
          <span className="landing-value-icon">03</span>
          <div><strong>Move toward synthesis</strong><p>Organize relevant papers and export your working review.</p></div>
        </div>
      </section>

      <section className="landing-explainer" aria-labelledby="landing-explainer-title">
        <div className="landing-section-heading">
          <span className="landing-eyebrow">The problem—and a practical solution</span>
          <h2 id="landing-explainer-title">Good literature reviews need more than a folder of PDFs.</h2>
          <p>
            SOROT helps make the path from reading papers to building a defensible synthesis easier to follow.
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
            <h3>Keep each note connected to the paper—and your decisions.</h3>
            <ul>
              <li>Organize papers and notes around your research question.</li>
              <li>Link factual notes to quotes and page references; check quotes against extracted paper text.</li>
              <li>Review claims, rank relevant studies, select bibliography papers, and export a working synthesis.</li>
            </ul>
            <p className="landing-solution-note">
              AI can assist with drafts and cross-checks. You inspect the evidence and decide what belongs in your review.
            </p>
          </article>
        </div>
      </section>

      <section className="landing-workflow" id="how-it-works">
        <div className="landing-section-heading">
          <span className="landing-eyebrow">From paper to perspective</span>
          <h2>A workflow built around your judgment.</h2>
          <p>Use SOROT to organize the work—not to replace the reading, thinking, or decisions behind it.</p>
        </div>
        <div className="landing-steps">
          {workflow.map((step) => (
            <article className="landing-step" key={step.number}>
              <span>{step.number}</span>
              <h3>{step.title}</h3>
              <p>{step.text}</p>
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
