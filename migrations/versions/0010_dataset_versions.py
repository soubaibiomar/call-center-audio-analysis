"""Append-only registry of training dataset versions: hashes and aggregate cards (STEP_33)."""

# ruff: noqa: E501
import sqlalchemy as sa
from alembic import op

revision = "0010_dataset_versions"
down_revision = "0009_training_permissions"
branch_labels = None
depends_on = None

TABLE = "dataset_versions"


def upgrade():
    op.execute("""
CREATE TABLE dataset_versions (
	name VARCHAR(128) NOT NULL,
	dataset_sha256 VARCHAR(64) NOT NULL,
	parent_sha256 VARCHAR(64),
	card_json TEXT NOT NULL,
	registered_by VARCHAR(36) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id, registered_by) REFERENCES users (tenant_id, id),
	CONSTRAINT uq_dataset_version_sha UNIQUE (tenant_id, dataset_sha256),
	CONSTRAINT ck_dataset_version_digests CHECK (dataset_sha256 ~ '^[a-f0-9]{64}$' AND (parent_sha256 IS NULL OR parent_sha256 ~ '^[a-f0-9]{64}$')),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
)
""")
    op.execute("CREATE INDEX ix_dataset_versions_tenant_id ON dataset_versions (tenant_id)")
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_scope ON {TABLE} USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')) WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),''))"
    )
    op.execute(
        f"DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='project28_app') THEN GRANT SELECT,INSERT ON {TABLE} TO project28_app; END IF; END $$"
    )
    # A version is lineage evidence for every model trained on it.
    op.execute("""CREATE FUNCTION preserve_dataset_version() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'Dataset versions are append-only'; END $$""")
    op.execute(
        f"CREATE TRIGGER immutable_{TABLE} BEFORE UPDATE OR DELETE ON {TABLE} FOR EACH ROW WHEN (pg_trigger_depth() = 0) EXECUTE FUNCTION preserve_dataset_version()"
    )


def downgrade():
    op.get_bind().execute(sa.text("SET LOCAL row_security=off"))
    if op.get_bind().execute(sa.text("SELECT EXISTS(SELECT 1 FROM dataset_versions)")).scalar():
        raise RuntimeError("Refusing populated downgrade: dataset versions; use reviewed restore")
    op.drop_table(TABLE)
    op.execute("DROP FUNCTION preserve_dataset_version()")
