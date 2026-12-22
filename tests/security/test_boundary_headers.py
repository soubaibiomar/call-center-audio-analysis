"""Refusals sent before the application runs carry the same headers as normal answers, once."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from services.api.app import create_app, security_headers
from services.api.security.ratelimit import RateLimits
from services.api.settings import ApiSettings


def assert_hardened(response, *, hsts=False):
    for name, value in security_headers(hsts_enabled=hsts).items():
        assert response.headers.get_list(name) == [value], (response.status_code, name)
    assert len(response.headers.get_list("x-request-id")) == 1
    assert ("strict-transport-security" in response.headers) == hsts


@pytest.mark.parametrize("hsts", [False, True])
def test_refusals_before_any_database_access(keys, hsts):
    unused = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/unused")  # never connected
    settings = ApiSettings(
        issuer="https://identity.example.test", audience="project28-api", public_key=keys[1],
        hsts_enabled=hsts,
    )  # fmt: skip
    with TestClient(create_app(settings, unused)) as client:
        ok, refused = client.get("/health"), client.get("/api/v1/calls")
        big = client.post("/api/v1/jobs", headers={"Content-Length": str(10**12)})
    assert (ok.status_code, refused.status_code) == (200, 401)
    assert big.status_code in {401, 413}
    assert refused.headers.get_list("www-authenticate") == ["Bearer"]
    for response in (ok, refused, big):
        assert_hardened(response, hsts=hsts)


def test_403_413_and_429(api, keys):
    client, token = api[0], api[1]
    assert_hardened(client.get("/api/v1/me", headers=token("disabled")))
    too_big = client.post(
        "/api/v1/calls/analyze", headers={**token(), "Content-Length": str(10**12)}
    )
    assert too_big.status_code == 413
    assert_hardened(too_big)
    settings = ApiSettings(
        issuer="https://identity.example.test", audience="project28-api", public_key=keys[1]
    )
    limited = TestClient(
        create_app(replace(settings, rate_limits=RateLimits(reads_per_minute=1)), api[7])
    )
    codes = [limited.get("/api/v1/me", headers=token("admin")) for _ in range(2)]
    assert [r.status_code for r in codes] == [200, 429]
    assert len(codes[1].headers.get_list("retry-after")) == 1
    for response in codes:
        assert_hardened(response)
