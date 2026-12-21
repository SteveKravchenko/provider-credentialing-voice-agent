# CredVoice — Provider Credentialing & Enrollment Agent with Voice Follow-up

CredVoice keeps clinicians' credentials current and chases payer enrollment
applications for medical billing companies, MSOs and multi-site practices.
AI agents monitor expiries, re-verify providers against public registries and
**phone insurance companies** to check application status, while people approve
anything adverse through a review queue.

* **Credential monitoring.** Tracks licences, DEA registrations, board
  certifications, malpractice cover and CAQH attestations. Checks providers
  against the NPPES NPI registry, the OIG exclusion list and state boards.
  Expired licences, exclusions and registry mismatches pause the run for a
  reviewer.
* **Enrollment follow-up calls.** The voice agent calls the payer, works the
  phone menu, waits on hold without spending model time, talks to the
  representative, and records the status, reference number, effective date and
  any missing items.
* **People stay in charge.** Uncertain or adverse results go to the review
  queue. Nothing adverse is written to a record until a person approves it.
* **Everything is recorded.** Workflow runs step by step, call transcripts, and
  a hash-chained audit log of every change.

Claude (Anthropic API) runs the call dialogue and reads the results. Twilio
ConversationRelay carries the phone call. Without keys, CredVoice runs fully
offline: a scripted agent and a payer phone simulator stand in.

Docs: [design and scope](docs/DESIGN.md) · [operations runbook](docs/RUNBOOK.md) ·
[changelog](CHANGELOG.md)

## Try it

With Docker:

```bash
docker compose up --build
```

Open http://localhost:8000 and sign in as `demo@lakesidemed.com` /
`CredVoice-demo-2026`. The demo organization has seven providers, four payers
and eight applications, with workflow runs, calls and reviews already done.
Open any application under **Enrollments** and choose **Call payer now** to
watch the agent call the simulated payer, then read the transcript.

To let Claude run the conversations:

```bash
ANTHROPIC_API_KEY=<key> CREDVOICE_LLM_PROVIDER=anthropic docker compose up --build
```

## Develop

Requirements: Python 3.14 with [uv](https://docs.astral.sh/uv/), Node 24 and
PostgreSQL 16 or later.

```bash
createdb credentialing
cd backend
cp .env.example .env          # defaults suit local development
uv sync
uv run alembic upgrade head
uv run python -m app.cli import-leie --sample
uv run python -m app.cli seed-demo
uv run uvicorn app.main:app --reload
```

```bash
cd frontend
npm ci
npm run dev                   # http://localhost:5173, proxies /api to :8000
```

API docs (development only): http://localhost:8000/api/docs

## Test

```bash
createdb credentialing_test
cd backend && uv run ruff check . && uv run mypy app && uv run pytest
```

```bash
cd frontend && npm run lint && npm run typecheck && npm test
```

End-to-end, against the API serving the production build:

```bash
createdb credentialing_e2e
cd frontend && npm run build && npm run e2e
```

GitHub Actions runs all of these, plus a build and smoke test of the container
image, on every push.

## Configure

Settings are environment variables prefixed `CREDVOICE_`, listed in
[backend/.env.example](backend/.env.example). The main switches:

| Setting | Values | Default |
|---|---|---|
| `CREDVOICE_LLM_PROVIDER` | `rules` (offline) or `anthropic` (Claude) | `rules` |
| `CREDVOICE_VOICE_CHANNEL` | `simulated` or `twilio` (real calls) | `simulated` |
| `CREDVOICE_VERIFICATION_MODE` | `live` (NPPES, OIG) or `fixtures` (bundled data) | `live` |

Claude defaults to `claude-opus-5-5`, with server-side fallbacks if a request
is refused. Real calls need a Twilio account with ConversationRelay enabled,
a voice number and a public https address (see the runbook).

## Deploy

`infra/main.bicep` deploys to Azure Container Apps with PostgreSQL Flexible
Server and Log Analytics. Pushing a tag `vX.Y.Z` publishes the image to GitHub
Container Registry and creates a release. Step-by-step deployment, Twilio
setup, backups, monitoring and incident playbooks are in
[docs/RUNBOOK.md](docs/RUNBOOK.md).

## Stack

Python 3.14 · FastAPI · SQLAlchemy 2.1 · Alembic · LangGraph 1 (Postgres
checkpoints) · Anthropic SDK · Twilio · APScheduler · React 19 · Vite 8 ·
TypeScript 6 · Tailwind CSS 4 · TanStack Query · React Router 8 · React Flow ·
Vitest · Playwright · PostgreSQL · Docker · GitHub Actions · Bicep

## Licence

Proprietary. See [LICENSE](LICENSE).
