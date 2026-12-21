# CredVoice — Provider Credentialing & Enrollment Agent with Voice Follow-up

Product design, scope decision and delivery plan.

## 1. Problem

Medical billing companies, management services organizations (MSOs) and multi-site
practices keep dozens to thousands of clinicians credentialed and enrolled with
insurance companies ("payers"). Two jobs eat most of the staff time:

1. **Keeping credentials current.** State licences, DEA registrations, board
   certifications, malpractice cover and CAQH attestations all expire on different
   dates. A lapse stops billing and can trigger claw-backs.
2. **Chasing payer enrollment applications.** Enrollment takes 60–180 days and the
   status mostly lives behind a payer phone line. Specialists spend hours in phone
   menus and on hold to hear "still in review".

A doctor who isn't enrolled can't bill that payer, so every week of delay is lost
revenue for the customer.

## 2. Product

CredVoice is a multi-tenant SaaS with two agent workflows and a voice agent:

| Capability | What the agent does | Where a human decides |
|---|---|---|
| Credential monitoring | Tracks every credential's expiry, re-verifies providers against the NPPES NPI registry, the OIG exclusion list (LEIE) and state licence boards, and ranks findings | Any exclusion, expired licence or registry mismatch pauses the run at an approval gate |
| Enrollment follow-up | Picks applications that are due for a status check and calls the payer | — |
| Voice agent | Navigates the payer's phone menu, waits on hold without paying for model time, talks to the representative, reads out NPI/TIN, asks for status, reference number, effective date and missing items, and ends the call politely | — |
| Result extraction | Turns the transcript into a structured result with a confidence score | Low confidence, denials and "missing information" results go to the review queue; nothing adverse is written to a record without a person approving it |

Everything is recorded: workflow runs step by step, every call event, every
decision and every record change in a tamper-evident (hash-chained) audit log.

### Not in scope (by design)

* **No patient data.** The product holds provider and organization data only, so
  it does not process HIPAA protected health information. Provider identifiers
  (DEA, licence numbers, the group's tax ID) are encrypted at rest.
* **No clinical or coverage decisions.**
* **No application submission on the customer's behalf** in this version: the
  agent prepares and tracks, a person submits.

## 3. Scope check

The full commercial product (Section 2 plus SSO, billing, payer portal scraping,
CAQH API integration, document OCR, analytics) is about 4 months for 1–2
developers. That is larger than one delivery, so this repository builds the
**minimized but launchable version (v1.0)**:

| Area | v1.0 (this repo) | Later |
|---|---|---|
| Tenancy & auth | Organizations, users, roles (admin, specialist, viewer), JWT sessions, argon2 passwords, login throttling | SAML/OIDC SSO, SCIM |
| Providers & credentials | CRUD, expiry engine (90/60/30-day windows), encrypted identifiers | Document OCR, CAQH ProView API |
| Verification | NPPES API (live, with offline fixtures), OIG LEIE (CSV import), state board adapter interface with a stub | Live state board adapters per state |
| Enrollments | Payers, applications, status history, follow-up scheduling | Portal scraping, auto-submission |
| Agent workflows | LangGraph graphs with Postgres checkpoints, human-in-the-loop interrupts, step tracking | Visual workflow editor |
| Voice agent | Call engine, IVR navigation, hold detection, scripted and Claude dialogue, payer simulator, Twilio ConversationRelay (speech-to-text and text-to-speech by Twilio, replies by Claude) | Inbound calls, voicemail handling, multi-language |
| LLM | Claude (Anthropic API) with structured outputs, plus a deterministic offline mode so the product runs and tests without keys | Model evaluation dashboards |
| UI | Dashboard, providers, credentials, enrollments, calls with transcripts, workflow canvas and run history, review queue, audit log, settings | White-label theming |
| Operations | Docker images, Compose stack, CI, Azure Container Apps template, runbook | Stripe billing, SOC 2 evidence automation |

## 4. Architecture

```
            ┌──────────────────────────── React 19 SPA ─────────────────────────────┐
            │ dashboard · providers · enrollments · calls · workflows · reviews ·    │
            │ audit · settings                                                       │
            └──────────────────────────────────┬────────────────────────────────────┘
                                               │ REST (JWT)
┌──────────────────────────────────────────────▼─────────────────────────────────────┐
│ FastAPI (api)                                                                       │
│  auth · tenancy · providers · credentials · verifications · payers · enrollments    │
│  workflows · reviews · calls · audit · voice webhooks (Twilio) · relay WebSocket    │
│                                                                                     │
│  services ── expiry engine · verification adapters (NPPES, OIG, state boards)       │
│  agents  ─── LangGraph: credential_monitor, enrollment_followup (interrupts)         │
│  voice   ─── CallEngine ─ CallAgent policy ─ HoldDetector ─ IVR navigator           │
│               channels: simulated payer line | Twilio ConversationRelay           │
│  llm     ─── Claude (Anthropic SDK) | rules (offline, deterministic)              │
└───────────────┬───────────────────────────────────────────────┬────────────────────┘
                │ SQLAlchemy 2 (psycopg 3)                      │ LangGraph checkpoints
        ┌───────▼────────┐                               ┌──────▼──────┐
        │ PostgreSQL 16+ │◄──────────────────────────────│  same DB    │
        └────────────────┘                               └─────────────┘
┌──────────────────────┐
│ scheduler (in-app)   │ daily credential monitor, hourly follow-up sweep per tenant;
└──────────────────────┘ a Postgres advisory lock lets one replica run each job
```

### Technology (latest stable at build time)

* **Backend:** Python 3.14, FastAPI, Pydantic 2, SQLAlchemy 2.1 (async, psycopg 3),
  Alembic, LangGraph 1.x with `langgraph-checkpoint-postgres`, the Anthropic SDK
  (Claude), Twilio SDK, structlog, APScheduler, uv for packaging, Ruff, mypy, pytest.
* **Frontend:** React 19, Vite 8, TypeScript 6, Tailwind CSS 4, TanStack Query,
  React Router 8, React Flow (`@xyflow/react` 13), Vitest, Testing Library.
  TypeScript stays on 6.0 until typescript-eslint supports the 7.x compiler.
* **E2E:** Playwright.
* **Ops:** Docker multi-stage images, Docker Compose, GitHub Actions, Azure
  Container Apps (Bicep). Any container host works; the app is stateless.

### Data model

```
tenants ─┬─ users
         ├─ providers ─┬─ credentials
         │             ├─ verifications
         │             └─ enrollments ─┬─ enrollment_events
         │                              └─ calls ── call_events
         ├─ payers
         ├─ workflow_runs ── workflow_steps
         ├─ review_tasks
         └─ audit_log (hash chain per tenant)
```

Every tenant-owned table carries `tenant_id`; every query goes through a
tenant-scoped dependency, and tests prove one tenant cannot read another's rows.

### Agent workflows

**credential_monitor**

`load → verify_sources → evaluate → approval_gate ⟂ → apply → complete`

* `evaluate` classifies findings: `critical` (OIG exclusion, expired licence or
  DEA, NPI deactivated or name mismatch), `warning` (expires ≤ 30 days),
  `notice` (≤ 90 days).
* `approval_gate` creates one review task per critical finding and calls
  LangGraph `interrupt()`. The run shows **Awaiting approval** until every task is
  decided; approving marks the provider `flagged`, rejecting records a dismissal
  with the reviewer's reason.

**enrollment_followup**

`select_due → place_calls (⟂ while live calls run) → extract → review_gate ⟂ → update_records → complete`

* `place_calls` uses the tenant's voice channel. Simulated calls finish inline;
  Twilio calls finish asynchronously and resume the run from the status webhook.
* `extract` returns `{status, reference_number, effective_date, missing_items,
  rep_name, confidence}`.
* Results are applied automatically only when confidence ≥ the tenant threshold
  (default 0.8) **and** the status is not adverse (`denied`, `pending_info`,
  `not_found`). Everything else waits for a reviewer.

### Voice agent

The call is a state machine shared by every channel:

`dialing → ivr → on_hold → with_rep → wrap_up → completed | failed | no_answer`

* **Disclosure first.** The first sentence to a human always says it is an
  automated assistant calling for the organization and that the call is recorded
  (all-party-consent states such as California).
* **IVR navigation.** Menu prompts are matched against the payer's IVR profile
  (keywords → digits) and generic intents ("provider services", "credentialing",
  "enrollment status"). When the menu asks for an identifier, the agent keys or
  speaks it. Keypad tones go out through Twilio's `sendDigits` message.
* **Hold handling.** A `HoldDetector` classifies incoming speech as recorded
  (repeated phrases, hold vocabulary, music) or a live person (greeting + name,
  questions). While on hold, nothing is sent to Claude, so a 40-minute hold
  costs no model time.
* **Dialogue.** `rules` mode is a deterministic slot-filling script; Claude mode
  phrases replies as structured output (`say` / `wait` / `end`) under the same
  guard rails: disclosure is forced into the first sentence, any digits that are
  not an identifier on file are refused, personal data is never shared.
* **Payer simulator.** A realistic payer phone system (menus, identifier
  prompts, hold messages, representatives with different outcomes) used for
  demos, the offline mode and the test suite.

## 5. Security & compliance

* Argon2id password hashing, JWT (HS256) with tenant and role claims, login throttling.
* Role checks on every write; viewers are read-only.
* Fernet (AES-128-CBC + HMAC) encryption for credential numbers and tax IDs.
* Hash-chained audit log; review decisions require a reason when rejecting.
* Twilio webhook signature validation.
* No PHI by design; transcripts are retained per tenant setting (default 365 days).
* Security headers (CSP for the web app, HSTS in production), CORS allow-list, request IDs,
  structured logs without secrets; API docs are off in production.
* The app refuses to start in production with a weak secret key, no encryption key,
  or Twilio signature checks turned off.

## 6. Delivery plan

Each step is its own branch, merged into `main` when its tests pass.

| Step | Branch | Content |
|---|---|---|
| 1 | `step-01-design` | This design, repository layout, licence |
| 2 | `step-02-backend-foundation` | FastAPI app, settings, database, migrations, tenancy, auth, users, audit log |
| 3 | `step-03-credentials` | Providers, credentials, encryption, expiry engine |
| 4 | `step-04-verification` | NPPES, OIG LEIE and state board adapters, verification API |
| 5 | `step-05-enrollments` | Payers, enrollments, status history, follow-up scheduling |
| 6 | `step-06-voice-agent` | Claude layer, call engine, IVR, hold detection, dialogue, extraction, payer simulator |
| 7 | `step-07-agent-workflows` | LangGraph workflows, interrupts, review queue, scheduler |
| 8 | `step-08-telephony` | Twilio calls over ConversationRelay, webhooks, signature checks |
| 9 | `step-09-frontend` | React app: auth, dashboard, providers, enrollments, calls and transcripts, workflow canvas and run history, review queue, audit log, settings; demo seed |
| 10 | `step-10-e2e-docker-ci` | Playwright suite, Docker images, Compose, CI |
| 11 | `step-11-launch` | Azure deployment template, hardening, runbook, v1.0.0 |

The two frontend steps planned at first were built as one, so that every merged
step builds and passes its checks on its own.

## 7. Definition of done for launch

* Backend and frontend unit tests, integration tests against PostgreSQL and the
  Playwright suite pass in CI.
* `docker compose up` starts a working stack with demo data and the payer simulator.
* A deployment template and runbook exist for a real environment; going live with
  real calls needs only Twilio and Anthropic API credentials.

## 8. Launch status

v1.0.0 meets the definition of done: CI runs the backend suite against
PostgreSQL, the frontend unit tests, the Playwright suite and a smoke test of
the container image. Deployment and operations are in [RUNBOOK.md](RUNBOOK.md).
