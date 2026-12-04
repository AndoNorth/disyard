-- Expand only: a new table, so the previous release keeps working against the others.
-- One row per cache key that a compile claimed. It has no foreign key to artifact or accepted_job,
-- because a claim is made before its entry exists and a job's row can outlive it.
CREATE TABLE compile_claim (
    cache_key text PRIMARY KEY CHECK (cache_key ~ '^[0-9a-f]{64}$'),
    holder_job uuid,
    holder_task text,
    held_until timestamptz,
    failed_until timestamptz,
    CONSTRAINT compile_claim_holder_together CHECK (
        (holder_job IS NULL) = (holder_task IS NULL) AND (holder_job IS NULL) = (held_until IS NULL)
    )
);
