"""Team assignment and covering indexes for operational analytics (STEP_28/29).

Additive only: a nullable ``users.team`` label and four indexes matching the analytics
filters (tenant + processing date with owner, language or model version; annotation state).
No data is rewritten, so downgrade is safe on populated databases.
"""

from alembic import op

revision = "0006_operational_analytics"
down_revision = "0005_call_review"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_calls_tenant_owner_processed", "calls", "tenant_id, owner_user_id, processed_at"),
    ("ix_calls_tenant_language_processed", "calls", "tenant_id, language, processed_at"),
    ("ix_calls_tenant_model_processed", "calls", "tenant_id, model_version_id, processed_at"),
    ("ix_call_annotations_tenant_state", "call_annotations", "tenant_id, state"),
)


def upgrade():
    op.execute("ALTER TABLE users ADD COLUMN team VARCHAR(100)")
    op.execute(
        "ALTER TABLE users ADD CONSTRAINT ck_user_team "
        "CHECK (team IS NULL OR length(btrim(team)) BETWEEN 1 AND 100)"
    )
    op.execute("CREATE INDEX ix_users_tenant_team ON users (tenant_id, team)")
    for name, table, columns in INDEXES:
        op.execute(f"CREATE INDEX {name} ON {table} ({columns})")


def downgrade():
    for name, _, _ in INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}")
    op.execute("DROP INDEX IF EXISTS ix_users_tenant_team")
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_user_team")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS team")
