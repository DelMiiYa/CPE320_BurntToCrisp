-- BurningUpp / TeamWell Multi-Tenant SaaS Core Schema (Supabase PostgreSQL 17)
-- Migration 0001: Private helper schema, Organizations, Workspaces, Users, Sessions, Password Resets, Teams, Memberships, Invitations

create schema if not exists private;
revoke all on schema private from public;

create table if not exists public.organizations (
  id bigint generated always as identity primary key,
  name text not null check (length(trim(name)) between 1 and 120),
  plan text not null default 'trial' check (plan in ('trial', 'starter', 'pro')),
  plan_status text not null default 'active' check (plan_status in ('active', 'paused')),
  created_at timestamptz not null default now()
);

create table if not exists public.workspaces (
  id bigint generated always as identity primary key,
  organization_id bigint not null references public.organizations(id) on delete cascade,
  name text not null check (length(trim(name)) between 1 and 120),
  description text not null default '' check (length(description) <= 500),
  settings_json jsonb not null default '{"anonymity_threshold": 3, "timezone": "Asia/Bangkok", "checkin_policy": "daily"}'::jsonb,
  is_default boolean not null default false,
  created_at timestamptz not null default now(),
  unique (id, organization_id)
);

create table if not exists public.users (
  id bigint generated always as identity primary key,
  organization_id bigint not null references public.organizations(id) on delete cascade,
  auth_user_id uuid unique,
  email text not null unique check (length(email) <= 254 and email = lower(trim(email))),
  password_hash text not null,
  display_name text not null check (length(trim(display_name)) between 1 and 80),
  org_role text not null check (org_role in ('owner', 'member', 'platform_admin')),
  personal_goal text not null default '' check (length(personal_goal) <= 500),
  consent_analytics boolean not null default true,
  consent_updated_at timestamptz,
  deleted_at timestamptz,
  created_at timestamptz not null default now(),
  unique (id, organization_id)
);

create table if not exists public.sessions (
  token_hash text primary key,
  user_id bigint not null references public.users(id) on delete cascade,
  expires_at timestamptz not null,
  created_at timestamptz not null default now()
);

create table if not exists public.password_reset_tokens (
  token_hash text primary key,
  user_id bigint not null references public.users(id) on delete cascade,
  expires_at timestamptz not null,
  used_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.workspace_members (
  id bigint generated always as identity primary key,
  organization_id bigint not null,
  workspace_id bigint not null,
  user_id bigint not null,
  role text not null check (role in ('admin', 'leader', 'member')),
  created_at timestamptz not null default now(),
  unique (workspace_id, user_id),
  foreign key (workspace_id, organization_id) references public.workspaces(id, organization_id) on delete cascade,
  foreign key (user_id, organization_id) references public.users(id, organization_id) on delete cascade
);

create table if not exists public.teams (
  id bigint generated always as identity primary key,
  organization_id bigint not null references public.organizations(id) on delete cascade,
  workspace_id bigint not null,
  name text not null check (length(trim(name)) between 1 and 120),
  description text not null default '' check (length(description) <= 300),
  join_code text not null unique check (length(join_code) >= 12),
  is_archived boolean not null default false,
  created_at timestamptz not null default now(),
  unique (id, organization_id),
  foreign key (workspace_id, organization_id) references public.workspaces(id, organization_id) on delete cascade
);

create table if not exists public.memberships (
  organization_id bigint not null,
  team_id bigint not null,
  user_id bigint not null,
  role text not null check (role in ('manager', 'member')),
  joined_on text not null check (joined_on ~ '^\d{4}-\d{2}-\d{2}$'),
  unique (team_id, user_id),
  foreign key (team_id, organization_id) references public.teams(id, organization_id) on delete cascade,
  foreign key (user_id, organization_id) references public.users(id, organization_id) on delete cascade
);

create table if not exists public.invitations (
  id bigint generated always as identity primary key,
  organization_id bigint not null,
  workspace_id bigint not null,
  team_id bigint not null,
  code text not null unique check (length(code) >= 12),
  invited_email text check (invited_email is null or invited_email = lower(trim(invited_email))),
  role text not null default 'member' check (role in ('manager', 'member')),
  created_by bigint not null,
  expires_at timestamptz not null,
  max_uses integer not null default 1 check (max_uses between 1 and 100),
  use_count integer not null default 0 check (use_count >= 0),
  revoked_at timestamptz,
  created_at timestamptz not null default now(),
  foreign key (team_id, organization_id) references public.teams(id, organization_id) on delete cascade,
  foreign key (workspace_id, organization_id) references public.workspaces(id, organization_id) on delete cascade,
  foreign key (created_by, organization_id) references public.users(id, organization_id) on delete cascade
);
