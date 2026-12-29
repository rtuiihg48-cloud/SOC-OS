-- Support tenant-scoped, bounded execution listing.
CREATE INDEX IF NOT EXISTS meta_cube_executions_tenant_status_created_id_idx
  ON meta_cube_executions (tenant_id, status, created_at DESC, id DESC);
