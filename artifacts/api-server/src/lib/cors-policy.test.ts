import { describe, expect, it } from "vitest";
import { isAllowedCorsOrigin } from "./cors-policy";

describe("credentialed CORS origin policy", () => {
  const production = {
    NODE_ENV: "production",
    APP_URL: "https://soc.example.com/dashboard",
    CORS_ALLOWED_ORIGINS: "https://admin.example.com, https://ops.example.com",
    REPLIT_DEV_DOMAIN: "soc-preview.replit.app",
    REPLIT_DOMAINS: "soc.example.replit.app, dashboard.example.replit.app",
  };

  it("allows only explicitly configured application origins", () => {
    expect(isAllowedCorsOrigin("https://soc.example.com", production)).toBe(true);
    expect(isAllowedCorsOrigin("https://admin.example.com", production)).toBe(true);
    expect(isAllowedCorsOrigin("https://ops.example.com", production)).toBe(true);
    expect(isAllowedCorsOrigin("https://soc-preview.replit.app", production)).toBe(true);
    expect(isAllowedCorsOrigin("https://dashboard.example.replit.app", production)).toBe(true);
  });

  it("rejects arbitrary, lookalike, and malformed origins", () => {
    expect(isAllowedCorsOrigin("https://attacker.example", production)).toBe(false);
    expect(isAllowedCorsOrigin("https://soc.example.com.attacker.example", production)).toBe(false);
    expect(isAllowedCorsOrigin("https://soc.example.com:444", production)).toBe(false);
    expect(isAllowedCorsOrigin("null", production)).toBe(false);
    expect(isAllowedCorsOrigin("javascript://soc.example.com", production)).toBe(false);
    expect(isAllowedCorsOrigin("https://soc.example.com/", production)).toBe(false);
  });

  it("does not enable localhost origins in production", () => {
    expect(isAllowedCorsOrigin("http://localhost:5173", production)).toBe(false);
  });

  it("allows common local development origins only outside production", () => {
    expect(isAllowedCorsOrigin("http://localhost:5173", { NODE_ENV: "development" })).toBe(true);
    expect(isAllowedCorsOrigin("http://127.0.0.1:5000", { NODE_ENV: "test" })).toBe(true);
    expect(isAllowedCorsOrigin("http://localhost:5173", { NODE_ENV: "production" })).toBe(false);
  });

  it("fails closed when production origin configuration is absent", () => {
    expect(isAllowedCorsOrigin("https://anything.example", { NODE_ENV: "production" })).toBe(false);
  });
});
