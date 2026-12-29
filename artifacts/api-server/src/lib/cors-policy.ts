type CorsEnvironment = Record<string, string | undefined>;

function normalizeConfiguredOrigin(value: string): string | null {
  try {
    const candidate = value.includes("://") ? value : `https://${value}`;
    const parsed = new URL(candidate);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (parsed.username || parsed.password) return null;
    return parsed.origin;
  } catch {
    return null;
  }
}

/**
 * Credentialed CORS must use an explicit origin allowlist. Never reflect an
 * arbitrary Origin header: that would let hostile sites read authenticated API
 * responses when browser credentials are available.
 */
export function isAllowedCorsOrigin(origin: string, env: CorsEnvironment = process.env): boolean {
  let requested: URL;
  try {
    requested = new URL(origin);
  } catch {
    return false;
  }
  if (
    (requested.protocol !== "http:" && requested.protocol !== "https:") ||
    requested.origin !== origin ||
    requested.username ||
    requested.password
  ) {
    return false;
  }

  const configured = [
    env.APP_URL,
    ...(env.CORS_ALLOWED_ORIGINS ?? "").split(","),
    env.REPLIT_DEV_DOMAIN,
    ...(env.REPLIT_DOMAINS ?? "").split(","),
  ].filter((value): value is string => Boolean(value?.trim()));

  const allowed = new Set(configured.map((value) => normalizeConfiguredOrigin(value.trim())).filter(
    (value): value is string => value !== null,
  ));

  if (env.NODE_ENV !== "production") {
    for (const port of [3000, 4173, 5000, 5173, 8080]) {
      allowed.add(`http://localhost:${port}`);
      allowed.add(`http://127.0.0.1:${port}`);
    }
  }

  return allowed.has(requested.origin);
}
