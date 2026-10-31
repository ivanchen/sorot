import {useCallback, useEffect, useMemo, useRef, useState} from "react";
import * as pdfjsLib from "pdfjs-dist";
import pdfWorker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import {api} from "../api/client.js";
import {highlightParagraph, pagesOf, pagesOfRects} from "../utils/highlight.js";
import {findInPdfDocument} from "../utils/pdfSearch.js";

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorker;

function EvidenceStatus({activeClaim, paper, onPdf}) {
  if (!activeClaim) return null;

  const reviewEvidence =
    activeClaim.ai_review?.evidence || activeClaim.ai_suggestion?.evidence || [];
  const pages = reviewEvidence.length
    ? [...new Set(reviewEvidence.map((item) => item.page))]
    : onPdf
      ? pagesOfRects(activeClaim)
      : pagesOf(activeClaim, paper);

  if (reviewEvidence.length) {
    return (
      <>
        <span className="badge b-inf">Grokbot evidence</span> on p.{pages.join(", ")}.
        {onPdf ? " Searching and highlighting the cited text below." : " Highlighted below."}
      </>
    );
  }

  if (activeClaim.kind === "extract" && activeClaim.verification_status !== "not_found") {
    const loose = activeClaim.verification_status === "verified_loose";
    return (
      <>
        <span className={`badge ${loose ? "b-warn" : "b-ok"}`}>
          {loose ? "Quote found (punctuation differs)" : "Quote verified"}
        </span>{" "}
        found on p.{pages.join(", ")}. {onPdf ? "Highlighted on the PDF below." : "Highlighted below."}
      </>
    );
  }
  if (activeClaim.kind === "extract") {
    return (
      <>
        <span className="badge b-bad">Quote NOT found</span> The whole paper was searched. the AI's quote is
        not in the text, so treat this note as fabricated.
      </>
    );
  }
  if (activeClaim.kind === "inference") {
    return (
      <>
        <span className="badge b-inf">AI inference</span> Nothing to highlight. Read the sections it mentions
        and judge for yourself.
      </>
    );
  }
  return (
    <>
      <span className="badge b-inf">Draft</span> This is your own judgment. Edit it, then mark it.
    </>
  );
}

function TextPaperView({paper, activeClaim, focusRef, rangesByParagraph, segments}) {
  return (
    <div>
      {paper.paragraphs.map((paragraph, index) => {
        const ranges = rangesByParagraph[index];
        const body = ranges
          ? highlightParagraph(paragraph.text, ranges)
          : paragraph.text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        const isFocus = Boolean(ranges);
        return (
          <div
            key={index}
            className={`para ${isFocus ? "focus" : ""}`}
            id={`paragraph-${index}`}
            ref={isFocus && segments[0]?.paragraph === index ? focusRef : undefined}
            dangerouslySetInnerHTML={{
              __html: `<span class="meta">p.${paragraph.page_number}</span>${body}`,
            }}
          />
        );
      })}
    </div>
  );
}

function PdfPage({
  pdfDoc,
  pageNumber,
  width,
  quoteRectsOnPage,
  quoteScrollRef,
  searchBoxes,
  activeSearchIndex,
  searchScrollRef,
}) {
  const canvasRef = useRef(null);
  const [page, setPage] = useState(null);

  useEffect(() => {
    let cancelled = false;
    pdfDoc.getPage(pageNumber).then((loaded) => {
      if (!cancelled) setPage(loaded);
    });
    return () => {
      cancelled = true;
    };
  }, [pdfDoc, pageNumber]);

  const viewport = useMemo(() => {
    if (!page || !width) return null;
    const base = page.getViewport({scale: 1});
    return page.getViewport({scale: width / base.width});
  }, [page, width]);

  useEffect(() => {
    if (!page || !viewport) return undefined;
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const context = canvas.getContext("2d");
    canvas.width = viewport.width;
    canvas.height = viewport.height;
    const task = page.render({canvasContext: context, viewport});
    return () => task.cancel?.();
  }, [page, viewport]);

  if (!page || !viewport) {
    return <div className="pdf-page pdf-page-loading" style={{width, minHeight: width * 1.3}} />;
  }

  return (
    <div
      className="pdf-page"
      ref={quoteScrollRef}
      style={{width: viewport.width, height: viewport.height}}
    >
      <canvas
        ref={canvasRef}
        className="pdf-canvas"
        width={viewport.width}
        height={viewport.height}
        style={{width: viewport.width, height: viewport.height}}
      />
      {quoteRectsOnPage.map((item, index) => {
        const [x0, y0, x1, y1] = viewport.convertToViewportRectangle(item.rect);
        const left = Math.min(x0, x1);
        const top = Math.min(y0, y1);
        const boxWidth = Math.abs(x1 - x0);
        const boxHeight = Math.abs(y1 - y0);
        return (
          <div
            key={`q-${index}`}
            className="pdf-highlight"
            style={{left, top, width: boxWidth, height: boxHeight}}
          />
        );
      })}
      {searchBoxes.map((box) => (
        <div
          key={`s-${box.index}`}
          ref={box.index === activeSearchIndex ? searchScrollRef : undefined}
          className={`pdf-search-hit ${box.index === activeSearchIndex ? "current" : ""}`}
          style={{left: box.left, top: box.top, width: box.width, height: box.height}}
        />
      ))}
    </div>
  );
}

function PdfPaperView({projectId, paperId, activeClaim, evidenceFocusQuote, quoteScrollRef}) {
  const containerRef = useRef(null);
  const searchScrollRef = useRef(null);
  const [pdfDoc, setPdfDoc] = useState(null);
  const [numPages, setNumPages] = useState(0);
  const [error, setError] = useState(null);
  const [width, setWidth] = useState(0);
  const [searchText, setSearchText] = useState("");
  const [searchHits, setSearchHits] = useState([]);
  const [activeSearchIndex, setActiveSearchIndex] = useState(-1);
  const [searching, setSearching] = useState(false);
  const [searchMessage, setSearchMessage] = useState("");

  const highlightRects = activeClaim?.highlight_rects ?? [];
  const firstHighlightPage = highlightRects[0]?.page;

  useEffect(() => {
    const node = containerRef.current;
    if (!node) return undefined;
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry?.contentRect.width) setWidth(entry.contentRect.width);
    });
    observer.observe(node);
    if (node.clientWidth) setWidth(node.clientWidth);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      setError(null);
      setPdfDoc(null);
      setNumPages(0);
      setSearchHits([]);
      setActiveSearchIndex(-1);
      try {
        const response = await fetch(`/api/projects/${projectId}/papers/${paperId}/file`, {
          credentials: "include",
        });
        if (!response.ok) throw new Error("Could not load PDF");
        const buffer = await response.arrayBuffer();
        const pdf = await pdfjsLib.getDocument({data: buffer}).promise;
        if (cancelled) return;
        setPdfDoc(pdf);
        setNumPages(pdf.numPages);
      } catch (loadError) {
        if (!cancelled) setError(loadError.message || "Could not load PDF");
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [projectId, paperId]);

  const runSearch = useCallback(
    async (queryOverride) => {
      const query = (queryOverride ?? searchText).trim();
      if (!pdfDoc || !width || !query) {
        setSearchHits([]);
        setActiveSearchIndex(-1);
        setSearchMessage("");
        return;
      }
      setSearching(true);
      setSearchMessage("");
      try {
        const hits = await findInPdfDocument(pdfDoc, query, width);
        setSearchHits(hits);
        setActiveSearchIndex(hits.length ? 0 : -1);
        setSearchMessage(hits.length ? `${hits.length} match${hits.length === 1 ? "" : "es"}` : "No matches");
      } finally {
        setSearching(false);
      }
    },
    [pdfDoc, searchText, width],
  );

  useEffect(() => {
    const evidenceQuote =
      evidenceFocusQuote || activeClaim?.ai_review?.evidence?.[0]?.quote || activeClaim?.ai_suggestion?.evidence?.[0]?.quote;
    if (!evidenceQuote || !pdfDoc || !width) return;
    setSearchText(evidenceQuote);
    runSearch(evidenceQuote);
  }, [
    activeClaim?.id,
    activeClaim?.ai_review?.reviewed_at,
    evidenceFocusQuote,
    pdfDoc,
    width,
    runSearch,
  ]);

  useEffect(() => {
    if (!firstHighlightPage || !quoteScrollRef.current) return;
    quoteScrollRef.current.scrollIntoView({block: "center", behavior: "smooth"});
  }, [activeClaim?.id, firstHighlightPage, quoteScrollRef, pdfDoc]);

  useEffect(() => {
    if (activeSearchIndex < 0 || !searchScrollRef.current) return;
    searchScrollRef.current.scrollIntoView({block: "center", behavior: "smooth"});
  }, [activeSearchIndex, searchHits]);

  function stepSearch(delta) {
    if (!searchHits.length) return;
    setActiveSearchIndex((index) => {
      if (index < 0) return 0;
      return (index + delta + searchHits.length) % searchHits.length;
    });
  }

  return (
    <div className="pdf-pages-host" ref={containerRef}>
      {!error && pdfDoc && width > 0 && (
        <div className="pdf-search-bar row" style={{marginBottom: 10}}>
          <input
            type="search"
            placeholder="Search in PDF…"
            value={searchText}
            onChange={(event) => setSearchText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") runSearch();
            }}
            style={{flex: "1 1 160px", minWidth: 120}}
          />
          <button type="button" disabled={searching || !searchText.trim()} onClick={() => runSearch()}>
            {searching ? "…" : "Find"}
          </button>
          <button type="button" disabled={!searchHits.length} onClick={() => stepSearch(-1)}>
            Prev
          </button>
          <button type="button" disabled={!searchHits.length} onClick={() => stepSearch(1)}>
            Next
          </button>
          {activeClaim?.quote && (
            <button
              type="button"
              disabled={searching}
              onClick={() => {
                setSearchText(activeClaim.quote);
                runSearch(activeClaim.quote);
              }}
            >
              Find quote
            </button>
          )}
          <span className="note">
            {searchHits.length && activeSearchIndex >= 0
              ? `${activeSearchIndex + 1} / ${searchHits.length}`
              : searchMessage}
          </span>
        </div>
      )}
      {error && <p className="note">{error}</p>}
      {!error && (!pdfDoc || !width) && <p className="note">Loading PDF…</p>}
      {!error && pdfDoc && width > 0 && (
        <div className="pdf-pages">
          {Array.from({length: numPages}, (_, index) => index + 1).map((pageNumber) => (
            <PdfPage
              key={pageNumber}
              pdfDoc={pdfDoc}
              pageNumber={pageNumber}
              width={width}
              quoteRectsOnPage={highlightRects.filter((item) => item.page === pageNumber)}
              quoteScrollRef={pageNumber === firstHighlightPage ? quoteScrollRef : undefined}
              searchBoxes={searchHits.filter((hit) => hit.page === pageNumber)}
              activeSearchIndex={activeSearchIndex}
              searchScrollRef={searchScrollRef}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export default function PaperViewer({
  projectId,
  paper,
  activeClaim,
  evidenceFocusQuote,
  title,
  onPaperUpdate,
}) {
  const focusRef = useRef(null);
  const pdfScrollRef = useRef(null);
  const fileInputRef = useRef(null);
  const [attachError, setAttachError] = useState(null);
  const [attaching, setAttaching] = useState(false);

  const evidenceList = evidenceFocusQuote
    ? (activeClaim?.ai_review?.evidence || activeClaim?.ai_suggestion?.evidence || []).filter(
        (item) => item.quote === evidenceFocusQuote,
      )
    : activeClaim?.ai_review?.evidence?.length
      ? activeClaim.ai_review.evidence
      : activeClaim?.ai_suggestion?.evidence || [];
  const segments = evidenceList.length
    ? evidenceList.flatMap((evidence) => {
        const paragraph = paper.paragraphs[evidence.paragraph];
        const start = paragraph?.text.indexOf(evidence.quote) ?? -1;
        return start < 0
          ? []
          : [{paragraph: evidence.paragraph, start, end: start + evidence.quote.length}];
      })
    : activeClaim
      ? activeClaim.highlight_segments
      : [];
  const rangesByParagraph = {};
  segments.forEach((segment) => {
    (rangesByParagraph[segment.paragraph] ||= []).push(segment);
  });

  useEffect(() => {
    if (paper.has_pdf || !focusRef.current) return;
    focusRef.current.scrollIntoView({block: "center", behavior: "smooth"});
  }, [activeClaim?.id, evidenceFocusQuote, paper.has_pdf]);

  const attachPdf = useCallback(
    async (file) => {
      if (!file) return;
      setAttachError(null);
      setAttaching(true);
      try {
        const form = new FormData();
        form.append("file", file);
        const updated = await api(`/api/projects/${projectId}/papers/${paper.id}/file`, {
          method: "POST",
          body: form,
        });
        onPaperUpdate?.(updated);
      } catch (attachErr) {
        setAttachError(attachErr.message);
      } finally {
        setAttaching(false);
      }
    },
    [projectId, paper.id, onPaperUpdate],
  );

  return (
    <div className="viewer card">
      <p className="pane-title">
        Paper (<span>{title}</span>)
      </p>
      <div className="row" style={{marginBottom: 8}}>
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,application/pdf"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            attachPdf(file);
          }}
        />
        <button type="button" disabled={attaching} onClick={() => fileInputRef.current?.click()}>
          {attaching ? "Uploading…" : paper.has_pdf ? "Replace PDF" : "Attach original PDF"}
        </button>
        <span className="note">
          {paper.has_pdf
            ? "Pick the same paper again to refresh PDF highlights."
            : "Shows quotes on the real PDF layout."}
        </span>
      </div>
      {attachError && (
        <p className="note" style={{color: "var(--bad)", marginBottom: 8}}>
          {attachError}
        </p>
      )}
      <div className="note" style={{marginBottom: 8}}>
        <EvidenceStatus activeClaim={activeClaim} paper={paper} onPdf={paper.has_pdf} />
      </div>
      {paper.has_pdf ? (
        <PdfPaperView
          projectId={projectId}
          paperId={paper.id}
          activeClaim={activeClaim}
          evidenceFocusQuote={evidenceFocusQuote}
          quoteScrollRef={pdfScrollRef}
        />
      ) : (
        <TextPaperView
          paper={paper}
          activeClaim={activeClaim}
          focusRef={focusRef}
          rangesByParagraph={rangesByParagraph}
          segments={segments}
        />
      )}
    </div>
  );
}
