from datetime import UTC, datetime, timedelta
import json
import secrets
import sqlite3
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import create_app


def _reg_org(client: TestClient, org: str, email: str, pw: str = 'secret1234', name: str = 'Owner'):
    r = client.post(
        '/api/auth/register-organization',
        json={'organization_name': org, 'email': email, 'password': pw, 'display_name': name},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _reg_member(client: TestClient, code: str, email: str, pw: str = 'secret1234', name: str = 'Member'):
    r = client.post(
        '/api/auth/register-member',
        json={'join_code': code, 'email': email, 'password': pw, 'display_name': name},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_workspaces_and_team_edit_delete_lifecycle(tmp_path):
    app = create_app(tmp_path)
    owner = TestClient(app)
    other_owner = TestClient(app)
    member = TestClient(app)

    _reg_org(owner, 'Acme Well', 'owner@acme.test', name='Acme Owner')
    _reg_org(other_owner, 'Beta Well', 'owner@beta.test', name='Beta Owner')

    # Default workspace auto-created
    ws_list = owner.get('/api/workspaces')
    assert ws_list.status_code == 200
    wss = ws_list.json()['workspaces']
    assert len(wss) == 1
    assert wss[0]['is_default'] is True

    # Owner creates second workspace and updates settings
    ws2 = owner.post('/api/workspaces', json={'name': 'Engineering Hub', 'description': 'Product & Platform'})
    assert ws2.status_code == 201
    ws2_id = ws2.json()['id']

    upd_ws = owner.patch(
        f'/api/workspaces/{ws2_id}',
        json={'name': 'Engineering Dept', 'description': 'Core Eng', 'anonymity_threshold': 5, 'checkin_policy': 'workdays'},
    )
    assert upd_ws.status_code == 200
    assert upd_ws.json()['settings']['anonymity_threshold'] == 5
    assert upd_ws.json()['settings']['checkin_policy'] == 'workdays'

    # Cross-tenant isolation: Beta owner cannot see or modify Acme workspace
    beta_ws = other_owner.get('/api/workspaces').json()['workspaces']
    assert len(beta_ws) == 1 and beta_ws[0]['is_default'] is True and 'Engineering' not in beta_ws[0]['name']
    assert other_owner.patch(
        f'/api/workspaces/{ws2_id}',
        json={'name': 'Hijack', 'description': '', 'anonymity_threshold': 3, 'checkin_policy': 'daily'},
    ).status_code == 404

    # Owner creates two teams under workspace 2
    t1 = owner.post('/api/teams', json={'name': 'Backend Squad', 'description': 'API team', 'workspace_id': ws2_id})
    t2 = owner.post('/api/teams', json={'name': 'Disposable Team', 'description': 'Temp', 'workspace_id': ws2_id})
    assert t1.status_code == 201 and t2.status_code == 201
    t1_id, t1_code = t1.json()['id'], t1.json()['join_code']
    t2_id = t2.json()['id']

    # Member joins t1 and gets 403 on workspace/team admin operations
    _reg_member(member, t1_code, 'dev@acme.test', name='Dev')
    assert member.post('/api/workspaces', json={'name': 'NoAuth', 'description': ''}).status_code == 403
    assert member.patch(f'/api/teams/{t1_id}', json={'name': 'X', 'description': ''}).status_code == 403
    assert member.request('DELETE', f'/api/teams/{t2_id}', json={'confirm_name': 'Disposable Team'}).status_code == 403

    # Owner updates t1 and deletes t2 safely
    upd_team = owner.patch(f'/api/teams/{t1_id}', json={'name': 'Core Backend', 'description': 'Updated desc'})
    assert upd_team.status_code == 200
    assert upd_team.json()['name'] == 'Core Backend'
    assert upd_team.json()['description'] == 'Updated desc'

    bad_del = owner.request('DELETE', f'/api/teams/{t2_id}', json={'confirm_name': 'Wrong Name'})
    assert bad_del.status_code == 422
    ok_del = owner.request('DELETE', f'/api/teams/{t2_id}', json={'confirm_name': 'Disposable Team'})
    assert ok_del.status_code == 200
    assert [t['id'] for t in owner.get('/api/teams').json()['teams']] == [t1_id]
    assert owner.get(f'/api/teams/{t2_id}/dashboard').status_code == 404


def test_invitations_expiry_email_scope_and_revoke(tmp_path):
    now = [datetime(2026, 11, 1, 9, 0, tzinfo=UTC)]
    app = create_app(tmp_path)
    app.state.clock = lambda: now[0]

    owner = TestClient(app)
    alice = TestClient(app)
    bob = TestClient(app)
    charlie = TestClient(app)

    _reg_org(owner, 'InvOrg', 'owner@inv.test')
    team = owner.post('/api/teams', json={'name': 'Product'}).json()
    tid = team['id']

    # Owner issues manager invite restricted to alice@inv.test, expiring in 2 hours, max_uses=1
    inv_alice = owner.post(
        f'/api/teams/{tid}/invitations',
        json={'invited_email': 'alice@inv.test', 'role': 'manager', 'expires_in_hours': 2, 'max_uses': 1},
    )
    assert inv_alice.status_code == 201
    alice_code = inv_alice.json()['code']

    # Wrong email blocked (403)
    bad_email = bob.post(
        '/api/auth/register-member',
        json={'join_code': alice_code, 'email': 'bob@inv.test', 'password': 'secret1234', 'display_name': 'Bob'},
    )
    assert bad_email.status_code == 403

    # Alice registers with matching email -> becomes team manager
    res_alice = _reg_member(alice, alice_code, 'alice@inv.test', name='Alice')
    assert alice.get('/api/teams').json()['teams'][0]['my_role'] == 'manager'
    assert res_alice['user']['display_name'] == 'Alice'

    # Manager cannot invite another manager (403), only member
    assert alice.post(
        f'/api/teams/{tid}/invitations',
        json={'role': 'manager', 'expires_in_hours': 24, 'max_uses': 1},
    ).status_code == 403

    inv_timed = alice.post(
        f'/api/teams/{tid}/invitations',
        json={'role': 'member', 'expires_in_hours': 1, 'max_uses': 2},
    ).json()
    inv_revoked = alice.post(
        f'/api/teams/{tid}/invitations',
        json={'role': 'member', 'expires_in_hours': 24, 'max_uses': 5},
    ).json()

    # Reusing exhausted single-use code before expiry still fails with 410
    assert bob.post(
        '/api/auth/register-member',
        json={'join_code': alice_code, 'email': 'bob2@inv.test', 'password': 'secret1234', 'display_name': 'Bob2'},
    ).status_code == 410

    # Revoke second invite -> 410 on registration
    rev = alice.post(f'/api/teams/{tid}/invitations/{inv_revoked["id"]}/revoke')
    assert rev.status_code == 200 and rev.json()['status'] == 'revoked'
    assert bob.post(
        '/api/auth/register-member',
        json={'join_code': inv_revoked['code'], 'email': 'bob@inv.test', 'password': 'secret1234', 'display_name': 'Bob'},
    ).status_code == 410

    statuses_before_exp = {i['id']: i['status'] for i in owner.get(f'/api/teams/{tid}/invitations').json()['invitations']}
    assert statuses_before_exp[inv_alice.json()['id']] == 'exhausted'
    assert statuses_before_exp[inv_revoked['id']] == 'revoked'
    assert statuses_before_exp[inv_timed['id']] == 'active'

    # Advance clock 2 hours -> timed invite expires -> 410
    now[0] = now[0] + timedelta(hours=2)
    assert charlie.post(
        '/api/auth/register-member',
        json={'join_code': inv_timed['code'], 'email': 'charlie@inv.test', 'password': 'secret1234', 'display_name': 'Charlie'},
    ).status_code == 410

    # List invitations reflects expired state after clock advance
    statuses_after_exp = {i['id']: i['status'] for i in owner.get(f'/api/teams/{tid}/invitations').json()['invitations']}
    assert statuses_after_exp[inv_timed['id']] == 'expired'


def test_solo_org_user_can_join_team_with_invite_code(tmp_path):
    app = create_app(tmp_path)
    leader = TestClient(app)
    solo_user = TestClient(app)

    _reg_org(leader, 'Neutrino Org', 'leader@neutrino.test', name='Leader')
    team = leader.post('/api/teams', json={'name': 'Core Team'}).json()

    # Solo user accidentally registered via register-organization (0 teams, 0 other members)
    _reg_org(solo_user, 'Accidental Solo Org', 'solo@swu.test', name='Solo User')
    solo_user.put('/api/checkins/today', json={'mood': 3, 'private_note': 'kept across join'})

    # Solo user pastes leader's team join_code (even with different casing) into /api/teams/join
    joined = solo_user.post('/api/teams/join', json={'join_code': team['join_code'].lower()})
    assert joined.status_code == 200, joined.text
    assert joined.json()['id'] == team['id']
    assert joined.json()['my_role'] == 'member'

    # Solo user is now inside Neutrino Org and their personal check-in is preserved
    me = solo_user.get('/api/me').json()
    assert me['organization']['name'] == 'Neutrino Org'
    assert me['user']['org_role'] == 'member'
    checkins = solo_user.get('/api/checkins').json()['entries']
    assert len(checkins) == 1 and checkins[0]['private_note'] == 'kept across join'



def test_password_change_reset_privacy_export_and_delete(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    owner_a = TestClient(app)
    owner_b = TestClient(app)
    member = TestClient(app)
    member_sess2 = TestClient(app)

    _reg_org(owner_a, 'PrivOrg', 'owner@priv.test', pw='ownerpass1')
    team = owner_a.post('/api/teams', json={'name': 'Care'}).json()
    _reg_member(member, team['join_code'], 'mem@priv.test', pw='oldpass123', name='Care Member')

    # Second concurrent session for member
    assert member_sess2.post('/api/auth/login', json={'email': 'mem@priv.test', 'password': 'oldpass123'}).status_code == 200
    assert member_sess2.get('/api/me').status_code == 200

    # Wrong current password rejected
    assert member.post('/api/auth/change-password', json={'current_password': 'wrong', 'new_password': 'newpass123'}).status_code == 401

    # Valid change password revokes other sessions while keeping current session alive
    assert member.post('/api/auth/change-password', json={'current_password': 'oldpass123', 'new_password': 'newpass123'}).status_code == 200
    assert member.get('/api/me').status_code == 200
    assert member_sess2.get('/api/me').status_code == 401

    # Password reset request + confirm flow
    fixed_tok = 'reset-tok-predictable-01'
    monkeypatch.setattr(secrets, 'token_urlsafe', lambda _n=32: fixed_tok)
    req_res = member.post('/api/auth/password-reset/request', json={'email': 'mem@priv.test'})
    assert req_res.status_code == 200 and req_res.json()['ok'] is True
    # Request for unknown email returns identical ok without enumeration
    assert member.post('/api/auth/password-reset/request', json={'email': 'nobody@priv.test'}).status_code == 200

    # Restore randomness not needed after confirm, confirm new password
    conf = member.post('/api/auth/password-reset/confirm', json={'token': fixed_tok, 'new_password': 'resetpass99'})
    assert conf.status_code == 200
    # Old member session revoked by password reset
    assert member.get('/api/me').status_code == 401
    # Replay of same reset token fails 400
    assert member.post('/api/auth/password-reset/confirm', json={'token': fixed_tok, 'new_password': 'resetpass88'}).status_code == 400

    # Login with reset password
    assert member.post('/api/auth/login', json={'email': 'mem@priv.test', 'password': 'resetpass99'}).status_code == 200

    # Privacy consent toggle + export
    assert member.patch('/api/me/privacy', json={'consent_analytics': False}).status_code == 200
    me_data = member.get('/api/me').json()
    assert me_data['user']['consent_analytics'] is False

    member.put('/api/checkins/today', json={'mood': 3, 'mood_tags': ['งานหนัก'], 'activity': 'sprint', 'private_note': 'my secret note'})
    exp = member.get('/api/me/export')
    assert exp.status_code == 200
    body = exp.json()
    assert body['profile']['email'] == 'mem@priv.test'
    assert body['profile']['consent_analytics'] is False
    assert len(body['checkins']) == 1 and body['checkins'][0]['private_note'] == 'my secret note'

    # Owner with active member cannot delete account (409)
    assert owner_a.request('DELETE', '/api/me', json={'confirm_password': 'ownerpass1'}).status_code == 409

    # Wrong password on member delete -> 401; valid -> 200 and logs out
    assert member.request('DELETE', '/api/me', json={'confirm_password': 'wrong'}).status_code == 401
    assert member.request('DELETE', '/api/me', json={'confirm_password': 'resetpass99'}).status_code == 200
    assert member.get('/api/me').status_code == 401
    assert member.post('/api/auth/login', json={'email': 'mem@priv.test', 'password': 'resetpass99'}).status_code == 401

    # Solo owner in separate org CAN delete own account & cascade org
    _reg_org(owner_b, 'SoloOrg', 'solo@priv.test', pw='solopass12')
    assert owner_b.request('DELETE', '/api/me', json={'confirm_password': 'solopass12'}).status_code == 200
    assert owner_b.get('/api/me').status_code == 401


def test_mood_tags_member_dashboard_schedules_analytics_reports_and_followups(tmp_path):
    app = create_app(tmp_path)
    owner = TestClient(app)
    m1 = TestClient(app)
    m2 = TestClient(app)

    _reg_org(owner, 'WellOrg', 'lead@well.test', name='Lead')
    team = owner.post('/api/teams', json={'name': 'Design Ops'}).json()
    tid, code = team['id'], team['join_code']
    _reg_member(m1, code, 'm1@well.test', name='Mem One')
    _reg_member(m2, code, 'm2@well.test', name='Mem Two')

    # Mood tags validation + deduplication
    assert m1.put('/api/checkins/today', json={'mood': 2, 'mood_tags': ['a', 'b', 'c', 'd', 'e', 'f']}).status_code == 422
    assert m1.put('/api/checkins/today', json={'mood': 2, 'mood_tags': ['x' * 31]}).status_code == 422
    ci = m1.put('/api/checkins/today', json={'mood': 4, 'mood_tags': ['งานหนัก', 'งานหนัก', 'พักผ่อนเพียงพอ'], 'private_note': 'confidential'}).json()
    assert ci['mood_tags'] == ['งานหนัก', 'พักผ่อนเพียงพอ']

    # Leader creates assessment schedule -> 201; member -> 403
    assert m1.post(f'/api/teams/{tid}/assessment-schedules', json={'title': 'Q4', 'cadence': 'monthly', 'due_date': '2026-12-15'}).status_code == 403
    sched = owner.post(f'/api/teams/{tid}/assessment-schedules', json={'title': 'เช็กสุขภาพทีม Q4', 'cadence': 'monthly', 'due_date': '2026-12-15'})
    assert sched.status_code == 201
    sched_id = sched.json()['id']

    # Member submits assessment linked to schedule -> normalized responses saved in SQLite
    sub = m1.post('/api/assessment', json={'answers': [2] * 12, 'team_id': tid, 'schedule_id': sched_id})
    assert sub.status_code == 201
    ass_id = sub.json()['id']
    assert sub.json()['validation_status'] == 'pending_validation'

    with sqlite3.connect(app.state.db_path) as db:
        resp_count = db.execute('SELECT count(*) FROM assessment_responses WHERE assessment_id=?', (ass_id,)).fetchone()[0]
        assert resp_count == 12

    # Schedule completion count updates
    scheds = owner.get(f'/api/teams/{tid}/assessment-schedules').json()['schedules']
    assert scheds[0]['completed_count'] == 1
    assert scheds[0]['member_count'] == 3  # owner + m1 + m2

    # Member dashboard reflects checkin, tags, upcoming schedule, and resources
    mdash = m1.get('/api/me/dashboard')
    assert mdash.status_code == 200
    md = mdash.json()
    assert md['checked_in_today'] is True
    assert md['today_mood'] == 4
    assert md['top_tags'][0]['tag'] in ('งานหนัก', 'พักผ่อนเพียงพอ')
    assert len(md['assessment_status']['upcoming_schedules']) == 1
    assert len(md['resources']) >= 1

    # Weekly & monthly analytics + member blocked (403) + anonymity threshold enforced (<3 assessed)
    assert m1.get(f'/api/teams/{tid}/analytics?period=weekly').status_code == 403
    weekly = owner.get(f'/api/teams/{tid}/analytics?period=weekly').json()
    monthly = owner.get(f'/api/teams/{tid}/analytics?period=monthly').json()
    assert weekly['period'] == 'weekly' and len(weekly['daily_series']) == 7
    assert monthly['period'] == 'monthly' and len(monthly['daily_series']) == 30
    assert weekly['data_origin'] == 'real_database_records'
    assert weekly['burnout_summary']['status'] == 'insufficient_data'
    assert weekly['burnout_summary']['total_assessed'] == 1
    assert 'confidential' not in json.dumps(weekly, ensure_ascii=False)

    # Save & list immutable report snapshot
    curr_month = weekly['to'][:7]
    snap = owner.post(f'/api/teams/{tid}/reports', json={'period_type': 'monthly', 'period_key': curr_month})
    assert snap.status_code == 201
    snaps = owner.get(f'/api/teams/{tid}/reports').json()['reports']
    assert len(snaps) == 1 and snaps[0]['period_key'] == curr_month

    # Team-level follow-ups (scope='team', category, target_date, in_progress status)
    assert owner.post(f'/api/teams/{tid}/followups', json={'scope': 'team', 'subject_user_id': 1, 'action': 'Bad'}).status_code == 422
    assert owner.post(f'/api/teams/{tid}/followups', json={'scope': 'member', 'action': 'Missing subject'}).status_code == 422
    fu = owner.post(
        f'/api/teams/{tid}/followups',
        json={'scope': 'team', 'category': 'workload_review', 'action': 'ทบทวนภาระงานสปรินต์หน้า', 'target_date': '2026-12-01'},
    )
    assert fu.status_code == 201
    fuj = fu.json()
    assert fuj['scope'] == 'team' and fuj['subject_user_id'] is None and fuj['status'] == 'open'

    upd_fu = owner.patch(
        f'/api/teams/{tid}/followups/{fuj["id"]}',
        json={'action': 'กำลังจัดเวิร์กชอปลดงานค้าง', 'status': 'in_progress', 'category': 'wellbeing_activity', 'target_date': '2026-12-05'},
    )
    assert upd_fu.status_code == 200
    assert upd_fu.json()['status'] == 'in_progress'
    assert m1.get(f'/api/teams/{tid}/followups').status_code == 403


def test_audit_logs_and_platform_admin_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv('PLATFORM_ADMIN_EMAILS', 'opsadmin@platform.test')
    app = create_app(tmp_path)

    org_owner = TestClient(app)
    member = TestClient(app)
    admin = TestClient(app)

    _reg_org(org_owner, 'Tenant One', 'boss@t1.test')
    team = org_owner.post('/api/teams', json={'name': 'T1'}).json()
    _reg_member(member, team['join_code'], 'staff@t1.test')
    member.put('/api/checkins/today', json={'mood': 1, 'private_note': 'ULTRA_SECRET_NOTE'})

    # Non-admin blocked from /api/admin/overview; member blocked from audit-logs
    assert org_owner.get('/api/admin/overview').status_code == 403
    assert member.get('/api/organizations/audit-logs').status_code == 403

    logs = org_owner.get('/api/organizations/audit-logs').json()['logs']
    assert any(l['action'] == 'team.create' for l in logs)

    # Admin user registers (promoted via PLATFORM_ADMIN_EMAILS)
    admin_reg = _reg_org(admin, 'Platform Ops', 'opsadmin@platform.test')
    assert admin_reg['user'].get('is_platform_admin') is True

    ov = admin.get('/api/admin/overview')
    assert ov.status_code == 200
    ov_json = ov.json()
    assert ov_json['service_status'] == 'healthy'
    assert ov_json['aggregate_counts']['organizations'] >= 2
    # Must NOT leak personal private_note into admin overview or audit logs
    assert 'ULTRA_SECRET_NOTE' not in json.dumps(ov_json)

    # Platform admin cannot view another organization's teams/dashboard directly
    assert admin.get(f'/api/teams/{team["id"]}/dashboard').status_code == 404


def test_supabase_store_mock_transport_headers_and_error_mapping():
    captured_requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append({
            'method': request.method,
            'path': request.url.path,
            'headers': {k.lower(): v for k, v in request.headers.items()},
            'body': json.loads(request.content.decode('utf-8')) if request.content else None,
        })
        if request.url.path == '/rest/v1/rpc/rpc_register_organization':
            body = json.loads(request.content.decode('utf-8'))
            if body['p_email'] == 'dup@test.com':
                return httpx.Response(409, json={'code': '23505', 'message': 'already exists'})
            if body['p_email'] == 'expired@test.com':
                return httpx.Response(400, json={'code': 'P0003', 'message': 'INVITATION_EXPIRED'})
            return httpx.Response(
                200,
                json={
                    'user': {'id': 10, 'display_name': body['p_display_name'], 'email': body['p_email'], 'org_role': 'owner'},
                    'organization': {'id': 1, 'name': body['p_org_name'], 'plan': 'starter', 'plan_status': 'active'},
                },
            )
        if request.url.path == '/rest/v1/rpc/rpc_join_team':
            return httpx.Response(403, json={'code': 'P0004', 'message': 'INVITATION_EMAIL_MISMATCH'})
        return httpx.Response(200, json=[])

    # 1. Modern sb_secret_ key must NOT send Authorization Bearer
    app = create_app(
        supabase_url='https://rsxrhfbirrqpspesxrlt.supabase.co',
        supabase_key='sb_secret_mock_value',
        supabase_transport=httpx.MockTransport(handler),
    )
    assert app.state.db_mode == 'supabase'
    client = TestClient(app)

    health = client.get('/api/health')
    assert health.status_code == 200
    assert health.json()['database_mode'] == 'supabase'
    assert health.json()['supabase_configured'] is True

    reg = client.post(
        '/api/auth/register-organization',
        json={'organization_name': 'CloudOrg', 'email': 'lead@cloud.test', 'password': 'secret1234', 'display_name': 'Cloud Lead'},
    )
    assert reg.status_code == 201
    rpc_req = captured_requests[-1]
    assert rpc_req['path'] == '/rest/v1/rpc/rpc_register_organization'
    assert rpc_req['headers']['apikey'] == 'sb_secret_mock_value'
    assert 'authorization' not in rpc_req['headers']

    # SQLSTATE error mapping checks
    assert client.post(
        '/api/auth/register-organization',
        json={'organization_name': 'Dup', 'email': 'dup@test.com', 'password': 'secret1234', 'display_name': 'Dup'},
    ).status_code == 409
    assert client.post(
        '/api/auth/register-organization',
        json={'organization_name': 'Exp', 'email': 'expired@test.com', 'password': 'secret1234', 'display_name': 'Exp'},
    ).status_code == 410

    # 2. Legacy JWT service_role key DOES send Authorization: Bearer
    legacy_app = create_app(
        supabase_url='https://rsxrhfbirrqpspesxrlt.supabase.co',
        supabase_key='eyJhbGciOiJIUzI1NiJ9.mock',
        supabase_transport=httpx.MockTransport(handler),
    )
    legacy_client = TestClient(legacy_app)
    assert legacy_client.post(
        '/api/auth/register-organization',
        json={'organization_name': 'LegOrg', 'email': 'leg@cloud.test', 'password': 'secret1234', 'display_name': 'Leg'},
    ).status_code == 201
    leg_req = captured_requests[-1]
    assert leg_req['headers']['apikey'] == 'eyJhbGciOiJIUzI1NiJ9.mock'
    assert leg_req['headers']['authorization'] == 'Bearer eyJhbGciOiJIUzI1NiJ9.mock'
