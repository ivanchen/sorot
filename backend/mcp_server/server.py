"""MCP server entrypoint (bound to 127.0.0.1:8150 when run standalone)."""

from __future__ import annotations

import os

from mcp_server.client import SorotApiClient
from mcp_server.schemas import ScreeningSuggestionInput

DEFAULT_HOST = os.environ.get("MCP_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("MCP_PORT", "8150"))
SOROT_INTERNAL_URL = os.environ.get("SOROT_INTERNAL_URL", "http://127.0.0.1:8000")


def tool_list_projects(token: str, *, base_url: str = SOROT_INTERNAL_URL, transport=None) -> dict:
    client = SorotApiClient(base_url, token, transport=transport)
    try:
        return client.list_projects()
    finally:
        client.close()


def tool_list_papers(
    token: str, project_id: int, *, fields: str = "summary", base_url: str = SOROT_INTERNAL_URL, transport=None
) -> dict:
    client = SorotApiClient(base_url, token, transport=transport)
    try:
        return client.list_papers(project_id, fields=fields)
    finally:
        client.close()


def tool_suggest_screening(
    token: str,
    project_id: int,
    paper_id: int,
    suggestion: ScreeningSuggestionInput,
    *,
    base_url: str = SOROT_INTERNAL_URL,
    transport=None,
) -> dict:
    client = SorotApiClient(base_url, token, transport=transport)
    try:
        return client.submit_screening_suggestion(
            project_id, paper_id, suggestion.model_dump(exclude_none=True)
        )
    finally:
        client.close()
