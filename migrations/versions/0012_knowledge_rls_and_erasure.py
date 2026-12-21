"""Add knowledge-table RLS (pgvector-safe) and audited coaching-eval erasure support."""

# ruff: noqa: E501
import sqlalchemy as sa
from alembic import op

revision = "0012_knowledge_rls_and_erasure"
down_revision = "0011_model_decisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Knowledge tables: create only if pgvector extension is installed on this server,
    #    and enforce FORCE ROW LEVEL SECURITY whenever the tables exist.
    op.execute("""
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'vector') THEN
            CREATE EXTENSION IF NOT EXISTS vector;
            CREATE TABLE IF NOT EXISTS knowledge_documents (
                tenant_id uuid NOT NULL,
                id uuid NOT NULL,
                version integer NOT NULL,
                metadata jsonb NOT NULL,
                model_revision text NOT NULL,
                PRIMARY KEY (tenant_id, id)
            );
            CREATE TABLE IF NOT EXISTS knowledge_chunks (
                tenant_id uuid NOT NULL,
                document_id uuid NOT NULL,
                ordinal integer NOT NULL,
                chunk jsonb NOT NULL,
                embedding vector(1024) NOT NULL,
                PRIMARY KEY (tenant_id, document_id, ordinal),
                FOREIGN KEY (tenant_id, document_id)
                    REFERENCES knowledge_documents (tenant_id, id)
                    ON DELETE CASCADE
            );
        END IF;
        IF to_regclass('public.knowledge_documents') IS NOT NULL THEN
            ALTER TABLE knowledge_documents ENABLE ROW LEVEL SECURITY;
            ALTER TABLE knowledge_documents FORCE ROW LEVEL SECURITY;
            DROP POLICY IF EXISTS tenant_scope ON knowledge_documents;
            CREATE POLICY tenant_scope ON knowledge_documents
                USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'project28_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON knowledge_documents TO project28_app;
            END IF;
        END IF;
        IF to_regclass('public.knowledge_chunks') IS NOT NULL THEN
            ALTER TABLE knowledge_chunks ENABLE ROW LEVEL SECURITY;
            ALTER TABLE knowledge_chunks FORCE ROW LEVEL SECURITY;
            DROP POLICY IF EXISTS tenant_scope ON knowledge_chunks;
            CREATE POLICY tenant_scope ON knowledge_chunks
                USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'project28_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON knowledge_chunks TO project28_app;
            END IF;
        END IF;
    END $$;
    """)

    # 2. Coaching evaluation erasure: preserve immutable audit metadata while allowing a
    #    controlled SECURITY DEFINER procedure to scrub transcript evidence for an erased call.
    op.execute("ALTER TABLE coaching_eval_items ADD COLUMN erased_at TIMESTAMP WITH TIME ZONE")
    op.execute("DROP TRIGGER IF EXISTS immutable_coaching_eval_items ON coaching_eval_items")
    op.execute("""
    CREATE FUNCTION protect_coaching_eval_item() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Coaching evaluation records are append-only';
        END IF;
        IF current_setting('app.allow_erasure', true) IS DISTINCT FROM 'on' THEN
            RAISE EXCEPTION 'Coaching evaluation records are append-only';
        END IF;
        IF NEW.id IS DISTINCT FROM OLD.id
           OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
           OR NEW.arm IS DISTINCT FROM OLD.arm
           OR NEW.source_key IS DISTINCT FROM OLD.source_key
           OR NEW.plan_id IS DISTINCT FROM OLD.plan_id
           OR NEW.theme_id IS DISTINCT FROM OLD.theme_id
           OR NEW.call_id IS DISTINCT FROM OLD.call_id
           OR NEW.agent_user_id IS DISTINCT FROM OLD.agent_user_id
           OR NEW.content IS DISTINCT FROM OLD.content
           OR NEW.content_digest IS DISTINCT FROM OLD.content_digest
           OR NEW.created_by IS DISTINCT FROM OLD.created_by
           OR NEW.created_at IS DISTINCT FROM OLD.created_at
        THEN
            RAISE EXCEPTION 'Only transcript evidence may be scrubbed during erasure';
        END IF;
        RETURN NEW;
    END $$;
    """)
    op.execute(
        "CREATE TRIGGER immutable_coaching_eval_items BEFORE UPDATE OR DELETE ON coaching_eval_items "
        "FOR EACH ROW WHEN (pg_trigger_depth() = 0) EXECUTE FUNCTION protect_coaching_eval_item()"
    )
    op.execute("""
    CREATE FUNCTION scrub_call_from_coaching_eval(p_tenant_id VARCHAR, p_call_id VARCHAR)
    RETURNS INTEGER
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, public
    AS $$
    DECLARE
        v_tenant VARCHAR;
        v_count INTEGER := 0;
    BEGIN
        v_tenant := NULLIF(pg_catalog.current_setting('app.tenant_id', true), '');
        IF v_tenant IS NULL OR p_tenant_id IS DISTINCT FROM v_tenant THEN
            RAISE EXCEPTION 'Tenant mismatch during coaching evidence erasure';
        END IF;
        PERFORM pg_catalog.set_config('app.allow_erasure', 'on', true);
        UPDATE public.coaching_eval_items item
        SET evidence = COALESCE(
                (
                    SELECT pg_catalog.jsonb_agg(
                        CASE
                            WHEN elem->>'call_id' = p_call_id THEN
                                pg_catalog.jsonb_build_object(
                                    'call_id', elem->>'call_id',
                                    'processed_at', elem->'processed_at',
                                    'scores', elem->'scores',
                                    'justifications', '{}'::jsonb,
                                    'passages', '["[ERASED]"]'::jsonb,
                                    'erased', true
                                )
                            ELSE elem
                        END
                    )
                    FROM pg_catalog.jsonb_array_elements(item.evidence) AS elem
                ),
                '[]'::jsonb
            ),
            erased_at = pg_catalog.now()
        WHERE item.tenant_id = p_tenant_id
          AND (
              item.call_id = p_call_id
              OR EXISTS (
                  SELECT 1
                  FROM pg_catalog.jsonb_array_elements(item.evidence) AS elem
                  WHERE elem->>'call_id' = p_call_id
              )
          );
        GET DIAGNOSTICS v_count = ROW_COUNT;
        PERFORM pg_catalog.set_config('app.allow_erasure', 'off', true);
        RETURN v_count;
    END $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION scrub_call_from_coaching_eval(VARCHAR, VARCHAR) FROM PUBLIC")
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'project28_app') THEN
            GRANT EXECUTE ON FUNCTION scrub_call_from_coaching_eval(VARCHAR, VARCHAR) TO project28_app;
        END IF;
    END $$;
    """)


def downgrade() -> None:
    op.get_bind().execute(sa.text("SET LOCAL row_security=off"))
    if (
        op.get_bind()
        .execute(
            sa.text("SELECT EXISTS(SELECT 1 FROM coaching_eval_items WHERE erased_at IS NOT NULL)")
        )
        .scalar()
    ):
        raise RuntimeError("Refusing downgrade while coaching_eval_items contains erased records")
    op.execute("DROP FUNCTION IF EXISTS scrub_call_from_coaching_eval(VARCHAR, VARCHAR)")
    op.execute("DROP TRIGGER IF EXISTS immutable_coaching_eval_items ON coaching_eval_items")
    op.execute("DROP FUNCTION IF EXISTS protect_coaching_eval_item()")
    op.execute(
        "CREATE TRIGGER immutable_coaching_eval_items BEFORE UPDATE OR DELETE ON coaching_eval_items "
        "FOR EACH ROW WHEN (pg_trigger_depth() = 0) EXECUTE FUNCTION preserve_coaching_evaluation()"
    )
    op.execute("ALTER TABLE coaching_eval_items DROP COLUMN erased_at")
    op.execute("""
    DO $$
    BEGIN
        IF to_regclass('public.knowledge_chunks') IS NOT NULL THEN
            DROP POLICY IF EXISTS tenant_scope ON knowledge_chunks;
        END IF;
        IF to_regclass('public.knowledge_documents') IS NOT NULL THEN
            DROP POLICY IF EXISTS tenant_scope ON knowledge_documents;
        END IF;
    END $$;
    """)
