from paper_audit.auth import hash_password, verify_password
from tests.conftest import TEST_PASSWORD, login


def test_hash_and_verify_password():
    stored = hash_password("correct horse")
    assert stored.startswith("scrypt$")
    assert "correct horse" not in stored
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong", stored)
    assert not verify_password("anything", "garbage")


def test_login_with_wrong_password_fails(client):
    response = client.post("/api/login", json={"username": "alice", "password": "nope"})
    assert response.status_code == 401
    response = client.post("/api/login", json={"username": "nobody", "password": TEST_PASSWORD})
    assert response.status_code == 401


def test_api_requires_login(client):
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/me").status_code == 401


def test_login_logout(client):
    login(client)
    assert client.get("/api/me").json() == {"username": "alice"}
    client.post("/api/logout")
    assert client.get("/api/me").status_code == 401


def test_root_redirects_to_login_when_signed_out(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/login"


def test_users_cannot_see_each_others_papers(client):
    login(client, "alice")
    project_id = client.post("/api/projects", json={"title": "Alice"}).json()["id"]
    paper_id = client.post(f"/api/projects/{project_id}/papers/sample").json()["id"]
    client.post("/api/logout")
    login(client, "bob")
    assert client.get(f"/api/projects/{project_id}").status_code == 404
    assert client.get(f"/api/projects/{project_id}/papers/{paper_id}").status_code == 404
    assert client.delete(f"/api/projects/{project_id}/papers/{paper_id}").status_code == 404
