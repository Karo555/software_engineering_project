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

## App layout (#25)

The persistent sidebar, blue accents, breadcrumb header and light workspace follow
[the approved wireframes attached to #13](https://github.com/Karo555/software_engineering_project/issues/13#issuecomment-7098236657).
Routes are `/notes`, `/notes/new`, `/graph` and `/chat`; `/` redirects to notes.
The sidebar becomes bottom navigation below 640 px. At tablet widths the graph
preview and conversation list stack to avoid horizontal scrolling.

Use Tab / Shift+Tab and Enter to navigate. A skip link leads to the main content;
changing routes focuses the main region and updates the document title. The active
link is exposed with `aria-current="page"`. Unknown URLs offer a return link.

This issue implements the shared shell and page containers, not fake patient or
note data. The pages explicitly show unavailable states until their features land:
notes/editor (#27), graph (#35), chat (#39), and authentication (#26). Search,
account controls and dark mode from the larger mockups are not part of this shell.

### Accessibility and review checks

The root redirect runs before the layout mounts, so entering `/` leaves the first
Tab stop on the skip link. Later route changes focus the main region with a visible
focus indicator. Titles, breadcrumbs and sidebar selection use the same matched
route metadata; an unknown URL such as `/notes/abc` has no selected sidebar item.
The breadcrumb is a separate named navigation landmark.

The shell intentionally uses system fonts and custom CSS for its components;
Tailwind remains configured for later features. Mobile navigation retains the DOM
order: brand, New note, navigation, then page content. No positive tabindex or CSS
reordering changes the keyboard sequence.

Review screenshots and manual regression steps are in
[the layout review guide](../docs/screenshots/README.md).
