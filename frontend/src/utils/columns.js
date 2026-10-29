export const COLUMN_ORDER = ["Problem", "Method", "Finding", "Limitations", "So what"];

export function autoColumnSummary(claims, column) {
  return claims
    .filter((claim) => claim.column === column && claim.verdict === "correct")
    .map((claim) => claim.text.trim())
    .filter(Boolean)
    .join(" ");
}

export function columnFullyAudited(claims, column) {
  const columnClaims = claims.filter((claim) => claim.column === column);
  return columnClaims.length > 0 && columnClaims.every((claim) => claim.verdict);
}

export function paperColumns(claims) {
  const seen = new Set();
  const ordered = [];
  for (const column of COLUMN_ORDER) {
    if (claims.some((claim) => claim.column === column)) {
      seen.add(column);
      ordered.push(column);
    }
  }
  for (const claim of claims) {
    if (!seen.has(claim.column)) ordered.push(claim.column);
  }
  return ordered;
}

export function columnsReadyForReview(columns, columnTexts) {
  return columns.every((column) => (columnTexts[column] ?? "").trim().length > 0);
}

export function initialColumnTexts(paper) {
  const saved = paper.column_summaries || {};
  const texts = {};
  for (const column of paperColumns(paper.claims)) {
    texts[column] = saved[column] ?? autoColumnSummary(paper.claims, column);
  }
  return texts;
}
