"""Prepare only the disposable CI PostgreSQL services, never the local project database."""

import os
import secrets
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from services.api.db.admin import provision_runtime
from services.knowledge.store import KnowledgeStore

# The persistence tests refuse to run on a database without the "project28_step08_check_" prefix.
ADMIN_URL = "postgresql+psycopg://postgres@127.0.0.1:5432/project28_step08_check_ci"
KNOWLEDGE_URL = "postgresql://postgres@127.0.0.1:5547/knowledge_test"
KNOWLEDGE_ROLE = "project28_knowledge_ci"


def prepare_application_database() -> str:
    """Migrate, then provision `project28_app`; return the URL of that role."""
    password = secrets.token_urlsafe(32)
    engine = create_engine(ADMIN_URL, hide_parameters=True)
    try:
        with engine.begin() as connection:
            config = Config("alembic.ini")
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            if connection.scalar(text("SELECT to_regclass('public.knowledge_chunks')")) is None:
                raise RuntimeError("Without pgvector the knowledge tests would be skipped silently")
        provision_runtime(engine, password)
    finally:
        engine.dispose()
    return (
        make_url(ADMIN_URL)
        .set(username="project28_app", password=password)
        .render_as_string(hide_password=False)
    )


def prepare_knowledge_role() -> str:
    """Create a role that row-level security applies to; return its URL.

    PostgreSQL never applies row-level security to a superuser. This role owns the tables, so
    only FORCE ROW LEVEL SECURITY keeps it inside one tenant.
    """
    with psycopg.connect(KNOWLEDGE_URL) as connection:
        connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
        connection.execute(
            f"CREATE ROLE {KNOWLEDGE_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
            "NOINHERIT NOBYPASSRLS"
        )
        connection.execute(f"GRANT USAGE, CREATE ON SCHEMA public TO {KNOWLEDGE_ROLE}")
    url = make_url(KNOWLEDGE_URL).set(username=KNOWLEDGE_ROLE).render_as_string()
    with psycopg.connect(url) as connection:
        KnowledgeStore(connection).initialize()
        role = connection.execute(
            "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
    if role != (KNOWLEDGE_ROLE, False, False):
        raise RuntimeError("The knowledge isolation test needs a NOSUPERUSER NOBYPASSRLS role")
    return url


def main() -> None:
    if os.getenv("CI") != "true":
        raise RuntimeError("This helper is restricted to disposable CI environments")
    urls = {
        "ci-admin-url": ADMIN_URL,
        "ci-app-url": prepare_application_database(),
        "ci-knowledge-url": KNOWLEDGE_URL,
        "ci-knowledge-restricted-url": prepare_knowledge_role(),
    }
    folder = Path(".local")
    folder.mkdir(exist_ok=True)
    for name, url in urls.items():
        (folder / name).write_text(url, encoding="utf-8")
    print("Disposable CI databases prepared")


if __name__ == "__main__":
    main()
