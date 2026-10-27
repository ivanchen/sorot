// Paper Audit frontend. Plain JS, no build step.

const $ = id => document.getElementById(id);
const NUMBER_PATTERN = /\d+(?:[.,]\d+)*%?/g;
const VERDICT_LABELS = {correct: "✓ Correct", wrong: "✗ Wrong", unsure: "? Unsure"};

const state = {
  paper: null,          // full paper being audited
  activeClaimId: null,
};

function escapeHtml(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: options.body instanceof FormData ? {} : {"Content-Type": "application/json"},
  });
  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("Not logged in");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}

function showView(name) {
  ["library-view", "audit-view", "summary-view"].forEach(id => $(id).classList.toggle("hidden", id !== name));
  window.scrollTo(0, 0);
}

// ---------- library ----------

async function loadLibrary() {
  showView("library-view");
  const [me, status, project, papers] = await Promise.all([
    api("/api/me"), api("/api/status"), api("/api/project"), api("/api/papers"),
  ]);
  $("current-user").textContent = me.username;
  $("llm-banner").classList.toggle("hidden", status.llm_configured);
  $("project-description").value = project.description;
  renderPaperRows(papers);
}

function renderPaperRows(papers) {
  $("empty-library").classList.toggle("hidden", papers.length > 0);
  $("audited-paper-count").textContent =
    papers.filter(paper => paper.claim_count > 0 && paper.audited_count === paper.claim_count).length;
  $("paper-rows").innerHTML = papers.map(paper => {
    const complete = paper.claim_count > 0 && paper.audited_count === paper.claim_count;
    const byline = [paper.authors, paper.year].filter(Boolean).join(" · ");
    return `<tr>
      <td class="title-cell"><b>${escapeHtml(paper.title || paper.filename)}</b><br><span class="note">${escapeHtml(byline || paper.filename)}</span></td>
      <td>${complete ? '<span class="badge b-ok">✓ Done</span>' : ""}${paper.audited_count} / ${paper.claim_count}<br><span class="note">${paper.correct_count} correct</span></td>
      <td>${paper.not_found_count ? `<span class="badge b-bad">${paper.not_found_count}</span>` : '<span class="note">0</span>'}</td>
      <td style="white-space:nowrap"><button data-open="${paper.id}">Audit</button> <button class="danger" data-delete="${paper.id}">Delete</button></td>
    </tr>`;
  }).join("");
}

async function saveProject() {
  await api("/api/project", {method: "PUT", body: JSON.stringify({description: $("project-description").value})});
  $("project-saved").textContent = "Saved";
  setTimeout(() => { $("project-saved").textContent = ""; }, 2000);
}

async function uploadFiles(files) {
  const pdfs = [...files].filter(file => file.name.toLowerCase().endsWith(".pdf"));
  if (!pdfs.length) return;
  // Save the project text first so the "So what" drafts use the latest version.
  await saveProject();
  const queue = $("upload-queue");
  const items = pdfs.map(file => {
    const item = document.createElement("li");
    item.textContent = `○ ${file.name}: waiting`;
    queue.appendChild(item);
    return item;
  });
  // One at a time: each upload makes one Claude request.
  for (let index = 0; index < pdfs.length; index++) {
    const file = pdfs[index], item = items[index];
    item.textContent = `… ${file.name}: extracting text, asking Claude, checking quotes`;
    const form = new FormData();
    form.append("file", file);
    try {
      const paper = await api("/api/papers", {method: "POST", body: form});
      item.className = "done";
      item.textContent = `✓ ${file.name}: ${paper.claim_count} notes, ${paper.not_found_count} quotes not found`;
    } catch (error) {
      item.className = "failed";
      item.textContent = `✗ ${file.name}: ${error.message}`;
    }
    renderPaperRows(await api("/api/papers"));
  }
}

// ---------- audit ----------

async function openPaper(paperId) {
  state.paper = await api(`/api/papers/${paperId}`);
  state.activeClaimId = null;
  showView("audit-view");
  $("paper-title").textContent = state.paper.title || state.paper.filename;
  renderClaims();
  if (state.paper.claims.length) selectClaim(state.paper.claims[0].id);
  updateProgress();
}

function activeClaim() {
  return state.paper.claims.find(claim => claim.id === state.activeClaimId) || null;
}

function highlightParagraph(text, ranges) {
  let html = "", cursor = 0;
  for (const range of [...ranges].sort((a, b) => a.start - b.start)) {
    html += escapeHtml(text.slice(cursor, range.start)) + "<mark>" + escapeHtml(text.slice(range.start, range.end)) + "</mark>";
    cursor = range.end;
  }
  return html + escapeHtml(text.slice(cursor));
}

function pagesOf(claim) {
  return [...new Set(claim.highlight_segments.map(segment => state.paper.paragraphs[segment.paragraph].page_number))];
}

function renderPaper() {
  const claim = activeClaim();
  const segments = claim ? claim.highlight_segments : [];
  const rangesByParagraph = {};
  segments.forEach(segment => { (rangesByParagraph[segment.paragraph] ||= []).push(segment); });

  $("paper-text").innerHTML = state.paper.paragraphs.map((paragraph, index) => {
    const ranges = rangesByParagraph[index];
    const body = ranges ? highlightParagraph(paragraph.text, ranges) : escapeHtml(paragraph.text);
    return `<div class="para ${ranges ? "focus" : ""}" id="paragraph-${index}"><span class="meta">p.${paragraph.page_number}</span>${body}</div>`;
  }).join("");

  const status = $("evidence-status");
  if (!claim) { status.textContent = ""; return; }
  if (claim.kind === "extract" && claim.verification_status !== "not_found") {
    const loose = claim.verification_status === "verified_loose";
    status.innerHTML = `<span class="badge ${loose ? "b-warn" : "b-ok"}">${loose ? "Quote found (punctuation differs)" : "Quote verified"}</span> found on p.${pagesOf(claim).join(", ")}. Highlighted below.`;
    $(`paragraph-${segments[0].paragraph}`).scrollIntoView({block: "center", behavior: "smooth"});
  } else if (claim.kind === "extract") {
    status.innerHTML = `<span class="badge b-bad">Quote NOT found</span> The whole paper was searched. Claude's quote is not in the text, so treat this note as fabricated.`;
  } else if (claim.kind === "inference") {
    status.innerHTML = `<span class="badge b-inf">AI inference</span> Nothing to highlight. Read the sections it mentions and judge for yourself.`;
  } else {
    status.innerHTML = `<span class="badge b-inf">Draft</span> This is your own judgment. Edit it, then mark it.`;
  }
}

function highlightNumbers(text) {
  return escapeHtml(text).replace(NUMBER_PATTERN, match => `<span class="num">${match}</span>`);
}

function claimHtml(claim) {
  let badge = "", extra = "";
  if (claim.kind === "extract") {
    if (claim.verification_status === "not_found") {
      badge = '<span class="badge b-bad">Quote not found</span>';
      extra = `<div class="alert bad">Claude cited “${escapeHtml(claim.quote)}”, but this text isn't in the paper. Suggested verdict: Wrong.</div>`;
    } else {
      const loose = claim.verification_status === "verified_loose";
      badge = `<span class="badge ${loose ? "b-warn" : "b-ok"}">Quote ${loose ? "found (loose)" : "verified"} · p.${pagesOf(claim).join(", ")}</span>`;
      extra = `<div class="quote">“${escapeHtml(claim.quote)}”</div>`;
    }
    if (claim.number_warnings.length) {
      extra += `<div class="alert warn">Number${claim.number_warnings.length > 1 ? "s" : ""} ${claim.number_warnings.map(escapeHtml).join(", ")} in the note ${claim.number_warnings.length > 1 ? "do" : "does"} not appear in the quote. Check it against the paper.</div>`;
    }
  } else if (claim.kind === "inference") {
    badge = '<span class="badge b-inf">AI inference</span>';
    extra = `<div class="alert inf">${escapeHtml(claim.rationale || "")}</div>`;
  } else {
    badge = '<span class="badge b-inf">Draft from your project</span>';
    extra = `<textarea aria-label="Edit draft" data-draft="${claim.id}">${escapeHtml(claim.text)}</textarea>`;
  }
  const body = claim.kind === "draft" ? "" : `<p>${highlightNumbers(claim.text)}</p>`;
  const buttons = Object.entries(VERDICT_LABELS).map(([value, label]) =>
    `<button data-claim="${claim.id}" data-verdict="${value}" class="${claim.verdict === value ? "sel-" + value : ""}">${label}</button>`
  ).join("");
  return `<div class="claim ${state.activeClaimId === claim.id ? "active" : ""}" data-claim-card="${claim.id}">
    ${badge}${body}${extra}<div class="verdicts">${buttons}</div></div>`;
}

function renderClaims() {
  const columns = [...new Set(state.paper.claims.map(claim => claim.column))];
  $("claim-list").innerHTML = columns.map(column =>
    `<div class="col"><h3>${escapeHtml(column)}</h3>${state.paper.claims.filter(claim => claim.column === column).map(claimHtml).join("")}</div>`
  ).join("");
}

function selectClaim(claimId) {
  state.activeClaimId = claimId;
  document.querySelectorAll("[data-claim-card]").forEach(card =>
    card.classList.toggle("active", Number(card.dataset.claimCard) === claimId));
  renderPaper();
}

async function setVerdict(claimId, verdict) {
  const claim = state.paper.claims.find(item => item.id === claimId);
  const body = {verdict};
  const draft = document.querySelector(`[data-draft="${claimId}"]`);
  if (draft) body.text = draft.value;
  Object.assign(claim, await api(`/api/papers/${state.paper.id}/claims/${claimId}`, {method: "PUT", body: JSON.stringify(body)}));
  renderClaims();
  selectClaim(claimId);
  updateProgress();
}

function updateProgress() {
  const total = state.paper.claims.length;
  const audited = state.paper.claims.filter(claim => claim.verdict).length;
  $("progress-bar").style.width = (total ? audited / total * 100 : 0) + "%";
  $("progress-text").textContent = `${audited} of ${total} notes audited`;
  $("finish-button").disabled = audited < total;
}

// ---------- summary ----------

async function showSummary() {
  showView("summary-view");
  const count = verdict => state.paper.claims.filter(claim => claim.verdict === verdict).length;
  $("verdict-summary").innerHTML =
    `<div><b style="color:var(--ok)">${count("correct")}</b>Correct</div>` +
    `<div><b style="color:var(--bad)">${count("wrong")}</b>Wrong</div>` +
    `<div><b style="color:var(--warn)">${count("unsure")}</b>Unsure</div>`;
  const response = await fetch(`/api/papers/${state.paper.id}/export.md`);
  $("paper-export").textContent = await response.text();
}

// ---------- wiring ----------

const dropZone = $("drop-zone");
["dragenter", "dragover"].forEach(name => dropZone.addEventListener(name, event => { event.preventDefault(); dropZone.classList.add("hover"); }));
["dragleave", "drop"].forEach(name => dropZone.addEventListener(name, event => { event.preventDefault(); dropZone.classList.remove("hover"); }));
dropZone.addEventListener("drop", event => uploadFiles(event.dataTransfer.files));
$("choose-file-button").addEventListener("click", () => $("file-input").click());
$("file-input").addEventListener("change", event => { uploadFiles(event.target.files); event.target.value = ""; });
$("sample-button").addEventListener("click", async () => {
  const paper = await api("/api/papers/sample", {method: "POST"});
  openPaper(paper.id);
});
$("save-project-button").addEventListener("click", saveProject);

$("paper-rows").addEventListener("click", async event => {
  const openId = event.target.dataset.open, deleteId = event.target.dataset.delete;
  if (openId) openPaper(Number(openId));
  if (deleteId && confirm("Delete this paper and its notes?")) {
    await api(`/api/papers/${deleteId}`, {method: "DELETE"});
    renderPaperRows(await api("/api/papers"));
  }
});

$("claim-list").addEventListener("click", event => {
  const verdictButton = event.target.closest("[data-verdict]");
  if (verdictButton) { setVerdict(Number(verdictButton.dataset.claim), verdictButton.dataset.verdict); return; }
  if (event.target.closest("textarea")) return;
  const card = event.target.closest("[data-claim-card]");
  if (card) selectClaim(Number(card.dataset.claimCard));
});

$("finish-button").addEventListener("click", showSummary);
$("back-to-library-button").addEventListener("click", loadLibrary);
$("summary-library-button").addEventListener("click", loadLibrary);
$("home-link").addEventListener("click", event => { event.preventDefault(); loadLibrary(); });
$("back-to-audit-button").addEventListener("click", () => showView("audit-view"));
$("copy-button").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("paper-export").textContent); $("copy-button").textContent = "Copied"; }
  catch { $("copy-button").textContent = "Select and copy manually"; }
});
$("logout-button").addEventListener("click", async () => {
  await fetch("/api/logout", {method: "POST"});
  window.location.href = "/login";
});

loadLibrary();
