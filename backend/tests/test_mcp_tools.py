"""Unit tests for Feature 3 (MCP server tools & schemas)."""

import httpx

from mcp_server.schemas import ScreeningSuggestionInput
from mcp_server.server import tool_list_papers, tool_list_projects, tool_suggest_screening


def test_mcp_tools_forward_bearer_token_and_payload():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("authorization")))
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    assert tool_list_projects("tok123", base_url="http://test", transport=transport) == {"ok": True}
    assert tool_list_papers("tok123", 5, base_url="http://test", transport=transport) == {"ok": True}
    payload = ScreeningSuggestionInput(decision="core", relevance=3, reason="Matches RQ")
    assert tool_suggest_screening("tok123", 5, 9, payload, base_url="http://test", transport=transport) == {"ok": True}
    assert all(auth == "Bearer tok123" for _, _, auth in seen)
