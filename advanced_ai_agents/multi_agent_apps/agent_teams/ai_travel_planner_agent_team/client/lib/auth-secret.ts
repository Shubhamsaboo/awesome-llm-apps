// Better Auth signs session cookies with this secret. Without one, the pinned
// release silently signs with a default value that is published in its source,
// so anyone could forge a session.

const PUBLISHED_DEFAULTS = new Set(["better-auth-secret-123456789"]);
const MINIMUM_LENGTH = 32;

type Env = Record<string, string | undefined>;

/**
 * Returns the configured signing secret (BETTER_AUTH_SECRET, else AUTH_SECRET).
 *
 * In production a missing, published, too short or reused secret throws, so the
 * auth routes fail closed instead of issuing forgeable sessions. `next build`
 * only compiles the routes and is exempt. In development an unset secret
 * returns undefined and Better Auth uses its local default.
 */
export function resolveAuthSecret(env: Env = process.env): string | undefined {
  const secret = env.BETTER_AUTH_SECRET?.trim() || env.AUTH_SECRET?.trim() || undefined;
  if (env.NODE_ENV !== "production" || env.NEXT_PHASE === "phase-production-build") {
    return secret;
  }
  if (!secret) {
    throw new Error(
      "BETTER_AUTH_SECRET is not set. Generate one with `openssl rand -base64 32` and set it before starting the client."
    );
  }
  if (PUBLISHED_DEFAULTS.has(secret) || secret.length < MINIMUM_LENGTH) {
    throw new Error(
      `BETTER_AUTH_SECRET must be a private random value of at least ${MINIMUM_LENGTH} characters. Generate one with \`openssl rand -base64 32\`.`
    );
  }
  if (secret === env.BACKEND_API_SECRET?.trim()) {
    throw new Error(
      "BETTER_AUTH_SECRET must be generated separately from BACKEND_API_SECRET."
    );
  }
  return secret;
}
