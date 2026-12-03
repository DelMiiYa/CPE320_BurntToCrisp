-- BurningUpp / TeamWell Well-being Modules & Security Audit Schema
-- Migration 0002: Mood Entries, Configurable Assessment System, Follow-ups, Team Reports, Audit Logs

create table if not exists public.checkins (
  id bigint generated always as identity primary key,
  organization_id bigint not null,
  user_id bigint not null,
  date text not null check (date ~ '^\d{4}-\d{2}-\d{2}$'),
  mood integer not null check (mood between 0 and 4),
  mood_tags jsonb not null default '[]'::jsonb,
  activity text not null default '' check (length(activity) <= 200),
  private_note text not null default '' check (length(private_note) <= 2000),
  updated_at timestamptz not null default now(),
  unique (user_id, date),
  foreign key (user_id, organization_id) references public.users(id, organization_id) on delete cascade
);

create table if not exists public.assessment_templates (
  id bigint generated always as identity primary key,
  organization_id bigint references public.organizations(id) on delete cascade,
  code text not null unique,
  title text not null check (length(trim(title)) between 1 and 160),
  description text not null default '',
  source_notice text not null,
  validation_status text not null default 'pending_validation' check (validation_status in ('pending_validation', 'validated')),
  frequency_days integer not null default 14 check (frequency_days between 1 and 365),
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

create table if not exists public.assessment_questions (
  id bigint generated always as identity primary key,
  template_id bigint not null references public.assessment_templates(id) on delete cascade,
  question_order integer not null check (question_order >= 1),
  dimension text not null check (dimension in ('exhaustion', 'cynicism', 'inefficacy')),
  text text not null check (length(trim(text)) between 1 and 500),
  min_value integer not null default 0,
  max_value integer not null default 4,
  unique (template_id, question_order)
);

create table if not exists public.assessment_schedules (
  id bigint generated always as identity primary key,
  organization_id bigint not null,
  team_id bigint not null,
  template_id bigint not null references public.assessment_templates(id) on delete cascade,
  title text not null check (length(trim(title)) between 1 and 160),
  cadence text not null default 'monthly' check (cadence in ('weekly', 'biweekly', 'monthly', 'quarterly')),
  due_date text not null check (due_date ~ '^\d{4}-\d{2}-\d{2}$'),
  created_by bigint not null,
  created_at timestamptz not null default now(),
  foreign key (team_id, organization_id) references public.teams(id, organization_id) on delete cascade,
  foreign key (created_by, organization_id) references public.users(id, organization_id) on delete cascade
);

create table if not exists public.assessments (
  id bigint generated always as identity primary key,
  user_id bigint not null,
  organization_id bigint not null,
  team_id bigint not null,
  template_id bigint references public.assessment_templates(id) on delete set null,
  schedule_id bigint references public.assessment_schedules(id) on delete set null,
  score double precision not null check (score >= 0 and score <= 4),
  exhaustion_score double precision not null check (exhaustion_score >= 0 and exhaustion_score <= 4),
  cynicism_score double precision not null check (cynicism_score >= 0 and cynicism_score <= 4),
  inefficacy_score double precision not null check (inefficacy_score >= 0 and inefficacy_score <= 4),
  risk_level text not null check (risk_level in ('low', 'moderate', 'high')),
  validation_status text not null default 'pending_validation' check (validation_status in ('pending_validation', 'validated')),
  answers_json jsonb not null,
  created_at timestamptz not null default now(),
  foreign key (user_id, organization_id) references public.users(id, organization_id) on delete cascade,
  foreign key (team_id, organization_id) references public.teams(id, organization_id) on delete cascade
);

create table if not exists public.assessment_responses (
  id bigint generated always as identity primary key,
  assessment_id bigint not null references public.assessments(id) on delete cascade,
  question_id bigint references public.assessment_questions(id) on delete set null,
  question_order integer not null,
  dimension text not null check (dimension in ('exhaustion', 'cynicism', 'inefficacy')),
  answer_value integer not null check (answer_value between 0 and 4)
);

create table if not exists public.followups (
  id bigint generated always as identity primary key,
  organization_id bigint not null,
  team_id bigint not null,
  subject_user_id bigint,
  created_by bigint not null,
  scope text not null default 'member' check (scope in ('team', 'member')),
  category text not null default 'general' check (category in ('general', 'workload_review', 'wellbeing_activity', 'feedback_collection', 'counseling_referral')),
  action text not null check (length(trim(action)) between 1 and 1000),
  target_date text check (target_date is null or target_date ~ '^\d{4}-\d{2}-\d{2}$'),
  status text not null check (status in ('open', 'in_progress', 'done')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (team_id, organization_id) references public.teams(id, organization_id) on delete cascade,
  foreign key (created_by, organization_id) references public.users(id, organization_id) on delete cascade
);

create table if not exists public.team_reports (
  id bigint generated always as identity primary key,
  organization_id bigint not null,
  team_id bigint not null,
  period_type text not null check (period_type in ('weekly', 'monthly')),
  period_key text not null check (length(trim(period_key)) between 4 and 32),
  payload_json jsonb not null,
  generated_by bigint not null,
  created_at timestamptz not null default now(),
  foreign key (team_id, organization_id) references public.teams(id, organization_id) on delete cascade,
  foreign key (generated_by, organization_id) references public.users(id, organization_id) on delete cascade
);

create table if not exists public.audit_logs (
  id bigint generated always as identity primary key,
  organization_id bigint references public.organizations(id) on delete set null,
  actor_user_id bigint,
  action text not null check (length(trim(action)) between 1 and 120),
  resource_type text not null check (length(trim(resource_type)) between 1 and 80),
  resource_id text,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

-- Seed default configurable burnout screening template (Pending Clinical Validation)
insert into public.assessment_templates (
  code,
  title,
  description,
  source_notice,
  validation_status,
  frequency_days,
  is_active
) values (
  'burningupp_v1_pending',
  'แบบประเมินคัดกรองสุขภาวะและความเสี่ยงภาวะหมดไฟ (12 ข้อ · 3 มิติ)',
  'ประเมินความเหนื่อยล้าทางอารมณ์ ความรู้สึกเหินห่างต่องาน และความรู้สึกด้อยประสิทธิภาพ สเกล 0–4',
  'เกณฑ์คะแนนและชุดคำถามฉบับนี้ใช้เพื่อการคัดกรองและดูแลตนเองเบื้องต้น (Pending Validation — รอการรับรองเกณฑ์ทางวิชาการ/คลินิกเพิ่มเติม) ไม่ใช่การวินิจฉัยทางการแพทย์',
  'pending_validation',
  14,
  true
) on conflict (code) do nothing;

with tpl as (
  select id from public.assessment_templates where code = 'burningupp_v1_pending' limit 1
)
insert into public.assessment_questions (template_id, question_order, dimension, text, min_value, max_value)
select tpl.id, q.ord, q.dim, q.txt, 0, 4
from tpl
cross join (
  values
    (1, 'exhaustion', 'ฉันรู้สึกหมดพลังหรือเหนื่อยล้าทางอารมณ์จากการทำงาน'),
    (2, 'exhaustion', 'ฉันรู้สึกหมดแรงเมื่อต้องตื่นไปเผชิญงานในวันใหม่'),
    (3, 'exhaustion', 'การทำงานทั้งวันทำให้ฉันรู้สึกหมดพลังจนแทบทำอะไรต่อไม่ไหว'),
    (4, 'exhaustion', 'ฉันรู้สึกเหนื่อยล้าเกินกว่าจะรับมือกับปัญหาใหม่ๆ ในที่ทำงาน'),
    (5, 'cynicism', 'ฉันรู้สึกเหินห่างและมีความผูกพันกับงานลดลงเรื่อยๆ'),
    (6, 'cynicism', 'ฉันเริ่มหมดใจหรือมองคุณค่าของงานที่ทำในแง่ลบ'),
    (7, 'cynicism', 'ฉันรู้สึกเหนื่อยหน่ายและอยากทำงานให้เสร็จๆ ไปโดยไม่ใส่ใจเหมือนเดิม'),
    (8, 'cynicism', 'ฉันสงสัยว่างานที่ทำอยู่นี้มีความหมายหรือสร้างประโยชน์จริงหรือไม่'),
    (9, 'inefficacy', 'ฉันรู้สึกว่าความสามารถและประสิทธิภาพในการทำงานของฉันลดลง'),
    (10, 'inefficacy', 'ฉันรู้สึกทำงานได้ไม่สำเร็จตามเป้าหมายเหมือนที่เคยทำได้'),
    (11, 'inefficacy', 'ฉันไม่มั่นใจในความสามารถหรือการตัดสินใจของตนเองในที่ทำงาน'),
    (12, 'inefficacy', 'ฉันรู้สึกว่าผลงานของตนเองไม่ได้สร้างความแตกต่างหรือมีคุณค่าเท่าเดิม')
) as q(ord, dim, txt)
on conflict (template_id, question_order) do nothing;
