-- Enforce monotonic Node Exchange key lifecycle at the database boundary.
-- Revoked keys are terminal; an older key version cannot be reactivated after rotation.

CREATE OR REPLACE FUNCTION protect_node_exchange_key_material()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  latest_version integer;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM pg_advisory_xact_lock(hashtext(NEW.tenant_id::text || ':' || NEW.node_id));
    SELECT MAX(key_version) INTO latest_version
      FROM node_exchange_nodes
      WHERE tenant_id = NEW.tenant_id AND node_id = NEW.node_id;
    IF latest_version IS NOT NULL AND NEW.key_version <= latest_version THEN
      RAISE EXCEPTION 'node exchange key versions must increase monotonically'
        USING ERRCODE = '55000';
    END IF;
    IF NEW.status = 'REVOKED' AND NEW.revoked_at IS NULL THEN
      RAISE EXCEPTION 'revoked node exchange keys require revoked_at'
        USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
  END IF;

  PERFORM pg_advisory_xact_lock(hashtext(NEW.tenant_id::text || ':' || NEW.node_id));

  IF NEW.tenant_id <> OLD.tenant_id
    OR NEW.node_id <> OLD.node_id
    OR NEW.key_version <> OLD.key_version
    OR NEW.public_key <> OLD.public_key
    OR NEW.role <> OLD.role
    OR NEW.allowed_peer_ids <> OLD.allowed_peer_ids
    OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'node exchange key material is immutable' USING ERRCODE = '55000';
  END IF;

  IF OLD.status = 'REVOKED' AND (
    NEW.status <> 'REVOKED' OR NEW.revoked_at IS DISTINCT FROM OLD.revoked_at
  ) THEN
    RAISE EXCEPTION 'revoked node exchange keys are terminal'
      USING ERRCODE = '55000';
  END IF;

  IF NEW.status = 'REVOKED' AND NEW.revoked_at IS NULL THEN
    RAISE EXCEPTION 'revoked node exchange keys require revoked_at'
      USING ERRCODE = '55000';
  END IF;
  IF NEW.status <> 'REVOKED' AND NEW.revoked_at IS NOT NULL THEN
    RAISE EXCEPTION 'non-revoked node exchange keys cannot retain revoked_at'
      USING ERRCODE = '55000';
  END IF;
  IF NEW.last_sender_sequence < OLD.last_sender_sequence THEN
    RAISE EXCEPTION 'node exchange sender sequence cannot move backwards'
      USING ERRCODE = '55000';
  END IF;

  IF NEW.status = 'ACTIVE' AND EXISTS (
    SELECT 1 FROM node_exchange_nodes newer
    WHERE newer.tenant_id = NEW.tenant_id
      AND newer.node_id = NEW.node_id
      AND newer.key_version > NEW.key_version
  ) THEN
    RAISE EXCEPTION 'older node exchange key versions cannot be reactivated'
      USING ERRCODE = '55000';
  END IF;

  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS node_exchange_key_material_immutable ON node_exchange_nodes;
CREATE TRIGGER node_exchange_key_material_immutable
  BEFORE INSERT OR UPDATE ON node_exchange_nodes
  FOR EACH ROW EXECUTE FUNCTION protect_node_exchange_key_material();
