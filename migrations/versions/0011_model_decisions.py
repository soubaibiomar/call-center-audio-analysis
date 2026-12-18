"""Append-only audit of model approvals, activations, rejections and rollbacks (STEP_36)."""

# ruff: noqa: E501
import sqlalchemy as sa
from alembic import op

revision = "0011_model_decisions"
down_revision = "0010_dataset_versions"
branch_labels = None
depends_on = None

TABLE = "model_decisions"
STATES = "('candidate','evaluated','approved','shadow','canary','deployed','retired','rejected')"


def upgrade():
    op.execute(f"""
CREATE TABLE model_decisions (
	model_version_id VARCHAR(36) NOT NULL,
	sequence INTEGER NOT NULL,
	action VARCHAR(20) NOT NULL,
	from_state VARCHAR(20) NOT NULL,
	to_state VARCHAR(20) NOT NULL,
	checksum_sha256 VARCHAR(64) NOT NULL,
	reason VARCHAR(500) NOT NULL,
	percent INTEGER,
	related_version_id VARCHAR(36),
	gate_report TEXT,
	actor_user_id VARCHAR(36) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id, model_version_id) REFERENCES model_versions (tenant_id, id),
	FOREIGN KEY(tenant_id, related_version_id) REFERENCES model_versions (tenant_id, id),
	FOREIGN KEY(tenant_id, actor_user_id) REFERENCES users (tenant_id, id),
	CONSTRAINT uq_model_decision_sequence UNIQUE (tenant_id, model_version_id, sequence),
	CONSTRAINT ck_model_decision_values CHECK (
		sequence >= 1 AND checksum_sha256 ~ '^[a-f0-9]{{64}}$' AND length(trim(reason)) >= 10
		AND from_state IN {STATES} AND to_state IN {STATES}
		AND action IN ('evaluate','approve','reject','shadow','canary','deploy','rollback','install','replace','restore')
		AND ((to_state = 'canary') = (percent IS NOT NULL)) AND (percent IS NULL OR percent BETWEEN 1 AND 50)
		AND ((action = 'evaluate') = (gate_report IS NOT NULL))),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
)
""")
    op.execute("CREATE INDEX ix_model_decisions_tenant_id ON model_decisions (tenant_id)")
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_scope ON {TABLE} USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')) WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),''))"
    )
    op.execute(
        f"DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='project28_app') THEN GRANT SELECT,INSERT ON {TABLE} TO project28_app; END IF; END $$"
    )
    op.execute("""CREATE FUNCTION preserve_model_decision() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'Model decisions are append-only'; END $$""")
    op.execute(
        f"CREATE TRIGGER immutable_{TABLE} BEFORE UPDATE OR DELETE ON {TABLE} FOR EACH ROW WHEN (pg_trigger_depth() = 0) EXECUTE FUNCTION preserve_model_decision()"
    )


def downgrade():
    op.get_bind().execute(sa.text("SET LOCAL row_security=off"))
    if op.get_bind().execute(sa.text("SELECT EXISTS(SELECT 1 FROM model_decisions)")).scalar():
        raise RuntimeError("Refusing populated downgrade: model decisions; use reviewed restore")
    op.drop_table(TABLE)
    op.execute("DROP FUNCTION preserve_model_decision()")
