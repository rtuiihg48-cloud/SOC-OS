import { describe, expect, it } from "vitest";
import { assessAuditReadiness, auditHash, canonicalAuditPayload, sanitizeMetadata } from "./audit";
import { authorize, capabilitiesForRoles, type Principal } from "./control-policy";
import { singleTenantScope } from "../middlewares/principal";

const admin: Principal = { principalId: "1", principalType: "USER", tenantIds: [7], roles: ["SOC_ADMIN"], capabilities: capabilitiesForRoles(["SOC_ADMIN"]), authMethod: "CLERK", credentialVersion: 1, correlationId: "test" };
const record = { partitionKey: "tenant:7", sequence: 1, tenantId: 7, occurredAt: "2026-08-30T00:00:00.000Z", principalId: "1", principalType: "USER", action: "events:ingest", targetType: "event", targetId: "1", decision: "COMMITTED", reasonCode: "OK", correlationId: "test", metadata: {}, prevHash: "GENESIS" };
describe("security control plane", () => {
  it("keeps authorization typed and tenant scoped", () => {
    expect(authorize(admin, "events:ingest", { type: "event", id: "1" }, 7).allowed).toBe(true);
    expect(authorize(admin, "events:ingest", { type: "event", id: "1" }, 8).reasonCode).toBe("TENANT_SCOPE_MISMATCH");
  });
  it("does not grant global tenant provisioning to tenant-scoped roles", () => {
    for (const role of ["SOC_ADMIN", "ANALYST", "VIEWER"]) {
      const principal: Principal = {
        ...admin,
        roles: [role],
        capabilities: capabilitiesForRoles([role]),
      };
      expect(principal.capabilities).not.toContain("tenants:provision");
      expect(authorize(principal, "tenants:provision", { type: "route", id: "/tenants" }, null).allowed).toBe(false);
    }
  });
  it("denies global provisioning even when a scoped service credential lists the capability", () => {
    const scopedService: Principal = {
      ...admin,
      principalId: "service:test",
      principalType: "SERVICE",
      authMethod: "SCOPED_CREDENTIAL",
      capabilities: ["tenants:provision"],
    };
    const decision = authorize(scopedService, "tenants:provision", { type: "route", id: "/tenants" }, null);
    expect(decision.allowed).toBe(false);
    expect(decision.reasonCode).toBe("GLOBAL_ADMIN_NOT_CONFIGURED");
  });
  it("keeps analyst privileges read-oriented and denies privileged operations", () => {
    const analyst: Principal = {
      ...admin,
      roles: ["ANALYST"],
      capabilities: capabilitiesForRoles(["ANALYST"]),
    };
    expect(authorize(analyst, "events:read", { type: "route", id: "/events" }, 7).allowed).toBe(true);
    for (const action of [
      "execution:retry",
      "execution:recover",
      "execution:dlq:operate",
      "quarantine:approve",
      "self_healing:apply",
      "rules:write",
      "virus:write",
      "testing:run",
    ] as const) {
      expect(authorize(analyst, action, { type: "route", id: "/restricted" }, 7).allowed).toBe(false);
    }
  });
  it("resolves a tenant scope only for exactly one membership", () => {
    const request = (tenantIds: number[]) => ({
      principal: { ...admin, tenantIds },
    }) as import("express").Request;
    expect(singleTenantScope(request([7]))).toBe(7);
    expect(singleTenantScope(request([]))).toBeNull();
    expect(singleTenantScope(request([7, 8]))).toBeNull();
    expect(singleTenantScope({} as import("express").Request)).toBeNull();
  });
  it("creates deterministic canonical evidence and redacts secrets", () => {
    expect(canonicalAuditPayload(record)).toBe(canonicalAuditPayload({ ...record }));
    expect(auditHash(record)).not.toBe(auditHash({ ...record, decision: "FAILED" }));
    expect(sanitizeMetadata({ token: "never", safe: "yes" })).toEqual({ safe: "yes" });
  });
  it("canonicalizes nested metadata regardless of object insertion order", () => {
    const first = { ...record, metadata: { z: [{ b: 2, a: 1 }], a: { y: true, x: false } } };
    const second = { ...record, metadata: { a: { x: false, y: true }, z: [{ a: 1, b: 2 }] } };
    expect(canonicalAuditPayload(first)).toBe(canonicalAuditPayload(second));
    expect(auditHash(first)).toBe(auditHash(second));
    expect(() => sanitizeMetadata({ value: undefined })).toThrow("JSON-compatible");
  });
  it("fails closed when the production API role can mutate audit evidence", () => {
    const safe = {
      audit_records_exists: true, audit_chain_heads_exists: true, immutable_trigger_exists: true,
      role_is_superuser: false, role_owns_audit_records: false,
      role_owns_audit_chain_heads: false,
      can_select_audit_records: true, can_insert_audit_records: true,
      can_select_audit_chain_heads: true, can_insert_audit_chain_heads: true, can_update_audit_chain_heads: true, can_delete_audit_chain_heads: false, can_truncate_audit_chain_heads: false, can_trigger_audit_chain_heads: false,
      can_use_audit_records_sequence: true, can_select_audit_records_sequence: true,
      can_update_audit_records: false, can_delete_audit_records: false, can_truncate_audit_records: false, can_trigger_audit_records: false,
    };
    expect(assessAuditReadiness(safe)).toEqual({ ready: true, failures: [] });
    expect(assessAuditReadiness({ ...safe, can_delete_audit_records: true })).toEqual(
      expect.objectContaining({ ready: false, failures: expect.arrayContaining(["API database role can DELETE audit_records"]) }),
    );
    expect(assessAuditReadiness({ ...safe, can_update_audit_chain_heads: false })).toEqual(
      expect.objectContaining({ ready: false, failures: expect.arrayContaining(["API database role cannot UPDATE audit_chain_heads"]) }),
    );
    expect(assessAuditReadiness({ ...safe, can_trigger_audit_records: true })).toEqual(
      expect.objectContaining({ ready: false, failures: expect.arrayContaining(["API database role can TRIGGER audit_records"]) }),
    );
  });
});