# CredVoice operations runbook

How to deploy, configure, watch and recover a CredVoice installation. The
reference deployment is Azure Container Apps (`infra/main.bicep`); any platform
that runs one container next to PostgreSQL 16+ works the same way.

## 1. What runs

| Piece | Where | Notes |
|---|---|---|
| `credvoice` container | Azure Container Apps, 1–3 replicas | API, web app, scheduled jobs and the Twilio WebSocket in one process |
| PostgreSQL 17 | Azure Database for PostgreSQL Flexible Server | App data, audit log, LangGraph checkpoints; 35-day point-in-time restore |
| Logs | Log Analytics workspace (90 days) | JSON logs with a `request_id` on every line |
| Claude | Anthropic API | Call dialogue and result extraction; optional (`rules` mode works offline) |
| Twilio | Programmable Voice + ConversationRelay | Outbound payer calls; optional (`simulated` mode uses the payer simulator) |

Every replica runs the scheduler. Each job takes a Postgres advisory lock
first, so only one replica does the work. Migrations run on start under a
lock too, so replicas that start together wait for each other.

Scheduled jobs (UTC):

| Job | When | What |
|---|---|---|
| Credential monitoring | Daily at `CREDVOICE_MONITOR_CRON_HOUR` (06:00) | Expiry check and re-verification for every organization |
| Enrollment follow-up | Every `CREDVOICE_FOLLOWUP_INTERVAL_MINUTES` (60) | Calls payers about applications that are due |
| OIG exclusion list | Mondays 05:00, and on first start of a live install | Downloads and imports the LEIE CSV |
| Transcript retention | Daily 03:30 | Deletes call transcripts older than each organization's retention setting |

## 2. Data and compliance

CredVoice stores provider and organization data only. It does not take patient
data (PHI). Licence, DEA and tax ID numbers are encrypted with
`CREDVOICE_ENCRYPTION_KEY` and shown masked; every reveal is audited. The audit
log is hash-chained; `GET /api/audit/verify` checks the chain.

Call audio is not stored. Transcripts are kept for the organization's
retention period (365 days by default, set in Settings).

Before going live, sign Twilio's and Anthropic's commercial terms for the
account you use, and record which representative names and phone numbers the
agent may share in your customer agreement.

## 3. First deployment (Azure)

Prerequisites: an Azure subscription, the Azure CLI (`az`) with Bicep, and an
image published by the release workflow (tag `v*` pushes
`ghcr.io/<owner>/provider-credentialing-voice-agent:<version>`). For a private
package, create a GitHub token with `read:packages`.

1. Generate secrets and keep them in your password manager or Key Vault:

   ```bash
   export CREDVOICE_SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))")
   export CREDVOICE_ENCRYPTION_KEY=$(python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
   export CREDVOICE_POSTGRES_PASSWORD=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")
   ```

   **Back up `CREDVOICE_ENCRYPTION_KEY`.** Without it, encrypted identifiers
   cannot be read, and v1.0 has no key-rotation command.

2. Set the remaining values:

   ```bash
   export CREDVOICE_IMAGE=ghcr.io/<owner>/provider-credentialing-voice-agent:1.0.0
   export CREDVOICE_REGISTRY_USERNAME=<github user>      # only for a private image
   export CREDVOICE_REGISTRY_PASSWORD=<token>            # only for a private image
   export ANTHROPIC_API_KEY=<key>                        # or CREDVOICE_LLM_PROVIDER=rules
   export CREDVOICE_VOICE_CHANNEL=simulated              # switch to twilio in step 5
   ```

3. Deploy:

   ```bash
   az group create -n credvoice-prod -l eastus2
   az deployment group create -g credvoice-prod -f infra/main.bicep -p infra/main.bicepparam
   ```

   The outputs give the public URL and the Twilio status callback base.

4. Check it:

   ```bash
   curl -fsS https://<url>/healthz
   curl -fsS https://<url>/readyz     # {"status":"ready","llm":"anthropic","voice":"simulated"}
   ```

   Open the URL, create the first organization (the person who signs up is its
   admin) and invite the team from Settings. To stop open sign-ups after
   onboarding, set `CREDVOICE_ALLOW_SIGNUP=false`:

   ```bash
   az containerapp update -g credvoice-prod -n credvoice-app --set-env-vars CREDVOICE_ALLOW_SIGNUP=false
   ```

5. Turn on real calls (section 5), then re-run the deployment with
   `CREDVOICE_VOICE_CHANNEL=twilio` and the Twilio values set.

A custom domain: add it to the container app (`az containerapp hostname add`
and `bind`), then set `CREDVOICE_PUBLIC_BASE_URL=https://<domain>` and deploy
again so call callbacks and CORS use it.

For a private network, deploy the Container Apps environment into a VNet,
give PostgreSQL private access in a delegated subnet, and remove the
`AllowAzureServices` firewall rule.

## 4. Configuration

All settings are environment variables prefixed `CREDVOICE_`; see
`backend/.env.example` for the full list. In production the app refuses to
start without a strong `SECRET_KEY` and an `ENCRYPTION_KEY`. With the Twilio
channel it also refuses a non-https `PUBLIC_BASE_URL` or signature checks that
are turned off.

| Setting | Default | Notes |
|---|---|---|
| `LLM_PROVIDER` | `rules` | `anthropic` uses Claude. Put the key in `CREDVOICE_ANTHROPIC_API_KEY`; if that is empty the SDK reads `ANTHROPIC_API_KEY` |
| `CLAUDE_MODEL`, `CLAUDE_DIALOGUE_MODEL` | `claude-opus-5-5` | Requests opt into server-side fallbacks, so a refused request is retried on a fallback model |
| `CLAUDE_DIALOGUE_EFFORT` | `low` | Phone replies must be fast; raise only if call quality needs it |
| `VOICE_CHANNEL` | `simulated` | `twilio` places real calls |
| `VERIFICATION_MODE` | `live` | `fixtures` uses bundled registry data (demos) |
| `MAX_CALL_MINUTES` | 90 | Hard limit per call, hold time included |
| `ALLOW_SIGNUP` | `true` | New organizations can sign up |

Per-organization settings (Settings page): auto-apply confidence (0.8), days
between status calls (14), transcript retention (365 days), caller name.

## 5. Twilio voice setup

1. Buy a voice-capable number in the Twilio console (local US number).
2. Enable ConversationRelay for the account (Voice → Settings: accept the
   predictive and generative AI features addendum).
3. Set `CREDVOICE_TWILIO_ACCOUNT_SID`, `CREDVOICE_TWILIO_AUTH_TOKEN` and
   `CREDVOICE_TWILIO_FROM_NUMBER` (E.164, e.g. `+15125550100`) and deploy with
   `CREDVOICE_VOICE_CHANNEL=twilio`.

No webhook needs configuring on the number: each call carries its own TwiML and
status callback. Calls connect Twilio to
`wss://<public url>/api/voice/relay/<call id>` with a signed 30-minute token.
Status callbacks are checked against Twilio's signature.

Test with one enrollment whose payer phone number is your own phone: open the
application and choose **Call payer now**. Answer and speak as the payer; the
transcript appears on the call page.

## 6. Releases and rollback

1. Update `CHANGELOG.md`, merge to `main`, and push a tag `vX.Y.Z`. The release
   workflow builds and publishes the image and creates the GitHub release.
2. Roll out:

   ```bash
   az containerapp update -g credvoice-prod -n credvoice-app \
     --image ghcr.io/<owner>/provider-credentialing-voice-agent:X.Y.Z
   ```

3. Watch `/readyz` and the logs for 10 minutes.

Rollback: update the app to the previous image tag. Migrations only add
columns and tables within a minor version, so the previous image runs against
the newer schema. If a release notes a breaking migration, restore the
database (section 7) before rolling back.

Workflow runs survive restarts: they are checkpointed in Postgres, and runs
that were running or waiting for calls resume when the app starts.

## 7. Backups and restore

Azure keeps point-in-time backups for 35 days. To restore, create a new server
from a point in time, then point the app at it:

```bash
az postgres flexible-server restore -g credvoice-prod \
  --name credvoice-pg-restored --source-server <server name> \
  --restore-time "2026-12-20T08:00:00Z"
az containerapp secret set -g credvoice-prod -n credvoice-app \
  --secrets database-url="postgresql+psycopg://credvoice:<url-encoded password>@<new host>:5432/credvoice?sslmode=require"
az containerapp revision restart -g credvoice-prod -n credvoice-app --revision <active revision>
```

After a restore, check the audit chain with `GET /api/audit/verify` as an
admin of each organization.

## 8. Monitoring

Useful Log Analytics queries (table `ContainerAppConsoleLogs_CL`):

```kusto
// Errors in the last hour
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(1h) and Log_s has '"level": "error"'
| project TimeGenerated, Log_s

// Failed workflow runs, resumes, scheduled jobs and call connections
ContainerAppConsoleLogs_CL
| where Log_s has_any ("workflow.failed", "workflow.resume_failed", "scheduler.run_failed", "relay.setup_failed")
```

Alert on:

* `/readyz` failing for 5 minutes (Container Apps health probe alerts).
* Any `workflow.failed` or `scheduler.run_failed` log line.
* Review queue backlog: the dashboard shows open reviews; more than 20 open for
  over a day means specialists are not keeping up.
* Twilio spend and error rate (Twilio console alerts).
* Anthropic usage limits (Claude Console).

## 9. Incident playbooks

**Calls fail to connect.** Check the call page's failure reason and the
Twilio call log. Common causes: wrong caller ID or a suspended number, the
public URL not reachable over https, or ConversationRelay not enabled.
Enrollments stay due, so the next sweep retries. To stop calling while you
investigate, set `CREDVOICE_VOICE_CHANNEL=simulated`.

**Claude is unavailable or rate-limited.** Calls fall back to the scripted
dialogue for the turn that failed and keep going. If extraction fails, the
rules read the transcript instead with confidence capped at 0.7, below the
default auto-apply threshold, so the result goes to the review queue. For a long outage set
`CREDVOICE_LLM_PROVIDER=rules`: calls use the scripted agent and results are
extracted by rules.

**A workflow run is stuck.** Runs waiting for review stay paused until someone
decides; that is expected. A run waiting for calls resumes when the last call
finishes. If a call never reported back, Twilio's status callback was lost:
restarting the app recovers waiting runs, and the follow-up sweep calls again.

**Database unavailable.** `/readyz` returns 503 and Container Apps stops
sending traffic. Check the server's status in the portal and storage
autogrowth. Nothing is lost: scheduled jobs that missed their slot run at the
next one.

**Suspected data exposure.** Rotate `CREDVOICE_SECRET_KEY` (this signs out
every user and invalidates call tokens), review `GET /api/audit` for
`credential.revealed` events, and follow your customer agreement's notification terms.

## 10. Go-live checklist

- [ ] Image tag pinned (not `latest`) and CI green for that commit
- [ ] `SECRET_KEY`, `ENCRYPTION_KEY` and the database password stored in two places
- [ ] Custom domain with https, `PUBLIC_BASE_URL` set to it
- [ ] `ALLOW_SIGNUP` decided (self-serve or invite-only)
- [ ] Claude key set and a test call extracted correctly
- [ ] Twilio number tested with a real call to your own phone
- [ ] `VERIFICATION_MODE=live` and the exclusion list loaded (Settings → Data sources)
- [ ] Alerts from section 8 configured
- [ ] A restore rehearsed once on a copy of the database
