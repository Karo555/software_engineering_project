# Nodebook frontend

React, TypeScript, Vite, Tailwind CSS, React Router and TanStack Query.
Use Node 22 or 24, matching the repository CI and Docker image.

```bash
cd frontend
npm ci
cp .env.example .env
npm run dev
```

Open http://localhost:5173. For the full stack use `docker compose up --build`
from the repository root, after configuring the root `.env` as described there.

`VITE_API_URL` is the browser-reachable backend **origin**, for example
`http://localhost:8000`, without `/api/v1`. The client adds that prefix for API
requests; `healthApi` uses the root `/health`. Compose supplies this variable
using `BACKEND_PORT`. Restart Vite after changing environment variables. Never
put secrets into `VITE_*` variables: they are included in browser code.

## API contract

`src/api/schema.d.ts` is generated from `../docs/api/openapi.yaml`.
Do not edit it manually. After a contract change run:

```bash
npm run api:generate
npm run typecheck
```

Use the exported `api` client for typed requests:

```ts
import { api } from "./api/client";
const { data, error } = await api.GET("/notes", {
  params: { query: { limit: 20, offset: 0 } },
});
```

Check `error` before using `data`; network failures reject the promise. Credentials
are included for refresh cookies. `createApiClient(origin, getAccessToken)` lets
the auth feature supply its in-memory access token. Login, session refresh and
protected routes are a separate feature (#26); this scaffold does not implement them.
The contract includes endpoints that the backend team is still implementing.

## Checks

```bash
npm run lint
npm run format:check
npm test
npm run build
npm run api:check
```

`build` runs TypeScript checks before Vite. `api:check` regenerates the schema and
fails if the committed types are out of date.
