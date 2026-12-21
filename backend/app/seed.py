"""Demo data: ``python -m app.cli seed-demo``.

Everything is created through the application's own API (in-process), so it is
validated and audited exactly like real use. Phone calls use the simulated payer
line and primary-source checks use the bundled fixtures, whatever the settings.
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from typing import Any

import httpx

DEMO_EMAIL = "demo@lakesidemed.com"
DEMO_PASSWORD = "CredVoice-demo-2026"
TODAY = date.today()


def _day(offset: int) -> str:
    return str(TODAY + timedelta(days=offset))


PROVIDERS: list[dict[str, Any]] = [
    {
        "p": ("Maria", "Lopez", "MD", "1003000001", "Family Medicine", "TX", "active"),
        "creds": [
            ("state_license", "Texas Medical Board", "Q48213", "TX", 210),
            ("dea", "Drug Enforcement Administration", "BL1234563", None, 24),
            ("board_certification", "American Board of Family Medicine", "ABFM-55120", None, 700),
            ("malpractice_insurance", "Lone Star Mutual", "LSM-889102", None, 120),
        ],
    },
    {
        "p": ("James", "Carter-Smith", "DO", "1104000009", "Internal Medicine", "CA", "active"),
        "creds": [
            ("state_license", "Osteopathic Medical Board of California", "20A9931", "CA", -9),
            ("dea", "Drug Enforcement Administration", "BC7654321", None, 300),
            ("caqh_attestation", "CAQH ProView", None, None, 61),
        ],
    },
    {
        "p": ("Priya", "Natarajan", "MD", "1205000007", "Cardiology", "NY", "active"),
        "creds": [
            ("state_license", "NYS Education Department", "301442", "NY", 55),
            ("board_certification", "American Board of Internal Medicine", "ABIM-77410", None, 410),
            ("caqh_attestation", "CAQH ProView", None, None, 12),
        ],
    },
    {
        "p": ("Robert", "Hughes", "MD", "1306000005", "Orthopaedic Surgery", "FL", "active"),
        "creds": [
            ("state_license", "Florida Board of Medicine", "ME118842", "FL", 500),
            ("malpractice_insurance", "Gulf Coast Physicians Insurance", "GCP-20021", None, 200),
        ],
    },
    {
        "p": ("Aisha", "Bello", "NP", "1407000003", "Psychiatric Mental Health", "IL", "active"),
        "creds": [
            ("state_license", "Illinois IDFPR", "209.018844", "IL", 80),
            ("cds", "Illinois Controlled Substance", "309.077120", "IL", 80),
        ],
    },
    {
        "p": ("Emily", "Novak", "LCSW", "1609000009", "Clinical Social Work", "CO", "active"),
        "creds": [
            ("state_license", "Colorado DORA", "CSW.09922", "CO", 150),
            ("malpractice_insurance", "Front Range Mutual", "FRM-44120", None, 40),
        ],
    },
    {
        "p": ("Samuel", "Okafor", "MD", "1700100005", "Pediatrics", "GA", "onboarding"),
        "creds": [("state_license", "Georgia Composite Medical Board", "081234", "GA", 365)],
    },
]

PAYERS: list[dict[str, Any]] = [
    {
        "name": "Lone Star Health Plan",
        "payer_type": "commercial",
        "phone": "+1 800 555 0101",
        "typical_turnaround_days": 90,
    },
    {
        "name": "Blue Meridian PPO",
        "payer_type": "commercial",
        "phone": "+1 800 555 0142",
        "typical_turnaround_days": 120,
    },
    {
        "name": "Evergreen Community Medicaid",
        "payer_type": "medicaid",
        "phone": "+1 800 555 0177",
        "typical_turnaround_days": 60,
    },
    {
        "name": "Medicare Part B",
        "payer_type": "medicare",
        "phone": "+1 800 555 0190",
        "typical_turnaround_days": 45,
    },
]

# (provider index, payer index, status, reference, days since submitted, due now)
# References are chosen so the simulated payer gives a mix of answers.
ENROLLMENTS = [
    (0, 0, "submitted", "APP-1001", 74, True),  # approved
    (1, 0, "submitted", "APP-1019", 95, True),  # denied, goes to review
    (2, 1, "in_review", "APP-1002", 41, True),  # still in review
    (4, 2, "submitted", "APP-1000", 52, True),  # payer asks for documents
    (5, 3, "submitted", "APP-1003", 33, True),  # application not on file
    (0, 1, "approved", "APP-0870", 160, False),
    (3, 2, "in_review", "APP-0912", 20, False),
    (6, 0, "not_submitted", None, 0, False),
]


async def seed(client: httpx.AsyncClient) -> str:
    response = await client.post(
        "/api/auth/signup",
        json={
            "organization_name": "Lakeside Medical Group",
            "full_name": "Dana Whitaker",
            "email": DEMO_EMAIL,
            "password": DEMO_PASSWORD,
        },
    )
    if response.status_code == 409:
        return "The demo organization already exists; nothing to do."
    response.raise_for_status()
    h = {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def call(method: str, path: str, body: Any = None) -> Any:
        r = await client.request(method, path, headers=h, json=body)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} failed: {r.status_code} {r.text}")
        return r.json() if r.content else None

    await call(
        "PATCH",
        "/api/organization",
        {"tax_id": "74-1234567", "callback_phone": "+1 512 555 0188"},
    )
    await call(
        "POST",
        "/api/users",
        {
            "email": "sam.reyes@lakesidemed.com",
            "full_name": "Sam Reyes",
            "role": "specialist",
            "password": "Specialist-2026-pw",
        },
    )
    providers = []
    for item in PROVIDERS:
        first, last, degree, npi, specialty, state, status = item["p"]
        provider = await call(
            "POST",
            "/api/providers",
            {
                "first_name": first,
                "last_name": last,
                "degree": degree,
                "npi": npi,
                "specialty": specialty,
                "primary_state": state,
                "status": status,
            },
        )
        providers.append(provider)
        for kind, issuer, number, cred_state, days in item["creds"]:
            await call(
                "POST",
                f"/api/providers/{provider['id']}/credentials",
                {
                    "kind": kind,
                    "issuer": issuer,
                    "number": number,
                    "state": cred_state,
                    "issued_on": _day(days - 730),
                    "expires_on": _day(days),
                },
            )
    payers = [await call("POST", "/api/payers", body) for body in PAYERS]
    for p_i, y_i, status, ref, age, due in ENROLLMENTS:
        enrollment = await call(
            "POST",
            "/api/enrollments",
            {
                "provider_id": providers[p_i]["id"],
                "payer_id": payers[y_i]["id"],
                "status": status,
                "application_ref": ref,
                "submitted_on": _day(-age) if status != "not_submitted" else None,
            },
        )
        if due:
            await call(
                "PATCH", f"/api/enrollments/{enrollment['id']}", {"next_follow_up_on": _day(0)}
            )

    await call("POST", "/api/workflows/credential_monitor/runs")
    await call("POST", "/api/workflows/enrollment_followup/runs")
    return f"Seeded Lakeside Medical Group. Sign in as {DEMO_EMAIL} with password {DEMO_PASSWORD}"


async def run() -> str:
    os.environ["CREDVOICE_VERIFICATION_MODE"] = "fixtures"
    os.environ["CREDVOICE_VOICE_CHANNEL"] = "simulated"
    from app.core.config import get_settings

    get_settings.cache_clear()
    from app.agents.runner import runner
    from app.core.db import dispose_engine
    from app.main import create_app

    app = create_app()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://seed") as client:
            return await seed(client)
    finally:
        await runner.close()
        await dispose_engine()
