# Working on Lumen

- Monorepo: `backend/` (Python 3.12, uv, FastAPI, Strawberry, arq), `frontend/` (Next.js,
  TypeScript, urql), `docs/adr/` (one ADR per significant decision).
- Backend checks: `cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests && uv run pytest`.
- Frontend checks: `cd frontend && npm run lint && npm run typecheck && npm run build`.
- After any GraphQL schema change run `make schema` and commit `schema.graphql` and
  `frontend/src/graphql/generated/`.
- New tables need an Alembic migration in `backend/migrations/versions/`; CI runs
  `alembic check` to catch model and migration drift.
- Next.js in `frontend/` is a recent major version: read `frontend/AGENTS.md` first.
