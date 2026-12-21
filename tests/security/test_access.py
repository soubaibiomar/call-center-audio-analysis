"""Every API route refuses missing and invalid tokens; roles get exactly their permissions."""

import re
from dataclasses import replace
from uuid import uuid4

from fastapi.testclient import TestClient

from services.api.app import create_app
from services.api.security.ratelimit import Limiter, RateLimits
from services.api.security.router import PERMISSIONS
from services.api.settings import ApiSettings


def routes(client):
    for path, methods in client.app.openapi()["paths"].items():
        if path.startswith("/api/v1"):
            for method in methods:
                yield method, path, re.sub(r"\{[^}]+\}", str(uuid4()), path)


def test_every_route_refuses_missing_and_invalid_tokens(api, monkeypatch):
    # Counting failed sign-ins would turn later answers into 429; that is tested separately.
    monkeypatch.setattr(Limiter, "failed_auth", lambda *args: None)
    client, token = api[0], api[1]
    expired = token("admin", exp=1, iat=0)
    attempts = denied = 0
    for method, path, url in routes(client):
        for headers in ({}, {"Authorization": "Bearer not.a.token"}, expired):
            attempts += 1
            status = client.request(method, url, headers=headers).status_code
            denied += status == 401
            assert status == 401, (method, path, headers.keys(), status)
    assert attempts == denied == 3 * 73


def test_permission_table_matches_what_the_api_does(api):
    client, token = api[0], api[1]
    for permission in PERMISSIONS:
        method, path = permission.example.split(" ")
        url = path.replace("{id}", str(uuid4()))
        body = (
            {"action": "evaluate", "expected_sha256": "0" * 64, "reason": "Permission check only."}
            if method == "POST"
            else None
        )
        for role in ("agent", "supervisor", "admin"):
            status = client.request(method, url, headers=token(role), json=body).status_code
            if role in permission.roles:
                assert status not in {401, 403}, (permission.example, role, status)
            else:
                assert status == 403, (permission.example, role, status)


def test_disabled_and_unknown_people_are_refused(api):
    client, token = api[0], api[1]
    assert client.get("/api/v1/me", headers=token("disabled")).status_code == 403
    assert client.get("/api/v1/me", headers=token("nobody-registered")).status_code == 403


def test_security_summary_is_true_to_the_configuration(api):
    client, token = api[0], api[1]
    data = client.get("/api/v1/security/summary", headers=token("agent")).json()
    assert data["role"] == "agent" and data["tenant_id"] == api[5]
    assert data["sign_in"]["passwords_stored_here"] is False
    assert data["sign_in"]["issuer_host"] == "identity.example.test"
    protection = data["protection"]
    assert protection["retention_days"] == 90 and protection["upload_limit_mb"] == 50
    assert (protection["reads_per_minute"], protection["writes_per_minute"]) == (600, 120)
    assert protection["backup_key_configured"] is False
    assert len(data["permissions"]) == len(PERMISSIONS)


def test_rate_limits_answer_429_with_a_wait(api, keys):
    limits = RateLimits(reads_per_minute=3, writes_per_minute=1, auth_failures_per_minute=2)
    settings = replace(
        ApiSettings(issuer="https://identity.example.test", audience="project28-api",
                    public_key=keys[1]),
        rate_limits=limits,
    )  # fmt: skip
    client, token = TestClient(create_app(settings, api[7])), api[1]
    reads = [client.get("/api/v1/me", headers=token("agent")) for _ in range(4)]
    assert [r.status_code for r in reads] == [200, 200, 200, 429]
    assert int(reads[-1].headers["retry-after"]) >= 1
    assert reads[-1].json()["error"]["retryable"] is True
    # Another person is not slowed down by the first one.
    assert client.get("/api/v1/me", headers=token("supervisor")).status_code == 200
    # Failed sign-ins from one address are capped, then even valid tokens wait.
    bad = [client.get("/api/v1/me", headers={"Authorization": "Bearer x.y.z"}) for _ in range(3)]
    assert [r.status_code for r in bad] == [401, 401, 429]
    assert client.get("/api/v1/me", headers=token("admin")).status_code == 429


def test_security_headers_and_openapi_gating(api, keys):
    settings = ApiSettings(
        issuer="https://identity.example.test",
        audience="project28-api",
        public_key=keys[1],
    )
    plain_client = TestClient(create_app(settings, api[7]))
    res = plain_client.get("/health")
    assert res.status_code == 200
    assert "default-src 'self'" in res.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in res.headers["content-security-policy"]
    assert res.headers["x-frame-options"] == "DENY"
    assert "microphone=(self)" in res.headers["permissions-policy"]
    assert "strict-transport-security" not in res.headers
    # OpenAPI schema is hidden when auth is configured and expose_openapi is False.
    assert plain_client.get("/openapi.json").status_code == 404

    tls_settings = replace(settings, hsts_enabled=True, expose_openapi=True)
    tls_client = TestClient(create_app(tls_settings, api[7]))
    tls_res = tls_client.get("/health")
    assert "max-age=31536000" in tls_res.headers["strict-transport-security"]
    assert tls_client.get("/openapi.json").status_code == 200


def test_platform_operator_gate_on_global_endpoints(api, keys):
    from services.streaming.settings import LiveSettings

    base = ApiSettings(
        issuer="https://identity.example.test",
        audience="project28-api",
        public_key=keys[1],
    )
    origin = "http://127.0.0.1:8788"
    live_cfg = LiveSettings(enabled=True, origins=(origin,))
    token = api[1]

    # Single-tenant supervisor and admin are denied on all 3 global endpoints.
    restricted = TestClient(create_app(base, api[7], live_settings=live_cfg))
    for role in ("agent", "supervisor", "admin"):
        hdrs = token(role) | {"Origin": origin}
        assert restricted.get("/api/v1/live/latency", headers=hdrs).status_code == 403
        assert restricted.post("/api/v1/live/degradation/restore", headers=hdrs).status_code == 403
        assert restricted.get("/api/v1/observability/metrics", headers=hdrs).status_code == 403

    # Explicit platform operator allow-list grants access.
    admin_id = str(api[9]["admin"])
    op_settings = replace(base, platform_operator_ids=frozenset({admin_id}))
    op_client = TestClient(create_app(op_settings, api[7], live_settings=live_cfg))
    op_hdrs = token("admin") | {"Origin": origin}
    assert op_client.get("/api/v1/live/latency", headers=op_hdrs).status_code == 200
    assert op_client.post("/api/v1/live/degradation/restore", headers=op_hdrs).status_code == 200
    assert op_client.get("/api/v1/observability/metrics", headers=op_hdrs).status_code == 200


def test_websocket_auth_failures_are_throttled_by_ip(api, keys):
    from starlette.websockets import WebSocketDisconnect

    from services.streaming.settings import LiveSettings

    origin = "http://127.0.0.1:8788"
    settings = replace(
        ApiSettings(
            issuer="https://identity.example.test",
            audience="project28-api",
            public_key=keys[1],
        ),
        rate_limits=RateLimits(
            reads_per_minute=600, writes_per_minute=120, auth_failures_per_minute=2
        ),
    )
    client = TestClient(
        create_app(settings, api[7], live_settings=LiveSettings(enabled=True, origins=(origin,)))
    )
    for _ in range(2):
        try:
            with client.websocket_connect(
                f"/api/v1/live/socket/{uuid4()}", headers={"Origin": "https://evil.example"}
            ):
                pass
        except WebSocketDisconnect:
            pass
    # IP is now blocked even for HTTP requests on /api/v1/me.
    assert client.get("/api/v1/me", headers=api[1]("admin")).status_code == 429
