/**
 * Resolve backend API base URL automatically:
 * - If NEXT_PUBLIC_API_BASE is explicitly set, use it.
 * - In production single-port mode (served directly by FastAPI on port 8000 or custom host/port),
 *   use `window.location.origin` so LAN / reverse-proxy / desktop app all work seamlessly.
 * - In Next.js dev mode (`localhost:3000`), point to `http://localhost:8000`.
 */
export function resolveApiBase(): string {
  const envUrl = process.env.NEXT_PUBLIC_API_BASE || process.env.NEXT_PUBLIC_API_URL;
  if (envUrl) {
    return envUrl.replace(/\/+$/, "");
  }
  if (typeof window !== "undefined") {
    const port = window.location.port;
    if (port && port !== "3000") {
      return window.location.origin;
    }
    if (!port && window.location.hostname !== "localhost" && window.location.hostname !== "127.0.0.1") {
      return window.location.origin;
    }
  }
  return "http://localhost:8000";
}

export const API_BASE = resolveApiBase();
