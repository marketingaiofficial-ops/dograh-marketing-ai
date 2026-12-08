/**
 * True when a URL's host is localhost or a private / loopback / link-local /
 * carrier-grade-NAT IPv4 address, i.e. not reachable from the internet.
 * Mirrors api/utils/common.py:is_local_or_private_url for the common cases.
 */
export function isLocalOrPrivateUrl(url: string): boolean {
  let host: string;
  try {
    host = new URL(url.includes("://") ? url : `http://${url}`).hostname;
  } catch {
    return true;
  }
  host = host.replace(/^\[|\]$/g, "").toLowerCase();
  if (host === "localhost" || host.endsWith(".localhost")) return true;
  if (host === "::1" || host.startsWith("fe80:") || host.startsWith("fc") || host.startsWith("fd")) {
    return host.includes(":");
  }
  const m = host.match(/^(\d+)\.(\d+)\.(\d+)\.(\d+)$/);
  if (!m) return false; // a hostname / domain is assumed public
  const [a, b] = [Number(m[1]), Number(m[2])];
  return (
    a === 10 ||
    a === 127 ||
    a === 0 ||
    (a === 169 && b === 254) ||
    (a === 172 && b >= 16 && b <= 31) ||
    (a === 192 && b === 168) ||
    (a === 100 && b >= 64 && b <= 127)
  );
}

/**
 * Public base URL that external callers (telephony providers, webhook senders)
 * should use to reach this deployment's API.
 *
 * Prefers the Cloudflare tunnel URL the backend reports via /health (set when the
 * host has no public IP, so `window.location.origin` would be a private/LAN
 * address an external caller can't reach), then a build-time configured backend
 * URL, then the backend's own public endpoint (BACKEND_API_ENDPOINT, e.g. a fixed
 * domain served through a named Cloudflare tunnel) when it is not a local/private
 * address, then the current origin (correct for a same-origin public deployment).
 */
export function resolveWebhookBaseUrl(
  tunnelUrl?: string | null,
  backendApiEndpoint?: string | null,
): string {
  return (
    tunnelUrl ||
    process.env.NEXT_PUBLIC_BACKEND_URL ||
    (backendApiEndpoint && !isLocalOrPrivateUrl(backendApiEndpoint)
      ? backendApiEndpoint.replace(/\/+$/, "")
      : "") ||
    (typeof window !== "undefined" ? window.location.origin : "")
  );
}
