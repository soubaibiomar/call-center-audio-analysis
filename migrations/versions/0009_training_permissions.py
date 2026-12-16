"""Append-only, administrator-recorded training permissions per call (STEP_32)."""

# ruff: noqa: E501
import sqlalchemy as sa
from alembic import op

revision = "0009_training_permissions"
down_revision = "0008_coaching_evaluations"
branch_labels = None
depends_on = None

TABLE = "training_permissions"

TABLE_DDL = [
    """
CREATE TABLE training_permissions (
	call_id VARCHAR(36) NOT NULL,
	consent_to_train BOOLEAN NOT NULL,
	audio_sha256 VARCHAR(64) NOT NULL,
	conversation_digest VARCHAR(64),
	evidence VARCHAR(300) NOT NULL,
	recorded_by VARCHAR(36) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id, call_id) REFERENCES calls (tenant_id, id) ON DELETE CASCADE,
	FOREIGN KEY(tenant_id, recorded_by) REFERENCES users (tenant_id, id),
	CONSTRAINT ck_training_permission_digests CHECK (audio_sha256 ~ '^[a-f0-9]{64}$' AND (conversation_digest IS NULL OR conversation_digest ~ '^[a-f0-9]{64}$')),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
)
""",
    "CREATE INDEX ix_training_permissions_tenant_id ON training_permissions (tenant_id)",
    "CREATE INDEX ix_training_permissions_tenant_call ON training_permissions (tenant_id, call_id, created_at)",
]


def upgrade():
    for ddl in TABLE_DDL:
        op.execute(ddl)
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_scope ON {TABLE} USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')) WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),''))"
    )
    op.execute(
        f"DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='project28_app') THEN GRANT SELECT,INSERT ON {TABLE} TO project28_app; END IF; END $$"
    )
    # A permission decision is evidence: revoke by adding a newer row, never by rewriting.
    # Cascaded deletes (call retention erase) run at trigger depth > 0 and stay allowed.
    op.execute("""CREATE FUNCTION preserve_training_permission() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'Training permissions are append-only'; END $$""")
    op.execute(
        f"CREATE TRIGGER immutable_{TABLE} BEFORE UPDATE OR DELETE ON {TABLE} FOR EACH ROW WHEN (pg_trigger_depth() = 0) EXECUTE FUNCTION preserve_training_permission()"
    )


def downgrade():
    op.get_bind().execute(sa.text("SET LOCAL row_security=off"))
    if op.get_bind().execute(sa.text("SELECT EXISTS(SELECT 1 FROM training_permissions)")).scalar():
        raise RuntimeError(
            "Refusing populated downgrade: training permissions; use reviewed restore"
        )
    op.drop_table(TABLE)
    op.execute("DROP FUNCTION preserve_training_permission()")
