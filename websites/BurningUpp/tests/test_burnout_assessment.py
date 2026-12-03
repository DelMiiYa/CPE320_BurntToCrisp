"""Automated acceptance tests for Burnout Assessment module (AC10, AC11)."""
import asyncio
from contextlib import AsyncExitStack
from datetime import timedelta

import pytest

import backend.main
from test_qa import (
    COOKIE, MARKER, PASSWORD, client, env, owner, req, sql, team, world,
)
from test_regression import snapshot


def test_assessment_definitions_and_empty_latest(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            clients, _, _ = await world(app, stack)
            c = clients['member']
            resp = (await req(c, 'GET', '/api/assessment')).json()
            assert 'questions' in resp
            assert 'scale' in resp
            assert resp['latest'] is None

            questions = resp['questions']
            assert len(questions) == 12
            for i, q in enumerate(questions, start=1):
                assert q['id'] == i
                assert isinstance(q['text'], str) and len(q['text']) > 0
                if 1 <= i <= 4:
                    assert q['dimension'] == 'exhaustion'
                elif 5 <= i <= 8:
                    assert q['dimension'] == 'cynicism'
                else:
                    assert q['dimension'] == 'inefficacy'

            scale = resp['scale']
            assert len(scale) == 5
            for i, item in enumerate(scale):
                assert item['value'] == i
                assert isinstance(item['label'], str) and len(item['label']) > 0

    asyncio.run(scenario())


def test_submit_assessment_scores_and_dimensions(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            clients, accounts, teams = await world(app, stack)
            c = clients['member']
            # exhaustion: 1, 2, 1, 2 -> mean = 1.50
            # cynicism: 3, 2, 3, 2 -> mean = 2.50
            # inefficacy: 0, 1, 0, 1 -> mean = 0.50
            # total: 18 / 12 = 1.50 -> 'moderate'
            answers = [1, 2, 1, 2, 3, 2, 3, 2, 0, 1, 0, 1]
            created = (await req(c, 'POST', '/api/assessment', 201, json={'answers': answers})).json()

            assert created['id'] is not None
            assert created['exhaustion_score'] == 1.50
            assert created['cynicism_score'] == 2.50
            assert created['inefficacy_score'] == 0.50
            assert created['score'] == 1.50
            assert created['risk_level'] == 'moderate'
            assert 'created_at' in created

            # Latest via GET /api/assessment
            latest = (await req(c, 'GET', '/api/assessment')).json()['latest']
            assert latest == created

            # Verify saved in SQLite assessments table
            row = sql(app, 'SELECT score,exhaustion_score,cynicism_score,inefficacy_score,risk_level FROM assessments WHERE id=?', (created['id'],))
            assert row == [(1.5, 1.5, 2.5, 0.5, 'moderate')]

    asyncio.run(scenario())


@pytest.mark.parametrize('answers,expected_score,expected_risk', [
    ([0] * 12, 0.0, 'low'),
    ([1] * 12, 1.0, 'low'),
    # 7 ones, 5 twos -> sum=17 -> 17/12 = 1.4166... -> round 1.42 < 1.5 -> low
    ([1] * 7 + [2] * 5, 1.42, 'low'),
    # 6 ones, 6 twos -> sum=18 -> 18/12 = 1.50 -> 1.50 <= score < 2.8 -> moderate
    ([1] * 6 + [2] * 6, 1.50, 'moderate'),
    # 3 twos, 9 threes -> sum=33 -> 33/12 = 2.75 -> moderate
    ([2] * 3 + [3] * 9, 2.75, 'moderate'),
    # 2 twos, 10 threes -> sum=34 -> 34/12 = 2.833... -> round 2.83 >= 2.8 -> high
    ([2] * 2 + [3] * 10, 2.83, 'high'),
    ([4] * 12, 4.0, 'high'),
])
def test_assessment_risk_level_boundaries(env, answers, expected_score, expected_risk):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            clients, _, _ = await world(app, stack)
            c = clients['member']
            res = (await req(c, 'POST', '/api/assessment', 201, json={'answers': answers})).json()
            assert res['score'] == expected_score
            assert res['risk_level'] == expected_risk

    asyncio.run(scenario())


def test_assessment_history_ordered_descending(env):
    _, app, clock = env

    async def scenario():
        async with AsyncExitStack() as stack:
            clients, _, _ = await world(app, stack)
            c = clients['member']

            first = (await req(c, 'POST', '/api/assessment', 201, json={'answers': [0] * 12})).json()
            clock[0] += timedelta(days=1)
            second = (await req(c, 'POST', '/api/assessment', 201, json={'answers': [2] * 12})).json()
            clock[0] += timedelta(days=1)
            third = (await req(c, 'POST', '/api/assessment', 201, json={'answers': [4] * 12})).json()

            history = (await req(c, 'GET', '/api/assessment/history')).json()['history']
            assert [item['id'] for item in history] == [third['id'], second['id'], first['id']]

            latest = (await req(c, 'GET', '/api/assessment')).json()['latest']
            assert latest['id'] == third['id']

    asyncio.run(scenario())


@pytest.mark.parametrize('payload', [
    {},
    {'answers': 'not-a-list'},
    {'answers': [2] * 11},
    {'answers': [2] * 13},
    {'answers': [-1] + [2] * 11},
    {'answers': [5] + [2] * 11},
    {'answers': ['2'] + [2] * 11},
    {'answers': [2.5] + [2] * 11},
    {'answers': [True] + [2] * 11},
    {'answers': [2] * 12, 'extra_key': 'not_allowed'},
])
def test_assessment_payload_validation_rejects_with_422(env, payload):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            clients, _, _ = await world(app, stack)
            c = clients['member']
            before = snapshot(app)
            await req(c, 'POST', '/api/assessment', 422, json=payload)
            assert snapshot(app) == before

    asyncio.run(scenario())


def test_assessment_unauthenticated_and_csrf_protection(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            clients, _, _ = await world(app, stack)
            anon = clients['anon']
            member = clients['member']

            # Unauthenticated access
            await req(anon, 'GET', '/api/assessment', 401)
            await req(anon, 'POST', '/api/assessment', 401, json={'answers': [1] * 12})
            await req(anon, 'GET', '/api/assessment/history', 401)

            # Invalid Origin rejected with 403
            await req(member, 'POST', '/api/assessment', 403,
                      headers={'Origin': 'https://malicious-site.test'},
                      json={'answers': [1] * 12})

            # Non-JSON content type rejected with 415
            await req(member, 'POST', '/api/assessment', 415,
                      headers={'Content-Type': 'text/plain'},
                      content=b'not json')

    asyncio.run(scenario())


def test_cross_tenant_and_cross_user_isolation(env):
    _, app, _ = env

    async def scenario():
        async with AsyncExitStack() as stack:
            clients, _, _ = await world(app, stack)
            member = clients['member']
            manager = clients['manager']
            owner_a = clients['a']
            owner_b = clients['b']

            # Member submits assessment
            created = (await req(member, 'POST', '/api/assessment', 201, json={'answers': [3] * 12})).json()

            # Manager in same team cannot see member's assessment
            mgr_assessment = (await req(manager, 'GET', '/api/assessment')).json()
            assert mgr_assessment['latest'] is None
            mgr_history = (await req(manager, 'GET', '/api/assessment/history')).json()
            assert mgr_history['history'] == []

            # Owner of same org cannot see member's assessment
            owner_a_assessment = (await req(owner_a, 'GET', '/api/assessment')).json()
            assert owner_a_assessment['latest'] is None
            owner_a_history = (await req(owner_a, 'GET', '/api/assessment/history')).json()
            assert owner_a_history['history'] == []

            # Owner of different org cannot see member's assessment
            owner_b_assessment = (await req(owner_b, 'GET', '/api/assessment')).json()
            assert owner_b_assessment['latest'] is None
            owner_b_history = (await req(owner_b, 'GET', '/api/assessment/history')).json()
            assert owner_b_history['history'] == []

            # Member's own assessment is returned
            member_latest = (await req(member, 'GET', '/api/assessment')).json()['latest']
            assert member_latest['id'] == created['id']
            member_history = (await req(member, 'GET', '/api/assessment/history')).json()['history']
            assert len(member_history) == 1
            assert member_history[0]['id'] == created['id']

    asyncio.run(scenario())


def test_assessment_persistence_across_app_restart(env):
    _, app, clock = env

    async def scenario():
        async with AsyncExitStack() as stack:
            clients, _, _ = await world(app, stack)
            c = clients['member']
            token = c.cookies.get(COOKIE)

            created = (await req(c, 'POST', '/api/assessment', 201, json={'answers': [2] * 12})).json()

            # Re-create application with the same data directory
            reopened_app = backend.main.create_app(data_dir=app.state.db_path.parent)
            reopened_app.state.clock = lambda: clock[0]

            async with client(reopened_app) as rc:
                headers = {'Cookie': f'{COOKIE}={token}'}
                latest = (await req(rc, 'GET', '/api/assessment', headers=headers)).json()['latest']
                assert latest == created
                history = (await req(rc, 'GET', '/api/assessment/history', headers=headers)).json()['history']
                assert len(history) == 1
                assert history[0] == created

    asyncio.run(scenario())


def test_submit_assessment_without_team_fails_422(env):
    _, app, _ = env

    async def scenario():
        async with client(app) as c:
            # Register owner without creating any team
            await owner(c, 'noteam@example.test')
            await req(c, 'POST', '/api/assessment', 422, json={'answers': [2] * 12})

    asyncio.run(scenario())
