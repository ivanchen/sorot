const NUMBER_PATTERN = /\d+(?:[.,]\d+)*%?/g;

export function escapeHtml(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function highlightParagraph(text, ranges) {
  let html = "";
  let cursor = 0;
  for (const range of [...ranges].sort((a, b) => a.start - b.start)) {
    html +=
      escapeHtml(text.slice(cursor, range.start)) +
      "<mark>" +
      escapeHtml(text.slice(range.start, range.end)) +
      "</mark>";
    cursor = range.end;
  }
  return html + escapeHtml(text.slice(cursor));
}

export function highlightNumbers(text) {
  return escapeHtml(text).replace(NUMBER_PATTERN, (match) => `<span class="num">${match}</span>`);
}

export const VERDICT_LABELS = {correct: "✓ Correct", wrong: "✗ Wrong", unsure: "? Unsure"};

export function pagesOf(claim, paper) {
  return [
    ...new Set(claim.highlight_segments.map((segment) => paper.paragraphs[segment.paragraph].page_number)),
  ];
}

export function pagesOfRects(claim) {
  return [...new Set((claim.highlight_rects ?? []).map((item) => item.page))];
}
