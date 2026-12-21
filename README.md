# Nodebook

[![CI](https://github.com/Karo555/software_engineering_project/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Karo555/software_engineering_project/actions/workflows/ci.yml?query=branch%3Amain)

Nodebook is a web application that turns daily notes into a personal knowledge graph.
It suggests links between notes, the user accepts or rejects them, and a query agent
answers questions about the graph with citations to the source notes.

Software Engineering course project, Wrocław University of Science and Technology, 2026/27.

## Repository structure

| Folder | Contents |
| --- | --- |
| `backend/` | Python 3.12, FastAPI, Neo4j, PostgreSQL |
| `frontend/` | TypeScript, React, Vite |
| `docs/` | Specification, diagrams, reports |
| `scripts/` | Project tooling (GitHub issue import) |

## Setup

You need [Docker](https://docs.docker.com/get-docker/) with Compose v2.

```bash
cp .env.example .env   # then replace the passwords and set JWT_SECRET (see comments in the file)
docker compose up      # add --build after changing a Dockerfile or dependencies
```

| Service | URL |
| --- | --- |
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 (health check at `/health`) |
| Neo4j Browser | http://localhost:7474 (user `neo4j`, password from `.env`) |
| PostgreSQL | `localhost:5432` |

Code in `backend/` and `frontend/` is mounted into the containers and reloads on save.
Database data is kept in named volumes. `docker compose down` keeps it, and
`docker compose down -v` deletes it.

The backend container applies the PostgreSQL migrations (`alembic upgrade head`) each time
it starts. After changing `backend/app/db/models.py`, add a migration in
`backend/migrations/versions/`; `docker compose exec backend alembic revision --autogenerate
-m "..."` writes a first draft.

The backend creates the Neo4j constraints and indexes when it starts
(`backend/app/db/neo4j.py`). Queries about user data go in `backend/app/repositories/`.

To load demo data (a user with 500 fictional notes and the links between them), run
`docker compose exec backend python -m app.seed`. The account is `demo@example.com` with
password `demo-password`, for local development only. Running it again resets that user's notes.

If a port is already in use on your machine, override it in `.env`
(see the optional port settings in `.env.example`).

Frontend-only setup and API type generation are documented in [frontend/README.md](frontend/README.md).

## Contributing

Branch naming, commit style, review rules and the Definition of Done are in
[CONTRIBUTING.md](CONTRIBUTING.md).

## Team

| Role | Member |
| --- | --- |
| Project manager | Karo555 |
| Frontend developer | kanwa5000|
| Backend developer | Aktreides44 |
| AI engineer | emiliamykowska|
| Data and QA engineer | majano-pwr |

## Licence

MIT, see [LICENSE](LICENSE).
