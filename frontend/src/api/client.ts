import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "./schema";

export const apiOrigin = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(
  /\/+$/,
  "",
);

// Auth state and refresh handling belong to #26. Tokens stay in memory there.
export function createApiClient(
  origin = apiOrigin,
  getAccessToken: () => string | null = () => null,
) {
  const client = createClient<paths>({
    baseUrl: `${origin.replace(/\/+$/, "")}/api/v1`,
    credentials: "include",
  });
  const auth: Middleware = {
    onRequest({ request }) {
      const token = getAccessToken();
      if (token) request.headers.set("Authorization", `Bearer ${token}`);
      return request;
    },
  };
  client.use(auth);
  return client;
}

export const api = createApiClient();
// /health overrides the OpenAPI server URL and lives at the backend root.
export const healthApi = createClient<paths>({ baseUrl: apiOrigin });
