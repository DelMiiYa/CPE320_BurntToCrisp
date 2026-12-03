-- BurningUpp / TeamWell Transactional Backend RPC Helpers
-- Migration 0004: Atomic PL/pgSQL RPCs callable ONLY by service_role (backend server)

create or replace function public.rpc_register_organization(
  p_org_name text,
  p_email text,
  p_password_hash text,
  p_display_name text,
  p_token_hash text,
  p_expires_at timestamptz,
  p_now timestamptz
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_org public.organizations%rowtype;
  v_ws public.workspaces%rowtype;
  v_user public.users%rowtype;
begin
  insert into public.organizations (name, plan, plan_status, created_at)
  values (p_org_name, 'trial', 'active', p_now)
  returning * into v_org;

  insert into public.workspaces (organization_id, name, description, is_default, created_at)
  values (v_org.id, p_org_name || ' · พื้นที่ทำงานหลัก', 'พื้นที่ทำงานเริ่มต้นขององค์กร', true, p_now)
  returning * into v_ws;

  insert into public.users (organization_id, email, password_hash, display_name, org_role, consent_analytics, consent_updated_at, created_at)
  values (v_org.id, p_email, p_password_hash, p_display_name, 'owner', true, p_now, p_now)
  returning * into v_user;

  insert into public.workspace_members (organization_id, workspace_id, user_id, role, created_at)
  values (v_org.id, v_ws.id, v_user.id, 'admin', p_now);

  insert into public.sessions (token_hash, user_id, expires_at, created_at)
  values (p_token_hash, v_user.id, p_expires_at, p_now);

  insert into public.audit_logs (organization_id, actor_user_id, action, resource_type, resource_id, metadata_json, created_at)
  values (v_org.id, v_user.id, 'auth.register_organization', 'organization', v_org.id::text, jsonb_build_object('workspace_id', v_ws.id), p_now);

  return jsonb_build_object(
    'user', jsonb_build_object(
      'id', v_user.id,
      'display_name', v_user.display_name,
      'email', v_user.email,
      'org_role', v_user.org_role
    ),
    'organization', jsonb_build_object(
      'id', v_org.id,
      'name', v_org.name,
      'plan', v_org.plan,
      'plan_status', v_org.plan_status
    ),
    'workspace_id', v_ws.id
  );
end;
$$;

create or replace function public.rpc_register_member(
  p_code text,
  p_email text,
  p_password_hash text,
  p_display_name text,
  p_joined_on text,
  p_token_hash text,
  p_expires_at timestamptz,
  p_now timestamptz
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_team public.teams%rowtype;
  v_inv public.invitations%rowtype;
  v_role text := 'member';
  v_user public.users%rowtype;
  v_org public.organizations%rowtype;
  v_inv_found boolean := false;
begin
  select * into v_team from public.teams where join_code = p_code and is_archived = false;
  if not found then
    select * into v_inv from public.invitations where code = p_code for update;
    if not found then
      raise exception 'INVALID_CODE' using errcode = 'P0002';
    end if;
    if v_inv.revoked_at is not null or v_inv.expires_at <= p_now or v_inv.use_count >= v_inv.max_uses then
      raise exception 'INVITATION_EXPIRED' using errcode = 'P0003';
    end if;
    if v_inv.invited_email is not null and v_inv.invited_email <> p_email then
      raise exception 'INVITATION_EMAIL_MISMATCH' using errcode = 'P0004';
    end if;
    select * into v_team from public.teams where id = v_inv.team_id and is_archived = false;
    if not found then
      raise exception 'INVALID_CODE' using errcode = 'P0002';
    end if;
    v_role := v_inv.role;
    v_inv_found := true;
  end if;

  select * into v_org from public.organizations where id = v_team.organization_id;

  insert into public.users (organization_id, email, password_hash, display_name, org_role, consent_analytics, consent_updated_at, created_at)
  values (v_team.organization_id, p_email, p_password_hash, p_display_name, 'member', true, p_now, p_now)
  returning * into v_user;

  insert into public.workspace_members (organization_id, workspace_id, user_id, role, created_at)
  values (v_team.organization_id, v_team.workspace_id, v_user.id, case when v_role = 'manager' then 'leader' else 'member' end, p_now)
  on conflict (workspace_id, user_id) do nothing;

  insert into public.memberships (organization_id, team_id, user_id, role, joined_on)
  values (v_team.organization_id, v_team.id, v_user.id, v_role, p_joined_on);

  if v_inv_found then
    update public.invitations set use_count = use_count + 1 where id = v_inv.id;
  end if;

  insert into public.sessions (token_hash, user_id, expires_at, created_at)
  values (p_token_hash, v_user.id, p_expires_at, p_now);

  insert into public.audit_logs (organization_id, actor_user_id, action, resource_type, resource_id, metadata_json, created_at)
  values (v_team.organization_id, v_user.id, 'auth.register_member', 'team', v_team.id::text, jsonb_build_object('role', v_role), p_now);

  return jsonb_build_object(
    'user', jsonb_build_object(
      'id', v_user.id,
      'display_name', v_user.display_name,
      'email', v_user.email,
      'org_role', v_user.org_role
    ),
    'organization', jsonb_build_object(
      'id', v_org.id,
      'name', v_org.name,
      'plan', v_org.plan,
      'plan_status', v_org.plan_status
    )
  );
end;
$$;

create or replace function public.rpc_create_team(
  p_org_id bigint,
  p_user_id bigint,
  p_workspace_id bigint,
  p_name text,
  p_description text,
  p_join_code text,
  p_joined_on text,
  p_now timestamptz
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_ws_id bigint := p_workspace_id;
  v_team public.teams%rowtype;
begin
  if v_ws_id is null then
    select id into v_ws_id from public.workspaces where organization_id = p_org_id order by is_default desc, id asc limit 1;
    if v_ws_id is null then
      insert into public.workspaces (organization_id, name, description, is_default, created_at)
      values (p_org_id, 'พื้นที่ทำงานหลัก', '', true, p_now)
      returning id into v_ws_id;
    end if;
  else
    if not exists (select 1 from public.workspaces where id = v_ws_id and organization_id = p_org_id) then
      raise exception 'WORKSPACE_NOT_FOUND' using errcode = 'P0002';
    end if;
  end if;

  insert into public.teams (organization_id, workspace_id, name, description, join_code, created_at)
  values (p_org_id, v_ws_id, p_name, coalesce(p_description, ''), p_join_code, p_now)
  returning * into v_team;

  insert into public.memberships (organization_id, team_id, user_id, role, joined_on)
  values (p_org_id, v_team.id, p_user_id, 'manager', p_joined_on);

  insert into public.audit_logs (organization_id, actor_user_id, action, resource_type, resource_id, metadata_json, created_at)
  values (p_org_id, p_user_id, 'team.create', 'team', v_team.id::text, jsonb_build_object('workspace_id', v_ws_id), p_now);

  return jsonb_build_object(
    'id', v_team.id,
    'workspace_id', v_team.workspace_id,
    'name', v_team.name,
    'description', v_team.description,
    'join_code', v_team.join_code
  );
end;
$$;

create or replace function public.rpc_join_team(
  p_org_id bigint,
  p_user_id bigint,
  p_user_email text,
  p_code text,
  p_joined_on text,
  p_now timestamptz
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_team public.teams%rowtype;
  v_inv public.invitations%rowtype;
  v_role text := 'member';
  v_inv_found boolean := false;
  v_existing_role text;
begin
  select * into v_team from public.teams where join_code = p_code and organization_id = p_org_id and is_archived = false;
  if not found then
    select * into v_inv from public.invitations where code = p_code and organization_id = p_org_id for update;
    if not found then
      raise exception 'INVALID_CODE' using errcode = 'P0002';
    end if;
    if v_inv.revoked_at is not null or v_inv.expires_at <= p_now or v_inv.use_count >= v_inv.max_uses then
      raise exception 'INVITATION_EXPIRED' using errcode = 'P0003';
    end if;
    if v_inv.invited_email is not null and v_inv.invited_email <> lower(trim(p_user_email)) then
      raise exception 'INVITATION_EMAIL_MISMATCH' using errcode = 'P0004';
    end if;
    select * into v_team from public.teams where id = v_inv.team_id and organization_id = p_org_id and is_archived = false;
    if not found then
      raise exception 'INVALID_CODE' using errcode = 'P0002';
    end if;
    v_role := v_inv.role;
    v_inv_found := true;
  end if;

  insert into public.workspace_members (organization_id, workspace_id, user_id, role, created_at)
  values (p_org_id, v_team.workspace_id, p_user_id, case when v_role = 'manager' then 'leader' else 'member' end, p_now)
  on conflict (workspace_id, user_id) do nothing;

  insert into public.memberships (organization_id, team_id, user_id, role, joined_on)
  values (p_org_id, v_team.id, p_user_id, v_role, p_joined_on)
  on conflict (team_id, user_id) do nothing;

  if v_inv_found then
    update public.invitations set use_count = use_count + 1 where id = v_inv.id;
  end if;

  select role into v_existing_role from public.memberships where team_id = v_team.id and user_id = p_user_id and organization_id = p_org_id;

  insert into public.audit_logs (organization_id, actor_user_id, action, resource_type, resource_id, metadata_json, created_at)
  values (p_org_id, p_user_id, 'team.join', 'team', v_team.id::text, jsonb_build_object('role', v_existing_role), p_now);

  return jsonb_build_object(
    'id', v_team.id,
    'workspace_id', v_team.workspace_id,
    'name', v_team.name,
    'description', v_team.description,
    'join_code', v_team.join_code,
    'membership_role', v_existing_role
  );
end;
$$;

create or replace function public.rpc_submit_assessment(
  p_org_id bigint,
  p_user_id bigint,
  p_team_id bigint,
  p_template_id bigint,
  p_schedule_id bigint,
  p_score double precision,
  p_exhaustion double precision,
  p_cynicism double precision,
  p_inefficacy double precision,
  p_risk_level text,
  p_validation_status text,
  p_answers jsonb,
  p_now timestamptz
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_row public.assessments%rowtype;
  v_idx integer;
  v_dim text;
  v_qid bigint;
  v_val integer;
begin
  insert into public.assessments (
    user_id, organization_id, team_id, template_id, schedule_id,
    score, exhaustion_score, cynicism_score, inefficacy_score,
    risk_level, validation_status, answers_json, created_at
  ) values (
    p_user_id, p_org_id, p_team_id, p_template_id, p_schedule_id,
    p_score, p_exhaustion, p_cynicism, p_inefficacy,
    p_risk_level, coalesce(p_validation_status, 'pending_validation'), p_answers, p_now
  ) returning * into v_row;

  for v_idx in 0..11 loop
    v_val := (p_answers ->> v_idx)::integer;
    v_dim := case when v_idx < 4 then 'exhaustion' when v_idx < 8 then 'cynicism' else 'inefficacy' end;
    select id into v_qid from public.assessment_questions
      where template_id = p_template_id and question_order = v_idx + 1 limit 1;
    insert into public.assessment_responses (assessment_id, question_id, question_order, dimension, answer_value)
    values (v_row.id, v_qid, v_idx + 1, v_dim, v_val);
  end loop;

  insert into public.audit_logs (organization_id, actor_user_id, action, resource_type, resource_id, metadata_json, created_at)
  values (p_org_id, p_user_id, 'assessment.submit', 'assessment', v_row.id::text, jsonb_build_object('team_id', p_team_id), p_now);

  return jsonb_build_object(
    'id', v_row.id,
    'team_id', v_row.team_id,
    'template_id', v_row.template_id,
    'schedule_id', v_row.schedule_id,
    'score', v_row.score,
    'exhaustion_score', v_row.exhaustion_score,
    'cynicism_score', v_row.cynicism_score,
    'inefficacy_score', v_row.inefficacy_score,
    'risk_level', v_row.risk_level,
    'validation_status', v_row.validation_status,
    'created_at', v_row.created_at
  );
end;
$$;

create or replace function public.rpc_confirm_password_reset(
  p_token_hash text,
  p_new_password_hash text,
  p_now timestamptz
)
returns boolean
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_uid bigint;
  v_org_id bigint;
begin
  select user_id into v_uid
  from public.password_reset_tokens
  where token_hash = p_token_hash
    and used_at is null
    and expires_at > p_now
  for update;

  if v_uid is null then
    return false;
  end if;

  update public.password_reset_tokens set used_at = p_now where token_hash = p_token_hash;
  update public.users set password_hash = p_new_password_hash where id = v_uid returning organization_id into v_org_id;
  update public.sessions set expires_at = p_now where user_id = v_uid;

  insert into public.audit_logs (organization_id, actor_user_id, action, resource_type, resource_id, metadata_json, created_at)
  values (v_org_id, v_uid, 'auth.password_reset_completed', 'user', v_uid::text, '{}'::jsonb, p_now);

  return true;
end;
$$;

revoke all on function public.rpc_register_organization(text, text, text, text, text, timestamptz, timestamptz) from public, anon, authenticated;
revoke all on function public.rpc_register_member(text, text, text, text, text, text, timestamptz, timestamptz) from public, anon, authenticated;
revoke all on function public.rpc_create_team(bigint, bigint, bigint, text, text, text, text, timestamptz) from public, anon, authenticated;
revoke all on function public.rpc_join_team(bigint, bigint, text, text, text, timestamptz) from public, anon, authenticated;
revoke all on function public.rpc_submit_assessment(bigint, bigint, bigint, bigint, bigint, double precision, double precision, double precision, double precision, text, text, jsonb, timestamptz) from public, anon, authenticated;
revoke all on function public.rpc_confirm_password_reset(text, text, timestamptz) from public, anon, authenticated;

grant execute on function public.rpc_register_organization(text, text, text, text, text, timestamptz, timestamptz) to service_role;
grant execute on function public.rpc_register_member(text, text, text, text, text, text, timestamptz, timestamptz) to service_role;
grant execute on function public.rpc_create_team(bigint, bigint, bigint, text, text, text, text, timestamptz) to service_role;
grant execute on function public.rpc_join_team(bigint, bigint, text, text, text, timestamptz) to service_role;
grant execute on function public.rpc_submit_assessment(bigint, bigint, bigint, bigint, bigint, double precision, double precision, double precision, double precision, text, text, jsonb, timestamptz) to service_role;
grant execute on function public.rpc_confirm_password_reset(text, text, timestamptz) to service_role;
