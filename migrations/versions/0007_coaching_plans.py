"""Advisory coaching plans with frozen evidence and an append-only decision trail (STEP_30)."""

# ruff: noqa: E501
import sqlalchemy as sa
from alembic import op

revision = "0007_coaching_plans"
down_revision = "0006_operational_analytics"
branch_labels = None
depends_on = None

TABLE_DDL = [
    """
CREATE TABLE coaching_plans (
	scope_type VARCHAR(8) NOT NULL,
	agent_user_id VARCHAR(36),
	team VARCHAR(100),
	window_start DATE NOT NULL,
	window_end DATE NOT NULL,
	state VARCHAR(10) NOT NULL,
	revision INTEGER NOT NULL,
	generator VARCHAR(60) NOT NULL,
	model_id VARCHAR(200),
	prompt_revision VARCHAR(16) NOT NULL,
	content JSONB NOT NULL,
	evidence JSONB NOT NULL,
	evidence_digest VARCHAR(64) NOT NULL,
	grounding JSONB NOT NULL,
	created_by VARCHAR(36) NOT NULL,
	decided_by VARCHAR(36),
	decided_at TIMESTAMP WITH TIME ZONE,
	decision_rationale TEXT,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_coaching_plan_tenant UNIQUE (tenant_id, id),
	FOREIGN KEY(tenant_id, agent_user_id) REFERENCES users (tenant_id, id),
	FOREIGN KEY(tenant_id, created_by) REFERENCES users (tenant_id, id),
	FOREIGN KEY(tenant_id, decided_by) REFERENCES users (tenant_id, id),
	CONSTRAINT ck_coaching_plan_scope CHECK ((scope_type='agent' AND agent_user_id IS NOT NULL AND team IS NULL) OR (scope_type='team' AND agent_user_id IS NULL AND team IS NOT NULL)),
	CONSTRAINT ck_coaching_plan_state CHECK (state IN ('draft','approved','rejected') AND revision > 0 AND window_start <= window_end),
	CONSTRAINT ck_coaching_plan_decision CHECK ((state='draft') = (decided_by IS NULL)),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
)
""",
    "CREATE INDEX ix_coaching_plans_tenant_team ON coaching_plans (tenant_id, team, created_at)",
    "CREATE INDEX ix_coaching_plans_tenant_agent ON coaching_plans (tenant_id, agent_user_id, created_at)",
    "CREATE INDEX ix_coaching_plans_tenant_id ON coaching_plans (tenant_id)",
    """
CREATE TABLE coaching_plan_events (
	plan_id VARCHAR(36) NOT NULL,
	actor_id VARCHAR(36) NOT NULL,
	action VARCHAR(16) NOT NULL,
	revision INTEGER NOT NULL,
	payload JSONB NOT NULL,
	payload_digest VARCHAR(64) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	id VARCHAR(36) NOT NULL,
	tenant_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id, plan_id) REFERENCES coaching_plans (tenant_id, id) ON DELETE CASCADE,
	FOREIGN KEY(tenant_id, actor_id) REFERENCES users (tenant_id, id),
	CONSTRAINT uq_coaching_plan_event UNIQUE (tenant_id, plan_id, revision),
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
)
""",
    "CREATE INDEX ix_coaching_plan_events_tenant_id ON coaching_plan_events (tenant_id)",
]


def upgrade():
    for ddl in TABLE_DDL:
        op.execute(ddl)
    for table in ("coaching_plans", "coaching_plan_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_scope ON {table} USING (tenant_id=NULLIF(current_setting('app.tenant_id',true),'')) WITH CHECK (tenant_id=NULLIF(current_setting('app.tenant_id',true),''))"
        )
        rights = "SELECT,INSERT" if table == "coaching_plan_events" else "SELECT,INSERT,UPDATE"
        op.execute(
            f"DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='project28_app') THEN GRANT {rights} ON {table} TO project28_app; END IF; END $$"
        )
    op.execute("""CREATE FUNCTION preserve_coaching_plan_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(OLD.id,OLD.tenant_id,OLD.scope_type,OLD.agent_user_id,OLD.team,OLD.window_start,OLD.window_end,OLD.evidence,OLD.evidence_digest,OLD.created_by,OLD.created_at)
        IS DISTINCT FROM ROW(NEW.id,NEW.tenant_id,NEW.scope_type,NEW.agent_user_id,NEW.team,NEW.window_start,NEW.window_end,NEW.evidence,NEW.evidence_digest,NEW.created_by,NEW.created_at) THEN
        RAISE EXCEPTION 'Coaching scope and evidence are immutable';
      END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER immutable_coaching_plan BEFORE UPDATE ON coaching_plans FOR EACH ROW EXECUTE FUNCTION preserve_coaching_plan_evidence()"
    )
    op.execute("""CREATE FUNCTION preserve_coaching_plan_event() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'Coaching audit events are append-only'; END $$""")
    op.execute(
        "CREATE TRIGGER immutable_coaching_plan_event BEFORE UPDATE OR DELETE ON coaching_plan_events FOR EACH ROW WHEN (pg_trigger_depth() = 0) EXECUTE FUNCTION preserve_coaching_plan_event()"
    )


def downgrade():
    op.get_bind().execute(sa.text("SET LOCAL row_security=off"))
    if op.get_bind().execute(sa.text("SELECT EXISTS(SELECT 1 FROM coaching_plans)")).scalar():
        raise RuntimeError("Refusing populated downgrade: coaching plans; use reviewed restore")
    op.drop_table("coaching_plan_events")
    op.drop_table("coaching_plans")
    op.execute("DROP FUNCTION preserve_coaching_plan_event()")
    op.execute("DROP FUNCTION preserve_coaching_plan_evidence()")
