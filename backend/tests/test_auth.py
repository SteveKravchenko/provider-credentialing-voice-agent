from __future__ import annotations

from tests.conftest import signup


async def test_signup_login_and_me(client):
    headers = await signup(client)
    me = await client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    body = me.json()
    assert body["user"]["role"] == "admin"
    assert body["organization"]["name"] == "Acme Billing"
    assert body["organization"]["settings"]["auto_apply_confidence"] == 0.8

    login = await client.post(
        "/api/auth/login", json={"email": "ADMIN@acmebilling.com", "password": "Sup3r-secret-pw"}
    )
    assert login.status_code == 200
    assert login.json()["user"]["last_login_at"] is not None


async def test_signup_rejects_weak_password_and_duplicates(client):
    weak = await client.post(
        "/api/auth/signup",
        json={
            "organization_name": "X Org",
            "full_name": "Xavier",
            "email": "x@xorg.com",
            "password": "password",
        },
    )
    assert weak.status_code == 422
    await signup(client)
    dup = await client.post(
        "/api/auth/signup",
        json={
            "organization_name": "Other",
            "full_name": "Other",
            "email": "admin@acmebilling.com",
            "password": "Sup3r-secret-pw",
        },
    )
    assert dup.status_code == 409


async def test_login_failures_are_throttled(client):
    await signup(client)
    for _ in range(5):
        bad = await client.post(
            "/api/auth/login",
            json={"email": "admin@acmebilling.com", "password": "wrong-password1"},
        )
        assert bad.status_code == 401
    locked = await client.post(
        "/api/auth/login", json={"email": "admin@acmebilling.com", "password": "Sup3r-secret-pw"}
    )
    assert locked.status_code == 429


async def test_requests_without_valid_token_are_rejected(client):
    assert (await client.get("/api/auth/me")).status_code == 401
    bad = await client.get("/api/auth/me", headers={"Authorization": "Bearer nope"})
    assert bad.status_code == 401


async def test_roles_and_user_management(client, admin):
    created = await client.post(
        "/api/users",
        headers=admin,
        json={
            "email": "viewer@acmebilling.com",
            "full_name": "Vera Viewer",
            "role": "viewer",
            "password": "View3r-password",
        },
    )
    assert created.status_code == 201
    login = await client.post(
        "/api/auth/login", json={"email": "viewer@acmebilling.com", "password": "View3r-password"}
    )
    viewer = {"Authorization": f"Bearer {login.json()['access_token']}"}
    forbidden = await client.post(
        "/api/users",
        headers=viewer,
        json={"email": "a@borg.com", "full_name": "Abc", "password": "Abcdef-12345"},
    )
    assert forbidden.status_code == 403
    users = await client.get("/api/users", headers=viewer)
    assert {u["email"] for u in users.json()} == {"admin@acmebilling.com", "viewer@acmebilling.com"}

    me = (await client.get("/api/auth/me", headers=admin)).json()["user"]["id"]
    demote_self = await client.patch(f"/api/users/{me}", headers=admin, json={"role": "viewer"})
    assert demote_self.status_code == 400


async def test_organization_settings_and_encrypted_tax_id(client, admin):
    updated = await client.patch(
        "/api/organization",
        headers=admin,
        json={"tax_id": "12-3456789", "settings": {"auto_apply_confidence": 0.9}},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["tax_id_masked"] == "•••••6789"
    assert body["settings"]["auto_apply_confidence"] == 0.9

    from sqlalchemy import text

    from app.core.db import get_engine

    async with get_engine().connect() as conn:
        raw = await conn.scalar(text("SELECT tax_id FROM tenants"))
    assert raw is not None and "3456789" not in raw


async def test_tenants_are_isolated(client, admin):
    other = await signup(client, org="Other Org", email="boss@otherorg.com")
    users = await client.get("/api/users", headers=other)
    assert [u["email"] for u in users.json()] == ["boss@otherorg.com"]
    admin_id = (await client.get("/api/auth/me", headers=admin)).json()["user"]["id"]
    cross = await client.patch(
        f"/api/users/{admin_id}", headers=other, json={"full_name": "Hacked"}
    )
    assert cross.status_code == 404
