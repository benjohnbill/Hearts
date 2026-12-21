-- A restored grant can predate its own withdrawal or its parent's withdrawal.
-- The same rule applies to the Memory and to each K07 input independently.
CREATE FUNCTION memory_grant_active(gid text) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM access_grant g
        WHERE g.grant_id = gid AND g.withdrawn_at IS NULL
        AND NOT EXISTS (
            SELECT 1 FROM prevention.record p
            WHERE p.owner_id=g.owner_id AND p.account_id=g.account_id AND p.kind='revoke'
              AND p.subject IN (g.grant_id,g.parent_id)
        )
    )
$$;

-- Live deletion and restore must agree. Each proof needs every input,
-- but a single complete proof is enough to keep the field.
CREATE FUNCTION memory_has_proof(mid uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM memory_dependency d WHERE d.memory_id = mid
        GROUP BY d.proof_no
        HAVING bool_and(
            (d.source_kind = 'message' OR EXISTS (
                SELECT 1 FROM evidence_item i WHERE i.evidence_id = d.evidence_id
                AND memory_grant_active(i.grant_id)
                AND NOT EXISTS (
                    SELECT 1 FROM prevention.evidence_end e
                    WHERE e.owner_id=i.owner_id AND e.account_id=i.account_id AND e.agent_id=i.agent_id
                    AND e.identity_key=i.identity_key AND e.forgotten
                )
            ))
            AND NOT EXISTS (
                SELECT 1 FROM prevention.memory_end e
                WHERE e.owner_id=d.owner_id AND e.account_id=d.account_id AND e.agent_id=d.agent_id
                AND e.block_key=d.source_key AND e.reason='removed'
            )
        )
    )
$$;

-- K07 deletion sets the input FK to NULL. Keep that missing input in
-- surviving fields so that a joint proof never becomes a weaker one.
CREATE FUNCTION memory_prune_derived() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM memory_field
    WHERE memory_id = NEW.memory_id AND kind = 'derived' AND NOT memory_has_proof(NEW.memory_id);
    RETURN NEW;
END
$$;

CREATE TRIGGER memory_on_evidence_loss AFTER UPDATE OF evidence_id ON memory_dependency
    FOR EACH ROW WHEN (OLD.evidence_id IS NOT NULL AND NEW.evidence_id IS NULL)
    EXECUTE FUNCTION memory_prune_derived();

-- Clean up only fields affected by K07 deletions before this migration.
DELETE FROM memory_field f WHERE f.kind = 'derived'
AND EXISTS (SELECT 1 FROM memory_dependency d WHERE d.memory_id = f.memory_id
            AND d.source_kind = 'k07' AND d.evidence_id IS NULL)
AND NOT memory_has_proof(f.memory_id);
