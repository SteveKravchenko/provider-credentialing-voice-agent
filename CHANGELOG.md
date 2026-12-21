# Changelog

## [1.0.0] - 2026-12-21

First release.

### Credentialing
- Organizations, users and roles (admin, specialist, viewer); argon2 passwords and login throttling
- Providers and credentials with 90/60/30-day expiry tracking; licence, DEA and tax ID numbers encrypted at rest, with audited reveal
- Verification against the NPPES NPI registry, the OIG exclusion list (LEIE) and a state board adapter

### Payer enrollment and voice agent
- Payers, enrollment applications, status history and follow-up scheduling
- Voice agent: phone menu navigation, hold detection that spends no model time on hold, disclosure on every call, identifier guard rails
- Claude runs the dialogue and extracts results, with a rules fallback; a payer simulator for demos and offline use
- Live calls through Twilio ConversationRelay with signed tokens and status callback signature checks

### Agent workflows
- Credential monitoring and enrollment follow-up as LangGraph workflows with Postgres checkpoints, surviving restarts
- Review queue: adverse or low-confidence results wait for a person; rejections require a reason
- Scheduled jobs, safe to run on every replica

### Web app
- Dashboard, providers, enrollments, calls with transcripts, workflow canvas and run history, review queue, audit log, settings

### Operations
- Single container image, Docker Compose with demo data, GitHub Actions CI with end-to-end tests
- Azure Container Apps template, runbook, hash-chained audit log, security headers and production configuration guards
