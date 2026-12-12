"""Tests for the public /documentations SPA route."""


def test_documentations_route_is_public(client):
    res = client.get("/documentations")
    assert res.status_code == 200
