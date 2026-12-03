-- BurningUpp / TeamWell Composite FK Covering Indexes & Missing Primary Key Fix
-- Migration 0005: Addresses Supabase performance advisor findings (0001_unindexed_foreign_keys & 0004_no_primary_key)

alter table public.memberships
  drop constraint if exists memberships_team_id_user_id_key,
  add primary key (team_id, user_id);

create index if not exists idx_assessment_schedules_creator_org on public.assessment_schedules (created_by, organization_id);
create index if not exists idx_assessment_schedules_team_org on public.assessment_schedules (team_id, organization_id);
create index if not exists idx_checkins_user_org on public.checkins (user_id, organization_id);
create index if not exists idx_followups_creator_org on public.followups (created_by, organization_id);
create index if not exists idx_followups_team_org on public.followups (team_id, organization_id);
create index if not exists idx_invitations_creator_org on public.invitations (created_by, organization_id);
create index if not exists idx_invitations_team_org on public.invitations (team_id, organization_id);
create index if not exists idx_invitations_ws_org on public.invitations (workspace_id, organization_id);
create index if not exists idx_memberships_team_org on public.memberships (team_id, organization_id);
create index if not exists idx_memberships_user_org on public.memberships (user_id, organization_id);
create index if not exists idx_team_reports_gen_org on public.team_reports (generated_by, organization_id);
create index if not exists idx_team_reports_team_org on public.team_reports (team_id, organization_id);
create index if not exists idx_teams_ws_org on public.teams (workspace_id, organization_id);
create index if not exists idx_workspace_members_user_org on public.workspace_members (user_id, organization_id);
create index if not exists idx_workspace_members_ws_org on public.workspace_members (workspace_id, organization_id);
