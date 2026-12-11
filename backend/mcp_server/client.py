"""HTTP client wrapper for Sorot /api/grokbot/v1 endpoints."""

from __future__ import annotations

import httpx


class SorotApiClient:
    def __init__(self, base_url: str, bearer_token: str, *, timeout: float = 30.0, transport=None):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {bearer_token}"},
            timeout=timeout,
            transport=transport,
        )

    def list_projects(self) -> dict:
        resp = self._client.get("/api/grokbot/v1/projects")
        resp.raise_for_status()
        return resp.json()

    def list_papers(self, project_id: int, *, fields: str = "summary") -> dict:
        resp = self._client.get(
            f"/api/grokbot/v1/projects/{project_id}/papers", params={"fields": fields}
        )
        resp.raise_for_status()
        return resp.json()

    def audit_progress(self, project_id: int) -> dict:
        resp = self._client.get(f"/api/grokbot/v1/projects/{project_id}/audit/progress")
        resp.raise_for_status()
        return resp.json()

    def submit_screening_suggestion(self, project_id: int, paper_id: int, payload: dict) -> dict:
        resp = self._client.put(
            f"/api/grokbot/v1/projects/{project_id}/papers/{paper_id}/screening-suggestion",
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    def close(self) -> None:
        self._client.close()
