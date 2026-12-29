import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { pool, type PoolClient } from "@workspace/db";

let client: PoolClient;
const tenantId = 910_000 + Math.floor(Math.random() * 80_000);

beforeAll(async () => {
  client = await pool.connect();
  await client.query("BEGIN");
  await client.query(
    "INSERT INTO tenants(id,name,api_key) VALUES ($1,'Node Exchange DB test',$2)",
    [tenantId, `node-exchange-test-${tenantId}`],
  );
});

afterAll(async () => {
  await client.query("ROLLBACK");
  client.release();
});

describe("Node Exchange key lifecycle database invariants", () => {
  it("permits forward rotation but prevents rollback to an older key version", async () => {
    await client.query(
      `INSERT INTO node_exchange_nodes
        (tenant_id,node_id,role,public_key,key_version,status,allowed_peer_ids)
       VALUES ($1,'NODE-A','WORKER','public-key-v1',1,'ACTIVE','[]'::jsonb)`,
      [tenantId],
    );
    await client.query(
      "UPDATE node_exchange_nodes SET status='SUSPENDED', rotated_at=now() WHERE tenant_id=$1 AND node_id='NODE-A' AND key_version=1",
      [tenantId],
    );
    await client.query(
      `INSERT INTO node_exchange_nodes
        (tenant_id,node_id,role,public_key,key_version,status,allowed_peer_ids)
       VALUES ($1,'NODE-A','WORKER','public-key-v2',2,'ACTIVE','[]'::jsonb)`,
      [tenantId],
    );

    await client.query("UPDATE node_exchange_nodes SET last_sender_sequence=8 WHERE tenant_id=$1 AND node_id='NODE-A' AND key_version=1", [tenantId]);
    await client.query("SAVEPOINT sender_sequence_rollback");
    await expect(client.query(
      "UPDATE node_exchange_nodes SET last_sender_sequence=7 WHERE tenant_id=$1 AND node_id='NODE-A' AND key_version=1",
      [tenantId],
    )).rejects.toMatchObject({ code: "55000" });
    await client.query("ROLLBACK TO SAVEPOINT sender_sequence_rollback");

    await client.query("SAVEPOINT old_key_reactivation");
    await expect(client.query(
      "UPDATE node_exchange_nodes SET status='ACTIVE' WHERE tenant_id=$1 AND node_id='NODE-A' AND key_version=1",
      [tenantId],
    )).rejects.toMatchObject({ code: "55000" });
    await client.query("ROLLBACK TO SAVEPOINT old_key_reactivation");

    await client.query("SAVEPOINT non_monotonic_insert");
    await expect(client.query(
      `INSERT INTO node_exchange_nodes
        (tenant_id,node_id,role,public_key,key_version,status,allowed_peer_ids)
       VALUES ($1,'NODE-A','WORKER','public-key-v1-duplicate',1,'SUSPENDED','[]'::jsonb)`,
      [tenantId],
    )).rejects.toMatchObject({ code: "55000" });
    await client.query("ROLLBACK TO SAVEPOINT non_monotonic_insert");
  });

  it("makes key revocation terminal even for direct SQL updates", async () => {
    await client.query(
      "UPDATE node_exchange_nodes SET status='REVOKED', revoked_at=now() WHERE tenant_id=$1 AND node_id='NODE-A' AND key_version=2",
      [tenantId],
    );

    await client.query("SAVEPOINT revoked_key_reactivation");
    await expect(client.query(
      "UPDATE node_exchange_nodes SET status='ACTIVE' WHERE tenant_id=$1 AND node_id='NODE-A' AND key_version=2",
      [tenantId],
    )).rejects.toMatchObject({ code: "55000" });
    await client.query("ROLLBACK TO SAVEPOINT revoked_key_reactivation");

    await client.query("SAVEPOINT revoked_timestamp_clear");
    await expect(client.query(
      "UPDATE node_exchange_nodes SET revoked_at=NULL WHERE tenant_id=$1 AND node_id='NODE-A' AND key_version=2",
      [tenantId],
    )).rejects.toMatchObject({ code: "55000" });
    await client.query("ROLLBACK TO SAVEPOINT revoked_timestamp_clear");
  });
});
