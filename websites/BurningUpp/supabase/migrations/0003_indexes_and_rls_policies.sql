-- BurningUpp / TeamWell Indexes, Least-Privilege Grants, Private Helper Functions, and Row-Level Security
-- Migration 0003

-- ---------------------------------------------------------------------------
-- 1. Indexes for all Foreign Keys and Multi-Tenant / RLS Lookups
-- ---------------------------------------------------------------------------
create index if not exists idx_workspaces_org on public.workspaces (organization_id);
create index if not exists idx_users_org on public.users (organization_id);
create index if not exists idx_users_auth_uid on public.users (auth_user_id) where auth_user_id is not null;
create index if not exists idx_sessions_user on public.sessions (user_id);
create index if not exists idx_sessions_expires on public.sessions (expires_at);
create index if not exists idx_reset_tokens_user on public.password_reset_tokens (user_id);
create index if not exists idx_workspace_members_org_user on public.workspace_members (organization_id, user_id);
create index if not exists idx_teams_org_ws on public.teams (organization_id, workspace_id);
create index if not exists idx_memberships_org_user on public.memberships (organization_id, user_id);
create index if not exists idx_memberships_team on public.memberships (team_id);
create index if not exists idx_invitations_org_team on public.invitations (organization_id, team_id);
create index if not exists idx_invitations_workspace on public.invitations (workspace_id);
create index if not exists idx_invitations_created_by on public.invitations (created_by);
create index if not exists idx_checkins_org_date on public.checkins (organization_id, date);
create index if not exists idx_checkins_user_date on public.checkins (user_id, date desc);
create index if not exists idx_assessment_templates_org on public.assessment_templates (organization_id) where organization_id is not null;
create index if not exists idx_assessment_questions_tpl on public.assessment_questions (template_id, question_order);
create index if not exists idx_assessment_schedules_team on public.assessment_schedules (organization_id, team_id);
create index if not exists idx_assessment_schedules_tpl on public.assessment_schedules (template_id);
create index if not exists idx_assessment_schedules_creator on public.assessment_schedules (created_by);
create index if not exists idx_assessments_user_org on public.assessments (user_id, organization_id, created_at desc);
create index if not exists idx_assessments_team_org on public.assessments (team_id, organization_id, created_at desc);
create index if not exists idx_assessments_tpl on public.assessments (template_id) where template_id is not null;
create index if not exists idx_assessments_sched on public.assessments (schedule_id) where schedule_id is not null;
create index if not exists idx_assessment_responses_ass on public.assessment_responses (assessment_id);
create index if not exists idx_assessment_responses_q on public.assessment_responses (question_id) where question_id is not null;
create index if not exists idx_followups_org_team on public.followups (organization_id, team_id, created_at desc);
create index if not exists idx_followups_created_by on public.followups (created_by);
create index if not exists idx_team_reports_org_team on public.team_reports (organization_id, team_id, period_type, period_key);
create index if not exists idx_team_reports_gen_by on public.team_reports (generated_by);
create index if not exists idx_audit_logs_org_created on public.audit_logs (organization_id, created_at desc);
create index if not exists idx_audit_logs_actor on public.audit_logs (actor_user_id) where actor_user_id is not null;

-- ---------------------------------------------------------------------------
-- 2. Private Security-Definer Helper Functions (Unexposed via Data API)
-- ---------------------------------------------------------------------------
create or replace function private.current_app_user_id()
returns bigint
language sql
stable
security definer
set search_path = ''
as $$
  select id from public.users
  where auth_user_id = (select auth.uid())
    and deleted_at is null
  limit 1;
$$;

create or replace function private.current_user_org_id()
returns bigint
language sql
stable
security definer
set search_path = ''
as $$
  select organization_id from public.users
  where auth_user_id = (select auth.uid())
    and deleted_at is null
  limit 1;
$$;

create or replace function private.is_org_owner(target_org_id bigint)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.users
    where auth_user_id = (select auth.uid())
      and deleted_at is null
      and organization_id = target_org_id
      and org_role = 'owner'
  );
$$;

create or replace function private.is_team_member(target_team_id bigint)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.users u
    join public.teams t on t.id = target_team_id and t.organization_id = u.organization_id
    where u.auth_user_id = (select auth.uid())
      and u.deleted_at is null
      and (
        u.org_role = 'owner'
        or exists (
          select 1 from public.memberships m
          where m.team_id = target_team_id
            and m.user_id = u.id
            and m.organization_id = u.organization_id
        )
      )
  );
$$;

create or replace function private.can_manage_team(target_team_id bigint)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.users u
    join public.teams t on t.id = target_team_id and t.organization_id = u.organization_id
    where u.auth_user_id = (select auth.uid())
      and u.deleted_at is null
      and (
        u.org_role = 'owner'
        or exists (
          select 1 from public.memberships m
          where m.team_id = target_team_id
            and m.user_id = u.id
            and m.organization_id = u.organization_id
            and m.role = 'manager'
        )
      )
  );
$$;

grant usage on schema private to authenticated, service_role;
revoke all on all functions in schema private from public, anon;
grant execute on function private.current_app_user_id() to authenticated, service_role;
grant execute on function private.current_user_org_id() to authenticated, service_role;
grant execute on function private.is_org_owner(bigint) to authenticated, service_role;
grant execute on function private.is_team_member(bigint) to authenticated, service_role;
grant execute on function private.can_manage_team(bigint) to authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 3. Enable Row Level Security on All Public Tables
-- ---------------------------------------------------------------------------
alter table public.organizations enable row level security;
alter table public.workspaces enable row level security;
alter table public.users enable row level security;
alter table public.sessions enable row level security;
alter table public.password_reset_tokens enable row level security;
alter table public.workspace_members enable row level security;
alter table public.teams enable row level security;
alter table public.memberships enable row level security;
alter table public.invitations enable row level security;
alter table public.checkins enable row level security;
alter table public.assessment_templates enable row level security;
alter table public.assessment_questions enable row level security;
alter table public.assessment_schedules enable row level security;
alter table public.assessments enable row level security;
alter table public.assessment_responses enable row level security;
alter table public.followups enable row level security;
alter table public.team_reports enable row level security;
alter table public.audit_logs enable row level security;

-- Revoke anon privileges from all public tables
revoke all on all tables in schema public from anon;

-- Least-privilege table grants for authenticated (all enforced by RLS below)
grant select, update on public.organizations to authenticated;
grant select, insert, update on public.workspaces to authenticated;
grant select, update on public.users to authenticated;
grant select on public.workspace_members to authenticated;
grant select, insert, update, delete on public.teams to authenticated;
grant select, insert, update on public.memberships to authenticated;
grant select, insert, update on public.invitations to authenticated;
grant select, insert, update on public.checkins to authenticated;
grant select on public.assessment_templates to authenticated;
grant select on public.assessment_questions to authenticated;
grant select, insert on public.assessment_schedules to authenticated;
grant select, insert on public.assessments to authenticated;
grant select, insert on public.assessment_responses to authenticated;
grant select, insert, update on public.followups to authenticated;
grant select, insert on public.team_reports to authenticated;
grant select on public.audit_logs to authenticated;
grant all on all tables in schema public to service_role;
grant usage, select on all sequences in schema public to service_role, authenticated;

-- ---------------------------------------------------------------------------
-- 4. Granular RLS Policies
-- ---------------------------------------------------------------------------

-- organizations
create policy "org_select_own" on public.organizations
  for select to authenticated
  using (id = (select private.current_user_org_id()));

create policy "org_update_owner" on public.organizations
  for update to authenticated
  using ((select private.is_org_owner(id)))
  with check ((select private.is_org_owner(id)));

-- workspaces
create policy "workspace_select_org" on public.workspaces
  for select to authenticated
  using (organization_id = (select private.current_user_org_id()));

create policy "workspace_insert_owner" on public.workspaces
  for insert to authenticated
  with check ((select private.is_org_owner(organization_id)));

create policy "workspace_update_owner" on public.workspaces
  for update to authenticated
  using ((select private.is_org_owner(organization_id)))
  with check ((select private.is_org_owner(organization_id)));

-- users (strictly own row only via auth_user_id)
create policy "users_select_self" on public.users
  for select to authenticated
  using (auth_user_id = (select auth.uid()) and deleted_at is null);

create policy "users_update_self" on public.users
  for update to authenticated
  using (auth_user_id = (select auth.uid()) and deleted_at is null)
  with check (auth_user_id = (select auth.uid()) and deleted_at is null);

-- sessions & password_reset_tokens: backend service_role only (no policies for anon/authenticated -> deny all)
create policy "sessions_deny_authenticated" on public.sessions
  for all to authenticated
  using (false)
  with check (false);

create policy "reset_tokens_deny_authenticated" on public.password_reset_tokens
  for all to authenticated
  using (false)
  with check (false);

-- workspace_members
create policy "workspace_members_select_own_org" on public.workspace_members
  for select to authenticated
  using (
    user_id = (select private.current_app_user_id())
    or (select private.is_org_owner(organization_id))
  );

-- teams
create policy "teams_select_member_or_owner" on public.teams
  for select to authenticated
  using ((select private.is_team_member(id)));

create policy "teams_insert_owner" on public.teams
  for insert to authenticated
  with check ((select private.is_org_owner(organization_id)));

create policy "teams_update_leader" on public.teams
  for update to authenticated
  using ((select private.can_manage_team(id)))
  with check ((select private.can_manage_team(id)));

create policy "teams_delete_owner" on public.teams
  for delete to authenticated
  using ((select private.is_org_owner(organization_id)));

-- memberships
create policy "memberships_select_scoped" on public.memberships
  for select to authenticated
  using (
    user_id = (select private.current_app_user_id())
    or (select private.can_manage_team(team_id))
  );

create policy "memberships_update_owner" on public.memberships
  for update to authenticated
  using ((select private.is_org_owner(organization_id)))
  with check ((select private.is_org_owner(organization_id)));

-- invitations
create policy "invitations_select_leader" on public.invitations
  for select to authenticated
  using ((select private.can_manage_team(team_id)));

create policy "invitations_insert_leader" on public.invitations
  for insert to authenticated
  with check ((select private.can_manage_team(team_id)));

create policy "invitations_update_leader" on public.invitations
  for update to authenticated
  using ((select private.can_manage_team(team_id)))
  with check ((select private.can_manage_team(team_id)));

-- checkins (STRICTLY PERSONAL — owners, managers, and platform admins CANNOT read rows directly)
create policy "checkins_select_own" on public.checkins
  for select to authenticated
  using (user_id = (select private.current_app_user_id()));

create policy "checkins_insert_own" on public.checkins
  for insert to authenticated
  with check (
    user_id = (select private.current_app_user_id())
    and organization_id = (select private.current_user_org_id())
  );

create policy "checkins_update_own" on public.checkins
  for update to authenticated
  using (user_id = (select private.current_app_user_id()))
  with check (user_id = (select private.current_app_user_id()));

-- assessment_templates & questions
create policy "assessment_templates_select_scoped" on public.assessment_templates
  for select to authenticated
  using (
    is_active = true
    and (organization_id is null or organization_id = (select private.current_user_org_id()))
  );

create policy "assessment_questions_select_scoped" on public.assessment_questions
  for select to authenticated
  using (
    exists (
      select 1 from public.assessment_templates t
      where t.id = template_id
        and t.is_active = true
        and (t.organization_id is null or t.organization_id = (select private.current_user_org_id()))
    )
  );

-- assessment_schedules
create policy "assessment_schedules_select_member" on public.assessment_schedules
  for select to authenticated
  using ((select private.is_team_member(team_id)));

create policy "assessment_schedules_insert_leader" on public.assessment_schedules
  for insert to authenticated
  with check ((select private.can_manage_team(team_id)));

-- assessments & assessment_responses (STRICTLY PERSONAL)
create policy "assessments_select_own" on public.assessments
  for select to authenticated
  using (user_id = (select private.current_app_user_id()));

create policy "assessments_insert_own" on public.assessments
  for insert to authenticated
  with check (
    user_id = (select private.current_app_user_id())
    and organization_id = (select private.current_user_org_id())
  );

create policy "assessment_responses_select_own" on public.assessment_responses
  for select to authenticated
  using (
    exists (
      select 1 from public.assessments a
      where a.id = assessment_id
        and a.user_id = (select private.current_app_user_id())
    )
  );

create policy "assessment_responses_insert_own" on public.assessment_responses
  for insert to authenticated
  with check (
    exists (
      select 1 from public.assessments a
      where a.id = assessment_id
        and a.user_id = (select private.current_app_user_id())
    )
  );

-- followups (Team Leaders & Owners)
create policy "followups_select_leader" on public.followups
  for select to authenticated
  using ((select private.can_manage_team(team_id)));

create policy "followups_insert_leader" on public.followups
  for insert to authenticated
  with check ((select private.can_manage_team(team_id)));

create policy "followups_update_leader" on public.followups
  for update to authenticated
  using ((select private.can_manage_team(team_id)))
  with check ((select private.can_manage_team(team_id)));

-- team_reports (Team Leaders & Owners)
create policy "team_reports_select_leader" on public.team_reports
  for select to authenticated
  using ((select private.can_manage_team(team_id)));

create policy "team_reports_insert_leader" on public.team_reports
  for insert to authenticated
  with check ((select private.can_manage_team(team_id)));

-- audit_logs (Org Owners view own org audit trail only)
create policy "audit_logs_select_owner" on public.audit_logs
  for select to authenticated
  using (organization_id is not null and (select private.is_org_owner(organization_id)));
