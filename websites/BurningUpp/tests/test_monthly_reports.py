"""Independent QA & Acceptance Verification: Monthly Team Report Endpoint (GET /api/teams/{team_id}/reports/monthly).

Covers AC24 and related isolation, authorization, calculation, and anonymity threshold rules:
- Default month selection using Asia/Bangkok local time
- Valid month parameter format (YYYY-MM) returning full report schema
- Invalid month parameter format returning HTTP 422
- Strict role-based authorization: 401 unauthenticated, 403 member, 200 manager/owner
- Cross-tenant and team isolation returning HTTP 404
- Checkin summary calculations (total, average mood, participation rate, mood distribution)
- Burnout summary anonymity threshold (< 3 insufficient_data, >= 3 available)
- Followup summary calculations (total, open, done)
- Actionable highlights recommendations
"""
import os
import sqlite3
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

# Ensure isolated temporary APP_DATA_DIR prior to importing backend.main
if "APP_DATA_DIR" not in os.environ:
    _temp_dir = tempfile.TemporaryDirectory()
    os.environ["APP_DATA_DIR"] = _temp_dir.name

from backend.main import create_app

BANGKOK = timezone(timedelta(hours=7))


@pytest.fixture
def test_env(tmp_path):
    """Factory fixture providing an isolated application instance and client."""
    db_dir = tmp_path / "data"
    db_dir.mkdir(parents=True, exist_ok=True)
    app = create_app(data_dir=str(db_dir))
    return app, db_dir


def make_client(app):
    return TestClient(app, follow_redirects=True)


def register_org(client, org_name="Acme Corp", owner_name="Owner Alice", email="owner@acme.com", password="password123"):
    res = client.post(
        "/api/auth/register-organization",
        json={
            "organization_name": org_name,
            "display_name": owner_name,
            "email": email,
            "password": password,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def create_team(owner_client, team_name="Alpha Team"):
    res = owner_client.post("/api/teams", json={"name": team_name})
    assert res.status_code == 201, res.text
    return res.json()


def register_member(client, join_code, display_name="Member Bob", email="bob@acme.com", password="password123"):
    res = client.post(
        "/api/auth/register-member",
        json={
            "join_code": join_code,
            "display_name": display_name,
            "email": email,
            "password": password,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def promote_member(owner_client, team_id, user_id, role="manager"):
    res = owner_client.patch(
        f"/api/teams/{team_id}/members/{user_id}",
        json={"role": role},
    )
    assert res.status_code == 200, res.text
    return res.json()


# ---------------------------------------------------------------------------
# 1. Month Parameter: Default Bangkok Month & Parameter Validation
# ---------------------------------------------------------------------------

def test_monthly_report_default_month_bangkok_time(test_env):
    """When month is omitted, defaults to the current YYYY-MM according to Asia/Bangkok time."""
    app, _ = test_env
    # Fixed aware clock: 2026-10-31 18:30:00 UTC -> 2026-11-01 01:30:00 Asia/Bangkok (+7h)
    app.state.clock = lambda: datetime(2026, 10, 31, 18, 30, 0, tzinfo=timezone.utc)

    client = make_client(app)
    register_org(client)
    team = create_team(client, "Bangkok Time Team")

    res = client.get(f"/api/teams/{team['id']}/reports/monthly")
    assert res.status_code == 200
    data = res.json()
    assert data["month"] == "2026-11"
    assert data["team_id"] == team["id"]
    assert data["team_name"] == "Bangkok Time Team"


def test_monthly_report_valid_month_query(test_env):
    """Specifying a valid month query parameter (YYYY-MM) returns 200 and exact data structure."""
    app, _ = test_env
    client = make_client(app)
    register_org(client)
    team = create_team(client, "Dev Team")

    res = client.get(f"/api/teams/{team['id']}/reports/monthly?month=2026-11")
    assert res.status_code == 200
    data = res.json()
    assert data["month"] == "2026-11"
    assert data["team_id"] == team["id"]
    assert "member_count" in data
    assert "checkin_summary" in data
    assert "burnout_summary" in data
    assert "followup_summary" in data
    assert "highlights" in data


@pytest.mark.parametrize("invalid_month", [
    "2026-13",
    "2026-00",
    "invalid",
    "2026-1",
    "2026/11",
    "11-2026",
    "2026-11-01",
    "",
])
def test_monthly_report_invalid_month_format_returns_422(test_env, invalid_month):
    """Invalid month formats must be rejected with 422 Unprocessable Entity."""
    app, _ = test_env
    client = make_client(app)
    register_org(client)
    team = create_team(client, "QA Team")

    res = client.get(f"/api/teams/{team['id']}/reports/monthly?month={invalid_month}")
    assert res.status_code == 422


# ---------------------------------------------------------------------------
# 2. Authorization & Role Verification
# ---------------------------------------------------------------------------

def test_monthly_report_access_roles(test_env):
    """Unauthenticated returns 401; Member returns 403; Manager and Owner return 200."""
    app, _ = test_env
    owner_client = make_client(app)
    register_org(owner_client, email="owner@corp.com")
    team = create_team(owner_client, "Core Team")

    # Member joins
    member_client = make_client(app)
    member_info = register_member(member_client, team["join_code"], email="member@corp.com")

    # 1. Unauthenticated request -> 401
    anon_client = make_client(app)
    res_anon = anon_client.get(f"/api/teams/{team['id']}/reports/monthly")
    assert res_anon.status_code == 401

    # 2. Standard Member request -> 403
    res_member = member_client.get(f"/api/teams/{team['id']}/reports/monthly")
    assert res_member.status_code == 403

    # 3. Owner request -> 200
    res_owner = owner_client.get(f"/api/teams/{team['id']}/reports/monthly")
    assert res_owner.status_code == 200

    # 4. Promote member to Manager -> Manager gets 200
    promote_member(owner_client, team["id"], member_info["user"]["id"], role="manager")
    res_manager = member_client.get(f"/api/teams/{team['id']}/reports/monthly")
    assert res_manager.status_code == 200


# ---------------------------------------------------------------------------
# 3. Tenant & Team Isolation
# ---------------------------------------------------------------------------

def test_monthly_report_cross_tenant_and_foreign_team_returns_404(test_env):
    """Accessing non-existent teams or teams from another tenant/organization must return 404."""
    app, _ = test_env
    # Organization A
    client_a = make_client(app)
    register_org(client_a, org_name="Org A", email="owner_a@orga.com")
    team_a = create_team(client_a, "Team A")

    # Organization B
    client_b = make_client(app)
    register_org(client_b, org_name="Org B", email="owner_b@orgb.com")

    # Org B owner attempts to view Org A's team report -> 404
    res_cross = client_b.get(f"/api/teams/{team_a['id']}/reports/monthly")
    assert res_cross.status_code == 404

    # Non-existent team ID -> 404
    res_notfound = client_a.get("/api/teams/999999/reports/monthly")
    assert res_notfound.status_code == 404

    # Signed 64-bit boundary / negative ID -> 404
    res_out_of_bounds = client_a.get(f"/api/teams/{(1 << 63)}/reports/monthly")
    assert res_out_of_bounds.status_code == 404


# ---------------------------------------------------------------------------
# 4. Check-in Summary Calculations
# ---------------------------------------------------------------------------

def test_monthly_report_checkin_summary_calculation(test_env):
    """checkin_summary calculates total_checkins, average_mood, participation_rate, and mood_distribution strictly for the requested month."""
    app, db_dir = test_env
    owner_client = make_client(app)
    owner = register_org(owner_client, email="owner@metrics.com")
    team = create_team(owner_client, "Metrics Team")

    # Add 2 members (total 3 members in roster: owner + 2 members)
    m1_client = make_client(app)
    m1 = register_member(m1_client, team["join_code"], email="m1@metrics.com")
    m2_client = make_client(app)
    m2 = register_member(m2_client, team["join_code"], email="m2@metrics.com")

    # Seed check-ins directly in SQLite
    db_path = db_dir / "burningupp.sqlite3"
    with sqlite3.connect(str(db_path)) as db:
        # Month 2026-11:
        # Owner check-ins: mood 3 and mood 4 (2 entries)
        db.execute(
            "INSERT INTO checkins(organization_id, user_id, date, mood, activity, private_note, updated_at) "
            "VALUES(?, ?, '2026-11-01', 3, '', '', '2026-11-01T00:00:00Z')",
            (owner["organization"]["id"], owner["user"]["id"]),
        )
        db.execute(
            "INSERT INTO checkins(organization_id, user_id, date, mood, activity, private_note, updated_at) "
            "VALUES(?, ?, '2026-11-02', 4, '', '', '2026-11-02T00:00:00Z')",
            (owner["organization"]["id"], owner["user"]["id"]),
        )
        # Member 1 check-in: mood 2 (1 entry)
        db.execute(
            "INSERT INTO checkins(organization_id, user_id, date, mood, activity, private_note, updated_at) "
            "VALUES(?, ?, '2026-11-05', 2, '', '', '2026-11-05T00:00:00Z')",
            (owner["organization"]["id"], m1["user"]["id"]),
        )
        # Member 2: no check-in in November.
        # Out-of-month check-in: 2026-10-31 (mood 0) - should NOT be included in November summary
        db.execute(
            "INSERT INTO checkins(organization_id, user_id, date, mood, activity, private_note, updated_at) "
            "VALUES(?, ?, '2026-10-31', 0, '', '', '2026-10-31T00:00:00Z')",
            (owner["organization"]["id"], owner["user"]["id"]),
        )
        db.commit()

    res = owner_client.get(f"/api/teams/{team['id']}/reports/monthly?month=2026-11")
    assert res.status_code == 200
    data = res.json()
    assert data["member_count"] == 3

    checkin = data["checkin_summary"]
    # Total check-ins in 2026-11 = 3 (moods 3, 4, 2)
    assert checkin["total_checkins"] == 3
    # Average mood = (3 + 4 + 2) / 3 = 3.0
    assert checkin["average_mood"] == 3.0
    # 2 distinct users out of 3 members checked in = 2 / 3 * 100 = 66.7%
    assert checkin["participation_rate"] == 66.7
    # Mood distribution: {"0": 0, "1": 0, "2": 1, "3": 1, "4": 1}
    assert checkin["mood_distribution"] == {"0": 0, "1": 0, "2": 1, "3": 1, "4": 1}

    # Querying an empty month returns clean zero/null summaries
    res_empty = owner_client.get(f"/api/teams/{team['id']}/reports/monthly?month=2026-12")
    assert res_empty.status_code == 200
    empty_checkin = res_empty.json()["checkin_summary"]
    assert empty_checkin["total_checkins"] == 0
    assert empty_checkin["average_mood"] is None
    assert empty_checkin["participation_rate"] == 0.0
    assert empty_checkin["mood_distribution"] == {"0": 0, "1": 0, "2": 0, "3": 0, "4": 0}


# ---------------------------------------------------------------------------
# 5. Burnout Summary & Strict Anonymity Threshold
# ---------------------------------------------------------------------------

def test_burnout_summary_anonymity_threshold_less_than_3(test_env):
    """When fewer than 3 team members completed assessments in that month: status='insufficient_data' and NO risk distribution leaked."""
    app, db_dir = test_env
    owner_client = make_client(app)
    owner = register_org(owner_client, email="owner@privacy.com")
    team = create_team(owner_client, "Privacy Team")

    # 1. Zero members assessed
    res0 = owner_client.get(f"/api/teams/{team['id']}/reports/monthly?month=2026-11")
    assert res0.status_code == 200
    burnout0 = res0.json()["burnout_summary"]
    assert burnout0["status"] == "insufficient_data"
    assert burnout0["total_assessed"] == 0
    assert "message" in burnout0
    assert "risk_distribution" not in burnout0
    assert "subscale_averages" not in burnout0
    assert "team_risk_level" not in burnout0

    # 2. Exactly 2 members assessed (< 3)
    m1_client = make_client(app)
    m1 = register_member(m1_client, team["join_code"], email="m1@privacy.com")

    db_path = db_dir / "burningupp.sqlite3"
    with sqlite3.connect(str(db_path)) as db:
        # Owner assessment
        db.execute(
            "INSERT INTO assessments(user_id, organization_id, team_id, score, exhaustion_score, "
            "cynicism_score, inefficacy_score, risk_level, answers_json, created_at) "
            "VALUES(?, ?, ?, 1.2, 1.0, 1.5, 1.1, 'low', '[]', '2026-11-05T10:00:00Z')",
            (owner["user"]["id"], owner["organization"]["id"], team["id"]),
        )
        # Member 1 assessment
        db.execute(
            "INSERT INTO assessments(user_id, organization_id, team_id, score, exhaustion_score, "
            "cynicism_score, inefficacy_score, risk_level, answers_json, created_at) "
            "VALUES(?, ?, ?, 2.5, 2.5, 2.5, 2.5, 'moderate', '[]', '2026-11-06T10:00:00Z')",
            (m1["user"]["id"], owner["organization"]["id"], team["id"]),
        )
        db.commit()

    res2 = owner_client.get(f"/api/teams/{team['id']}/reports/monthly?month=2026-11")
    assert res2.status_code == 200
    burnout2 = res2.json()["burnout_summary"]
    assert burnout2["status"] == "insufficient_data"
    assert burnout2["total_assessed"] == 2
    assert "risk_distribution" not in burnout2
    assert "subscale_averages" not in burnout2
    assert "team_risk_level" not in burnout2


def test_burnout_summary_anonymity_threshold_met_at_least_3(test_env):
    """When >= 3 team members completed assessments in that month: status='available', scores, subscales, and risk distribution are returned."""
    app, db_dir = test_env
    owner_client = make_client(app)
    owner = register_org(owner_client, email="owner@threshold.com")
    team = create_team(owner_client, "Threshold Team")

    m1_client = make_client(app)
    m1 = register_member(m1_client, team["join_code"], email="m1@threshold.com")
    m2_client = make_client(app)
    m2 = register_member(m2_client, team["join_code"], email="m2@threshold.com")

    db_path = db_dir / "burningupp.sqlite3"
    with sqlite3.connect(str(db_path)) as db:
        # User 1: low risk (score 1.0)
        db.execute(
            "INSERT INTO assessments(user_id, organization_id, team_id, score, exhaustion_score, "
            "cynicism_score, inefficacy_score, risk_level, answers_json, created_at) "
            "VALUES(?, ?, ?, 1.0, 1.0, 1.0, 1.0, 'low', '[]', '2026-11-01T10:00:00Z')",
            (owner["user"]["id"], owner["organization"]["id"], team["id"]),
        )
        # User 2: moderate risk (score 2.0)
        db.execute(
            "INSERT INTO assessments(user_id, organization_id, team_id, score, exhaustion_score, "
            "cynicism_score, inefficacy_score, risk_level, answers_json, created_at) "
            "VALUES(?, ?, ?, 2.0, 2.0, 2.0, 2.0, 'moderate', '[]', '2026-11-02T10:00:00Z')",
            (m1["user"]["id"], owner["organization"]["id"], team["id"]),
        )
        # User 3: high risk (score 3.0)
        db.execute(
            "INSERT INTO assessments(user_id, organization_id, team_id, score, exhaustion_score, "
            "cynicism_score, inefficacy_score, risk_level, answers_json, created_at) "
            "VALUES(?, ?, ?, 3.0, 3.0, 3.0, 3.0, 'high', '[]', '2026-11-03T10:00:00Z')",
            (m2["user"]["id"], owner["organization"]["id"], team["id"]),
        )
        # User 3 takes a second assessment later in the month -> only the latest should be used
        db.execute(
            "INSERT INTO assessments(user_id, organization_id, team_id, score, exhaustion_score, "
            "cynicism_score, inefficacy_score, risk_level, answers_json, created_at) "
            "VALUES(?, ?, ?, 3.2, 3.0, 3.4, 3.2, 'high', '[]', '2026-11-10T10:00:00Z')",
            (m2["user"]["id"], owner["organization"]["id"], team["id"]),
        )
        db.commit()

    res = owner_client.get(f"/api/teams/{team['id']}/reports/monthly?month=2026-11")
    assert res.status_code == 200
    burnout = res.json()["burnout_summary"]

    assert burnout["status"] == "available"
    assert burnout["total_assessed"] == 3
    # 3 assessed out of 3 members = 100.0%
    assert burnout["participation_rate"] == 100.0
    # Average score = (1.0 + 2.0 + 3.2) / 3 = 2.07 (moderate)
    assert burnout["average_score"] == 2.07
    assert burnout["team_risk_level"] == "moderate"
    assert burnout["risk_distribution"] == {"low": 1, "moderate": 1, "high": 1}
    assert "exhaustion" in burnout["subscale_averages"]
    assert "cynicism" in burnout["subscale_averages"]
    assert "inefficacy" in burnout["subscale_averages"]


# ---------------------------------------------------------------------------
# 6. Followup Summary & Actionable Highlights
# ---------------------------------------------------------------------------

def test_monthly_report_followup_summary_and_highlights(test_env):
    """followup_summary calculates total, open, done accurately; highlights contains supportive advice."""
    app, db_dir = test_env
    owner_client = make_client(app)
    owner = register_org(owner_client, email="owner@followup.com")
    team = create_team(owner_client, "Action Team")

    m1_client = make_client(app)
    m1 = register_member(m1_client, team["join_code"], email="m1@followup.com")

    # Create followups in this team
    res_f1 = owner_client.post(
        f"/api/teams/{team['id']}/followups",
        json={"subject_user_id": m1["user"]["id"], "action": "Schedule 1-on-1 checkin"},
    )
    assert res_f1.status_code == 201
    f1_id = res_f1.json()["id"]

    res_f2 = owner_client.post(
        f"/api/teams/{team['id']}/followups",
        json={"subject_user_id": m1["user"]["id"], "action": "Review workload sharing"},
    )
    assert res_f2.status_code == 201

    # Mark f1 as done
    owner_client.patch(
        f"/api/teams/{team['id']}/followups/{f1_id}",
        json={"action": "Schedule 1-on-1 checkin", "status": "done"},
    )

    res = owner_client.get(f"/api/teams/{team['id']}/reports/monthly?month=2026-11")
    assert res.status_code == 200
    data = res.json()

    followup = data["followup_summary"]
    assert followup["total"] == 2
    assert followup["open"] == 1
    assert followup["done"] == 1

    highlights = data["highlights"]
    assert isinstance(highlights, list)
    assert len(highlights) >= 1
    # Check that open follow-up recommendation is triggered
    assert any("ติดตามผลที่ยังค้างอยู่" in h or "1" in h for h in highlights)
