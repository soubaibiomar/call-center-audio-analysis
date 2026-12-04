"""Analytics latency and plan evidence on a large synthetic tenant (STEP_29).

Run (Linux test runner, isolated test database only):
  python -m scripts.benchmark_analytics --calls 20000 --output <json>

Seeds one new synthetic tenant with N calls spread over 365 days, 30 agents in 3 teams plus
an unassigned group, 2 model versions, and approved reviews with verified outcomes for about
10% of calls. Then it measures real HTTP latency of the analytics endpoints (signed tokens,
restricted runtime role, row-level security) and stores EXPLAIN ANALYZE plans. Synthetic data
only; nothing is written outside the isolated database named by the URL files.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from services.api.analytics import queries
from services.api.analytics.contracts import AnalyticsFilters
from services.api.app import create_app
from services.api.auth import Principal
from services.api.db.models import Call, ExternalIdentity, ModelVersion, Tenant, User
from services.api.settings import ApiSettings
from src.database.connection import get_engine, session_scope

ISSUER, AUDIENCE = "https://analytics-benchmark.example.test", "project28-analytics"


def nearest(values: list[float], p: int) -> float:
    ordered = sorted(values)
    return round(ordered[max(1, -(-p * len(ordered) // 100)) - 1], 2)


def seed(admin_url: str, calls: int, end: date) -> tuple[str, dict[str, str], list[str]]:
    admin = create_engine(admin_url, hide_parameters=True)
    tenant = str(uuid4())
    supervisor = str(uuid4())
    agents = [str(uuid4()) for _ in range(30)]
    versions = [str(uuid4()), str(uuid4())]
    teams = ["North", "South", "Central", None]
    with Session(admin) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant})
        session.add(Tenant(id=tenant, name="Analytics benchmark (synthetic)", retention_days=3650))
        session.flush()
        session.add(
            User(
                id=supervisor,
                tenant_id=tenant,
                display_name="Synthetic supervisor",
                role="supervisor",
                enabled=True,
            )
        )
        for index, agent in enumerate(agents):
            session.add(
                User(
                    id=agent,
                    tenant_id=tenant,
                    display_name=f"Synthetic agent {index:02d}",
                    role="agent",
                    enabled=True,
                    team=teams[index % 4],
                )
            )
        session.flush()
        for subject, user in [("supervisor", supervisor), ("agent", agents[0])]:
            session.add(
                ExternalIdentity(tenant_id=tenant, user_id=user, issuer=ISSUER, subject=subject)
            )
        session.add_all(
            [
                ModelVersion(id=versions[0], tenant_id=tenant, family="analysis", version="v1"),
                ModelVersion(id=versions[1], tenant_id=tenant, family="analysis", version="v2"),
            ]
        )
        session.flush()
        params = {
            "t": tenant,
            "n": calls,
            "end": datetime.combine(end, datetime.min.time(), tzinfo=UTC),
            "agents": agents,
            "v1": versions[0],
            "v2": versions[1],
        }
        # Deterministic pseudo-random attributes from md5 of the series index.
        session.execute(
            text(
                """
                CREATE TEMP TABLE bench_calls ON COMMIT DROP AS
                SELECT gen_random_uuid()::text AS id, g,
                  (CAST(:end AS timestamptz)
                    - make_interval(secs => (abs(hashtext('d'||g)) % (365*86400))))
                      AS processed_at,
                  (CAST(:agents AS text[]))[1 + abs(hashtext('a'||g)) % 30] AS owner,
                  CASE WHEN abs(hashtext('s'||g)) % 100 < 4 THEN 'failed'
                       WHEN abs(hashtext('s'||g)) % 100 < 14 THEN 'flagged_for_review'
                       ELSE 'completed' END AS status,
                  (ARRAY['fr','ar','ary','en',''])[1 + abs(hashtext('l'||g)) % 5] AS language,
                  (ARRAY['resolved','unresolved','escalated',NULL])[1 + abs(hashtext('r'||g)) % 4]
                      AS resolution,
                  CASE WHEN abs(hashtext('q'||g)) % 10 = 0 THEN NULL
                       ELSE round((abs(hashtext('q'||g)) % 500) / 100.0, 2) END AS qa,
                  CASE WHEN abs(hashtext('d'||g)) % (365*86400) < 120*86400 THEN CAST(:v2 AS text)
                       ELSE CAST(:v1 AS text) END AS model
                FROM generate_series(1, :n) g
                """
            ),
            params,
        )
        session.execute(
            text(
                """INSERT INTO call_records (tenant_id, call_id, status, audio_filename,
                processed_at) SELECT :t, id, status, 'synthetic.wav', processed_at
                FROM bench_calls"""
            ),
            params,
        )
        session.execute(
            text(
                """INSERT INTO calls (id, tenant_id, owner_user_id, model_version_id,
                legacy_call_id, status, audio_filename, language, qa_score, resolution_status,
                processed_at, expires_at, legal_hold)
                SELECT id, :t, owner, model, id, status, 'synthetic.wav', language, qa,
                resolution, processed_at, processed_at + interval '3650 days', false
                FROM bench_calls"""
            ),
            params,
        )
        session.execute(
            text(
                """INSERT INTO call_annotations (id, tenant_id, call_id, original, original_digest,
                source_digest, source_attestation, group_keys, partition, consent_to_train,
                consent_evidence, payload, state, revision, author_id, submitter_id, approver_id,
                created_at, updated_at)
                SELECT gen_random_uuid()::text, :t, id,
                  jsonb_build_object('duration_seconds', 30 + abs(hashtext('u'||g)) % 600),
                  repeat('0', 64), repeat('1', 64), 'synthetic benchmark',
                  jsonb_build_array('g'||g), 'evaluation', false, '',
                  jsonb_build_object('segments', '[]'::jsonb, 'qa_override', NULL,
                    'resolution_outcome',
                    (ARRAY['resolved','unresolved','escalated'])[1 + abs(hashtext('v'||g)) % 3]),
                  'approved', 3, owner, owner, :sup, processed_at, processed_at
                FROM bench_calls WHERE status <> 'failed' AND abs(hashtext('w'||g)) % 10 = 0"""
            ),
            params | {"sup": supervisor},
        )
    # Refresh planner statistics after the bulk insert, as autovacuum would in normal use;
    # otherwise the first scenario measures stale-statistics plans.
    with admin.connect() as connection:
        connection.execution_options(isolation_level="AUTOCOMMIT").execute(
            text("ANALYZE calls, call_annotations, users, call_annotation_events")
        )
    admin.dispose()
    return tenant, {"supervisor": supervisor, "agent": agents[0]}, versions


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=20000)
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 100 <= args.calls <= 200000:
        raise SystemExit("--calls must be between 100 and 200000")
    admin_url = Path(os.environ["PROJECT28_TEST_ADMIN_URL_FILE"]).read_text().strip()
    app_url = Path(os.environ["PROJECT28_TEST_APP_URL_FILE"]).read_text().strip()
    if "test" not in (make_url(admin_url).database or ""):
        raise SystemExit("Refusing: benchmark only runs against an isolated *test* database")
    end = datetime.now(UTC).date()
    started = time.perf_counter()
    tenant, users, versions = seed(admin_url, args.calls, end)
    seed_seconds = round(time.perf_counter() - started, 1)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    runtime = get_engine(app_url)
    client = TestClient(
        create_app(ApiSettings(issuer=ISSUER, audience=AUDIENCE, public_key=public), runtime)
    )

    def headers(subject: str) -> dict[str, str]:
        now = int(time.time())
        claims = dict(iss=ISSUER, aud=AUDIENCE, sub=subject, tenant_id=tenant, iat=now,
                      exp=now + 600)  # fmt: skip
        return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}

    scenarios = {
        "supervisor_30d_summary": ("supervisor", "/api/v1/analytics/summary", 30, {}),
        "supervisor_365d_summary": ("supervisor", "/api/v1/analytics/summary", 365, {}),
        "supervisor_90d_team_north": (
            "supervisor",
            "/api/v1/analytics/summary",
            90,
            {"team": "North"},
        ),
        "agent_365d_summary": ("agent", "/api/v1/analytics/summary", 365, {}),
        "supervisor_365d_drilldown_reviewed": (
            "supervisor",
            "/api/v1/analytics/calls",
            365,
            {"segment": "reviewed", "limit": 100},
        ),
    }
    results: dict[str, object] = {}
    for name, (subject, path, days, extra) in scenarios.items():
        params = {
            "date_from": (end - timedelta(days=days - 1)).isoformat(),
            "date_to": end.isoformat(),
        } | extra
        response = client.get(path, headers=headers(subject), params=params)
        assert response.status_code == 200, response.text
        timings = []
        for _ in range(args.runs):
            before = time.perf_counter()
            response = client.get(path, headers=headers(subject), params=params)
            timings.append((time.perf_counter() - before) * 1000)
            assert response.status_code == 200
        body = response.json()
        results[name] = {
            "n": len(timings),
            "p50_ms": nearest(timings, 50),
            "p95_ms": nearest(timings, 95),
            "max_ms": round(max(timings), 2),
            "calls_total": body.get("reconciliation", {}).get("calls_total", body.get("total")),
            "status_sum_matches": body.get("reconciliation", {}).get("status_sum_matches"),
            "trend_sum_matches": body.get("reconciliation", {}).get("trend_sum_matches"),
            "buckets": len(body.get("trend", [])),
        }
    # Reconcile the 365-day API total against a direct SQL count under the same RLS role.
    year = AnalyticsFilters(date_from=end - timedelta(days=364), date_to=end)
    principal = Principal(tenant, users["supervisor"], "supervisor")

    def scoped(identity: Principal):  # type: ignore[no-untyped-def]
        return select(Call).where(Call.tenant_id == identity.tenant_id)

    with session_scope(runtime, tenant_id=tenant) as session:
        start, stop = queries.window(year)
        direct = session.scalar(
            text(
                "SELECT count(*) FROM calls WHERE tenant_id=:t AND processed_at>=:a "
                "AND processed_at<:b"
            ),
            {"t": tenant, "a": start, "b": stop},
        )
        rows = queries.call_rows(principal, year, scoped)
        statement = select(*queries._measures(rows).values())
        compiled = statement.compile(
            dialect=runtime.dialect, compile_kwargs={"render_postcompile": True}
        )
        plan = [
            row[0]
            for row in session.connection().exec_driver_sql(
                "EXPLAIN (ANALYZE, BUFFERS) " + str(compiled), compiled.params
            )
        ]
    output = {
        "conditions": {
            "calls_seeded": args.calls,
            "seed_seconds": seed_seconds,
            "window_end": end.isoformat(),
            "agents": 30,
            "teams": "North/South/Central/unassigned",
            "approved_review_share": "about 10% of non-failed calls",
            "statistics": "ANALYZE run after seeding",
            "runs_per_scenario": args.runs,
            "transport": "FastAPI TestClient in-process, signed RS256 tokens, restricted DB role",
            "database": "pgvector/pgvector:0.8.0-pg17 container, 512 MB limit, loopback",
        },
        "latency": results,
        "reconciliation_365d": {
            "api_calls_total": results["supervisor_365d_summary"]["calls_total"],  # type: ignore[index]
            "direct_sql_count": direct,
        },
        "explain_totals_365d": plan,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, default=str) + "\n", encoding="utf-8")
    print(
        json.dumps({"latency": results, "reconciliation": output["reconciliation_365d"]}, indent=1)
    )
    runtime.dispose()


if __name__ == "__main__":
    main()
