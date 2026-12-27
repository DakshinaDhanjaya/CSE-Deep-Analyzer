import json
import httpx
import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.services import cloud_access


def _mock_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_normalize_and_validate_email():
    assert cloud_access.normalize_and_validate_email("  Alice@Gmail.COM ") == "alice@gmail.com"
    for bad in ("", "not-an-email", "a@b", "foo bar@gmail.com"):
        with pytest.raises(cloud_access.CloudAccessError) as exc:
            cloud_access.normalize_and_validate_email(bad)
        assert exc.value.status_code == 400


def test_list_allowed_emails_orders_owner_first(monkeypatch):
    monkeypatch.setattr(cloud_access, "_get_supabase_creds", lambda: ("https://example.supabase.co", "svc-key"))

    def handler(request: httpx.Request):
        assert request.headers["Authorization"] == "Bearer svc-key"
        return httpx.Response(
            200,
            json=[
                {"email": "old@gmail.com", "label": "Tester", "role": "member", "created_at": "2026-01-01T00:00:00Z"},
                {"email": "owner@gmail.com", "label": "Owner", "role": "owner", "created_at": "2025-12-01T00:00:00Z"},
                {"email": "new@gmail.com", "label": "Recruiter", "role": "member", "created_at": "2026-06-01T00:00:00Z"},
            ],
        )

    rows = cloud_access.list_allowed_emails(_client=_mock_client(handler))
    assert [r["email"] for r in rows] == ["owner@gmail.com", "new@gmail.com", "old@gmail.com"]


def test_add_allowed_email_inserts_member_and_preserves_owner_role(monkeypatch):
    monkeypatch.setattr(cloud_access, "_get_supabase_creds", lambda: ("https://example.supabase.co", "svc-key"))
    calls = []

    def handler(request: httpx.Request):
        calls.append((request.method, str(request.url), json.loads(request.content.decode()) if request.content else None))
        if request.method == "GET" and "owner%40gmail.com" in str(request.url):
            return httpx.Response(200, json=[{"email": "owner@gmail.com", "label": "Owner", "role": "owner", "created_at": "2026-01-01T00:00:00Z"}])
        if request.method == "PATCH":
            body = json.loads(request.content.decode())
            assert "role" not in body  # Never downgrade owner role
            return httpx.Response(200, json=[{"email": "owner@gmail.com", "label": body["label"], "role": "owner", "created_at": "2026-01-01T00:00:00Z"}])
        if request.method == "GET":
            return httpx.Response(200, json=[])
        if request.method == "POST":
            body = json.loads(request.content.decode())
            assert body == {"email": "friend@gmail.com", "label": "Friend", "role": "member", "status": "active"}
            return httpx.Response(201, json=[{**body, "created_at": "2026-12-27T00:00:00Z"}])
        return httpx.Response(404)

    # New member insert
    added = cloud_access.add_allowed_email("  Friend@Gmail.com ", "Friend", _client=_mock_client(handler))
    assert added["email"] == "friend@gmail.com"
    assert added["role"] == "member"
    assert added["label"] == "Friend"

    # Existing owner relabel never changes role
    updated = cloud_access.add_allowed_email("owner@gmail.com", "Primary Owner", _client=_mock_client(handler))
    assert updated["role"] == "owner"
    assert updated["label"] == "Primary Owner"


def test_remove_allowed_email_blocks_owner_and_deletes_member(monkeypatch):
    monkeypatch.setattr(cloud_access, "_get_supabase_creds", lambda: ("https://example.supabase.co", "svc-key"))

    def handler(request: httpx.Request):
        if request.method == "GET" and "owner%40gmail.com" in str(request.url):
            return httpx.Response(200, json=[{"email": "owner@gmail.com", "role": "owner"}])
        if request.method == "GET" and "friend%40gmail.com" in str(request.url):
            return httpx.Response(200, json=[{"email": "friend@gmail.com", "role": "member"}])
        if request.method == "DELETE" and "friend%40gmail.com" in str(request.url):
            assert "role=neq.owner" in str(request.url)
            return httpx.Response(200, json=[{"email": "friend@gmail.com"}])
        return httpx.Response(404)

    with pytest.raises(cloud_access.CloudAccessError) as exc:
        cloud_access.remove_allowed_email("owner@gmail.com", _client=_mock_client(handler))
    assert exc.value.status_code == 400
    assert "owner" in exc.value.message.lower()

    res = cloud_access.remove_allowed_email("Friend@Gmail.com", _client=_mock_client(handler))
    assert res == {"deleted": True, "email": "friend@gmail.com"}


def test_missing_credentials_returns_503(monkeypatch):
    monkeypatch.setattr(cloud_access, "_get_supabase_creds", lambda: ("", ""))
    client = TestClient(create_app())
    r = client.get("/api/cloud/allowed-emails")
    assert r.status_code == 503
    assert "SUPABASE_SERVICE_ROLE_KEY" in r.json()["error"]


def test_fastapi_routes_block_invalid_email_and_owner_delete(monkeypatch):
    monkeypatch.setattr("server.routes.sync.list_allowed_emails", lambda: [{"email": "owner@gmail.com", "label": "Owner", "role": "owner", "created_at": "2026-01-01T00:00:00Z"}])
    def _block_owner(email: str):
        raise cloud_access.CloudAccessError("Cannot remove owner account.", status_code=400)
    monkeypatch.setattr("server.routes.sync.remove_allowed_email", _block_owner)

    client = TestClient(create_app())
    r_list = client.get("/api/cloud/allowed-emails")
    assert r_list.status_code == 200
    assert r_list.json()["count"] == 1

    r_bad = client.post("/api/cloud/allowed-emails", json={"email": "bad-email", "label": "X"})
    assert r_bad.status_code == 400

    r_del = client.delete("/api/cloud/allowed-emails/owner@gmail.com")
    assert r_del.status_code == 400
    assert "owner" in r_del.json()["error"].lower()


def test_set_allowed_email_status_hold_resume_and_owner_block(monkeypatch):
    monkeypatch.setattr(cloud_access, "_get_supabase_creds", lambda: ("https://example.supabase.co", "svc-key"))

    def handler(request: httpx.Request):
        if request.method == "GET" and "owner%40gmail.com" in str(request.url):
            return httpx.Response(200, json=[{"email": "owner@gmail.com", "label": "Owner", "role": "owner", "status": "active"}])
        if request.method == "GET" and "friend%40gmail.com" in str(request.url):
            return httpx.Response(200, json=[{"email": "friend@gmail.com", "label": "Friend", "role": "member", "status": "active"}])
        if request.method == "PATCH" and "friend%40gmail.com" in str(request.url):
            body = json.loads(request.content.decode())
            return httpx.Response(200, json=[{"email": "friend@gmail.com", "label": "Friend", "role": "member", "status": body["status"]}])
        return httpx.Response(404)

    # Reject invalid status
    with pytest.raises(cloud_access.CloudAccessError) as exc_bad:
        cloud_access.set_allowed_email_status("friend@gmail.com", "banned", _client=_mock_client(handler))
    assert exc_bad.value.status_code == 400

    # Block placing owner on hold
    with pytest.raises(cloud_access.CloudAccessError) as exc_own:
        cloud_access.set_allowed_email_status("owner@gmail.com", "on_hold", _client=_mock_client(handler))
    assert exc_own.value.status_code == 400
    assert "owner" in exc_own.value.message.lower()

    # Hold and resume member
    held = cloud_access.set_allowed_email_status("Friend@Gmail.com", "on_hold", _client=_mock_client(handler))
    assert held["status"] == "on_hold"
    resumed = cloud_access.set_allowed_email_status("Friend@Gmail.com", "active", _client=_mock_client(handler))
    assert resumed["status"] == "active"

    # Verify PATCH route wiring
    monkeypatch.setattr(
        "server.routes.sync.set_allowed_email_status",
        lambda email, status: {"email": email, "role": "member", "status": status},
    )
    client = TestClient(create_app())
    r = client.patch("/api/cloud/allowed-emails/friend%40gmail.com/status", json={"status": "on_hold"})
    assert r.status_code == 200
    assert r.json()["item"]["status"] == "on_hold"


def test_set_allowed_email_status_errors_if_not_persisted(monkeypatch):
    monkeypatch.setattr(cloud_access, "_get_supabase_creds", lambda: ("https://example.supabase.co", "svc-key"))

    def empty_patch_handler(request: httpx.Request):
        if request.method == "GET":
            return httpx.Response(200, json=[{"email": "friend@gmail.com", "label": "Friend", "role": "member", "status": "active"}])
        if request.method == "PATCH":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    with pytest.raises(cloud_access.CloudAccessError) as exc:
        cloud_access.set_allowed_email_status("friend@gmail.com", "on_hold", _client=_mock_client(empty_patch_handler))
    assert exc.value.status_code == 502
