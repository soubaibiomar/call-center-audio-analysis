"""Blind human evaluation of coaching text: frozen items and append-only reviews (STEP_31)."""

# ruff: noqa: E501
import sqlalchemy as sa
from alembic import op

revision = "0008_coaching_evaluations"
down_revision = "0007_coaching_plans"
branch_labels = None
depends_on = None

TABLES = ("coaching_eval_items", "coaching_eval_reviews")

TABLE_DDL = [
    """
CREATE TABLE coaching_eval_items (
	arm VARCHAR(10) NOT NULL,
	source_key VARCHAR(80) NOT NULL,
	plan_id VARCHAR(36),
	theme_id VARCHAR(4),
	call_id VARCHAR(36),
	agent_user_id VARCHAR(36),
	content JSONB NOT NULL,
	evidence JSONB NOT NULL,
	content_digest VARCHAR(64) NOT NULL,
	created_by VARCHAR(36) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_coaching_eval_item_tenant UNIQUE (tenant_id, id),
	CONSTRAINT uq_coaching_eval_item_source UNIQUE (tenant_id, source_key, content_digest),
	FOREIGN KEY(tenant_id, plan_id) REFERENCES coaching_plans (tenant_id, id) ON DELETE CASCADE,
	FOREIGN KEY(tenant_id, agent_user_id) REFERENCES users (tenant_id, id),
	FOREIGN KEY(tenant_id, created_by) REFERENCES users (tenant_id, id),
	CONSTRAINT ck_coaching_eval_item_arm CHECK ((arm='grounded' AND plan_id IS NOT NULL AND theme_id IS NOT NULL) OR (arm='baseline' AND plan_id IS NULL AND theme_id IS NULL AND call_id IS NOT NULL)),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
)
""",
    "CREATE INDEX ix_coaching_eval_items_tenant_id ON coaching_eval_items (tenant_id)",
    "CREATE INDEX ix_coaching_eval_items_tenant_plan ON coaching_eval_items (tenant_id, plan_id, theme_id)",
    """
CREATE TABLE coaching_eval_reviews (
	item_id VARCHAR(36) NOT NULL,
	reviewer_id VARCHAR(36) NOT NULL,
	scores JSONB NOT NULL,
	claims_total INTEGER NOT NULL,
	claims_unsupported INTEGER NOT NULL,
	verdict VARCHAR(6) NOT NULL,
	reasons JSONB NOT NULL,
	comment TEXT,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id, item_id) REFERENCES coaching_eval_items (tenant_id, id) ON DELETE CASCADE,
	FOREIGN KEY(tenant_id, reviewer_id) REFERENCES users (tenant_id, id),
	CONSTRAINT uq_coaching_eval_review UNIQUE (tenant_id, item_id, reviewer_id),
	CONSTRAINT ck_coaching_eval_review CHECK (verdict IN ('accept','reject') AND claims_total BETWEEN 1 AND 20 AND claims_unsupported BETWEEN 0 AND claims_total),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
)
""",
    "CREATE INDEX ix_coaching_eval_reviews_tenant_id ON coaching_eval_reviews (tenant_id)",
]


def upgrade():
    for ddl in TABLE_DDL:
        op.execute(ddl)
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_scope ON {table} USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')) WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),''))"
        )
        op.execute(
            f"DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='project28_app') THEN GRANT SELECT,INSERT ON {table} TO project28_app; END IF; END $$"
        )
    # Sampled items and submitted reviews are evidence of the evaluation: never rewritten.
    op.execute("""CREATE FUNCTION preserve_coaching_evaluation() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'Coaching evaluation records are append-only'; END $$""")
    for table in TABLES:
        op.execute(
            f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW WHEN (pg_trigger_depth() = 0) EXECUTE FUNCTION preserve_coaching_evaluation()"
        )


def downgrade():
    op.get_bind().execute(sa.text("SET LOCAL row_security=off"))
    if op.get_bind().execute(sa.text("SELECT EXISTS(SELECT 1 FROM coaching_eval_items)")).scalar():
        raise RuntimeError(
            "Refusing populated downgrade: coaching evaluations; use reviewed restore"
        )
    op.drop_table("coaching_eval_reviews")
    op.drop_table("coaching_eval_items")
    op.execute("DROP FUNCTION preserve_coaching_evaluation()")
