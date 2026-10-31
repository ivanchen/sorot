export function projectsApi() {
  return "/api/projects";
}

export function projectApi(projectId) {
  return `/api/projects/${projectId}`;
}

export function projectQuestionApi(projectId) {
  return `/api/projects/${projectId}/question`;
}

export function projectLockQuestionApi(projectId) {
  return `/api/projects/${projectId}/question/lock`;
}

export function projectPapersApi(projectId) {
  return `/api/projects/${projectId}/papers`;
}

export function projectPaperApi(projectId, paperId) {
  return `/api/projects/${projectId}/papers/${paperId}`;
}

export function projectPaperMetadataApi(projectId, paperId) {
  return `/api/projects/${projectId}/papers/${paperId}/metadata`;
}

export function projectPaperScreeningApi(projectId, paperId) {
  return `/api/projects/${projectId}/papers/${paperId}/screening`;
}

export function projectPaperScreeningSuggestApi(projectId, paperId) {
  return `/api/projects/${projectId}/papers/${paperId}/screening/suggest`;
}

export function projectPaperClaimsApi(projectId, paperId) {
  return `/api/projects/${projectId}/papers/${paperId}/claims`;
}

export function projectPaperClaimApi(projectId, paperId, claimId) {
  return `/api/projects/${projectId}/papers/${paperId}/claims/${claimId}`;
}

export function projectPaperColumnRefreshApi(projectId, paperId, columnName) {
  const column = encodeURIComponent(columnName);
  return `/api/projects/${projectId}/papers/${paperId}/columns/${column}/refresh-claims`;
}

export function projectReviewMd(projectId) {
  return `/api/projects/${projectId}/review.md`;
}

export function projectReviewCsv(projectId) {
  return `/api/projects/${projectId}/review.csv`;
}

export function projectReviewPreview(projectId) {
  return `/api/projects/${projectId}/review-preview`;
}

export function projectReviewRewriteApi(projectId) {
  return `/api/projects/${projectId}/review/rewrite-from-audit`;
}

export function projectAuditQueueApi(projectId) {
  return `/api/projects/${projectId}/audit/queue`;
}

export function projectAuditProgressApi(projectId) {
  return `/api/projects/${projectId}/audit/progress`;
}

export function projectRelevanceRescoreApi(projectId) {
  return `/api/projects/${projectId}/relevance/rescore`;
}

export function projectRelevanceRescoreStatusApi(projectId) {
  return `/api/projects/${projectId}/relevance/rescore-status`;
}

export function projectBulkAcceptPreviewApi(projectId) {
  return `/api/projects/${projectId}/audit/bulk-accept/preview`;
}

export function projectBulkAcceptApi(projectId) {
  return `/api/projects/${projectId}/audit/bulk-accept`;
}

export function projectBulkAcceptUndoApi(projectId) {
  return `/api/projects/${projectId}/audit/bulk-accept/undo`;
}

export function projectClaimAiAcceptApi(projectId, claimId) {
  return `/api/projects/${projectId}/claims/${claimId}/ai-suggestion/accept`;
}

export function projectClaimAiRejectApi(projectId, claimId) {
  return `/api/projects/${projectId}/claims/${claimId}/ai-suggestion/reject`;
}

export function projectClaimAiReviewEditApi(projectId, claimId) {
  return `/api/projects/${projectId}/claims/${claimId}/ai-review/edit`;
}

export function projectScreeningSuggestionAcceptApi(projectId, paperId) {
  return `/api/projects/${projectId}/papers/${paperId}/screening-suggestion/accept`;
}

export function projectScreeningSuggestionRejectApi(projectId, paperId) {
  return `/api/projects/${projectId}/papers/${paperId}/screening-suggestion/reject`;
}

export function projectRankingsApi(projectId) {
  return `/api/projects/${projectId}/rankings`;
}

export function projectBibliographySelectionApi(projectId) {
  return `/api/projects/${projectId}/bibliography-selection`;
}

export function projectBibliographyExportApi(projectId) {
  return `/api/projects/${projectId}/bibliography.bib`;
}
