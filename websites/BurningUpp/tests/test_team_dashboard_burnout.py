"""Tests for Team Dashboard Burnout Summary and Anonymity Threshold.

Verifies:
- Insufficient data status when total_assessed < 3 (0, 1, 2)
- Privacy notice message and no risk_distribution leaked when below threshold
- Available status when total_assessed >= 3 with accurate calculations
- Subscale averages (exhaustion, cynicism, inefficacy) and team_risk_level
- Multiple assessments per member using latest assessment only
- Cross-team and cross-organization data isolation
- Access control: 401 unauthenticated, 403 member, 404 cross-org, 200 manager/owner
- 100% preservation of all existing dashboard fields
"""
import asyncio
from contextlib import AsyncExitStack

import pytest

from test_qa import (
    COOKIE,
    PASSWORD,
    client,
    env,
    owner,
    req,
    team,
)


async def register_member(c, join_code: str, email: str, display_name: str):
    res = await req(c, "POST", "/api/auth/register-member", 201, json={
        "join_code": join_code,
        "display_name": display_name,
        "email": email,
        "password": PASSWORD,
    })
    return res.json()


async def submit_assessment(c, answers: list[int]):
    res = await req(c, "POST", "/api/assessment", 201, json={
        "answers": answers,
    })
    return res.json()


def test_dashboard_burnout_zero_assessed(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            c_owner = await stack.enter_async_context(client(app))
            await owner(c_owner, "owner_zero@example.test")
            t = await team(c_owner, "Team Zero")

            # Team created, no one has taken any assessment
            dash = (await req(c_owner, "GET", f"/api/teams/{t['id']}/dashboard")).json()
            assert "burnout_summary" in dash
            summary = dash["burnout_summary"]

            assert summary["status"] == "insufficient_data"
            assert summary["total_assessed"] == 0
            assert summary["message"] == "ต้องมีสมาชิกทำแบบประเมินอย่างน้อย 3 คน เพื่อรักษาความเป็นส่วนตัวในการแสดงผลภาพรวม"
            assert "risk_distribution" not in summary
            assert "team_risk_level" not in summary
            assert "average_score" not in summary
            assert "subscale_averages" not in summary
            assert "participation_rate" not in summary

    asyncio.run(scenario())


@pytest.mark.parametrize("assessed_count", [1, 2])
def test_dashboard_burnout_below_threshold(env, assessed_count):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            c_owner = await stack.enter_async_context(client(app))
            await owner(c_owner, f"owner_below_{assessed_count}@example.test")
            t = await team(c_owner, f"Team Below {assessed_count}")

            # Register 3 members
            for i in range(1, 4):
                c_mem = await stack.enter_async_context(client(app))
                await register_member(c_mem, t["join_code"], f"m_below_{assessed_count}_{i}@example.test", f"Member {i}")
                if i <= assessed_count:
                    await submit_assessment(c_mem, [2] * 12)

            dash = (await req(c_owner, "GET", f"/api/teams/{t['id']}/dashboard")).json()
            summary = dash["burnout_summary"]

            assert summary["status"] == "insufficient_data"
            assert summary["total_assessed"] == assessed_count
            assert summary["message"] == "ต้องมีสมาชิกทำแบบประเมินอย่างน้อย 3 คน เพื่อรักษาความเป็นส่วนตัวในการแสดงผลภาพรวม"
            assert "risk_distribution" not in summary
            assert "team_risk_level" not in summary
            assert "average_score" not in summary
            assert "subscale_averages" not in summary
            assert "participation_rate" not in summary

    asyncio.run(scenario())


def test_dashboard_burnout_at_or_above_threshold_metrics(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            c_owner = await stack.enter_async_context(client(app))
            await owner(c_owner, "owner_avail@example.test")
            t = await team(c_owner, "Team Avail")

            # Register 3 members (total members = 4 including owner)
            c1 = await stack.enter_async_context(client(app))
            await register_member(c1, t["join_code"], "m1_avail@example.test", "Member 1")
            # Member 1: all 0s -> score 0.0, risk 'low'
            await submit_assessment(c1, [0] * 12)

            c2 = await stack.enter_async_context(client(app))
            await register_member(c2, t["join_code"], "m2_avail@example.test", "Member 2")
            # Member 2: all 2s -> score 2.0, risk 'moderate'
            await submit_assessment(c2, [2] * 12)

            c3 = await stack.enter_async_context(client(app))
            await register_member(c3, t["join_code"], "m3_avail@example.test", "Member 3")
            # Member 3: all 3s -> score 3.0, risk 'high'
            await submit_assessment(c3, [3] * 12)

            dash = (await req(c_owner, "GET", f"/api/teams/{t['id']}/dashboard")).json()
            summary = dash["burnout_summary"]

            assert summary["status"] == "available"
            assert summary["total_assessed"] == 3
            # 3 assessed out of 4 total members (owner + 3 members) = 75.0%
            assert summary["participation_rate"] == 75.0
            # (0.0 + 2.0 + 3.0) / 3 = 1.6666... -> rounded to 2 places: 1.67
            assert summary["average_score"] == 1.67
            assert summary["subscale_averages"] == {
                "exhaustion": 1.67,
                "cynicism": 1.67,
                "inefficacy": 1.67,
            }
            # 1.5 <= 1.67 < 2.8 -> 'moderate'
            assert summary["team_risk_level"] == "moderate"
            assert summary["risk_distribution"] == {
                "low": 1,
                "moderate": 1,
                "high": 1,
            }
            assert "message" not in summary

    asyncio.run(scenario())


def test_dashboard_burnout_subscale_dimensions_and_levels(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            c_owner = await stack.enter_async_context(client(app))
            await owner(c_owner, "owner_subscales@example.test")
            t = await team(c_owner, "Team Subscales")

            # 3 members with differentiated dimension scores
            # Member 1: high exhaustion (4,4,4,4), low cynicism (0,0,0,0), mod inefficacy (2,2,2,2)
            c1 = await stack.enter_async_context(client(app))
            await register_member(c1, t["join_code"], "m1_sub@example.test", "Member 1")
            await submit_assessment(c1, [4, 4, 4, 4, 0, 0, 0, 0, 2, 2, 2, 2])

            # Member 2: mod exhaustion (2,2,2,2), high cynicism (4,4,4,4), low inefficacy (0,0,0,0)
            c2 = await stack.enter_async_context(client(app))
            await register_member(c2, t["join_code"], "m2_sub@example.test", "Member 2")
            await submit_assessment(c2, [2, 2, 2, 2, 4, 4, 4, 4, 0, 0, 0, 0])

            # Member 3: low exhaustion (0,0,0,0), mod cynicism (2,2,2,2), high inefficacy (4,4,4,4)
            c3 = await stack.enter_async_context(client(app))
            await register_member(c3, t["join_code"], "m3_sub@example.test", "Member 3")
            await submit_assessment(c3, [0, 0, 0, 0, 2, 2, 2, 2, 4, 4, 4, 4])

            dash = (await req(c_owner, "GET", f"/api/teams/{t['id']}/dashboard")).json()
            summary = dash["burnout_summary"]

            assert summary["status"] == "available"
            assert summary["total_assessed"] == 3
            assert summary["average_score"] == 2.0
            # exhaustion: (4.0 + 2.0 + 0.0) / 3 = 2.0
            # cynicism: (0.0 + 4.0 + 2.0) / 3 = 2.0
            # inefficacy: (2.0 + 0.0 + 4.0) / 3 = 2.0
            assert summary["subscale_averages"] == {
                "exhaustion": 2.0,
                "cynicism": 2.0,
                "inefficacy": 2.0,
            }
            assert summary["team_risk_level"] == "moderate"
            assert summary["risk_distribution"] == {
                "low": 0,
                "moderate": 3,
                "high": 0,
            }

    asyncio.run(scenario())


def test_dashboard_burnout_latest_assessment_only(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            c_owner = await stack.enter_async_context(client(app))
            await owner(c_owner, "owner_latest@example.test")
            t = await team(c_owner, "Team Latest")

            c1 = await stack.enter_async_context(client(app))
            await register_member(c1, t["join_code"], "m1_latest@example.test", "Member 1")
            # Member 1 first submission: all 4s (high risk)
            await submit_assessment(c1, [4] * 12)

            c2 = await stack.enter_async_context(client(app))
            await register_member(c2, t["join_code"], "m2_latest@example.test", "Member 2")
            # Member 2 submission: all 2s (moderate risk)
            await submit_assessment(c2, [2] * 12)

            c3 = await stack.enter_async_context(client(app))
            await register_member(c3, t["join_code"], "m3_latest@example.test", "Member 3")
            # Member 3 submission: all 4s (high risk)
            await submit_assessment(c3, [4] * 12)

            dash1 = (await req(c_owner, "GET", f"/api/teams/{t['id']}/dashboard")).json()
            sum1 = dash1["burnout_summary"]
            assert sum1["status"] == "available"
            assert sum1["total_assessed"] == 3
            assert sum1["risk_distribution"] == {"low": 0, "moderate": 1, "high": 2}
            assert sum1["team_risk_level"] == "high"

            # Member 1 retakes assessment with all 0s (low risk)
            await submit_assessment(c1, [0] * 12)
            # Member 3 retakes assessment with all 0s (low risk)
            await submit_assessment(c3, [0] * 12)

            dash2 = (await req(c_owner, "GET", f"/api/teams/{t['id']}/dashboard")).json()
            sum2 = dash2["burnout_summary"]

            # total_assessed should remain 3, NOT 5
            assert sum2["total_assessed"] == 3
            # Latest scores: m1=0.0, m2=2.0, m3=0.0 -> average = 2.0 / 3 = 0.67
            assert sum2["average_score"] == 0.67
            assert sum2["subscale_averages"] == {
                "exhaustion": 0.67,
                "cynicism": 0.67,
                "inefficacy": 0.67,
            }
            # 0.67 < 1.5 -> 'low'
            assert sum2["team_risk_level"] == "low"
            # Now low: 2 (m1, m3), moderate: 1 (m2), high: 0
            assert sum2["risk_distribution"] == {
                "low": 2,
                "moderate": 1,
                "high": 0,
            }

    asyncio.run(scenario())


def test_dashboard_burnout_cross_team_and_org_isolation(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            # Org 1
            c_owner1 = await stack.enter_async_context(client(app))
            await owner(c_owner1, "org1_owner@example.test")
            t1 = await team(c_owner1, "Org1 Team 1")
            t2 = await team(c_owner1, "Org1 Team 2")

            # 3 members in Org1 Team 1 submit assessments
            for i in range(1, 4):
                c = await stack.enter_async_context(client(app))
                await register_member(c, t1["join_code"], f"org1_t1_m{i}@example.test", f"T1 M{i}")
                await submit_assessment(c, [1] * 12)

            # 2 members in Org1 Team 2 submit assessments (all 4s)
            for i in range(1, 3):
                c = await stack.enter_async_context(client(app))
                await register_member(c, t2["join_code"], f"org1_t2_m{i}@example.test", f"T2 M{i}")
                await submit_assessment(c, [4] * 12)

            # Check Org1 Team 1: should have 3 assessed, all from t1 (scores 1.0 -> 'low')
            dash_t1 = (await req(c_owner1, "GET", f"/api/teams/{t1['id']}/dashboard")).json()
            sum_t1 = dash_t1["burnout_summary"]
            assert sum_t1["status"] == "available"
            assert sum_t1["total_assessed"] == 3
            assert sum_t1["average_score"] == 1.0
            assert sum_t1["team_risk_level"] == "low"
            assert sum_t1["risk_distribution"] == {"low": 3, "moderate": 0, "high": 0}

            # Check Org1 Team 2: should have only 2 assessed -> insufficient_data
            dash_t2 = (await req(c_owner1, "GET", f"/api/teams/{t2['id']}/dashboard")).json()
            sum_t2 = dash_t2["burnout_summary"]
            assert sum_t2["status"] == "insufficient_data"
            assert sum_t2["total_assessed"] == 2
            assert "risk_distribution" not in sum_t2

            # Org 2
            c_owner2 = await stack.enter_async_context(client(app))
            await owner(c_owner2, "org2_owner@example.test")
            t_org2 = await team(c_owner2, "Org2 Team")

            # 3 members in Org 2 Team submit high risk assessments (all 4s)
            for i in range(1, 4):
                c = await stack.enter_async_context(client(app))
                await register_member(c, t_org2["join_code"], f"org2_m{i}@example.test", f"Org2 M{i}")
                await submit_assessment(c, [4] * 12)

            # Org 2 dashboard check: available, high risk
            dash_org2 = (await req(c_owner2, "GET", f"/api/teams/{t_org2['id']}/dashboard")).json()
            sum_org2 = dash_org2["burnout_summary"]
            assert sum_org2["status"] == "available"
            assert sum_org2["total_assessed"] == 3
            assert sum_org2["average_score"] == 4.0
            assert sum_org2["team_risk_level"] == "high"

            # Re-verify Org 1 Team 1: completely untouched by Org 2
            dash_t1_again = (await req(c_owner1, "GET", f"/api/teams/{t1['id']}/dashboard")).json()
            assert dash_t1_again["burnout_summary"]["average_score"] == 1.0
            assert dash_t1_again["burnout_summary"]["total_assessed"] == 3

    asyncio.run(scenario())


def test_dashboard_burnout_access_permissions(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            c_owner = await stack.enter_async_context(client(app))
            await owner(c_owner, "perm_owner@example.test")
            t = await team(c_owner, "Perm Team")

            # Member registers
            c_mem = await stack.enter_async_context(client(app))
            mem_acct = await register_member(c_mem, t["join_code"], "perm_member@example.test", "Perm Member")

            # 1. Unauthenticated -> 401
            c_anon = await stack.enter_async_context(client(app))
            await req(c_anon, "GET", f"/api/teams/{t['id']}/dashboard", 401)

            # 2. Regular member -> 403 (manager required)
            await req(c_mem, "GET", f"/api/teams/{t['id']}/dashboard", 403)

            # 3. User from another organization -> 404
            c_other_org = await stack.enter_async_context(client(app))
            await owner(c_other_org, "other_org@example.test")
            await req(c_other_org, "GET", f"/api/teams/{t['id']}/dashboard", 404)

            # 4. Promote member to manager
            await req(c_owner, "PATCH", f"/api/teams/{t['id']}/members/{mem_acct['user']['id']}", 200, json={
                "role": "manager",
            })

            # Now manager -> 200 OK
            dash_mgr = (await req(c_mem, "GET", f"/api/teams/{t['id']}/dashboard", 200)).json()
            assert "burnout_summary" in dash_mgr

            # Owner -> 200 OK
            dash_owner = (await req(c_owner, "GET", f"/api/teams/{t['id']}/dashboard", 200)).json()
            assert "burnout_summary" in dash_owner

    asyncio.run(scenario())


def test_dashboard_preserves_all_original_fields_100_percent(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            c_owner = await stack.enter_async_context(client(app))
            await owner(c_owner, "fields_owner@example.test")
            t = await team(c_owner, "Fields Team")

            dash = (await req(c_owner, "GET", f"/api/teams/{t['id']}/dashboard")).json()

            # Verify 100% preservation of all existing fields per AC7
            expected_keys = {
                "team",
                "today",
                "member_count",
                "days",
                "trend",
                "followup_candidates",
                "disclaimer",
                "burnout_summary",
            }
            assert set(dash.keys()) == expected_keys

            assert isinstance(dash["team"], dict)
            assert dash["team"]["id"] == t["id"]
            assert dash["team"]["name"] == "Fields Team"

            assert isinstance(dash["today"], str)
            assert isinstance(dash["member_count"], int)
            assert isinstance(dash["days"], list)
            assert len(dash["days"]) == 7
            for d in dash["days"]:
                assert {"date", "eligible_members", "checkin_count", "participation_rate", "mean_mood"}.issubset(d.keys())

            assert isinstance(dash["trend"], dict)
            assert {"current_mean", "previous_mean", "delta", "current_count", "previous_count"}.issubset(dash["trend"].keys())

            assert isinstance(dash["followup_candidates"], list)
            assert isinstance(dash["disclaimer"], str)
            assert "burnout" in dash["disclaimer"]

    asyncio.run(scenario())
