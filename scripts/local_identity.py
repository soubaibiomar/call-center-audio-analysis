"""Local identities for the Compose stack (STEP_41): bootstrap users, issue short tokens.

``bootstrap`` runs inside the stack (it needs the private database URL) and creates, if they do
not exist yet, the workspace from ``tenant_id`` and three enabled accounts (admin, supervisor,
agent) linked to the local issuer. It is idempotent and prints IDs only.

``token`` runs on the host and signs a token of at most 60 minutes with the local private key.
It never touches the database. Both are for this local stack only; production uses the
organisation's identity provider (``OIDC_JWKS_URL``).
"""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

ROLES = ("admin", "supervisor", "agent")
ISSUER = os.environ.get("OIDC_ISSUER", "https://identity.project28.localhost")
AUDIENCE = os.environ.get("OIDC_AUDIENCE", "project28-api")


def user_id(tenant: str, role: str) -> str:
    import uuid

    return str(uuid.uuid5(uuid.UUID(tenant), f"project28-local-{role}"))


def bootstrap(tenant: str) -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from services.api.db.models import ExternalIdentity, Tenant, User
    from services.api.db.settings import database_url

    url = database_url()
    if not url:
        raise SystemExit("DATABASE_URL_FILE (the private database URL) is required")
    engine = create_engine(url, hide_parameters=True)
    with Session(engine) as session, session.begin():
        if session.get(Tenant, tenant) is None:
            session.add(Tenant(id=tenant, name="Local workspace"))
            session.flush()
        for role in ROLES:
            uid = user_id(tenant, role)
            if session.get(User, uid) is None:
                session.add(User(id=uid, tenant_id=tenant, display_name=f"Local {role}",
                                 role=role, enabled=True))  # fmt: skip
                session.flush()
                session.add(ExternalIdentity(tenant_id=tenant, user_id=uid, issuer=ISSUER,
                                             subject=role))  # fmt: skip
    engine.dispose()
    print(f"workspace {tenant} ready with accounts: {', '.join(ROLES)}")


def token(folder: Path, role: str, minutes: int) -> str:
    import jwt

    if role not in ROLES or not 1 <= minutes <= 60:
        raise SystemExit("role must be admin/supervisor/agent and minutes 1-60")
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": role, "iat": now, "exp": now + 60 * minutes,
              "tenant_id": (folder / "tenant_id").read_text(encoding="utf-8").strip()}  # fmt: skip
    key = (folder / "oidc_private_key.pem").read_text(encoding="utf-8")
    return jwt.encode(claims, key, algorithm="RS256")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    boot = sub.add_parser("bootstrap")
    boot.add_argument("--tenant-file", type=Path, default=Path("/run/secrets/tenant_id"))
    issue = sub.add_parser("token")
    issue.add_argument("--role", default="admin", choices=ROLES)
    issue.add_argument("--minutes", type=int, default=30)
    issue.add_argument("--folder", type=Path, default=Path(".local/compose"))
    args = parser.parse_args(argv)
    if args.command == "bootstrap":
        bootstrap(args.tenant_file.read_text(encoding="utf-8").strip())
    else:
        print(token(args.folder, args.role, args.minutes))


if __name__ == "__main__":
    main()
