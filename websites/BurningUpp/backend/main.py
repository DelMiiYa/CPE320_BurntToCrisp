from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, ValidationInfo, field_validator

UTC = timezone.utc
BANGKOK = timezone(timedelta(hours=7))
COOKIE = 'burningupp_session'
SESSION_SECONDS = 7 * 24 * 60 * 60
PASSWORD_ITERATIONS = int(os.environ.get('PASSWORD_ITERATIONS', '1000'))
FOLLOWUP_CATEGORIES = ('general', 'workload_review', 'wellbeing_activity', 'feedback_collection', 'counseling_referral')

DISCLAIMER = (
    'ค่าเฉลี่ยเป็นความรู้สึกที่รายงานเอง 0–4 จากเช็กอิน ไม่ใช่คะแนน burnout หรือการวินิจฉัย '
    'นับเฉพาะสมาชิกปัจจุบันและเช็กอินตั้งแต่วันที่เข้าทีม '
    'สัญญาณความรู้สึกต่ำใช้เช็กอินล่าสุดวันนี้หรือเมื่อวานที่มีค่าไม่เกิน 1 '
    'สัญญาณขาดเช็กอิน 3 วันใช้สมาชิกที่เข้าทีมตั้งแต่วันนี้ลบ 2 วันและไม่มีเช็กอินใน 3 วันล่าสุด '
    'สัญญาณใช้เพื่อเริ่มพูดคุยและติดตามโดยมนุษย์'
)

ASSESSMENT_SOURCE_NOTICE = (
    'เครื่องมือคัดกรองสุขภาวะและความเสี่ยงภาวะหมดไฟเบื้องต้น (12 ข้อ · 3 มิติ) — '
    'เกณฑ์คะแนนและคำถามอยู่ระหว่างรอการตรวจสอบรับรอง (Pending Validation) '
    'ใช้เพื่อการสำรวจและดูแลตนเองเท่านั้น ไม่ใช่การวินิจฉัยทางการแพทย์'
)

ASSESSMENT_QUESTIONS = [
    {'id': 1, 'dimension': 'exhaustion', 'text': 'ฉันรู้สึกหมดพลังหรือเหนื่อยล้าทางอารมณ์จากการทำงาน'},
    {'id': 2, 'dimension': 'exhaustion', 'text': 'ฉันรู้สึกหมดแรงเมื่อต้องตื่นไปเผชิญงานในวันใหม่'},
    {'id': 3, 'dimension': 'exhaustion', 'text': 'การทำงานทั้งวันทำให้ฉันรู้สึกหมดพลังจนแทบทำอะไรต่อไม่ไหว'},
    {'id': 4, 'dimension': 'exhaustion', 'text': 'ฉันรู้สึกเหนื่อยล้าเกินกว่าจะรับมือกับปัญหาใหม่ๆ ในที่ทำงาน'},
    {'id': 5, 'dimension': 'cynicism', 'text': 'ฉันรู้สึกเหินห่างและมีความผูกพันกับงานลดลงเรื่อยๆ'},
    {'id': 6, 'dimension': 'cynicism', 'text': 'ฉันเริ่มหมดใจหรือมองคุณค่าของงานที่ทำในแง่ลบ'},
    {'id': 7, 'dimension': 'cynicism', 'text': 'ฉันรู้สึกเหนื่อยหน่ายและอยากทำงานให้เสร็จๆ ไปโดยไม่ใส่ใจเหมือนเดิม'},
    {'id': 8, 'dimension': 'cynicism', 'text': 'ฉันสงสัยว่างานที่ทำอยู่นี้มีความหมายหรือสร้างประโยชน์จริงหรือไม่'},
    {'id': 9, 'dimension': 'inefficacy', 'text': 'ฉันรู้สึกว่าความสามารถและประสิทธิภาพในการทำงานของฉันลดลง'},
    {'id': 10, 'dimension': 'inefficacy', 'text': 'ฉันรู้สึกทำงานได้ไม่สำเร็จตามเป้าหมายเหมือนที่เคยทำได้'},
    {'id': 11, 'dimension': 'inefficacy', 'text': 'ฉันไม่มั่นใจในความสามารถหรือการตัดสินใจของตนเองในที่ทำงาน'},
    {'id': 12, 'dimension': 'inefficacy', 'text': 'ฉันรู้สึกว่าผลงานของตนเองไม่ได้สร้างความแตกต่างหรือมีคุณค่าเท่าเดิม'},
]

ASSESSMENT_SCALE = [
    {'value': 0, 'label': 'ไม่เคย'},
    {'value': 1, 'label': 'นานๆ ครั้ง'},
    {'value': 2, 'label': 'บางครั้ง'},
    {'value': 3, 'label': 'บ่อยครั้ง'},
    {'value': 4, 'label': 'เป็นประจำ'},
]

WELLBEING_RESOURCES = [
    {
        'id': 'breathing-reset',
        'title': 'พักหายใจ 4-7-8 (2 นาที)',
        'category': 'ผ่อนคลายเร่งด่วน',
        'summary': 'หายใจเข้า 4 วินาที กลั้น 7 วินาที และผ่อนออกช้าๆ 8 วินาที ช่วยลดความตึงเครียดระหว่างวัน',
    },
    {
        'id': 'workload-sync',
        'title': 'จัดลำดับความสำคัญกับหัวหน้าทีม',
        'category': 'การสื่อสารในทีม',
        'summary': 'เมื่อรู้สึกงานล้นมือ ให้ระบุ 1–2 งานสำคัญที่สุดและขอทบทวนกำหนดส่งร่วมกับหัวหน้าทีม',
    },
    {
        'id': 'mental-health-hotline',
        'title': 'สายด่วนสุขภาพจิต 1323 (กรมสุขภาพจิต)',
        'category': 'คำปรึกษาผู้เชี่ยวชาญ',
        'summary': 'ให้บริการคำปรึกษาฟรีตลอด 24 ชั่วโมงสำหรับผู้ที่ต้องการพูดคุยกับผู้เชี่ยวชาญด้านสุขภาพจิต',
    },
]

SCHEMA = '''
CREATE TABLE IF NOT EXISTS organizations (
 id INTEGER PRIMARY KEY,
 name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 120),
 plan TEXT NOT NULL DEFAULT 'trial' CHECK(plan IN ('trial','starter','pro')),
 plan_status TEXT NOT NULL DEFAULT 'active' CHECK(plan_status IN ('active','paused')),
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workspaces (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
 name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 120),
 description TEXT NOT NULL DEFAULT '' CHECK(length(description) <= 500),
 settings_json TEXT NOT NULL DEFAULT '{"anonymity_threshold":3,"timezone":"Asia/Bangkok","checkin_policy":"daily"}',
 is_default INTEGER NOT NULL DEFAULT 0 CHECK(is_default IN (0,1)),
 created_at TEXT NOT NULL,
 UNIQUE(id, organization_id)
);
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
 email TEXT NOT NULL UNIQUE CHECK(length(email)<=254 AND email=lower(trim(email))),
 password_hash TEXT NOT NULL,
 display_name TEXT NOT NULL CHECK(length(trim(display_name)) BETWEEN 1 AND 80),
 org_role TEXT NOT NULL CHECK(org_role IN ('owner','member','platform_admin')),
 personal_goal TEXT NOT NULL DEFAULT '' CHECK(length(personal_goal)<=500),
 consent_analytics INTEGER NOT NULL DEFAULT 1 CHECK(consent_analytics IN (0,1)),
 consent_updated_at TEXT,
 deleted_at TEXT,
 created_at TEXT NOT NULL,
 UNIQUE(id,organization_id)
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS password_reset_tokens (
 token_hash TEXT PRIMARY KEY,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires_at TEXT NOT NULL,
 used_at TEXT,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workspace_members (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER NOT NULL,
 workspace_id INTEGER NOT NULL,
 user_id INTEGER NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('admin','leader','member')),
 created_at TEXT NOT NULL,
 UNIQUE(workspace_id, user_id),
 FOREIGN KEY(workspace_id,organization_id) REFERENCES workspaces(id,organization_id) ON DELETE CASCADE,
 FOREIGN KEY(user_id,organization_id) REFERENCES users(id,organization_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS teams (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
 workspace_id INTEGER,
 name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 120),
 description TEXT NOT NULL DEFAULT '' CHECK(length(description)<=300),
 join_code TEXT NOT NULL UNIQUE CHECK(length(join_code)>=12),
 is_archived INTEGER NOT NULL DEFAULT 0 CHECK(is_archived IN (0,1)),
 created_at TEXT NOT NULL,
 UNIQUE(id,organization_id)
);
CREATE TABLE IF NOT EXISTS memberships (
 organization_id INTEGER NOT NULL,
 team_id INTEGER NOT NULL,
 user_id INTEGER NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('manager','member')),
 joined_on TEXT NOT NULL,
 UNIQUE(team_id,user_id),
 FOREIGN KEY(team_id,organization_id) REFERENCES teams(id,organization_id) ON DELETE CASCADE,
 FOREIGN KEY(user_id,organization_id) REFERENCES users(id,organization_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS invitations (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER NOT NULL,
 workspace_id INTEGER,
 team_id INTEGER NOT NULL,
 code TEXT NOT NULL UNIQUE CHECK(length(code)>=12),
 invited_email TEXT,
 role TEXT NOT NULL DEFAULT 'member' CHECK(role IN ('manager','member')),
 created_by INTEGER NOT NULL,
 expires_at TEXT NOT NULL,
 max_uses INTEGER NOT NULL DEFAULT 1 CHECK(max_uses BETWEEN 1 AND 100),
 use_count INTEGER NOT NULL DEFAULT 0 CHECK(use_count >= 0),
 revoked_at TEXT,
 created_at TEXT NOT NULL,
 FOREIGN KEY(team_id,organization_id) REFERENCES teams(id,organization_id) ON DELETE CASCADE,
 FOREIGN KEY(created_by,organization_id) REFERENCES users(id,organization_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS checkins (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER NOT NULL,
 user_id INTEGER NOT NULL,
 date TEXT NOT NULL,
 mood INTEGER NOT NULL CHECK(typeof(mood)='integer' AND mood BETWEEN 0 AND 4),
 mood_tags TEXT NOT NULL DEFAULT '[]',
 activity TEXT NOT NULL DEFAULT '' CHECK(length(activity)<=200),
 private_note TEXT NOT NULL DEFAULT '' CHECK(length(private_note)<=2000),
 updated_at TEXT NOT NULL,
 UNIQUE(user_id,date),
 FOREIGN KEY(user_id,organization_id) REFERENCES users(id,organization_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS assessment_templates (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER REFERENCES organizations(id) ON DELETE CASCADE,
 code TEXT NOT NULL UNIQUE,
 title TEXT NOT NULL,
 description TEXT NOT NULL DEFAULT '',
 source_notice TEXT NOT NULL,
 validation_status TEXT NOT NULL DEFAULT 'pending_validation' CHECK(validation_status IN ('pending_validation','validated')),
 frequency_days INTEGER NOT NULL DEFAULT 14,
 is_active INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assessment_questions (
 id INTEGER PRIMARY KEY,
 template_id INTEGER NOT NULL REFERENCES assessment_templates(id) ON DELETE CASCADE,
 question_order INTEGER NOT NULL,
 dimension TEXT NOT NULL CHECK(dimension IN ('exhaustion','cynicism','inefficacy')),
 text TEXT NOT NULL,
 min_value INTEGER NOT NULL DEFAULT 0,
 max_value INTEGER NOT NULL DEFAULT 4,
 UNIQUE(template_id, question_order)
);
CREATE TABLE IF NOT EXISTS assessment_schedules (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER NOT NULL,
 team_id INTEGER NOT NULL,
 template_id INTEGER NOT NULL REFERENCES assessment_templates(id) ON DELETE CASCADE,
 title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 160),
 cadence TEXT NOT NULL DEFAULT 'monthly' CHECK(cadence IN ('weekly','biweekly','monthly','quarterly')),
 due_date TEXT NOT NULL,
 created_by INTEGER NOT NULL,
 created_at TEXT NOT NULL,
 FOREIGN KEY(team_id,organization_id) REFERENCES teams(id,organization_id) ON DELETE CASCADE,
 FOREIGN KEY(created_by,organization_id) REFERENCES users(id,organization_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS assessments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
 team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
 template_id INTEGER REFERENCES assessment_templates(id) ON DELETE SET NULL,
 schedule_id INTEGER REFERENCES assessment_schedules(id) ON DELETE SET NULL,
 score REAL NOT NULL,
 exhaustion_score REAL NOT NULL,
 cynicism_score REAL NOT NULL,
 inefficacy_score REAL NOT NULL,
 risk_level TEXT NOT NULL CHECK (risk_level IN ('low', 'moderate', 'high')),
 validation_status TEXT NOT NULL DEFAULT 'pending_validation' CHECK(validation_status IN ('pending_validation','validated')),
 answers_json TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assessment_responses (
 id INTEGER PRIMARY KEY,
 assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
 question_id INTEGER REFERENCES assessment_questions(id) ON DELETE SET NULL,
 question_order INTEGER NOT NULL,
 dimension TEXT NOT NULL CHECK(dimension IN ('exhaustion','cynicism','inefficacy')),
 answer_value INTEGER NOT NULL CHECK(answer_value BETWEEN 0 AND 4)
);
CREATE TABLE IF NOT EXISTS followups (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER NOT NULL,
 team_id INTEGER NOT NULL,
 subject_user_id INTEGER,
 created_by INTEGER NOT NULL,
 scope TEXT NOT NULL DEFAULT 'member' CHECK(scope IN ('team','member')),
 category TEXT NOT NULL DEFAULT 'general' CHECK(category IN ('general','workload_review','wellbeing_activity','feedback_collection','counseling_referral')),
 action TEXT NOT NULL CHECK(length(trim(action)) BETWEEN 1 AND 1000),
 target_date TEXT,
 status TEXT NOT NULL CHECK(status IN ('open','in_progress','done')),
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 FOREIGN KEY(team_id,organization_id) REFERENCES teams(id,organization_id) ON DELETE CASCADE,
 FOREIGN KEY(team_id,subject_user_id) REFERENCES memberships(team_id,user_id),
 FOREIGN KEY(created_by,organization_id) REFERENCES users(id,organization_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS team_reports (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER NOT NULL,
 team_id INTEGER NOT NULL,
 period_type TEXT NOT NULL CHECK(period_type IN ('weekly','monthly')),
 period_key TEXT NOT NULL,
 payload_json TEXT NOT NULL,
 generated_by INTEGER NOT NULL,
 created_at TEXT NOT NULL,
 FOREIGN KEY(team_id,organization_id) REFERENCES teams(id,organization_id) ON DELETE CASCADE,
 FOREIGN KEY(generated_by,organization_id) REFERENCES users(id,organization_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS audit_logs (
 id INTEGER PRIMARY KEY,
 organization_id INTEGER,
 actor_user_id INTEGER,
 action TEXT NOT NULL,
 resource_type TEXT NOT NULL,
 resource_id TEXT,
 metadata_json TEXT NOT NULL DEFAULT '{}',
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS workspaces_org ON workspaces(organization_id);
CREATE INDEX IF NOT EXISTS memberships_user ON memberships(user_id,organization_id);
CREATE INDEX IF NOT EXISTS invitations_team ON invitations(organization_id,team_id);
CREATE INDEX IF NOT EXISTS checkins_org_date ON checkins(organization_id,date);
CREATE INDEX IF NOT EXISTS followups_team ON followups(organization_id,team_id);
CREATE INDEX IF NOT EXISTS assessments_user ON assessments(user_id,organization_id,created_at);
CREATE INDEX IF NOT EXISTS team_reports_idx ON team_reports(organization_id,team_id,period_type,period_key);
CREATE INDEX IF NOT EXISTS audit_logs_org ON audit_logs(organization_id,created_at);
'''


# ---------------------------------------------------------------------------
# Pydantic Validation Schemas
# ---------------------------------------------------------------------------

class Payload(BaseModel):
    model_config = ConfigDict(extra='forbid')

    @field_validator('*', mode='before')
    @classmethod
    def trim_strings(cls, value, info: ValidationInfo):
        if isinstance(value, str) and info.field_name not in ('password', 'current_password', 'new_password', 'confirm_password'):
            return value.strip()
        return value


class Credentials(Payload):
    email: StrictStr = Field(..., min_length=3, max_length=254)
    password: StrictStr = Field(..., min_length=1, max_length=128)

    @field_validator('email')
    @classmethod
    def valid_email(cls, value):
        if not re.fullmatch(r'[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+', value):
            raise ValueError('Invalid email')
        return value.lower()


class RegisterOrganization(Credentials):
    organization_name: StrictStr = Field(..., min_length=1, max_length=120)
    display_name: StrictStr = Field(..., min_length=1, max_length=80)
    password: StrictStr = Field(..., min_length=10, max_length=128)

    @field_validator('password')
    @classmethod
    def nonblank_password(cls, value):
        if not value.strip():
            raise ValueError('Password must not be blank')
        return value


class RegisterMember(Credentials):
    join_code: StrictStr = Field(..., min_length=1, max_length=256)
    display_name: StrictStr = Field(..., min_length=1, max_length=80)
    password: StrictStr = Field(..., min_length=10, max_length=128)

    @field_validator('password')
    @classmethod
    def nonblank_password(cls, value):
        if not value.strip():
            raise ValueError('Password must not be blank')
        return value


class ChangePassword(Payload):
    current_password: StrictStr = Field(..., min_length=1, max_length=128)
    new_password: StrictStr = Field(..., min_length=10, max_length=128)

    @field_validator('new_password')
    @classmethod
    def nonblank_new_password(cls, value):
        if not value.strip():
            raise ValueError('Password must not be blank')
        return value


class PasswordResetRequest(Payload):
    email: StrictStr = Field(..., min_length=3, max_length=254)

    @field_validator('email')
    @classmethod
    def valid_email(cls, value):
        if not re.fullmatch(r'[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+', value):
            raise ValueError('Invalid email')
        return value.lower()


class PasswordResetConfirm(Payload):
    token: StrictStr = Field(..., min_length=12, max_length=256)
    new_password: StrictStr = Field(..., min_length=10, max_length=128)

    @field_validator('new_password')
    @classmethod
    def nonblank_new_password(cls, value):
        if not value.strip():
            raise ValueError('Password must not be blank')
        return value


class Profile(Payload):
    display_name: StrictStr = Field(..., min_length=1, max_length=80)
    personal_goal: StrictStr = Field(..., max_length=500)


class PrivacyUpdate(Payload):
    consent_analytics: StrictBool


class DeleteAccount(Payload):
    confirm_password: StrictStr = Field(..., min_length=1, max_length=128)


class WorkspaceCreate(Payload):
    name: StrictStr = Field(..., min_length=1, max_length=120)
    description: StrictStr = Field('', max_length=500)


class WorkspaceUpdate(Payload):
    name: StrictStr = Field(..., min_length=1, max_length=120)
    description: StrictStr = Field('', max_length=500)
    anonymity_threshold: StrictInt = Field(3, ge=3, le=20)
    checkin_policy: Literal['daily', 'workdays'] = 'daily'


class TeamName(Payload):
    name: StrictStr = Field(..., min_length=1, max_length=120)
    description: StrictStr = Field('', max_length=300)
    workspace_id: StrictInt | None = None

    @field_validator('workspace_id')
    @classmethod
    def positive_ws_id(cls, value):
        if value is not None and value <= 0:
            raise ValueError('ID must be positive')
        return value


class TeamUpdate(Payload):
    name: StrictStr = Field(..., min_length=1, max_length=120)
    description: StrictStr = Field('', max_length=300)


class TeamDelete(Payload):
    confirm_name: StrictStr = Field(..., min_length=1, max_length=120)


class JoinTeam(Payload):
    join_code: StrictStr = Field(..., min_length=1, max_length=256)


class InvitationCreate(Payload):
    invited_email: StrictStr | None = None
    role: Literal['manager', 'member'] = 'member'
    expires_in_hours: StrictInt = Field(168, ge=1, le=720)
    max_uses: StrictInt = Field(1, ge=1, le=100)

    @field_validator('invited_email')
    @classmethod
    def check_email(cls, value):
        if value is None or value == '':
            return None
        if len(value) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+', value):
            raise ValueError('Invalid email')
        return value.lower()


class MemberRole(Payload):
    role: Literal['manager', 'member']


class Checkin(Payload):
    mood: StrictInt
    activity: StrictStr = Field('', max_length=200)
    private_note: StrictStr = Field('', max_length=2000)
    mood_tags: list[StrictStr] = Field(default_factory=list, max_length=5)

    @field_validator('mood')
    @classmethod
    def mood_range(cls, value):
        if not 0 <= value <= 4:
            raise ValueError('Mood must be between 0 and 4')
        return value

    @field_validator('mood_tags')
    @classmethod
    def clean_tags(cls, value):
        cleaned = []
        seen = set()
        for raw in value:
            tag = raw.strip()
            if not tag or len(tag) > 30:
                raise ValueError('Each mood tag must be 1..30 chars')
            if tag not in seen:
                seen.add(tag)
                cleaned.append(tag)
        if len(cleaned) > 5:
            raise ValueError('At most 5 mood tags allowed')
        return cleaned


class NewFollowup(Payload):
    subject_user_id: StrictInt | None = None
    scope: Literal['team', 'member'] | None = None
    category: Literal['general', 'workload_review', 'wellbeing_activity', 'feedback_collection', 'counseling_referral'] = 'general'
    action: StrictStr = Field(..., min_length=1, max_length=1000)
    target_date: StrictStr | None = None

    @field_validator('subject_user_id')
    @classmethod
    def positive_id(cls, value):
        if value is not None and value <= 0:
            raise ValueError('ID must be positive')
        return value

    @field_validator('target_date')
    @classmethod
    def check_target_date(cls, value):
        if value is None or value == '':
            return None
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError('Invalid target date')
        date.fromisoformat(value)
        return value

    @field_validator('scope')
    @classmethod
    def check_scope(cls, value, info: ValidationInfo):
        subj = info.data.get('subject_user_id')
        if value == 'team' and subj is not None:
            raise ValueError('Team follow-up cannot specify subject_user_id')
        if value == 'member' and subj is None:
            raise ValueError('Member follow-up requires subject_user_id')
        return value


class EditFollowup(Payload):
    action: StrictStr = Field(..., min_length=1, max_length=1000)
    status: Literal['open', 'in_progress', 'done']
    category: Literal['general', 'workload_review', 'wellbeing_activity', 'feedback_collection', 'counseling_referral'] | None = None
    target_date: StrictStr | None = None

    @field_validator('target_date')
    @classmethod
    def check_target_date(cls, value):
        if value is None or value == '':
            return None
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError('Invalid target date')
        date.fromisoformat(value)
        return value


class AssessmentSubmission(Payload):
    answers: list[StrictInt] = Field(..., min_length=12, max_length=12)
    team_id: StrictInt | None = None
    template_id: StrictInt | None = None
    schedule_id: StrictInt | None = None

    @field_validator('answers')
    @classmethod
    def validate_answers(cls, value):
        if len(value) != 12:
            raise ValueError('Must provide exactly 12 answers')
        for v in value:
            if isinstance(v, bool) or not (0 <= v <= 4):
                raise ValueError('Each answer must be an integer between 0 and 4')
        return value

    @field_validator('team_id', 'template_id', 'schedule_id')
    @classmethod
    def positive_optional_ids(cls, value):
        if value is not None and value <= 0:
            raise ValueError('ID must be positive')
        return value


class AssessmentScheduleCreate(Payload):
    title: StrictStr = Field(..., min_length=1, max_length=160)
    cadence: Literal['weekly', 'biweekly', 'monthly', 'quarterly'] = 'monthly'
    due_date: StrictStr = Field(..., pattern=r'^\d{4}-\d{2}-\d{2}$')

    @field_validator('due_date')
    @classmethod
    def valid_date(cls, value):
        date.fromisoformat(value)
        return value


class TeamReportCreate(Payload):
    period_type: Literal['monthly', 'weekly'] = 'monthly'
    period_key: StrictStr = Field(..., min_length=4, max_length=32)


# ---------------------------------------------------------------------------
# Pure Utility & Shared Domain Helpers
# ---------------------------------------------------------------------------

def _load_dotenv_file(env_path: Path):
    if not env_path.is_file():
        return
    try:
        for line in env_path.read_text(encoding='utf-8').splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith('#') or '=' not in stripped:
                continue
            key, val = stripped.split('=', 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


def utc_now():
    return datetime.now(UTC)


def now_for(app):
    value = app.state.clock()
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise RuntimeError('app.state.clock must return a timezone-aware datetime')
    return value.astimezone(UTC)


def bangkok_date(value):
    return value.astimezone(BANGKOK).date()


def iso(value):
    return value.astimezone(UTC).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def _norm_iso(value):
    if value is None:
        return None
    text = str(value)
    if text.endswith('+00:00'):
        text = text[:-6] + 'Z'
    return text


def _parse_json_field(value, default):
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return default


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, PASSWORD_ITERATIONS)
    return f'pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}'


def verify_password(password, encoded):
    try:
        algorithm, iterations, salt, expected = encoded.split('$')
        rounds = int(iterations)
        if algorithm != 'pbkdf2_sha256' or not 1 <= rounds <= 2000000:
            return False
        actual = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), rounds)
        return hmac.compare_digest(actual, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


def token_hash(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def require_sqlite_resource_id(value, detail):
    # SQLite binds integers only within its signed 64-bit range.
    if not -(1 << 63) <= value <= (1 << 63) - 1:
        raise HTTPException(404, detail)


def set_session(response, request, token):
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_SECONDS,
        expires=now_for(request.app) + timedelta(days=7),
        httponly=True,
        samesite='lax',
        secure=request.url.scheme == 'https',
        path='/',
    )


def team_json(row, role):
    return {
        'id': row['id'],
        'workspace_id': row.get('workspace_id') if isinstance(row, dict) else row['workspace_id'],
        'name': row['name'],
        'description': (row.get('description') if isinstance(row, dict) else row['description']) or '',
        'my_role': role,
        'join_code': row['join_code'] if role in ('owner', 'manager') else None,
    }


def account_json(org, user, today, private=False, admin_emails=None):
    is_admin = user['org_role'] == 'platform_admin' or (admin_emails and user['email'] in admin_emails)
    public_user = {k: user[k] for k in ('id', 'display_name', 'email', 'org_role')}
    if is_admin:
        public_user['is_platform_admin'] = True
    if private:
        public_user['personal_goal'] = user.get('personal_goal', '')
        public_user['consent_analytics'] = bool(user.get('consent_analytics', 1))
        public_user['consent_updated_at'] = _norm_iso(user.get('consent_updated_at'))
    return {'user': public_user, 'organization': dict(org), 'today': today.isoformat()}


def checkin_json(row):
    return {
        'id': row['id'],
        'date': row['date'],
        'mood': row['mood'],
        'mood_tags': _parse_json_field(row.get('mood_tags') if isinstance(row, dict) else row['mood_tags'], []),
        'activity': row['activity'],
        'private_note': row['private_note'],
        'updated_at': _norm_iso(row['updated_at']),
    }


def followup_json(row):
    return {
        'id': row['id'],
        'subject_user_id': row['subject_user_id'],
        'created_by': row['created_by'],
        'scope': (row.get('scope') if isinstance(row, dict) else row['scope']) or ('member' if row['subject_user_id'] else 'team'),
        'category': (row.get('category') if isinstance(row, dict) else row['category']) or 'general',
        'action': row['action'],
        'target_date': row.get('target_date') if isinstance(row, dict) else row['target_date'],
        'status': row['status'],
        'created_at': _norm_iso(row['created_at']),
        'updated_at': _norm_iso(row['updated_at']),
    }


def assessment_json(row):
    return {
        'id': row['id'],
        'score': row['score'],
        'exhaustion_score': row['exhaustion_score'],
        'cynicism_score': row['cynicism_score'],
        'inefficacy_score': row['inefficacy_score'],
        'risk_level': row['risk_level'],
        'validation_status': (row.get('validation_status') if isinstance(row, dict) else row['validation_status']) or 'pending_validation',
        'created_at': _norm_iso(row['created_at']),
    }


def trend(rows, today):
    current_start = (today - timedelta(days=6)).isoformat()
    previous_start = (today - timedelta(days=13)).isoformat()
    end = today.isoformat()
    current = [r['mood'] for r in rows if current_start <= r['date'] <= end]
    previous = [r['mood'] for r in rows if previous_start <= r['date'] < current_start]
    # Keep raw means for delta; rounding each mean first can change the result.
    cm = sum(current) / len(current) if current else None
    pm = sum(previous) / len(previous) if previous else None
    return {
        'current_mean': round(cm, 2) if cm is not None else None,
        'previous_mean': round(pm, 2) if pm is not None else None,
        'delta': round(cm - pm, 2) if cm is not None and pm is not None else None,
        'current_count': len(current),
        'previous_count': len(previous),
    }


def parse_range(start, end, today):
    try:
        for value in (start, end):
            if value is not None and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
                raise ValueError
        first = date.fromisoformat(start) if start is not None else today - timedelta(days=29)
        last = date.fromisoformat(end) if end is not None else today
        if not first <= last <= today or (last - first).days >= 366:
            raise ValueError
        return first.isoformat(), last.isoformat()
    except ValueError:
        raise HTTPException(422, 'Invalid date range: use YYYY-MM-DD, from <= to <= today, at most 366 days')


def compute_burnout_summary(latest_assessments, member_count: int):
    total_assessed = len(latest_assessments)
    if total_assessed < 3:
        return {
            'status': 'insufficient_data',
            'message': 'ต้องมีสมาชิกทำแบบประเมินอย่างน้อย 3 คน เพื่อรักษาความเป็นส่วนตัวในการแสดงผลภาพรวม',
            'total_assessed': total_assessed,
        }
    participation_rate = round(100.0 * total_assessed / member_count, 1) if member_count > 0 else 0.0
    average_score = round(sum(a['score'] for a in latest_assessments) / total_assessed, 2)
    subscale_averages = {
        'exhaustion': round(sum(a['exhaustion_score'] for a in latest_assessments) / total_assessed, 2),
        'cynicism': round(sum(a['cynicism_score'] for a in latest_assessments) / total_assessed, 2),
        'inefficacy': round(sum(a['inefficacy_score'] for a in latest_assessments) / total_assessed, 2),
    }
    team_risk_level = 'low' if average_score < 1.5 else ('moderate' if average_score < 2.8 else 'high')
    risk_distribution = {
        'low': sum(1 for a in latest_assessments if a['risk_level'] == 'low'),
        'moderate': sum(1 for a in latest_assessments if a['risk_level'] == 'moderate'),
        'high': sum(1 for a in latest_assessments if a['risk_level'] == 'high'),
    }
    return {
        'status': 'available',
        'team_risk_level': team_risk_level,
        'average_score': average_score,
        'subscale_averages': subscale_averages,
        'risk_distribution': risk_distribution,
        'total_assessed': total_assessed,
        'participation_rate': participation_rate,
    }


def build_monthly_report_payload(team_row, month: str, roster, checkin_rows, latest_month_assessments, followup_rows, prev_checkin_rows=None):
    member_count = len(roster)
    total_checkins = len(checkin_rows)
    average_mood = round(sum(r['mood'] for r in checkin_rows) / total_checkins, 2) if total_checkins > 0 else None
    distinct_users = len(set(r['user_id'] for r in checkin_rows))
    participation_rate = round(100.0 * distinct_users / member_count, 1) if member_count > 0 else 0.0
    mood_distribution = {str(i): sum(1 for r in checkin_rows if r['mood'] == i) for i in range(5)}
    checkin_summary = {
        'total_checkins': total_checkins,
        'average_mood': average_mood,
        'participation_rate': participation_rate,
        'mood_distribution': mood_distribution,
    }
    burnout_summary = compute_burnout_summary(latest_month_assessments, member_count)
    followup_summary = {
        'total': len(followup_rows),
        'open': sum(1 for f in followup_rows if f['status'] == 'open'),
        'in_progress': sum(1 for f in followup_rows if f['status'] == 'in_progress'),
        'done': sum(1 for f in followup_rows if f['status'] == 'done'),
    }
    highlights = []
    if checkin_summary['average_mood'] is not None and checkin_summary['average_mood'] < 1.5:
        highlights.append('คะแนนอารมณ์เฉลี่ยของทีมอยู่ในระดับต่ำ แนะนำให้หัวหน้าทีมจัดเวลาพูดคุยแบบ 1-on-1 เพื่อรับฟังและสนับสนุนสมาชิก')
    if burnout_summary.get('status') == 'available' and burnout_summary.get('team_risk_level') == 'high':
        highlights.append('ทีมมีความเสี่ยงภาวะหมดไฟระดับสูง ควรทบทวนภาระงาน (workload review) และวางแผนจัดสรรงานใหม่เพื่อลดความเหนื่อยล้า')
    if followup_summary['open'] > 0:
        highlights.append(f"มีรายการติดตามผลที่ยังค้างอยู่ {followup_summary['open']} รายการ ควรติดตามความคืบหน้าอย่างใกล้ชิด")
    if checkin_summary['average_mood'] is not None and checkin_summary['average_mood'] >= 2.5 and burnout_summary.get('team_risk_level') == 'low':
        highlights.append('ทีมมีสุขภาวะและบรรยากาศการทำงานที่ดี ควรรักษามาตรฐานการสื่อสารและสร้างพลังบวกในทีมอย่างต่อเนื่อง')
    if not highlights:
        highlights.append('ส่งเสริมการสื่อสารที่เปิดกว้างและสนับสนุนสุขภาวะที่ดีในทีมอย่างสม่ำเสมอ')

    payload = {
        'team_id': team_row['id'],
        'team_name': team_row['name'],
        'month': month,
        'member_count': member_count,
        'checkin_summary': checkin_summary,
        'burnout_summary': burnout_summary,
        'followup_summary': followup_summary,
        'highlights': highlights,
    }
    if prev_checkin_rows is not None:
        prev_total = len(prev_checkin_rows)
        prev_avg = round(sum(r['mood'] for r in prev_checkin_rows) / prev_total, 2) if prev_total > 0 else None
        payload['previous_month_comparison'] = {
            'previous_total_checkins': prev_total,
            'previous_average_mood': prev_avg,
            'mood_delta': round(average_mood - prev_avg, 2) if average_mood is not None and prev_avg is not None else None,
        }
    return payload


# ---------------------------------------------------------------------------
# SQLite Store + Safe Additive Migration
# ---------------------------------------------------------------------------

@contextmanager
def connect(path):
    db = sqlite3.connect(str(path), timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        yield db
    finally:
        db.close()


def _sqlite_columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in db.execute(f'PRAGMA table_info({table})').fetchall()}


def _seed_sqlite_assessment_template(db: sqlite3.Connection, now_iso: str):
    existing = db.execute("SELECT id FROM assessment_templates WHERE code='burningupp_v1_pending'").fetchone()
    if existing:
        return
    tpl_id = db.execute(
        'INSERT INTO assessment_templates(organization_id,code,title,description,source_notice,validation_status,frequency_days,is_active,created_at) '
        "VALUES(NULL,'burningupp_v1_pending',?,?,?,'pending_validation',14,1,?)",
        (
            'แบบประเมินคัดกรองสุขภาวะและความเสี่ยงภาวะหมดไฟ (12 ข้อ · 3 มิติ)',
            'ประเมินความเหนื่อยล้าทางอารมณ์ ความรู้สึกเหินห่างต่องาน และความรู้สึกด้อยประสิทธิภาพ สเกล 0–4',
            ASSESSMENT_SOURCE_NOTICE,
            now_iso,
        ),
    ).lastrowid
    for q in ASSESSMENT_QUESTIONS:
        db.execute(
            'INSERT INTO assessment_questions(template_id,question_order,dimension,text,min_value,max_value) VALUES(?,?,?,?,0,4)',
            (tpl_id, q['id'], q['dimension'], q['text']),
        )


def migrate_sqlite_db(db: sqlite3.Connection):
    db.executescript(SCHEMA)

    user_cols = _sqlite_columns(db, 'users')
    if 'consent_analytics' not in user_cols:
        db.execute('ALTER TABLE users ADD COLUMN consent_analytics INTEGER NOT NULL DEFAULT 1')
    if 'consent_updated_at' not in user_cols:
        db.execute('ALTER TABLE users ADD COLUMN consent_updated_at TEXT')
    if 'deleted_at' not in user_cols:
        db.execute('ALTER TABLE users ADD COLUMN deleted_at TEXT')
    # Ensure existing users CHECK constraint compatibility without dropping data; upgrade role check if legacy
    user_sql = (db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone() or [None])[0] or ''
    if "'platform_admin'" not in user_sql:
        # Preserve every existing row while updating CHECK constraint for org_role
        db.execute('PRAGMA foreign_keys=OFF')
        db.execute('''
            CREATE TABLE users_new (
             id INTEGER PRIMARY KEY,
             organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
             email TEXT NOT NULL UNIQUE CHECK(length(email)<=254 AND email=lower(trim(email))),
             password_hash TEXT NOT NULL,
             display_name TEXT NOT NULL CHECK(length(trim(display_name)) BETWEEN 1 AND 80),
             org_role TEXT NOT NULL CHECK(org_role IN ('owner','member','platform_admin')),
             personal_goal TEXT NOT NULL DEFAULT '' CHECK(length(personal_goal)<=500),
             consent_analytics INTEGER NOT NULL DEFAULT 1 CHECK(consent_analytics IN (0,1)),
             consent_updated_at TEXT,
             deleted_at TEXT,
             created_at TEXT NOT NULL,
             UNIQUE(id,organization_id)
            )
        ''')
        db.execute(
            'INSERT INTO users_new(id,organization_id,email,password_hash,display_name,org_role,personal_goal,consent_analytics,consent_updated_at,deleted_at,created_at) '
            'SELECT id,organization_id,email,password_hash,display_name,org_role,personal_goal,COALESCE(consent_analytics,1),consent_updated_at,deleted_at,created_at FROM users'
        )
        db.execute('DROP TABLE users')
        db.execute('ALTER TABLE users_new RENAME TO users')
        db.execute('PRAGMA foreign_keys=ON')

    team_cols = _sqlite_columns(db, 'teams')
    if 'workspace_id' not in team_cols:
        db.execute('ALTER TABLE teams ADD COLUMN workspace_id INTEGER')
    if 'description' not in team_cols:
        db.execute("ALTER TABLE teams ADD COLUMN description TEXT NOT NULL DEFAULT ''")
    if 'is_archived' not in team_cols:
        db.execute('ALTER TABLE teams ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0')

    checkin_cols = _sqlite_columns(db, 'checkins')
    if 'mood_tags' not in checkin_cols:
        db.execute("ALTER TABLE checkins ADD COLUMN mood_tags TEXT NOT NULL DEFAULT '[]'")

    ass_cols = _sqlite_columns(db, 'assessments')
    if 'template_id' not in ass_cols:
        db.execute('ALTER TABLE assessments ADD COLUMN template_id INTEGER')
    if 'schedule_id' not in ass_cols:
        db.execute('ALTER TABLE assessments ADD COLUMN schedule_id INTEGER')
    if 'validation_status' not in ass_cols:
        db.execute("ALTER TABLE assessments ADD COLUMN validation_status TEXT NOT NULL DEFAULT 'pending_validation'")

    fu_sql = (db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='followups'").fetchone() or [None])[0] or ''
    if "'in_progress'" not in fu_sql or 'subject_user_id INTEGER NOT NULL' in fu_sql:
        fu_cols = _sqlite_columns(db, 'followups')
        has_scope = 'scope' in fu_cols
        has_cat = 'category' in fu_cols
        has_td = 'target_date' in fu_cols
        db.execute('PRAGMA foreign_keys=OFF')
        db.execute('''
            CREATE TABLE followups_new (
             id INTEGER PRIMARY KEY,
             organization_id INTEGER NOT NULL,
             team_id INTEGER NOT NULL,
             subject_user_id INTEGER,
             created_by INTEGER NOT NULL,
             scope TEXT NOT NULL DEFAULT 'member' CHECK(scope IN ('team','member')),
             category TEXT NOT NULL DEFAULT 'general' CHECK(category IN ('general','workload_review','wellbeing_activity','feedback_collection','counseling_referral')),
             action TEXT NOT NULL CHECK(length(trim(action)) BETWEEN 1 AND 1000),
             target_date TEXT,
             status TEXT NOT NULL CHECK(status IN ('open','in_progress','done')),
             created_at TEXT NOT NULL,
             updated_at TEXT NOT NULL,
             FOREIGN KEY(team_id,organization_id) REFERENCES teams(id,organization_id) ON DELETE CASCADE,
             FOREIGN KEY(team_id,subject_user_id) REFERENCES memberships(team_id,user_id),
             FOREIGN KEY(created_by,organization_id) REFERENCES users(id,organization_id) ON DELETE CASCADE
            )
        ''')
        scope_expr = 'COALESCE(scope, CASE WHEN subject_user_id IS NULL THEN \'team\' ELSE \'member\' END)' if has_scope else "CASE WHEN subject_user_id IS NULL THEN 'team' ELSE 'member' END"
        cat_expr = "COALESCE(category, 'general')" if has_cat else "'general'"
        td_expr = 'target_date' if has_td else 'NULL'
        db.execute(
            f'INSERT INTO followups_new(id,organization_id,team_id,subject_user_id,created_by,scope,category,action,target_date,status,created_at,updated_at) '
            f'SELECT id,organization_id,team_id,subject_user_id,created_by,{scope_expr},{cat_expr},action,{td_expr},status,created_at,updated_at FROM followups'
        )
        db.execute('DROP TABLE followups')
        db.execute('ALTER TABLE followups_new RENAME TO followups')
        db.execute('CREATE INDEX IF NOT EXISTS followups_team ON followups(organization_id,team_id)')
        db.execute('PRAGMA foreign_keys=ON')

    # Backfill default workspaces for pre-upgrade organizations
    orgs_without_ws = db.execute(
        'SELECT o.id, o.name, o.created_at FROM organizations o WHERE NOT EXISTS (SELECT 1 FROM workspaces w WHERE w.organization_id = o.id)'
    ).fetchall()
    for org in orgs_without_ws:
        ws_id = db.execute(
            'INSERT INTO workspaces(organization_id,name,description,is_default,created_at) VALUES(?,?,?,1,?)',
            (org['id'], f"{org['name']} · พื้นที่ทำงานหลัก", 'พื้นที่ทำงานเริ่มต้นขององค์กร', org['created_at']),
        ).lastrowid
        db.execute('UPDATE teams SET workspace_id=? WHERE organization_id=? AND workspace_id IS NULL', (ws_id, org['id']))

    _seed_sqlite_assessment_template(db, iso(utc_now()))


class SqliteStore:
    def __init__(self, db_path: Path, admin_emails: set[str]):
        self.db_path = db_path
        self.admin_emails = admin_emails
        with connect(self.db_path) as db:
            with db:
                migrate_sqlite_db(db)

    def _audit(self, db: sqlite3.Connection, org_id: int | None, actor_user_id: int | None, action: str, resource_type: str, resource_id: str | None, metadata: dict, now_iso: str):
        db.execute(
            'INSERT INTO audit_logs(organization_id,actor_user_id,action,resource_type,resource_id,metadata_json,created_at) VALUES(?,?,?,?,?,?,?)',
            (org_id, actor_user_id, action, resource_type, resource_id, json.dumps(metadata), now_iso),
        )

    def _resolve_team_access(self, db: sqlite3.Connection, user: dict, team_id: int, manage: bool = False):
        require_sqlite_resource_id(team_id, 'Team not found')
        row = db.execute(
            'SELECT id,workspace_id,name,description,join_code FROM teams WHERE id=? AND organization_id=? AND is_archived=0',
            (team_id, user['organization_id']),
        ).fetchone()
        if row is None:
            raise HTTPException(404, 'Team not found')
        membership = db.execute(
            'SELECT role FROM memberships WHERE team_id=? AND user_id=? AND organization_id=?',
            (team_id, user['id'], user['organization_id']),
        ).fetchone()
        role = 'owner' if user['org_role'] == 'owner' else (membership['role'] if membership else None)
        if role is None:
            raise HTTPException(404, 'Team not found')
        if manage and role not in ('owner', 'manager'):
            raise HTTPException(403, 'Team manager required')
        return dict(row), role

    def register_organization(self, org_name: str, email: str, password_hash: str, display_name: str, now_dt: datetime, today: date):
        now_iso = iso(now_dt)
        expires_iso = iso(now_dt + timedelta(days=7))
        token = secrets.token_urlsafe(32)
        org_role = 'platform_admin' if email in self.admin_emails else 'owner'
        try:
            with connect(self.db_path) as db:
                with db:
                    org_id = db.execute('INSERT INTO organizations(name,created_at) VALUES(?,?)', (org_name, now_iso)).lastrowid
                    ws_id = db.execute(
                        'INSERT INTO workspaces(organization_id,name,description,is_default,created_at) VALUES(?,?,?,1,?)',
                        (org_id, f'{org_name} · พื้นที่ทำงานหลัก', 'พื้นที่ทำงานเริ่มต้นขององค์กร', now_iso),
                    ).lastrowid
                    user_id = db.execute(
                        'INSERT INTO users(organization_id,email,password_hash,display_name,org_role,consent_analytics,consent_updated_at,created_at) '
                        'VALUES(?,?,?,?,?,1,?,?)',
                        (org_id, email, password_hash, display_name, org_role, now_iso, now_iso),
                    ).lastrowid
                    db.execute(
                        'INSERT INTO workspace_members(organization_id,workspace_id,user_id,role,created_at) VALUES(?,?,?,?,?)',
                        (org_id, ws_id, user_id, 'admin', now_iso),
                    )
                    db.execute('INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)', (token_hash(token), user_id, expires_iso))
                    self._audit(db, org_id, user_id, 'auth.register_organization', 'organization', str(org_id), {'workspace_id': ws_id}, now_iso)
                    user = dict(db.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone())
                    org = dict(db.execute('SELECT id,name,plan,plan_status FROM organizations WHERE id=?', (org_id,)).fetchone())
        except sqlite3.IntegrityError:
            raise HTTPException(409, 'Email already exists')
        return account_json(org, user, today, admin_emails=self.admin_emails), token

    def register_member(self, code: str, email: str, password_hash: str, display_name: str, now_dt: datetime, today: date):
        now_iso = iso(now_dt)
        expires_iso = iso(now_dt + timedelta(days=7))
        today_str = today.isoformat()
        token = secrets.token_urlsafe(32)
        try:
            with connect(self.db_path) as db:
                with db:
                    inv = None
                    team_row = db.execute(
                        'SELECT id,organization_id,workspace_id FROM teams WHERE (join_code=? OR lower(join_code)=lower(?)) AND is_archived=0',
                        (code, code),
                    ).fetchone()
                    role = 'member'
                    if team_row is None:
                        inv = db.execute('SELECT * FROM invitations WHERE code=? OR lower(code)=lower(?)', (code, code)).fetchone()
                        if inv is None:
                            raise HTTPException(404, 'Invalid join code')
                        if inv['revoked_at'] is not None or inv['expires_at'] <= now_iso or inv['use_count'] >= inv['max_uses']:
                            raise HTTPException(410, 'Invitation expired or revoked')
                        if inv['invited_email'] is not None and inv['invited_email'] != email:
                            raise HTTPException(403, 'Invitation reserved for another email')
                        team_row = db.execute('SELECT id,organization_id,workspace_id FROM teams WHERE id=? AND is_archived=0', (inv['team_id'],)).fetchone()
                        if team_row is None:
                            raise HTTPException(404, 'Invalid join code')
                        role = inv['role']
                    user_id = db.execute(
                        'INSERT INTO users(organization_id,email,password_hash,display_name,org_role,consent_analytics,consent_updated_at,created_at) '
                        "VALUES(?,?,?,?,'member',1,?,?)",
                        (team_row['organization_id'], email, password_hash, display_name, now_iso, now_iso),
                    ).lastrowid
                    ws_id = team_row['workspace_id']
                    if ws_id is not None:
                        db.execute(
                            'INSERT INTO workspace_members(organization_id,workspace_id,user_id,role,created_at) VALUES(?,?,?,?,?) ON CONFLICT(workspace_id,user_id) DO NOTHING',
                            (team_row['organization_id'], ws_id, user_id, 'leader' if role == 'manager' else 'member', now_iso),
                        )
                    db.execute(
                        'INSERT INTO memberships(organization_id,team_id,user_id,role,joined_on) VALUES(?,?,?,?,?)',
                        (team_row['organization_id'], team_row['id'], user_id, role, today_str),
                    )
                    if inv is not None:
                        db.execute('UPDATE invitations SET use_count=use_count+1 WHERE id=?', (inv['id'],))
                    db.execute('INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)', (token_hash(token), user_id, expires_iso))
                    self._audit(db, team_row['organization_id'], user_id, 'auth.register_member', 'team', str(team_row['id']), {'role': role}, now_iso)
                    user = dict(db.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone())
                    org = dict(db.execute('SELECT id,name,plan,plan_status FROM organizations WHERE id=?', (team_row['organization_id'],)).fetchone())
        except sqlite3.IntegrityError:
            raise HTTPException(409, 'Email already exists')
        return account_json(org, user, today, admin_emails=self.admin_emails), token

    def login(self, email: str, password: str, dummy_hash: str, now_dt: datetime, today: date):
        now_iso = iso(now_dt)
        expires_iso = iso(now_dt + timedelta(days=7))
        with connect(self.db_path) as db:
            user_row = db.execute('SELECT * FROM users WHERE email=? AND deleted_at IS NULL', (email,)).fetchone()
            valid = verify_password(password, user_row['password_hash'] if user_row else dummy_hash)
            if not valid or user_row is None:
                if user_row is not None:
                    with db:
                        self._audit(db, user_row['organization_id'], user_row['id'], 'auth.login_failed', 'user', str(user_row['id']), {}, now_iso)
                raise HTTPException(401, 'Invalid credentials')
            token = secrets.token_urlsafe(32)
            with db:
                db.execute('INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)', (token_hash(token), user_row['id'], expires_iso))
                self._audit(db, user_row['organization_id'], user_row['id'], 'auth.login_success', 'user', str(user_row['id']), {}, now_iso)
            user = dict(user_row)
            org = dict(db.execute('SELECT id,name,plan,plan_status FROM organizations WHERE id=?', (user['organization_id'],)).fetchone())
        return account_json(org, user, today, admin_emails=self.admin_emails), token

    def authenticate(self, raw_token: str, now_iso: str):
        with connect(self.db_path) as db:
            row = db.execute(
                'SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id '
                'WHERE s.token_hash=? AND s.expires_at>? AND u.deleted_at IS NULL',
                (token_hash(raw_token), now_iso),
            ).fetchone()
        return dict(row) if row else None

    def logout(self, raw_token: str, user: dict, now_iso: str):
        with connect(self.db_path) as db:
            with db:
                db.execute('DELETE FROM sessions WHERE token_hash=? AND user_id=?', (token_hash(raw_token), user['id']))
                self._audit(db, user['organization_id'], user['id'], 'auth.logout', 'user', str(user['id']), {}, now_iso)

    def get_me(self, user: dict, today: date):
        with connect(self.db_path) as db:
            org = dict(db.execute('SELECT id,name,plan,plan_status FROM organizations WHERE id=?', (user['organization_id'],)).fetchone())
        return account_json(org, user, today, private=True, admin_emails=self.admin_emails)

    def update_me(self, user: dict, display_name: str, personal_goal: str, now_iso: str):
        with connect(self.db_path) as db:
            with db:
                db.execute(
                    'UPDATE users SET display_name=?,personal_goal=? WHERE id=? AND organization_id=?',
                    (display_name, personal_goal, user['id'], user['organization_id']),
                )
        return {'id': user['id'], 'display_name': display_name, 'personal_goal': personal_goal}

    def update_privacy(self, user: dict, consent_analytics: bool, now_iso: str):
        val_int = 1 if consent_analytics else 0
        with connect(self.db_path) as db:
            with db:
                db.execute(
                    'UPDATE users SET consent_analytics=?,consent_updated_at=? WHERE id=? AND organization_id=?',
                    (val_int, now_iso, user['id'], user['organization_id']),
                )
                self._audit(db, user['organization_id'], user['id'], 'privacy.consent_update', 'user', str(user['id']), {'consent_analytics': consent_analytics}, now_iso)
        return {'consent_analytics': consent_analytics, 'consent_updated_at': now_iso}

    def change_password(self, user: dict, current_password: str, new_password: str, current_token: str | None, now_iso: str):
        if not verify_password(current_password, user['password_hash']):
            raise HTTPException(401, 'Current password is incorrect')
        new_hash = hash_password(new_password)
        with connect(self.db_path) as db:
            with db:
                db.execute('UPDATE users SET password_hash=? WHERE id=? AND organization_id=?', (new_hash, user['id'], user['organization_id']))
                if current_token:
                    db.execute('DELETE FROM sessions WHERE user_id=? AND token_hash<>?', (user['id'], token_hash(current_token)))
                self._audit(db, user['organization_id'], user['id'], 'auth.change_password', 'user', str(user['id']), {}, now_iso)
        return {'ok': True}

    def request_password_reset(self, email: str, now_dt: datetime):
        now_iso = iso(now_dt)
        exp_iso = iso(now_dt + timedelta(minutes=30))
        with connect(self.db_path) as db:
            user_row = db.execute('SELECT id,organization_id FROM users WHERE email=? AND deleted_at IS NULL', (email,)).fetchone()
            if user_row is not None:
                raw_token = secrets.token_urlsafe(24)
                with db:
                    db.execute(
                        'INSERT INTO password_reset_tokens(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)',
                        (token_hash(raw_token), user_row['id'], exp_iso, now_iso),
                    )
                    self._audit(db, user_row['organization_id'], user_row['id'], 'auth.password_reset_requested', 'user', str(user_row['id']), {}, now_iso)
        return {
            'ok': True,
            'delivery_mode': 'smtp_unconfigured',
            'message': 'หากอีเมลนี้ลงทะเบียนอยู่ในระบบ คำขอรีเซ็ตรหัสผ่านจะถูกดำเนินการตามนโยบายอีเมลขององค์กร',
        }

    def confirm_password_reset(self, raw_token: str, new_password: str, now_dt: datetime):
        now_iso = iso(now_dt)
        t_hash = token_hash(raw_token)
        new_hash = hash_password(new_password)
        with connect(self.db_path) as db:
            with db:
                row = db.execute(
                    'SELECT prt.user_id, u.organization_id FROM password_reset_tokens prt '
                    'JOIN users u ON u.id=prt.user_id '
                    'WHERE prt.token_hash=? AND prt.used_at IS NULL AND prt.expires_at>? AND u.deleted_at IS NULL',
                    (t_hash, now_iso),
                ).fetchone()
                if row is None:
                    raise HTTPException(400, 'Invalid or expired reset token')
                db.execute('UPDATE password_reset_tokens SET used_at=? WHERE token_hash=?', (now_iso, t_hash))
                db.execute('UPDATE users SET password_hash=? WHERE id=?', (new_hash, row['user_id']))
                db.execute('DELETE FROM sessions WHERE user_id=?', (row['user_id'],))
                self._audit(db, row['organization_id'], row['user_id'], 'auth.password_reset_completed', 'user', str(row['user_id']), {}, now_iso)
        return {'ok': True}

    def export_personal_data(self, user: dict):
        with connect(self.db_path) as db:
            teams = db.execute(
                'SELECT t.id, t.name, m.role, m.joined_on FROM memberships m '
                'JOIN teams t ON t.id=m.team_id AND t.organization_id=m.organization_id '
                'WHERE m.user_id=? AND m.organization_id=?',
                (user['id'], user['organization_id']),
            ).fetchall()
            checkins = db.execute(
                'SELECT id,date,mood,mood_tags,activity,private_note,updated_at FROM checkins WHERE user_id=? AND organization_id=? ORDER BY date',
                (user['id'], user['organization_id']),
            ).fetchall()
            assessments = db.execute(
                'SELECT id,score,exhaustion_score,cynicism_score,inefficacy_score,risk_level,validation_status,created_at FROM assessments '
                'WHERE user_id=? AND organization_id=? ORDER BY created_at DESC',
                (user['id'], user['organization_id']),
            ).fetchall()
        return {
            'profile': {
                'id': user['id'],
                'email': user['email'],
                'display_name': user['display_name'],
                'org_role': user['org_role'],
                'personal_goal': user.get('personal_goal', ''),
                'consent_analytics': bool(user.get('consent_analytics', 1)),
            },
            'memberships': [dict(r) for r in teams],
            'checkins': [checkin_json(dict(r)) for r in checkins],
            'assessments': [assessment_json(dict(r)) for r in assessments],
        }

    def delete_personal_account(self, user: dict, confirm_password: str, now_iso: str):
        if not verify_password(confirm_password, user['password_hash']):
            raise HTTPException(401, 'Password confirmation failed')
        with connect(self.db_path) as db:
            with db:
                others = db.execute(
                    'SELECT id FROM users WHERE organization_id=? AND id<>? AND deleted_at IS NULL',
                    (user['organization_id'], user['id']),
                ).fetchall()
                if user['org_role'] == 'owner' and others:
                    raise HTTPException(409, 'เจ้าขององค์กรที่มีสมาชิกอื่นอยู่ไม่สามารถลบบัญชีจนกว่าจะจัดการทีมเสร็จสิ้น')
                self._audit(db, user['organization_id'], user['id'], 'privacy.account_delete', 'user', str(user['id']), {'org_deleted': not others}, now_iso)
                if user['org_role'] == 'owner' and not others:
                    db.execute('DELETE FROM organizations WHERE id=?', (user['organization_id'],))
                else:
                    owner_row = db.execute("SELECT id FROM users WHERE organization_id=? AND org_role='owner' AND id<>? LIMIT 1", (user['organization_id'], user['id'])).fetchone()
                    fallback_uid = owner_row['id'] if owner_row else user['id']
                    db.execute('DELETE FROM followups WHERE subject_user_id=? AND organization_id=?', (user['id'], user['organization_id']))
                    db.execute('UPDATE followups SET created_by=? WHERE created_by=? AND organization_id=?', (fallback_uid, user['id'], user['organization_id']))
                    db.execute('UPDATE team_reports SET generated_by=? WHERE generated_by=? AND organization_id=?', (fallback_uid, user['id'], user['organization_id']))
                    db.execute('UPDATE assessment_schedules SET created_by=? WHERE created_by=? AND organization_id=?', (fallback_uid, user['id'], user['organization_id']))
                    db.execute('UPDATE invitations SET created_by=? WHERE created_by=? AND organization_id=?', (fallback_uid, user['id'], user['organization_id']))
                    db.execute('DELETE FROM users WHERE id=? AND organization_id=?', (user['id'], user['organization_id']))
        return {'ok': True}

    def list_workspaces(self, user: dict):
        with connect(self.db_path) as db:
            if user['org_role'] == 'owner':
                rows = db.execute('SELECT * FROM workspaces WHERE organization_id=? ORDER BY is_default DESC, id ASC', (user['organization_id'],)).fetchall()
            else:
                rows = db.execute(
                    'SELECT DISTINCT w.* FROM workspaces w '
                    'LEFT JOIN workspace_members wm ON wm.workspace_id=w.id AND wm.user_id=? '
                    'LEFT JOIN teams t ON t.workspace_id=w.id AND t.organization_id=w.organization_id '
                    'LEFT JOIN memberships m ON m.team_id=t.id AND m.user_id=? '
                    'WHERE w.organization_id=? AND (wm.user_id IS NOT NULL OR m.user_id IS NOT NULL) '
                    'ORDER BY w.is_default DESC, w.id ASC',
                    (user['id'], user['id'], user['organization_id']),
                ).fetchall()
        res = []
        for r in rows:
            d = dict(r)
            d['is_default'] = bool(d['is_default'])
            d['settings'] = _parse_json_field(d.pop('settings_json', '{}'), {})
            res.append(d)
        return res

    def create_workspace(self, user: dict, name: str, description: str, now_iso: str):
        with connect(self.db_path) as db:
            with db:
                ws_id = db.execute(
                    'INSERT INTO workspaces(organization_id,name,description,is_default,created_at) VALUES(?,?,?,0,?)',
                    (user['organization_id'], name, description, now_iso),
                ).lastrowid
                db.execute(
                    'INSERT INTO workspace_members(organization_id,workspace_id,user_id,role,created_at) VALUES(?,?,?,?,?)',
                    (user['organization_id'], ws_id, user['id'], 'admin', now_iso),
                )
                self._audit(db, user['organization_id'], user['id'], 'workspace.create', 'workspace', str(ws_id), {}, now_iso)
                row = dict(db.execute('SELECT * FROM workspaces WHERE id=?', (ws_id,)).fetchone())
        row['is_default'] = bool(row['is_default'])
        row['settings'] = _parse_json_field(row.pop('settings_json', '{}'), {})
        return row

    def update_workspace(self, user: dict, workspace_id: int, name: str, description: str, settings: dict, now_iso: str):
        require_sqlite_resource_id(workspace_id, 'Workspace not found')
        with connect(self.db_path) as db:
            row = db.execute('SELECT * FROM workspaces WHERE id=? AND organization_id=?', (workspace_id, user['organization_id'])).fetchone()
            if row is None:
                raise HTTPException(404, 'Workspace not found')
            cur_settings = _parse_json_field(row['settings_json'], {})
            cur_settings.update(settings)
            with db:
                db.execute(
                    'UPDATE workspaces SET name=?,description=?,settings_json=? WHERE id=? AND organization_id=?',
                    (name, description, json.dumps(cur_settings), workspace_id, user['organization_id']),
                )
                self._audit(db, user['organization_id'], user['id'], 'workspace.update', 'workspace', str(workspace_id), {}, now_iso)
                updated = dict(db.execute('SELECT * FROM workspaces WHERE id=?', (workspace_id,)).fetchone())
        updated['is_default'] = bool(updated['is_default'])
        updated['settings'] = _parse_json_field(updated.pop('settings_json', '{}'), {})
        return updated

    def list_teams(self, user: dict):
        with connect(self.db_path) as db:
            rows = db.execute(
                'SELECT t.id,t.workspace_id,t.name,t.description,t.join_code,m.role FROM teams t '
                'LEFT JOIN memberships m ON m.team_id=t.id AND m.organization_id=t.organization_id AND m.user_id=? '
                "WHERE t.organization_id=? AND t.is_archived=0 AND (?='owner' OR m.user_id IS NOT NULL) ORDER BY t.id",
                (user['id'], user['organization_id'], user['org_role']),
            ).fetchall()
            return [team_json(dict(r), 'owner' if user['org_role'] == 'owner' else r['role']) for r in rows]

    def create_team(self, user: dict, workspace_id: int | None, name: str, description: str, now_dt: datetime, today: date):
        now_iso = iso(now_dt)
        today_str = today.isoformat()
        code = secrets.token_urlsafe(18)
        with connect(self.db_path) as db:
            with db:
                if workspace_id is None:
                    ws = db.execute('SELECT id FROM workspaces WHERE organization_id=? ORDER BY is_default DESC, id ASC LIMIT 1', (user['organization_id'],)).fetchone()
                    if ws is None:
                        ws_id = db.execute(
                            'INSERT INTO workspaces(organization_id,name,description,is_default,created_at) VALUES(?,?,?,1,?)',
                            (user['organization_id'], 'พื้นที่ทำงานหลัก', '', now_iso),
                        ).lastrowid
                    else:
                        ws_id = ws['id']
                else:
                    require_sqlite_resource_id(workspace_id, 'Workspace not found')
                    ws = db.execute('SELECT id FROM workspaces WHERE id=? AND organization_id=?', (workspace_id, user['organization_id'])).fetchone()
                    if ws is None:
                        raise HTTPException(404, 'Workspace not found')
                    ws_id = ws['id']
                team_id = db.execute(
                    'INSERT INTO teams(organization_id,workspace_id,name,description,join_code,created_at) VALUES(?,?,?,?,?,?)',
                    (user['organization_id'], ws_id, name, description, code, now_iso),
                ).lastrowid
                db.execute(
                    "INSERT INTO memberships(organization_id,team_id,user_id,role,joined_on) VALUES(?,?,?,'manager',?)",
                    (user['organization_id'], team_id, user['id'], today_str),
                )
                self._audit(db, user['organization_id'], user['id'], 'team.create', 'team', str(team_id), {'workspace_id': ws_id}, now_iso)
                row = dict(db.execute('SELECT id,workspace_id,name,description,join_code FROM teams WHERE id=? AND organization_id=?', (team_id, user['organization_id'])).fetchone())
        return team_json(row, 'owner')

    def update_team(self, user: dict, team_id: int, name: str, description: str, now_iso: str):
        with connect(self.db_path) as db:
            team_row, role = self._resolve_team_access(db, user, team_id, manage=True)
            with db:
                db.execute('UPDATE teams SET name=?,description=? WHERE id=? AND organization_id=?', (name, description, team_id, user['organization_id']))
                self._audit(db, user['organization_id'], user['id'], 'team.update', 'team', str(team_id), {}, now_iso)
                updated = dict(db.execute('SELECT id,workspace_id,name,description,join_code FROM teams WHERE id=?', (team_id,)).fetchone())
        return team_json(updated, role)

    def delete_team(self, user: dict, team_id: int, confirm_name: str, now_iso: str):
        with connect(self.db_path) as db:
            team_row, _ = self._resolve_team_access(db, user, team_id, manage=True)
            if team_row['name'] != confirm_name:
                raise HTTPException(422, 'ชื่อทีมที่ยืนยันไม่ตรงกัน')
            with db:
                self._audit(db, user['organization_id'], user['id'], 'team.delete', 'team', str(team_id), {'name': team_row['name']}, now_iso)
                db.execute('DELETE FROM teams WHERE id=? AND organization_id=?', (team_id, user['organization_id']))
        return {'ok': True, 'deleted_team_id': team_id}

    def join_team(self, user: dict, code: str, now_dt: datetime, today: date):
        now_iso = iso(now_dt)
        today_str = today.isoformat()
        with connect(self.db_path) as db:
            with db:
                inv = None
                row = db.execute(
                    'SELECT id,organization_id,workspace_id,name,description,join_code FROM teams WHERE (join_code=? OR lower(join_code)=lower(?)) AND organization_id=? AND is_archived=0',
                    (code, code, user['organization_id']),
                ).fetchone()
                role_to_assign = 'member'
                if row is None:
                    inv = db.execute(
                        'SELECT * FROM invitations WHERE (code=? OR lower(code)=lower(?)) AND organization_id=?',
                        (code, code, user['organization_id']),
                    ).fetchone()
                    if inv is not None:
                        if inv['revoked_at'] is not None or inv['expires_at'] <= now_iso or inv['use_count'] >= inv['max_uses']:
                            raise HTTPException(410, 'Invitation expired or revoked')
                        if inv['invited_email'] is not None and inv['invited_email'] != user['email']:
                            raise HTTPException(403, 'Invitation reserved for another email')
                        row = db.execute(
                            'SELECT id,organization_id,workspace_id,name,description,join_code FROM teams WHERE id=? AND organization_id=? AND is_archived=0',
                            (inv['team_id'], user['organization_id']),
                        ).fetchone()
                        if row is None:
                            raise HTTPException(404, 'Invalid join code')
                        role_to_assign = inv['role']

                # If a solo owner with no other users and no teams in their accidental org enters a valid code from another org,
                # seamlessly migrate their solo account into that team's organization.
                if row is None:
                    other_users = db.execute(
                        'SELECT count(*) FROM users WHERE organization_id=? AND id<>? AND deleted_at IS NULL',
                        (user['organization_id'], user['id']),
                    ).fetchone()[0]
                    if user['org_role'] == 'owner' and other_users == 0:
                        ext_team = db.execute(
                            'SELECT id,organization_id,workspace_id,name,description,join_code FROM teams WHERE (join_code=? OR lower(join_code)=lower(?)) AND is_archived=0',
                            (code, code),
                        ).fetchone()
                        if ext_team is None:
                            ext_inv = db.execute(
                                'SELECT * FROM invitations WHERE code=? OR lower(code)=lower(?)',
                                (code, code),
                            ).fetchone()
                            if ext_inv is not None:
                                if ext_inv['revoked_at'] is not None or ext_inv['expires_at'] <= now_iso or ext_inv['use_count'] >= ext_inv['max_uses']:
                                    raise HTTPException(410, 'Invitation expired or revoked')
                                if ext_inv['invited_email'] is not None and ext_inv['invited_email'] != user['email']:
                                    raise HTTPException(403, 'Invitation reserved for another email')
                                ext_team = db.execute(
                                    'SELECT id,organization_id,workspace_id,name,description,join_code FROM teams WHERE id=? AND is_archived=0',
                                    (ext_inv['team_id'],),
                                ).fetchone()
                                if ext_team is not None:
                                    inv = ext_inv
                                    role_to_assign = ext_inv['role']
                        if ext_team is not None:
                            old_org_id = user['organization_id']
                            target_org_id = ext_team['organization_id']
                            saved_checkins = [dict(c) for c in db.execute('SELECT * FROM checkins WHERE user_id=?', (user['id'],)).fetchall()]
                            db.execute('DELETE FROM checkins WHERE user_id=?', (user['id'],))
                            db.execute('DELETE FROM assessments WHERE user_id=?', (user['id'],))
                            db.execute('DELETE FROM followups WHERE organization_id=?', (old_org_id,))
                            db.execute('DELETE FROM team_reports WHERE organization_id=?', (old_org_id,))
                            db.execute('DELETE FROM assessment_schedules WHERE organization_id=?', (old_org_id,))
                            db.execute('DELETE FROM invitations WHERE organization_id=?', (old_org_id,))
                            db.execute('DELETE FROM workspace_members WHERE user_id=?', (user['id'],))
                            db.execute('DELETE FROM memberships WHERE user_id=?', (user['id'],))
                            db.execute('DELETE FROM teams WHERE organization_id=?', (old_org_id,))
                            db.execute("UPDATE users SET organization_id=?, org_role='member' WHERE id=?", (target_org_id, user['id']))
                            db.execute('DELETE FROM organizations WHERE id=?', (old_org_id,))
                            for sc in saved_checkins:
                                db.execute(
                                    'INSERT INTO checkins(organization_id,user_id,date,mood,mood_tags,activity,private_note,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                                    (target_org_id, user['id'], sc['date'], sc['mood'], sc['mood_tags'], sc['activity'], sc['private_note'], sc['updated_at']),
                                )
                            user = dict(user, organization_id=target_org_id, org_role='member')
                            row = ext_team

                if row is None:
                    raise HTTPException(404, 'Invalid join code')

                if row['workspace_id'] is not None:
                    db.execute(
                        'INSERT INTO workspace_members(organization_id,workspace_id,user_id,role,created_at) VALUES(?,?,?,?,?) ON CONFLICT(workspace_id,user_id) DO NOTHING',
                        (user['organization_id'], row['workspace_id'], user['id'], 'leader' if role_to_assign == 'manager' else 'member', now_iso),
                    )
                db.execute(
                    'INSERT INTO memberships(organization_id,team_id,user_id,role,joined_on) VALUES(?,?,?,?,?) ON CONFLICT(team_id,user_id) DO NOTHING',
                    (user['organization_id'], row['id'], user['id'], role_to_assign, today_str),
                )
                if inv is not None:
                    db.execute('UPDATE invitations SET use_count=use_count+1 WHERE id=?', (inv['id'],))
                self._audit(db, user['organization_id'], user['id'], 'team.join', 'team', str(row['id']), {}, now_iso)
                team_dict, role = self._resolve_team_access(db, user, row['id'])
        return team_json(team_dict, role)

    def list_members(self, user: dict, team_id: int):
        with connect(self.db_path) as db:
            self._resolve_team_access(db, user, team_id, manage=True)
            rows = db.execute(
                'SELECT m.user_id,u.display_name,m.role,m.joined_on FROM memberships m '
                'JOIN users u ON u.id=m.user_id AND u.organization_id=m.organization_id '
                'WHERE m.team_id=? AND m.organization_id=? AND u.deleted_at IS NULL ORDER BY m.user_id',
                (team_id, user['organization_id']),
            ).fetchall()
        return [dict(r) for r in rows]

    def update_member_role(self, actor: dict, team_id: int, target_user_id: int, role: str, now_iso: str):
        with connect(self.db_path) as db:
            self._resolve_team_access(db, actor, team_id)
            require_sqlite_resource_id(target_user_id, 'Membership not found')
            target = db.execute('SELECT user_id FROM memberships WHERE team_id=? AND user_id=? AND organization_id=?', (team_id, target_user_id, actor['organization_id'])).fetchone()
            if target is None:
                raise HTTPException(404, 'Membership not found')
            if actor['org_role'] != 'owner':
                raise HTTPException(403, 'Owner required')
            with db:
                db.execute('UPDATE memberships SET role=? WHERE team_id=? AND user_id=? AND organization_id=?', (role, team_id, target_user_id, actor['organization_id']))
                self._audit(db, actor['organization_id'], actor['id'], 'member.role_change', 'membership', f'{team_id}:{target_user_id}', {'role': role}, now_iso)
        return {'user_id': target_user_id, 'role': role}

    def list_invitations(self, user: dict, team_id: int, now_iso: str):
        with connect(self.db_path) as db:
            self._resolve_team_access(db, user, team_id, manage=True)
            rows = db.execute(
                'SELECT id,code,invited_email,role,expires_at,max_uses,use_count,revoked_at,created_at '
                'FROM invitations WHERE team_id=? AND organization_id=? ORDER BY id DESC',
                (team_id, user['organization_id']),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            if d['revoked_at'] is not None:
                d['status'] = 'revoked'
            elif d['expires_at'] <= now_iso:
                d['status'] = 'expired'
            elif d['use_count'] >= d['max_uses']:
                d['status'] = 'exhausted'
            else:
                d['status'] = 'active'
            out.append(d)
        return out

    def create_invitation(self, user: dict, team_id: int, invited_email: str | None, role: str, expires_in_hours: int, max_uses: int, now_dt: datetime):
        if role == 'manager' and user['org_role'] != 'owner':
            raise HTTPException(403, 'Owner required to invite managers')
        now_iso = iso(now_dt)
        exp_iso = iso(now_dt + timedelta(hours=expires_in_hours))
        code = 'INV-' + secrets.token_urlsafe(14)
        with connect(self.db_path) as db:
            team_row, _ = self._resolve_team_access(db, user, team_id, manage=True)
            with db:
                inv_id = db.execute(
                    'INSERT INTO invitations(organization_id,workspace_id,team_id,code,invited_email,role,created_by,expires_at,max_uses,use_count,created_at) '
                    'VALUES(?,?,?,?,?,?,?,?,?,0,?)',
                    (user['organization_id'], team_row.get('workspace_id'), team_id, code, invited_email, role, user['id'], exp_iso, max_uses, now_iso),
                ).lastrowid
                self._audit(db, user['organization_id'], user['id'], 'invitation.create', 'invitation', str(inv_id), {'team_id': team_id, 'role': role}, now_iso)
                row = dict(db.execute('SELECT id,code,invited_email,role,expires_at,max_uses,use_count,revoked_at,created_at FROM invitations WHERE id=?', (inv_id,)).fetchone())
        row['status'] = 'active'
        return row

    def revoke_invitation(self, user: dict, team_id: int, invitation_id: int, now_iso: str):
        require_sqlite_resource_id(invitation_id, 'Invitation not found')
        with connect(self.db_path) as db:
            self._resolve_team_access(db, user, team_id, manage=True)
            row = db.execute('SELECT id FROM invitations WHERE id=? AND team_id=? AND organization_id=?', (invitation_id, team_id, user['organization_id'])).fetchone()
            if row is None:
                raise HTTPException(404, 'Invitation not found')
            with db:
                db.execute('UPDATE invitations SET revoked_at=? WHERE id=?', (now_iso, invitation_id))
                self._audit(db, user['organization_id'], user['id'], 'invitation.revoke', 'invitation', str(invitation_id), {'team_id': team_id}, now_iso)
        return {'id': invitation_id, 'status': 'revoked', 'revoked_at': now_iso}

    def save_checkin(self, user: dict, today_str: str, mood: int, mood_tags: list[str], activity: str, private_note: str, now_iso: str):
        tags_json = json.dumps(mood_tags, ensure_ascii=False)
        with connect(self.db_path) as db:
            with db:
                db.execute(
                    'INSERT INTO checkins(organization_id,user_id,date,mood,mood_tags,activity,private_note,updated_at) '
                    'VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(user_id,date) DO UPDATE SET '
                    'mood=excluded.mood,mood_tags=excluded.mood_tags,activity=excluded.activity,private_note=excluded.private_note,updated_at=excluded.updated_at',
                    (user['organization_id'], user['id'], today_str, mood, tags_json, activity, private_note, now_iso),
                )
                row = dict(db.execute('SELECT id,date,mood,mood_tags,activity,private_note,updated_at FROM checkins WHERE user_id=? AND organization_id=? AND date=?', (user['id'], user['organization_id'], today_str)).fetchone())
        return checkin_json(row)

    def get_checkins(self, user: dict, first: str, last: str, recent_start: str, today: date):
        with connect(self.db_path) as db:
            rows = db.execute(
                'SELECT id,date,mood,mood_tags,activity,private_note,updated_at FROM checkins '
                'WHERE user_id=? AND organization_id=? AND date BETWEEN ? AND ? ORDER BY date',
                (user['id'], user['organization_id'], first, last),
            ).fetchall()
            recent = db.execute(
                'SELECT date,mood FROM checkins WHERE user_id=? AND organization_id=? AND date BETWEEN ? AND ?',
                (user['id'], user['organization_id'], recent_start, today.isoformat()),
            ).fetchall()
        return {
            'from': first,
            'to': last,
            'entries': [checkin_json(dict(r)) for r in rows],
            'insight': trend([dict(r) for r in recent], today),
        }

    def get_member_dashboard(self, user: dict, today: date):
        today_str = today.isoformat()
        start_30 = (today - timedelta(days=29)).isoformat()
        start_14 = (today - timedelta(days=13)).isoformat()
        with connect(self.db_path) as db:
            rows_30 = [dict(r) for r in db.execute(
                'SELECT date,mood,mood_tags FROM checkins WHERE user_id=? AND organization_id=? AND date BETWEEN ? AND ? ORDER BY date ASC',
                (user['id'], user['organization_id'], start_30, today_str),
            ).fetchall()]
            latest_ass = db.execute(
                'SELECT id,score,exhaustion_score,cynicism_score,inefficacy_score,risk_level,validation_status,created_at '
                'FROM assessments WHERE user_id=? AND organization_id=? ORDER BY created_at DESC, id DESC LIMIT 1',
                (user['id'], user['organization_id']),
            ).fetchone()
            schedules = [dict(r) for r in db.execute(
                'SELECT s.id,s.title,s.cadence,s.due_date,t.name AS team_name FROM assessment_schedules s '
                'JOIN memberships m ON m.team_id=s.team_id AND m.organization_id=s.organization_id AND m.user_id=? '
                'JOIN teams t ON t.id=s.team_id '
                'WHERE s.organization_id=? ORDER BY s.due_date ASC',
                (user['id'], user['organization_id']),
            ).fetchall()]
        rows_14 = [r for r in rows_30 if r['date'] >= start_14]
        tag_counts: dict[str, int] = {}
        for r in rows_30:
            for tag in _parse_json_field(r.get('mood_tags'), []):
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
        top_tags = sorted([{'tag': k, 'count': v} for k, v in tag_counts.items()], key=lambda x: (-x['count'], x['tag']))[:6]
        mean_30 = round(sum(r['mood'] for r in rows_30) / len(rows_30), 2) if rows_30 else None
        today_entry = next((r for r in rows_30 if r['date'] == today_str), None)
        return {
            'today': today_str,
            'checked_in_today': today_entry is not None,
            'today_mood': today_entry['mood'] if today_entry else None,
            'insight_7d': trend(rows_14, today),
            'summary_30d': {'count': len(rows_30), 'mean_mood': mean_30},
            'recent_series': [{'date': r['date'], 'mood': r['mood']} for r in rows_14],
            'top_tags': top_tags,
            'assessment_status': {
                'validation_status': 'pending_validation',
                'latest': assessment_json(dict(latest_ass)) if latest_ass else None,
                'upcoming_schedules': schedules,
            },
            'resources': WELLBEING_RESOURCES,
        }

    def get_dashboard(self, user: dict, team_id: int, today: date):
        today_text = today.isoformat()
        yesterday = (today - timedelta(days=1)).isoformat()
        missing_start = (today - timedelta(days=2)).isoformat()
        with connect(self.db_path) as db:
            team, _ = self._resolve_team_access(db, user, team_id, manage=True)
            roster = [dict(r) for r in db.execute(
                'SELECT m.user_id,u.display_name,m.joined_on FROM memberships m '
                'JOIN users u ON u.id=m.user_id AND u.organization_id=m.organization_id '
                'WHERE m.team_id=? AND m.organization_id=? AND u.deleted_at IS NULL ORDER BY m.user_id',
                (team_id, user['organization_id']),
            ).fetchall()]
            recent = [dict(r) for r in db.execute(
                'SELECT c.user_id,c.date,c.mood FROM checkins c JOIN memberships m '
                'ON m.user_id=c.user_id AND m.organization_id=c.organization_id '
                'WHERE m.team_id=? AND m.organization_id=? AND c.date>=m.joined_on AND c.date BETWEEN ? AND ?',
                (team_id, user['organization_id'], (today - timedelta(days=13)).isoformat(), today_text),
            ).fetchall()]
            latest = [dict(r) for r in db.execute(
                'SELECT c.user_id,c.date,c.mood FROM checkins c JOIN memberships m '
                'ON m.user_id=c.user_id AND m.organization_id=c.organization_id '
                'WHERE m.team_id=? AND m.organization_id=? AND c.date>=m.joined_on '
                'AND c.date<=? AND NOT EXISTS ('
                'SELECT 1 FROM checkins newer WHERE newer.user_id=c.user_id '
                'AND newer.organization_id=c.organization_id AND newer.date>c.date AND newer.date<=?) ORDER BY c.user_id',
                (team_id, user['organization_id'], today_text, today_text),
            ).fetchall()]
            member_ids = [m['user_id'] for m in roster]
            if member_ids:
                placeholders = ','.join('?' for _ in member_ids)
                latest_assessments = [dict(r) for r in db.execute(
                    'SELECT a.user_id, a.score, a.exhaustion_score, a.cynicism_score, a.inefficacy_score, a.risk_level '
                    'FROM assessments a JOIN ('
                    'SELECT user_id, MAX(id) AS max_id FROM assessments '
                    f'WHERE organization_id=? AND user_id IN ({placeholders}) GROUP BY user_id'
                    ') m ON a.id=m.max_id',
                    (user['organization_id'], *member_ids),
                ).fetchall()]
            else:
                latest_assessments = []

        days = []
        for offset in range(6, -1, -1):
            day = (today - timedelta(days=offset)).isoformat()
            eligible = sum(1 for member in roster if member['joined_on'] <= day)
            moods = [r['mood'] for r in recent if r['date'] == day]
            days.append({
                'date': day,
                'eligible_members': eligible,
                'checkin_count': len(moods),
                'participation_rate': round(100.0 * len(moods) / eligible, 1) if eligible else None,
                'mean_mood': round(sum(moods) / len(moods), 2) if moods else None,
            })
        latest_by_user = {entry['user_id']: entry for entry in latest}
        candidates = []
        for member in roster:
            entry = latest_by_user.get(member['user_id'])
            reasons = []
            if entry is not None and yesterday <= entry['date'] <= today_text and entry['mood'] <= 1:
                reasons.append('low_mood')
            if member['joined_on'] <= missing_start and (entry is None or entry['date'] < missing_start):
                reasons.append('missing_3_days')
            if reasons:
                candidates.append({'user_id': member['user_id'], 'display_name': member['display_name'], 'reasons': reasons})
        return {
            'team': {'id': team['id'], 'name': team['name']},
            'today': today_text,
            'member_count': len(roster),
            'days': days,
            'trend': trend(recent, today),
            'followup_candidates': candidates,
            'disclaimer': DISCLAIMER,
            'burnout_summary': compute_burnout_summary(latest_assessments, len(roster)),
        }

    def get_team_analytics(self, user: dict, team_id: int, period: str, today: date):
        window_days = 7 if period == 'weekly' else 30
        today_str = today.isoformat()
        curr_start = (today - timedelta(days=window_days - 1)).isoformat()
        prev_start = (today - timedelta(days=window_days * 2 - 1)).isoformat()
        with connect(self.db_path) as db:
            team, _ = self._resolve_team_access(db, user, team_id, manage=True)
            roster = [dict(r) for r in db.execute(
                'SELECT m.user_id, m.joined_on FROM memberships m '
                'JOIN users u ON u.id=m.user_id AND u.organization_id=m.organization_id '
                'WHERE m.team_id=? AND m.organization_id=? AND u.deleted_at IS NULL',
                (team_id, user['organization_id']),
            ).fetchall()]
            rows = [dict(r) for r in db.execute(
                'SELECT c.user_id, c.date, c.mood FROM checkins c JOIN memberships m '
                'ON m.user_id=c.user_id AND m.organization_id=c.organization_id '
                'WHERE m.team_id=? AND m.organization_id=? AND c.date>=m.joined_on AND c.date BETWEEN ? AND ?',
                (team_id, user['organization_id'], prev_start, today_str),
            ).fetchall()]
            member_ids = [m['user_id'] for m in roster]
            if member_ids:
                placeholders = ','.join('?' for _ in member_ids)
                latest_ass = [dict(r) for r in db.execute(
                    'SELECT a.user_id, a.score, a.exhaustion_score, a.cynicism_score, a.inefficacy_score, a.risk_level '
                    'FROM assessments a JOIN ('
                    'SELECT user_id, MAX(id) AS max_id FROM assessments '
                    f'WHERE organization_id=? AND user_id IN ({placeholders}) GROUP BY user_id'
                    ') m ON a.id=m.max_id',
                    (user['organization_id'], *member_ids),
                ).fetchall()]
            else:
                latest_ass = []
        current_rows = [r for r in rows if curr_start <= r['date'] <= today_str]
        prev_rows = [r for r in rows if prev_start <= r['date'] < curr_start]
        cm = sum(r['mood'] for r in current_rows) / len(current_rows) if current_rows else None
        pm = sum(r['mood'] for r in prev_rows) / len(prev_rows) if prev_rows else None
        member_count = len(roster)
        possible_slots = sum(
            min(window_days, max(0, (today - date.fromisoformat(m['joined_on'])).days + 1))
            for m in roster if m['joined_on'] <= today_str
        )
        completeness = round(100.0 * len(current_rows) / possible_slots, 1) if possible_slots > 0 else 0.0
        series = []
        for offset in range(window_days - 1, -1, -1):
            d_str = (today - timedelta(days=offset)).isoformat()
            eligible = sum(1 for m in roster if m['joined_on'] <= d_str)
            day_moods = [r['mood'] for r in current_rows if r['date'] == d_str]
            series.append({
                'date': d_str,
                'checkin_count': len(day_moods),
                'eligible_members': eligible,
                'mean_mood': round(sum(day_moods) / len(day_moods), 2) if day_moods else None,
            })
        return {
            'team': {'id': team['id'], 'name': team['name']},
            'period': period,
            'window_days': window_days,
            'from': curr_start,
            'to': today_str,
            'member_count': member_count,
            'is_empty_state': len(current_rows) == 0,
            'data_completeness': completeness,
            'current_period': {'count': len(current_rows), 'mean_mood': round(cm, 2) if cm is not None else None},
            'previous_period': {'count': len(prev_rows), 'mean_mood': round(pm, 2) if pm is not None else None},
            'delta': round(cm - pm, 2) if cm is not None and pm is not None else None,
            'daily_series': series,
            'burnout_summary': compute_burnout_summary(latest_ass, member_count),
            'data_origin': 'real_database_records',
        }

    def list_followups(self, user: dict, team_id: int):
        with connect(self.db_path) as db:
            self._resolve_team_access(db, user, team_id, manage=True)
            rows = db.execute(
                'SELECT id,subject_user_id,created_by,scope,category,action,target_date,status,created_at,updated_at FROM followups '
                'WHERE team_id=? AND organization_id=? ORDER BY created_at DESC,id DESC',
                (team_id, user['organization_id']),
            ).fetchall()
        return [followup_json(dict(r)) for r in rows]

    def create_followup(self, user: dict, team_id: int, subject_user_id: int | None, scope: str, category: str, action: str, target_date: str | None, now_iso: str):
        with connect(self.db_path) as db:
            with db:
                self._resolve_team_access(db, user, team_id, manage=True)
                if subject_user_id is not None:
                    require_sqlite_resource_id(subject_user_id, 'Subject not found')
                    subject = db.execute(
                        'SELECT user_id FROM memberships WHERE team_id=? AND user_id=? AND organization_id=?',
                        (team_id, subject_user_id, user['organization_id']),
                    ).fetchone()
                    if subject is None:
                        raise HTTPException(404, 'Subject not found')
                task_id = db.execute(
                    'INSERT INTO followups(organization_id,team_id,subject_user_id,created_by,scope,category,action,target_date,status,created_at,updated_at) '
                    "VALUES(?,?,?,?,?,?,?,?,'open',?,?)",
                    (user['organization_id'], team_id, subject_user_id, user['id'], scope, category, action, target_date, now_iso, now_iso),
                ).lastrowid
                self._audit(db, user['organization_id'], user['id'], 'followup.create', 'followup', str(task_id), {'team_id': team_id, 'scope': scope}, now_iso)
                row = dict(db.execute('SELECT * FROM followups WHERE id=? AND team_id=? AND organization_id=?', (task_id, team_id, user['organization_id'])).fetchone())
        return followup_json(row)

    def update_followup(self, user: dict, team_id: int, followup_id: int, action: str, status: str, category: str | None, target_date: str | None, now_iso: str):
        with connect(self.db_path) as db:
            with db:
                self._resolve_team_access(db, user, team_id, manage=True)
                require_sqlite_resource_id(followup_id, 'Followup not found')
                cur = db.execute('SELECT id,category,target_date FROM followups WHERE id=? AND team_id=? AND organization_id=?', (followup_id, team_id, user['organization_id'])).fetchone()
                if cur is None:
                    raise HTTPException(404, 'Followup not found')
                next_cat = category if category is not None else cur['category']
                next_td = target_date if target_date is not None else cur['target_date']
                db.execute(
                    'UPDATE followups SET action=?,status=?,category=?,target_date=?,updated_at=? WHERE id=? AND team_id=? AND organization_id=?',
                    (action, status, next_cat, next_td, now_iso, followup_id, team_id, user['organization_id']),
                )
                self._audit(db, user['organization_id'], user['id'], 'followup.update', 'followup', str(followup_id), {'team_id': team_id, 'status': status}, now_iso)
                row = dict(db.execute('SELECT * FROM followups WHERE id=? AND team_id=? AND organization_id=?', (followup_id, team_id, user['organization_id'])).fetchone())
        return followup_json(row)

    def get_monthly_report(self, user: dict, team_id: int, month: str):
        y, m = map(int, month.split('-'))
        prev_y, prev_m = (y - 1, 12) if m == 1 else (y, m - 1)
        prev_month = f'{prev_y:04d}-{prev_m:02d}'
        with connect(self.db_path) as db:
            team, _ = self._resolve_team_access(db, user, team_id, manage=True)
            roster = [dict(r) for r in db.execute(
                'SELECT m.user_id,u.display_name,m.joined_on FROM memberships m '
                'JOIN users u ON u.id=m.user_id AND u.organization_id=m.organization_id '
                'WHERE m.team_id=? AND m.organization_id=? AND u.deleted_at IS NULL ORDER BY m.user_id',
                (team_id, user['organization_id']),
            ).fetchall()]
            member_ids = [r['user_id'] for r in roster]
            if member_ids:
                placeholders = ','.join('?' for _ in member_ids)
                checkin_rows = [dict(r) for r in db.execute(
                    f'SELECT user_id, date, mood FROM checkins WHERE organization_id=? AND user_id IN ({placeholders}) AND date LIKE ?',
                    (user['organization_id'], *member_ids, f'{month}-%'),
                ).fetchall()]
                prev_checkins = [dict(r) for r in db.execute(
                    f'SELECT user_id, date, mood FROM checkins WHERE organization_id=? AND user_id IN ({placeholders}) AND date LIKE ?',
                    (user['organization_id'], *member_ids, f'{prev_month}-%'),
                ).fetchall()]
                latest_ass = [dict(r) for r in db.execute(
                    'SELECT a.user_id, a.score, a.exhaustion_score, a.cynicism_score, a.inefficacy_score, a.risk_level '
                    'FROM assessments a JOIN ('
                    'SELECT user_id, MAX(id) AS max_id FROM assessments '
                    f'WHERE organization_id=? AND user_id IN ({placeholders}) AND created_at LIKE ? GROUP BY user_id'
                    ') m ON a.id=m.max_id',
                    (user['organization_id'], *member_ids, f'{month}%'),
                ).fetchall()]
            else:
                checkin_rows, prev_checkins, latest_ass = [], [], []
            followup_rows = [dict(r) for r in db.execute('SELECT status FROM followups WHERE team_id=? AND organization_id=?', (team_id, user['organization_id'])).fetchall()]
        return build_monthly_report_payload(team, month, roster, checkin_rows, latest_ass, followup_rows, prev_checkins)

    def save_team_report(self, user: dict, team_id: int, period_type: str, period_key: str, now_dt: datetime):
        now_iso = iso(now_dt)
        if period_type == 'monthly':
            if not re.fullmatch(r'^\d{4}-(?:0[1-9]|1[0-2])$', period_key):
                raise HTTPException(422, 'Invalid month format (YYYY-MM)')
            payload = self.get_monthly_report(user, team_id, period_key)
        else:
            payload = self.get_team_analytics(user, team_id, 'weekly', bangkok_date(now_dt))
        with connect(self.db_path) as db:
            with db:
                rep_id = db.execute(
                    'INSERT INTO team_reports(organization_id,team_id,period_type,period_key,payload_json,generated_by,created_at) VALUES(?,?,?,?,?,?,?)',
                    (user['organization_id'], team_id, period_type, period_key, json.dumps(payload, ensure_ascii=False), user['id'], now_iso),
                ).lastrowid
                self._audit(db, user['organization_id'], user['id'], 'report.snapshot', 'team_report', str(rep_id), {'team_id': team_id, 'period_key': period_key}, now_iso)
                row = dict(db.execute('SELECT * FROM team_reports WHERE id=?', (rep_id,)).fetchone())
        row['payload'] = _parse_json_field(row.pop('payload_json'), {})
        return row

    def list_team_reports(self, user: dict, team_id: int):
        with connect(self.db_path) as db:
            self._resolve_team_access(db, user, team_id, manage=True)
            rows = db.execute(
                'SELECT id,team_id,period_type,period_key,payload_json,generated_by,created_at FROM team_reports '
                'WHERE team_id=? AND organization_id=? ORDER BY id DESC LIMIT 24',
                (team_id, user['organization_id']),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d['payload'] = _parse_json_field(d.pop('payload_json'), {})
            out.append(d)
        return out

    def get_assessment(self, user: dict):
        with connect(self.db_path) as db:
            tpl = db.execute(
                'SELECT id,code,title,description,source_notice,validation_status,frequency_days FROM assessment_templates '
                'WHERE is_active=1 AND (organization_id IS NULL OR organization_id=?) ORDER BY organization_id DESC NULLS LAST, id ASC LIMIT 1',
                (user['organization_id'],),
            ).fetchone()
            questions = []
            if tpl:
                questions = [
                    {'id': r['question_order'], 'question_id': r['id'], 'dimension': r['dimension'], 'text': r['text']}
                    for r in db.execute(
                        'SELECT id,question_order,dimension,text FROM assessment_questions WHERE template_id=? ORDER BY question_order ASC',
                        (tpl['id'],),
                    ).fetchall()
                ]
            row = db.execute(
                'SELECT id,score,exhaustion_score,cynicism_score,inefficacy_score,risk_level,validation_status,created_at '
                'FROM assessments WHERE user_id=? AND organization_id=? ORDER BY created_at DESC, id DESC LIMIT 1',
                (user['id'], user['organization_id']),
            ).fetchone()
            schedules = [dict(r) for r in db.execute(
                'SELECT s.id,s.team_id,s.title,s.cadence,s.due_date,t.name AS team_name FROM assessment_schedules s '
                'JOIN memberships m ON m.team_id=s.team_id AND m.organization_id=s.organization_id AND m.user_id=? '
                'JOIN teams t ON t.id=s.team_id WHERE s.organization_id=? ORDER BY s.due_date ASC',
                (user['id'], user['organization_id']),
            ).fetchall()]
        return {
            'status': tpl['validation_status'] if tpl else 'pending_validation',
            'validation_status': tpl['validation_status'] if tpl else 'pending_validation',
            'template': dict(tpl) if tpl else {'code': 'burningupp_v1_pending', 'validation_status': 'pending_validation', 'source_notice': ASSESSMENT_SOURCE_NOTICE},
            'disclaimer': ASSESSMENT_SOURCE_NOTICE,
            'questions': questions or ASSESSMENT_QUESTIONS,
            'scale': ASSESSMENT_SCALE,
            'latest': assessment_json(dict(row)) if row else None,
            'schedules': schedules,
        }

    def submit_assessment(self, user: dict, answers: list[int], team_id: int | None, template_id: int | None, schedule_id: int | None, now_dt: datetime):
        exhaustion_score = round(sum(answers[0:4]) / 4.0, 2)
        cynicism_score = round(sum(answers[4:8]) / 4.0, 2)
        inefficacy_score = round(sum(answers[8:12]) / 4.0, 2)
        score = round(sum(answers) / 12.0, 2)
        risk_level = 'low' if score < 1.5 else ('moderate' if score < 2.8 else 'high')
        created_at = iso(now_dt)
        with connect(self.db_path) as db:
            with db:
                if team_id is not None:
                    self._resolve_team_access(db, user, team_id, manage=False)
                    resolved_team = team_id
                else:
                    mem = db.execute('SELECT team_id FROM memberships WHERE user_id=? AND organization_id=? ORDER BY team_id ASC LIMIT 1', (user['id'], user['organization_id'])).fetchone()
                    if mem:
                        resolved_team = mem['team_id']
                    else:
                        first_team = db.execute('SELECT id FROM teams WHERE organization_id=? AND is_archived=0 ORDER BY id ASC LIMIT 1', (user['organization_id'],)).fetchone()
                        if not first_team:
                            raise HTTPException(422, 'No team in organization')
                        resolved_team = first_team['id']
                tpl = db.execute(
                    'SELECT id,validation_status FROM assessment_templates WHERE id=? AND (organization_id IS NULL OR organization_id=?)',
                    (template_id, user['organization_id']),
                ).fetchone() if template_id else db.execute(
                    'SELECT id,validation_status FROM assessment_templates WHERE is_active=1 AND (organization_id IS NULL OR organization_id=?) ORDER BY id ASC LIMIT 1',
                    (user['organization_id'],),
                ).fetchone()
                resolved_tpl = tpl['id'] if tpl else None
                val_status = tpl['validation_status'] if tpl else 'pending_validation'
                record_id = db.execute(
                    'INSERT INTO assessments(user_id,organization_id,team_id,template_id,schedule_id,score,exhaustion_score,cynicism_score,inefficacy_score,risk_level,validation_status,answers_json,created_at) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (user['id'], user['organization_id'], resolved_team, resolved_tpl, schedule_id, score, exhaustion_score, cynicism_score, inefficacy_score, risk_level, val_status, json.dumps(answers), created_at),
                ).lastrowid
                if resolved_tpl:
                    q_rows = {r['question_order']: r['id'] for r in db.execute('SELECT id,question_order FROM assessment_questions WHERE template_id=?', (resolved_tpl,)).fetchall()}
                else:
                    q_rows = {}
                for idx, ans in enumerate(answers):
                    dim = 'exhaustion' if idx < 4 else ('cynicism' if idx < 8 else 'inefficacy')
                    db.execute(
                        'INSERT INTO assessment_responses(assessment_id,question_id,question_order,dimension,answer_value) VALUES(?,?,?,?,?)',
                        (record_id, q_rows.get(idx + 1), idx + 1, dim, ans),
                    )
                self._audit(db, user['organization_id'], user['id'], 'assessment.submit', 'assessment', str(record_id), {'team_id': resolved_team}, created_at)
                row = dict(db.execute('SELECT * FROM assessments WHERE id=?', (record_id,)).fetchone())
        return assessment_json(row)

    def assessment_history(self, user: dict):
        with connect(self.db_path) as db:
            rows = db.execute(
                'SELECT id,score,exhaustion_score,cynicism_score,inefficacy_score,risk_level,validation_status,created_at '
                'FROM assessments WHERE user_id=? AND organization_id=? ORDER BY created_at DESC, id DESC',
                (user['id'], user['organization_id']),
            ).fetchall()
        return [assessment_json(dict(r)) for r in rows]

    def list_assessment_schedules(self, user: dict, team_id: int):
        with connect(self.db_path) as db:
            self._resolve_team_access(db, user, team_id, manage=True)
            member_count = db.execute('SELECT count(*) FROM memberships WHERE team_id=? AND organization_id=?', (team_id, user['organization_id'])).fetchone()[0]
            rows = db.execute(
                'SELECT id,title,cadence,due_date,template_id,created_at FROM assessment_schedules WHERE team_id=? AND organization_id=? ORDER BY due_date DESC, id DESC',
                (team_id, user['organization_id']),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                comp = db.execute(
                    'SELECT count(DISTINCT user_id) FROM assessments WHERE schedule_id=? AND organization_id=?',
                    (d['id'], user['organization_id']),
                ).fetchone()[0]
                d['completed_count'] = comp
                d['member_count'] = member_count
                d['completion_rate'] = round(100.0 * comp / member_count, 1) if member_count > 0 else 0.0
                out.append(d)
        return out

    def create_assessment_schedule(self, user: dict, team_id: int, title: str, cadence: str, due_date: str, now_iso: str):
        with connect(self.db_path) as db:
            self._resolve_team_access(db, user, team_id, manage=True)
            tpl = db.execute('SELECT id FROM assessment_templates WHERE is_active=1 ORDER BY id ASC LIMIT 1').fetchone()
            tpl_id = tpl['id'] if tpl else 1
            with db:
                sid = db.execute(
                    'INSERT INTO assessment_schedules(organization_id,team_id,template_id,title,cadence,due_date,created_by,created_at) VALUES(?,?,?,?,?,?,?,?)',
                    (user['organization_id'], team_id, tpl_id, title, cadence, due_date, user['id'], now_iso),
                ).lastrowid
                self._audit(db, user['organization_id'], user['id'], 'assessment.schedule_create', 'assessment_schedule', str(sid), {'team_id': team_id}, now_iso)
                row = dict(db.execute('SELECT id,title,cadence,due_date,template_id,created_at FROM assessment_schedules WHERE id=?', (sid,)).fetchone())
        row['completed_count'] = 0
        return row

    def list_org_audit_logs(self, user: dict, limit: int = 50):
        with connect(self.db_path) as db:
            rows = db.execute(
                'SELECT id,actor_user_id,action,resource_type,resource_id,metadata_json,created_at FROM audit_logs '
                'WHERE organization_id=? ORDER BY id DESC LIMIT ?',
                (user['organization_id'], limit),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d['metadata'] = _parse_json_field(d.pop('metadata_json', '{}'), {})
            out.append(d)
        return out

    def get_platform_admin_overview(self, limit: int = 40):
        with connect(self.db_path) as db:
            stats = {
                'organizations': db.execute('SELECT count(*) FROM organizations').fetchone()[0],
                'workspaces': db.execute('SELECT count(*) FROM workspaces').fetchone()[0],
                'teams': db.execute('SELECT count(*) FROM teams').fetchone()[0],
                'users': db.execute('SELECT count(*) FROM users WHERE deleted_at IS NULL').fetchone()[0],
                'checkins_count': db.execute('SELECT count(*) FROM checkins').fetchone()[0],
                'assessments_count': db.execute('SELECT count(*) FROM assessments').fetchone()[0],
            }
            logs = db.execute(
                'SELECT id,organization_id,actor_user_id,action,resource_type,resource_id,metadata_json,created_at '
                'FROM audit_logs ORDER BY id DESC LIMIT ?',
                (limit,),
            ).fetchall()
        parsed_logs = []
        for r in logs:
            d = dict(r)
            d['metadata'] = _parse_json_field(d.pop('metadata_json', '{}'), {})
            parsed_logs.append(d)
        return {
            'service_status': 'healthy',
            'database_mode': 'sqlite',
            'aggregate_counts': stats,
            'privacy_notice': 'ผู้ดูแลแพลตฟอร์มเห็นเฉพาะสถิติรวมและ Audit Logs เชิงปฏิบัติการ ไม่สามารถเข้าถึงบันทึกส่วนตัวหรือคำตอบแบบประเมินรายบุคคล',
            'recent_audit_logs': parsed_logs,
        }


# ---------------------------------------------------------------------------
# Supabase PostgREST + Transactional RPC Store (Zero Extra Dependencies!)
# ---------------------------------------------------------------------------

class SupabaseStore:
    def __init__(self, url: str, secret_key: str, admin_emails: set[str], transport=None):
        self.base_url = url.rstrip('/')
        self.secret_key = secret_key
        self.admin_emails = admin_emails
        headers = {
            'apikey': secret_key,
            'Content-Type': 'application/json',
            'Accept': 'application/json',
        }
        # Legacy service_role JWTs accept Bearer auth; new sb_secret_ keys must NOT be passed in Bearer Authorization header.
        if secret_key.startswith('eyJ'):
            headers['Authorization'] = f'Bearer {secret_key}'
        self.client = httpx.Client(base_url=f'{self.base_url}/rest/v1', headers=headers, timeout=15.0, transport=transport)

    def _rest(self, method: str, path: str, *, params: dict | None = None, json_body: Any = None, prefer: str | None = None):
        extra = {}
        if prefer:
            extra['Prefer'] = prefer
        resp = self.client.request(method, path, params=params, json=json_body, headers=extra)
        if resp.status_code >= 400:
            try:
                err_data = resp.json()
            except Exception:
                err_data = {'message': resp.text}
            code = str(err_data.get('code') or '')
            msg = str(err_data.get('message') or err_data.get('hint') or '')
            if code == '23505' or 'already exists' in msg.lower():
                raise HTTPException(409, 'Resource conflict or email already exists')
            if code in ('P0002', '22003') or 'INVALID_CODE' in msg or 'NOT_FOUND' in msg:
                raise HTTPException(404, 'Not found or invalid code')
            if code == 'P0003' or 'INVITATION_EXPIRED' in msg:
                raise HTTPException(410, 'Invitation expired or revoked')
            if code == 'P0004' or 'INVITATION_EMAIL_MISMATCH' in msg:
                raise HTTPException(403, 'Invitation reserved for another email')
            if code == '23503':
                raise HTTPException(404, 'Referenced resource not found')
            raise HTTPException(502, f'Supabase request failed: {msg or resp.status_code}')
        if not resp.text:
            return None
        return resp.json()

    def _rpc(self, fn_name: str, payload: dict):
        return self._rest('POST', f'/rpc/{fn_name}', json_body=payload)

    def _audit(self, org_id: int | None, actor_user_id: int | None, action: str, resource_type: str, resource_id: str | None, metadata: dict, now_iso: str):
        self._rest(
            'POST',
            '/audit_logs',
            json_body={
                'organization_id': org_id,
                'actor_user_id': actor_user_id,
                'action': action,
                'resource_type': resource_type,
                'resource_id': resource_id,
                'metadata_json': metadata,
                'created_at': now_iso,
            },
        )

    def _resolve_team_access(self, user: dict, team_id: int, manage: bool = False):
        require_sqlite_resource_id(team_id, 'Team not found')
        if team_id <= 0:
            raise HTTPException(404, 'Team not found')
        rows = self._rest(
            'GET',
            '/teams',
            params={'id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}', 'is_archived': 'eq.false', 'select': 'id,workspace_id,name,description,join_code'},
        )
        if not rows:
            raise HTTPException(404, 'Team not found')
        team_row = rows[0]
        mems = self._rest(
            'GET',
            '/memberships',
            params={'team_id': f'eq.{team_id}', 'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'select': 'role'},
        )
        role = 'owner' if user['org_role'] == 'owner' else (mems[0]['role'] if mems else None)
        if role is None:
            raise HTTPException(404, 'Team not found')
        if manage and role not in ('owner', 'manager'):
            raise HTTPException(403, 'Team manager required')
        return team_row, role

    def register_organization(self, org_name: str, email: str, password_hash: str, display_name: str, now_dt: datetime, today: date):
        token = secrets.token_urlsafe(32)
        res = self._rpc(
            'rpc_register_organization',
            {
                'p_org_name': org_name,
                'p_email': email,
                'p_password_hash': password_hash,
                'p_display_name': display_name,
                'p_token_hash': token_hash(token),
                'p_expires_at': iso(now_dt + timedelta(days=7)),
                'p_now': iso(now_dt),
            },
        )
        if email in self.admin_emails:
            self._rest('PATCH', '/users', params={'id': f'eq.{res["user"]["id"]}'}, json_body={'org_role': 'platform_admin'})
            res['user']['org_role'] = 'platform_admin'
            res['user']['is_platform_admin'] = True
        res['today'] = today.isoformat()
        return res, token

    def register_member(self, code: str, email: str, password_hash: str, display_name: str, now_dt: datetime, today: date):
        token = secrets.token_urlsafe(32)
        res = self._rpc(
            'rpc_register_member',
            {
                'p_code': code,
                'p_email': email,
                'p_password_hash': password_hash,
                'p_display_name': display_name,
                'p_joined_on': today.isoformat(),
                'p_token_hash': token_hash(token),
                'p_expires_at': iso(now_dt + timedelta(days=7)),
                'p_now': iso(now_dt),
            },
        )
        res['today'] = today.isoformat()
        return res, token

    def login(self, email: str, password: str, dummy_hash: str, now_dt: datetime, today: date):
        now_iso = iso(now_dt)
        rows = self._rest('GET', '/users', params={'email': f'eq.{email}', 'deleted_at': 'is.null', 'select': '*'})
        user = rows[0] if rows else None
        valid = verify_password(password, user['password_hash'] if user else dummy_hash)
        if not valid or user is None:
            if user is not None:
                self._audit(user['organization_id'], user['id'], 'auth.login_failed', 'user', str(user['id']), {}, now_iso)
            raise HTTPException(401, 'Invalid credentials')
        token = secrets.token_urlsafe(32)
        self._rest('POST', '/sessions', json_body={'token_hash': token_hash(token), 'user_id': user['id'], 'expires_at': iso(now_dt + timedelta(days=7)), 'created_at': now_iso})
        self._audit(user['organization_id'], user['id'], 'auth.login_success', 'user', str(user['id']), {}, now_iso)
        orgs = self._rest('GET', '/organizations', params={'id': f'eq.{user["organization_id"]}', 'select': 'id,name,plan,plan_status'})
        return account_json(orgs[0], user, today, admin_emails=self.admin_emails), token

    def authenticate(self, raw_token: str, now_iso: str):
        sessions = self._rest('GET', '/sessions', params={'token_hash': f'eq.{token_hash(raw_token)}', 'expires_at': f'gt.{now_iso}', 'select': 'user_id'})
        if not sessions:
            return None
        uid = sessions[0]['user_id']
        users = self._rest('GET', '/users', params={'id': f'eq.{uid}', 'deleted_at': 'is.null', 'select': '*'})
        return users[0] if users else None

    def logout(self, raw_token: str, user: dict, now_iso: str):
        self._rest('DELETE', '/sessions', params={'token_hash': f'eq.{token_hash(raw_token)}', 'user_id': f'eq.{user["id"]}'})
        self._audit(user['organization_id'], user['id'], 'auth.logout', 'user', str(user['id']), {}, now_iso)

    def get_me(self, user: dict, today: date):
        orgs = self._rest('GET', '/organizations', params={'id': f'eq.{user["organization_id"]}', 'select': 'id,name,plan,plan_status'})
        return account_json(orgs[0], user, today, private=True, admin_emails=self.admin_emails)

    def update_me(self, user: dict, display_name: str, personal_goal: str, now_iso: str):
        self._rest('PATCH', '/users', params={'id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}'}, json_body={'display_name': display_name, 'personal_goal': personal_goal})
        return {'id': user['id'], 'display_name': display_name, 'personal_goal': personal_goal}

    def update_privacy(self, user: dict, consent_analytics: bool, now_iso: str):
        self._rest('PATCH', '/users', params={'id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}'}, json_body={'consent_analytics': consent_analytics, 'consent_updated_at': now_iso})
        self._audit(user['organization_id'], user['id'], 'privacy.consent_update', 'user', str(user['id']), {'consent_analytics': consent_analytics}, now_iso)
        return {'consent_analytics': consent_analytics, 'consent_updated_at': now_iso}

    def change_password(self, user: dict, current_password: str, new_password: str, current_token: str | None, now_iso: str):
        if not verify_password(current_password, user['password_hash']):
            raise HTTPException(401, 'Current password is incorrect')
        self._rest('PATCH', '/users', params={'id': f'eq.{user["id"]}'}, json_body={'password_hash': hash_password(new_password)})
        if current_token:
            self._rest('DELETE', '/sessions', params={'user_id': f'eq.{user["id"]}', 'token_hash': f'neq.{token_hash(current_token)}'})
        self._audit(user['organization_id'], user['id'], 'auth.change_password', 'user', str(user['id']), {}, now_iso)
        return {'ok': True}

    def request_password_reset(self, email: str, now_dt: datetime):
        now_iso = iso(now_dt)
        rows = self._rest('GET', '/users', params={'email': f'eq.{email}', 'deleted_at': 'is.null', 'select': 'id,organization_id'})
        if rows:
            u = rows[0]
            raw_token = secrets.token_urlsafe(24)
            self._rest('POST', '/password_reset_tokens', json_body={'token_hash': token_hash(raw_token), 'user_id': u['id'], 'expires_at': iso(now_dt + timedelta(minutes=30)), 'created_at': now_iso})
            self._audit(u['organization_id'], u['id'], 'auth.password_reset_requested', 'user', str(u['id']), {}, now_iso)
        return {
            'ok': True,
            'delivery_mode': 'smtp_unconfigured',
            'message': 'หากอีเมลนี้ลงทะเบียนอยู่ในระบบ คำขอรีเซ็ตรหัสผ่านจะถูกดำเนินการตามนโยบายอีเมลขององค์กร',
        }

    def confirm_password_reset(self, raw_token: str, new_password: str, now_dt: datetime):
        ok = self._rpc('rpc_confirm_password_reset', {'p_token_hash': token_hash(raw_token), 'p_new_password_hash': hash_password(new_password), 'p_now': iso(now_dt)})
        if not ok:
            raise HTTPException(400, 'Invalid or expired reset token')
        return {'ok': True}

    def export_personal_data(self, user: dict):
        mems = self._rest('GET', '/memberships', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'select': 'team_id,role,joined_on'})
        checkins = self._rest('GET', '/checkins', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'date.asc'})
        assessments = self._rest('GET', '/assessments', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'created_at.desc'})
        return {
            'profile': {'id': user['id'], 'email': user['email'], 'display_name': user['display_name'], 'org_role': user['org_role'], 'personal_goal': user.get('personal_goal', ''), 'consent_analytics': bool(user.get('consent_analytics', True))},
            'memberships': mems or [],
            'checkins': [checkin_json(r) for r in (checkins or [])],
            'assessments': [assessment_json(r) for r in (assessments or [])],
        }

    def delete_personal_account(self, user: dict, confirm_password: str, now_iso: str):
        if not verify_password(confirm_password, user['password_hash']):
            raise HTTPException(401, 'Password confirmation failed')
        others = self._rest('GET', '/users', params={'organization_id': f'eq.{user["organization_id"]}', 'id': f'neq.{user["id"]}', 'deleted_at': 'is.null', 'select': 'id'})
        if user['org_role'] == 'owner' and others:
            raise HTTPException(409, 'เจ้าขององค์กรที่มีสมาชิกอื่นอยู่ไม่สามารถลบบัญชีจนกว่าจะจัดการทีมเสร็จสิ้น')
        self._audit(user['organization_id'], user['id'], 'privacy.account_delete', 'user', str(user['id']), {'org_deleted': not others}, now_iso)
        if user['org_role'] == 'owner' and not others:
            self._rest('DELETE', '/organizations', params={'id': f'eq.{user["organization_id"]}'})
        else:
            owners = self._rest('GET', '/users', params={'organization_id': f'eq.{user["organization_id"]}', 'org_role': 'eq.owner', 'id': f'neq.{user["id"]}', 'limit': '1', 'select': 'id'}) or []
            if owners:
                fallback_uid = owners[0]['id']
                for tbl, col in (('followups', 'created_by'), ('team_reports', 'generated_by'), ('assessment_schedules', 'created_by'), ('invitations', 'created_by')):
                    self._rest('PATCH', f'/{tbl}', params={col: f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}'}, json_body={col: fallback_uid})
            self._rest('DELETE', '/followups', params={'subject_user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}'})
            self._rest('DELETE', '/users', params={'id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}'})
        return {'ok': True}

    def list_workspaces(self, user: dict):
        rows = self._rest('GET', '/workspaces', params={'organization_id': f'eq.{user["organization_id"]}', 'order': 'is_default.desc,id.asc'}) or []
        if user['org_role'] != 'owner':
            wms = self._rest('GET', '/workspace_members', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'select': 'workspace_id'}) or []
            allowed = {w['workspace_id'] for w in wms}
            rows = [r for r in rows if r['id'] in allowed]
        for r in rows:
            r['settings'] = _parse_json_field(r.pop('settings_json', {}), {})
        return rows

    def create_workspace(self, user: dict, name: str, description: str, now_iso: str):
        rows = self._rest('POST', '/workspaces', json_body={'organization_id': user['organization_id'], 'name': name, 'description': description, 'is_default': False, 'created_at': now_iso}, prefer='return=representation')
        ws = rows[0]
        self._rest('POST', '/workspace_members', json_body={'organization_id': user['organization_id'], 'workspace_id': ws['id'], 'user_id': user['id'], 'role': 'admin', 'created_at': now_iso})
        self._audit(user['organization_id'], user['id'], 'workspace.create', 'workspace', str(ws['id']), {}, now_iso)
        ws['settings'] = _parse_json_field(ws.pop('settings_json', {}), {})
        return ws

    def update_workspace(self, user: dict, workspace_id: int, name: str, description: str, settings: dict, now_iso: str):
        cur = self._rest('GET', '/workspaces', params={'id': f'eq.{workspace_id}', 'organization_id': f'eq.{user["organization_id"]}'})
        if not cur:
            raise HTTPException(404, 'Workspace not found')
        cur_settings = _parse_json_field(cur[0].get('settings_json'), {})
        cur_settings.update(settings)
        rows = self._rest('PATCH', '/workspaces', params={'id': f'eq.{workspace_id}', 'organization_id': f'eq.{user["organization_id"]}'}, json_body={'name': name, 'description': description, 'settings_json': cur_settings}, prefer='return=representation')
        self._audit(user['organization_id'], user['id'], 'workspace.update', 'workspace', str(workspace_id), {}, now_iso)
        ws = rows[0]
        ws['settings'] = _parse_json_field(ws.pop('settings_json', {}), {})
        return ws

    def list_teams(self, user: dict):
        all_teams = self._rest('GET', '/teams', params={'organization_id': f'eq.{user["organization_id"]}', 'is_archived': 'eq.false', 'order': 'id.asc'}) or []
        mems = self._rest('GET', '/memberships', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'select': 'team_id,role'}) or []
        role_map = {m['team_id']: m['role'] for m in mems}
        out = []
        for t in all_teams:
            if user['org_role'] == 'owner':
                out.append(team_json(t, 'owner'))
            elif t['id'] in role_map:
                out.append(team_json(t, role_map[t['id']]))
        return out

    def create_team(self, user: dict, workspace_id: int | None, name: str, description: str, now_dt: datetime, today: date):
        code = secrets.token_urlsafe(18)
        row = self._rpc(
            'rpc_create_team',
            {
                'p_org_id': user['organization_id'],
                'p_user_id': user['id'],
                'p_workspace_id': workspace_id,
                'p_name': name,
                'p_description': description,
                'p_join_code': code,
                'p_joined_on': today.isoformat(),
                'p_now': iso(now_dt),
            },
        )
        return team_json(row, 'owner')

    def update_team(self, user: dict, team_id: int, name: str, description: str, now_iso: str):
        _, role = self._resolve_team_access(user, team_id, manage=True)
        rows = self._rest('PATCH', '/teams', params={'id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}'}, json_body={'name': name, 'description': description}, prefer='return=representation')
        self._audit(user['organization_id'], user['id'], 'team.update', 'team', str(team_id), {}, now_iso)
        return team_json(rows[0], role)

    def delete_team(self, user: dict, team_id: int, confirm_name: str, now_iso: str):
        team_row, _ = self._resolve_team_access(user, team_id, manage=True)
        if team_row['name'] != confirm_name:
            raise HTTPException(422, 'ชื่อทีมที่ยืนยันไม่ตรงกัน')
        self._audit(user['organization_id'], user['id'], 'team.delete', 'team', str(team_id), {'name': team_row['name']}, now_iso)
        self._rest('DELETE', '/teams', params={'id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}'})
        return {'ok': True, 'deleted_team_id': team_id}

    def join_team(self, user: dict, code: str, now_dt: datetime, today: date):
        row = self._rpc(
            'rpc_join_team',
            {
                'p_org_id': user['organization_id'],
                'p_user_id': user['id'],
                'p_user_email': user['email'],
                'p_code': code,
                'p_joined_on': today.isoformat(),
                'p_now': iso(now_dt),
            },
        )
        eff_role = 'owner' if user['org_role'] == 'owner' else row.get('membership_role', 'member')
        return team_json(row, eff_role)

    def list_members(self, user: dict, team_id: int):
        self._resolve_team_access(user, team_id, manage=True)
        mems = self._rest('GET', '/memberships', params={'team_id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'user_id.asc', 'select': 'user_id,role,joined_on'}) or []
        if not mems:
            return []
        ids_csv = ','.join(str(m['user_id']) for m in mems)
        users = self._rest('GET', '/users', params={'id': f'in.({ids_csv})', 'deleted_at': 'is.null', 'select': 'id,display_name'}) or []
        names = {u['id']: u['display_name'] for u in users}
        return [{'user_id': m['user_id'], 'display_name': names[m['user_id']], 'role': m['role'], 'joined_on': m['joined_on']} for m in mems if m['user_id'] in names]

    def update_member_role(self, actor: dict, team_id: int, target_user_id: int, role: str, now_iso: str):
        self._resolve_team_access(actor, team_id)
        mems = self._rest('GET', '/memberships', params={'team_id': f'eq.{team_id}', 'user_id': f'eq.{target_user_id}', 'organization_id': f'eq.{actor["organization_id"]}', 'select': 'user_id'})
        if not mems:
            raise HTTPException(404, 'Membership not found')
        if actor['org_role'] != 'owner':
            raise HTTPException(403, 'Owner required')
        self._rest('PATCH', '/memberships', params={'team_id': f'eq.{team_id}', 'user_id': f'eq.{target_user_id}', 'organization_id': f'eq.{actor["organization_id"]}'}, json_body={'role': role})
        self._audit(actor['organization_id'], actor['id'], 'member.role_change', 'membership', f'{team_id}:{target_user_id}', {'role': role}, now_iso)
        return {'user_id': target_user_id, 'role': role}

    def list_invitations(self, user: dict, team_id: int, now_iso: str):
        self._resolve_team_access(user, team_id, manage=True)
        rows = self._rest('GET', '/invitations', params={'team_id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'id.desc'}) or []
        for d in rows:
            if d['revoked_at'] is not None:
                d['status'] = 'revoked'
            elif _norm_iso(d['expires_at']) <= now_iso:
                d['status'] = 'expired'
            elif d['use_count'] >= d['max_uses']:
                d['status'] = 'exhausted'
            else:
                d['status'] = 'active'
        return rows

    def create_invitation(self, user: dict, team_id: int, invited_email: str | None, role: str, expires_in_hours: int, max_uses: int, now_dt: datetime):
        if role == 'manager' and user['org_role'] != 'owner':
            raise HTTPException(403, 'Owner required to invite managers')
        team_row, _ = self._resolve_team_access(user, team_id, manage=True)
        now_iso = iso(now_dt)
        exp_iso = iso(now_dt + timedelta(hours=expires_in_hours))
        code = 'INV-' + secrets.token_urlsafe(14)
        rows = self._rest(
            'POST',
            '/invitations',
            json_body={
                'organization_id': user['organization_id'],
                'workspace_id': team_row['workspace_id'],
                'team_id': team_id,
                'code': code,
                'invited_email': invited_email,
                'role': role,
                'created_by': user['id'],
                'expires_at': exp_iso,
                'max_uses': max_uses,
                'use_count': 0,
                'created_at': now_iso,
            },
            prefer='return=representation',
        )
        inv = rows[0]
        inv['status'] = 'active'
        self._audit(user['organization_id'], user['id'], 'invitation.create', 'invitation', str(inv['id']), {'team_id': team_id, 'role': role}, now_iso)
        return inv

    def revoke_invitation(self, user: dict, team_id: int, invitation_id: int, now_iso: str):
        self._resolve_team_access(user, team_id, manage=True)
        rows = self._rest('PATCH', '/invitations', params={'id': f'eq.{invitation_id}', 'team_id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}'}, json_body={'revoked_at': now_iso}, prefer='return=representation')
        if not rows:
            raise HTTPException(404, 'Invitation not found')
        self._audit(user['organization_id'], user['id'], 'invitation.revoke', 'invitation', str(invitation_id), {'team_id': team_id}, now_iso)
        return {'id': invitation_id, 'status': 'revoked', 'revoked_at': now_iso}

    def save_checkin(self, user: dict, today_str: str, mood: int, mood_tags: list[str], activity: str, private_note: str, now_iso: str):
        rows = self._rest(
            'POST',
            '/checkins',
            params={'on_conflict': 'user_id,date'},
            json_body={
                'organization_id': user['organization_id'],
                'user_id': user['id'],
                'date': today_str,
                'mood': mood,
                'mood_tags': mood_tags,
                'activity': activity,
                'private_note': private_note,
                'updated_at': now_iso,
            },
            prefer='resolution=merge-duplicates,return=representation',
        )
        return checkin_json(rows[0])

    def get_checkins(self, user: dict, first: str, last: str, recent_start: str, today: date):
        rows = self._rest(
            'GET',
            '/checkins',
            params={
                'user_id': f'eq.{user["id"]}',
                'organization_id': f'eq.{user["organization_id"]}',
                'and': f'(date.gte.{first},date.lte.{last})',
                'order': 'date.asc',
            },
        ) or []
        recent = self._rest(
            'GET',
            '/checkins',
            params={
                'user_id': f'eq.{user["id"]}',
                'organization_id': f'eq.{user["organization_id"]}',
                'and': f'(date.gte.{recent_start},date.lte.{today.isoformat()})',
                'select': 'date,mood',
            },
        ) or []
        return {'from': first, 'to': last, 'entries': [checkin_json(r) for r in rows], 'insight': trend(recent, today)}

    def get_member_dashboard(self, user: dict, today: date):
        today_str = today.isoformat()
        start_30 = (today - timedelta(days=29)).isoformat()
        start_14 = (today - timedelta(days=13)).isoformat()
        rows_30 = self._rest(
            'GET',
            '/checkins',
            params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'and': f'(date.gte.{start_30},date.lte.{today_str})', 'order': 'date.asc', 'select': 'date,mood,mood_tags'},
        ) or []
        ass_rows = self._rest(
            'GET',
            '/assessments',
            params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'created_at.desc,id.desc', 'limit': '1'},
        ) or []
        mems = self._rest('GET', '/memberships', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'select': 'team_id'}) or []
        schedules = []
        if mems:
            tids = ','.join(str(m['team_id']) for m in mems)
            sched_rows = self._rest('GET', '/assessment_schedules', params={'team_id': f'in.({tids})', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'due_date.asc'}) or []
            teams_rows = self._rest('GET', '/teams', params={'id': f'in.({tids})', 'select': 'id,name'}) or []
            t_names = {t['id']: t['name'] for t in teams_rows}
            for s in sched_rows:
                s['team_name'] = t_names.get(s['team_id'], '')
                schedules.append(s)
        rows_14 = [r for r in rows_30 if r['date'] >= start_14]
        tag_counts: dict[str, int] = {}
        for r in rows_30:
            for tag in _parse_json_field(r.get('mood_tags'), []):
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
        top_tags = sorted([{'tag': k, 'count': v} for k, v in tag_counts.items()], key=lambda x: (-x['count'], x['tag']))[:6]
        mean_30 = round(sum(r['mood'] for r in rows_30) / len(rows_30), 2) if rows_30 else None
        today_entry = next((r for r in rows_30 if r['date'] == today_str), None)
        return {
            'today': today_str,
            'checked_in_today': today_entry is not None,
            'today_mood': today_entry['mood'] if today_entry else None,
            'insight_7d': trend(rows_14, today),
            'summary_30d': {'count': len(rows_30), 'mean_mood': mean_30},
            'recent_series': [{'date': r['date'], 'mood': r['mood']} for r in rows_14],
            'top_tags': top_tags,
            'assessment_status': {
                'validation_status': 'pending_validation',
                'latest': assessment_json(ass_rows[0]) if ass_rows else None,
                'upcoming_schedules': schedules,
            },
            'resources': WELLBEING_RESOURCES,
        }

    def _fetch_team_roster_and_data(self, user: dict, team_id: int, start_date: str, end_date: str):
        roster_raw = self.list_members(user, team_id)
        member_ids = [m['user_id'] for m in roster_raw]
        join_map = {m['user_id']: m['joined_on'] for m in roster_raw}
        checkins = []
        assessments = []
        if member_ids:
            ids_csv = ','.join(str(uid) for uid in member_ids)
            all_c = self._rest(
                'GET',
                '/checkins',
                params={'organization_id': f'eq.{user["organization_id"]}', 'user_id': f'in.({ids_csv})', 'and': f'(date.gte.{start_date},date.lte.{end_date})', 'select': 'user_id,date,mood'},
            ) or []
            checkins = [c for c in all_c if c['date'] >= join_map[c['user_id']]]
            all_a = self._rest(
                'GET',
                '/assessments',
                params={'organization_id': f'eq.{user["organization_id"]}', 'user_id': f'in.({ids_csv})', 'order': 'id.desc', 'select': 'id,user_id,score,exhaustion_score,cynicism_score,inefficacy_score,risk_level,created_at'},
            ) or []
            seen = set()
            for a in all_a:
                if a['user_id'] not in seen:
                    seen.add(a['user_id'])
                    assessments.append(a)
        return roster_raw, checkins, assessments

    def get_dashboard(self, user: dict, team_id: int, today: date):
        team, _ = self._resolve_team_access(user, team_id, manage=True)
        today_text = today.isoformat()
        yesterday = (today - timedelta(days=1)).isoformat()
        missing_start = (today - timedelta(days=2)).isoformat()
        roster, recent, latest_assessments = self._fetch_team_roster_and_data(user, team_id, (today - timedelta(days=13)).isoformat(), today_text)
        days = []
        for offset in range(6, -1, -1):
            day = (today - timedelta(days=offset)).isoformat()
            eligible = sum(1 for member in roster if member['joined_on'] <= day)
            moods = [r['mood'] for r in recent if r['date'] == day]
            days.append({
                'date': day,
                'eligible_members': eligible,
                'checkin_count': len(moods),
                'participation_rate': round(100.0 * len(moods) / eligible, 1) if eligible else None,
                'mean_mood': round(sum(moods) / len(moods), 2) if moods else None,
            })
        member_ids = [m['user_id'] for m in roster]
        latest_by_user = {}
        if member_ids:
            ids_csv = ','.join(str(uid) for uid in member_ids)
            join_map = {m['user_id']: m['joined_on'] for m in roster}
            all_up_to_today = self._rest(
                'GET',
                '/checkins',
                params={'organization_id': f'eq.{user["organization_id"]}', 'user_id': f'in.({ids_csv})', 'date': f'lte.{today_text}', 'order': 'date.desc', 'select': 'user_id,date,mood'},
            ) or []
            for c in all_up_to_today:
                if c['user_id'] not in latest_by_user and c['date'] >= join_map[c['user_id']]:
                    latest_by_user[c['user_id']] = c
        candidates = []
        for member in roster:
            entry = latest_by_user.get(member['user_id'])
            reasons = []
            if entry is not None and yesterday <= entry['date'] <= today_text and entry['mood'] <= 1:
                reasons.append('low_mood')
            if member['joined_on'] <= missing_start and (entry is None or entry['date'] < missing_start):
                reasons.append('missing_3_days')
            if reasons:
                candidates.append({'user_id': member['user_id'], 'display_name': member['display_name'], 'reasons': reasons})
        return {
            'team': {'id': team['id'], 'name': team['name']},
            'today': today_text,
            'member_count': len(roster),
            'days': days,
            'trend': trend(recent, today),
            'followup_candidates': candidates,
            'disclaimer': DISCLAIMER,
            'burnout_summary': compute_burnout_summary(latest_assessments, len(roster)),
        }

    def get_team_analytics(self, user: dict, team_id: int, period: str, today: date):
        team, _ = self._resolve_team_access(user, team_id, manage=True)
        window_days = 7 if period == 'weekly' else 30
        today_str = today.isoformat()
        curr_start = (today - timedelta(days=window_days - 1)).isoformat()
        prev_start = (today - timedelta(days=window_days * 2 - 1)).isoformat()
        roster, rows, latest_ass = self._fetch_team_roster_and_data(user, team_id, prev_start, today_str)
        current_rows = [r for r in rows if curr_start <= r['date'] <= today_str]
        prev_rows = [r for r in rows if prev_start <= r['date'] < curr_start]
        cm = sum(r['mood'] for r in current_rows) / len(current_rows) if current_rows else None
        pm = sum(r['mood'] for r in prev_rows) / len(prev_rows) if prev_rows else None
        possible_slots = sum(min(window_days, max(0, (today - date.fromisoformat(m['joined_on'])).days + 1)) for m in roster if m['joined_on'] <= today_str)
        completeness = round(100.0 * len(current_rows) / possible_slots, 1) if possible_slots > 0 else 0.0
        series = []
        for offset in range(window_days - 1, -1, -1):
            d_str = (today - timedelta(days=offset)).isoformat()
            eligible = sum(1 for m in roster if m['joined_on'] <= d_str)
            day_moods = [r['mood'] for r in current_rows if r['date'] == d_str]
            series.append({'date': d_str, 'checkin_count': len(day_moods), 'eligible_members': eligible, 'mean_mood': round(sum(day_moods) / len(day_moods), 2) if day_moods else None})
        return {
            'team': {'id': team['id'], 'name': team['name']},
            'period': period,
            'window_days': window_days,
            'from': curr_start,
            'to': today_str,
            'member_count': len(roster),
            'is_empty_state': len(current_rows) == 0,
            'data_completeness': completeness,
            'current_period': {'count': len(current_rows), 'mean_mood': round(cm, 2) if cm is not None else None},
            'previous_period': {'count': len(prev_rows), 'mean_mood': round(pm, 2) if pm is not None else None},
            'delta': round(cm - pm, 2) if cm is not None and pm is not None else None,
            'daily_series': series,
            'burnout_summary': compute_burnout_summary(latest_ass, len(roster)),
            'data_origin': 'real_database_records',
        }

    def list_followups(self, user: dict, team_id: int):
        self._resolve_team_access(user, team_id, manage=True)
        rows = self._rest('GET', '/followups', params={'team_id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'created_at.desc,id.desc'}) or []
        return [followup_json(r) for r in rows]

    def create_followup(self, user: dict, team_id: int, subject_user_id: int | None, scope: str, category: str, action: str, target_date: str | None, now_iso: str):
        self._resolve_team_access(user, team_id, manage=True)
        if subject_user_id is not None:
            mems = self._rest('GET', '/memberships', params={'team_id': f'eq.{team_id}', 'user_id': f'eq.{subject_user_id}', 'organization_id': f'eq.{user["organization_id"]}', 'select': 'user_id'})
            if not mems:
                raise HTTPException(404, 'Subject not found')
        rows = self._rest(
            'POST',
            '/followups',
            json_body={
                'organization_id': user['organization_id'],
                'team_id': team_id,
                'subject_user_id': subject_user_id,
                'created_by': user['id'],
                'scope': scope,
                'category': category,
                'action': action,
                'target_date': target_date,
                'status': 'open',
                'created_at': now_iso,
                'updated_at': now_iso,
            },
            prefer='return=representation',
        )
        self._audit(user['organization_id'], user['id'], 'followup.create', 'followup', str(rows[0]['id']), {'team_id': team_id, 'scope': scope}, now_iso)
        return followup_json(rows[0])

    def update_followup(self, user: dict, team_id: int, followup_id: int, action: str, status: str, category: str | None, target_date: str | None, now_iso: str):
        self._resolve_team_access(user, team_id, manage=True)
        patch = {'action': action, 'status': status, 'updated_at': now_iso}
        if category is not None:
            patch['category'] = category
        if target_date is not None:
            patch['target_date'] = target_date
        rows = self._rest('PATCH', '/followups', params={'id': f'eq.{followup_id}', 'team_id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}'}, json_body=patch, prefer='return=representation')
        if not rows:
            raise HTTPException(404, 'Followup not found')
        self._audit(user['organization_id'], user['id'], 'followup.update', 'followup', str(followup_id), {'team_id': team_id, 'status': status}, now_iso)
        return followup_json(rows[0])

    def get_monthly_report(self, user: dict, team_id: int, month: str):
        team, _ = self._resolve_team_access(user, team_id, manage=True)
        roster = self.list_members(user, team_id)
        member_ids = [r['user_id'] for r in roster]
        y, m = map(int, month.split('-'))
        next_y, next_m = (y + 1, 1) if m == 12 else (y, m + 1)
        prev_y, prev_m = (y - 1, 12) if m == 1 else (y, m - 1)
        month_start = f'{month}-01'
        next_month_start = f'{next_y:04d}-{next_m:02d}-01'
        prev_month_start = f'{prev_y:04d}-{prev_m:02d}-01'
        checkin_rows, prev_checkins, latest_ass = [], [], []
        if member_ids:
            ids_csv = ','.join(str(uid) for uid in member_ids)
            checkin_rows = self._rest(
                'GET',
                '/checkins',
                params={'organization_id': f'eq.{user["organization_id"]}', 'user_id': f'in.({ids_csv})', 'and': f'(date.gte.{month_start},date.lt.{next_month_start})', 'select': 'user_id,date,mood'},
            ) or []
            prev_checkins = self._rest(
                'GET',
                '/checkins',
                params={'organization_id': f'eq.{user["organization_id"]}', 'user_id': f'in.({ids_csv})', 'and': f'(date.gte.{prev_month_start},date.lt.{month_start})', 'select': 'user_id,date,mood'},
            ) or []
            all_ass = self._rest(
                'GET',
                '/assessments',
                params={'organization_id': f'eq.{user["organization_id"]}', 'user_id': f'in.({ids_csv})', 'and': f'(created_at.gte.{month_start}T00:00:00Z,created_at.lt.{next_month_start}T00:00:00Z)', 'order': 'id.desc', 'select': 'id,user_id,score,exhaustion_score,cynicism_score,inefficacy_score,risk_level'},
            ) or []
            seen = set()
            for a in all_ass:
                if a['user_id'] not in seen:
                    seen.add(a['user_id'])
                    latest_ass.append(a)
        followup_rows = self._rest('GET', '/followups', params={'team_id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}', 'select': 'status'}) or []
        return build_monthly_report_payload(team, month, roster, checkin_rows, latest_ass, followup_rows, prev_checkins)

    def save_team_report(self, user: dict, team_id: int, period_type: str, period_key: str, now_dt: datetime):
        now_iso = iso(now_dt)
        if period_type == 'monthly':
            if not re.fullmatch(r'^\d{4}-(?:0[1-9]|1[0-2])$', period_key):
                raise HTTPException(422, 'Invalid month format (YYYY-MM)')
            payload = self.get_monthly_report(user, team_id, period_key)
        else:
            payload = self.get_team_analytics(user, team_id, 'weekly', bangkok_date(now_dt))
        rows = self._rest(
            'POST',
            '/team_reports',
            json_body={'organization_id': user['organization_id'], 'team_id': team_id, 'period_type': period_type, 'period_key': period_key, 'payload_json': payload, 'generated_by': user['id'], 'created_at': now_iso},
            prefer='return=representation',
        )
        rep = rows[0]
        self._audit(user['organization_id'], user['id'], 'report.snapshot', 'team_report', str(rep['id']), {'team_id': team_id, 'period_key': period_key}, now_iso)
        rep['payload'] = _parse_json_field(rep.pop('payload_json', {}), {})
        return rep

    def list_team_reports(self, user: dict, team_id: int):
        self._resolve_team_access(user, team_id, manage=True)
        rows = self._rest('GET', '/team_reports', params={'team_id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'id.desc', 'limit': '24'}) or []
        for r in rows:
            r['payload'] = _parse_json_field(r.pop('payload_json', {}), {})
        return rows

    def get_assessment(self, user: dict):
        tpls = self._rest('GET', '/assessment_templates', params={'is_active': 'eq.true', 'or': f'(organization_id.is.null,organization_id.eq.{user["organization_id"]})', 'order': 'id.asc', 'limit': '1'}) or []
        tpl = tpls[0] if tpls else None
        questions = []
        if tpl:
            q_rows = self._rest('GET', '/assessment_questions', params={'template_id': f'eq.{tpl["id"]}', 'order': 'question_order.asc'}) or []
            questions = [{'id': r['question_order'], 'question_id': r['id'], 'dimension': r['dimension'], 'text': r['text']} for r in q_rows]
        ass_rows = self._rest('GET', '/assessments', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'created_at.desc,id.desc', 'limit': '1'}) or []
        mems = self._rest('GET', '/memberships', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'select': 'team_id'}) or []
        schedules = []
        if mems:
            tids = ','.join(str(m['team_id']) for m in mems)
            schedules = self._rest('GET', '/assessment_schedules', params={'team_id': f'in.({tids})', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'due_date.asc'}) or []
            teams_rows = self._rest('GET', '/teams', params={'id': f'in.({tids})', 'select': 'id,name'}) or []
            t_names = {t['id']: t['name'] for t in teams_rows}
            for s in schedules:
                s['team_name'] = t_names.get(s['team_id'], '')
        return {
            'status': tpl['validation_status'] if tpl else 'pending_validation',
            'validation_status': tpl['validation_status'] if tpl else 'pending_validation',
            'template': tpl or {'code': 'burningupp_v1_pending', 'validation_status': 'pending_validation', 'source_notice': ASSESSMENT_SOURCE_NOTICE},
            'disclaimer': ASSESSMENT_SOURCE_NOTICE,
            'questions': questions or ASSESSMENT_QUESTIONS,
            'scale': ASSESSMENT_SCALE,
            'latest': assessment_json(ass_rows[0]) if ass_rows else None,
            'schedules': schedules,
        }

    def submit_assessment(self, user: dict, answers: list[int], team_id: int | None, template_id: int | None, schedule_id: int | None, now_dt: datetime):
        exhaustion_score = round(sum(answers[0:4]) / 4.0, 2)
        cynicism_score = round(sum(answers[4:8]) / 4.0, 2)
        inefficacy_score = round(sum(answers[8:12]) / 4.0, 2)
        score = round(sum(answers) / 12.0, 2)
        risk_level = 'low' if score < 1.5 else ('moderate' if score < 2.8 else 'high')
        if team_id is not None:
            self._resolve_team_access(user, team_id, manage=False)
            resolved_team = team_id
        else:
            mems = self._rest('GET', '/memberships', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'team_id.asc', 'limit': '1', 'select': 'team_id'})
            if mems:
                resolved_team = mems[0]['team_id']
            else:
                teams = self._rest('GET', '/teams', params={'organization_id': f'eq.{user["organization_id"]}', 'is_archived': 'eq.false', 'order': 'id.asc', 'limit': '1', 'select': 'id'})
                if not teams:
                    raise HTTPException(422, 'No team in organization')
                resolved_team = teams[0]['id']
        tpls = self._rest('GET', '/assessment_templates', params={'is_active': 'eq.true', 'order': 'id.asc', 'limit': '1'}) or []
        resolved_tpl = template_id or (tpls[0]['id'] if tpls else 1)
        val_status = tpls[0]['validation_status'] if tpls else 'pending_validation'
        row = self._rpc(
            'rpc_submit_assessment',
            {
                'p_org_id': user['organization_id'],
                'p_user_id': user['id'],
                'p_team_id': resolved_team,
                'p_template_id': resolved_tpl,
                'p_schedule_id': schedule_id,
                'p_score': score,
                'p_exhaustion': exhaustion_score,
                'p_cynicism': cynicism_score,
                'p_inefficacy': inefficacy_score,
                'p_risk_level': risk_level,
                'p_validation_status': val_status,
                'p_answers': answers,
                'p_now': iso(now_dt),
            },
        )
        return assessment_json(row)

    def assessment_history(self, user: dict):
        rows = self._rest('GET', '/assessments', params={'user_id': f'eq.{user["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'created_at.desc,id.desc'}) or []
        return [assessment_json(r) for r in rows]

    def list_assessment_schedules(self, user: dict, team_id: int):
        self._resolve_team_access(user, team_id, manage=True)
        member_count = len(self.list_members(user, team_id))
        rows = self._rest('GET', '/assessment_schedules', params={'team_id': f'eq.{team_id}', 'organization_id': f'eq.{user["organization_id"]}', 'order': 'due_date.desc,id.desc'}) or []
        for d in rows:
            ass = self._rest('GET', '/assessments', params={'schedule_id': f'eq.{d["id"]}', 'organization_id': f'eq.{user["organization_id"]}', 'select': 'user_id'}) or []
            comp = len({a['user_id'] for a in ass})
            d['completed_count'] = comp
            d['member_count'] = member_count
            d['completion_rate'] = round(100.0 * comp / member_count, 1) if member_count > 0 else 0.0
        return rows

    def create_assessment_schedule(self, user: dict, team_id: int, title: str, cadence: str, due_date: str, now_iso: str):
        self._resolve_team_access(user, team_id, manage=True)
        tpls = self._rest('GET', '/assessment_templates', params={'is_active': 'eq.true', 'order': 'id.asc', 'limit': '1'}) or []
        tpl_id = tpls[0]['id'] if tpls else 1
        rows = self._rest('POST', '/assessment_schedules', json_body={'organization_id': user['organization_id'], 'team_id': team_id, 'template_id': tpl_id, 'title': title, 'cadence': cadence, 'due_date': due_date, 'created_by': user['id'], 'created_at': now_iso}, prefer='return=representation')
        row = rows[0]
        row['completed_count'] = 0
        self._audit(user['organization_id'], user['id'], 'assessment.schedule_create', 'assessment_schedule', str(row['id']), {'team_id': team_id}, now_iso)
        return row

    def list_org_audit_logs(self, user: dict, limit: int = 50):
        rows = self._rest('GET', '/audit_logs', params={'organization_id': f'eq.{user["organization_id"]}', 'order': 'id.desc', 'limit': str(limit)}) or []
        for r in rows:
            r['metadata'] = _parse_json_field(r.pop('metadata_json', {}), {})
        return rows

    def get_platform_admin_overview(self, limit: int = 40):
        orgs = self._rest('GET', '/organizations', params={'select': 'id'}) or []
        ws = self._rest('GET', '/workspaces', params={'select': 'id'}) or []
        teams = self._rest('GET', '/teams', params={'select': 'id'}) or []
        users = self._rest('GET', '/users', params={'deleted_at': 'is.null', 'select': 'id'}) or []
        logs = self._rest('GET', '/audit_logs', params={'order': 'id.desc', 'limit': str(limit)}) or []
        for r in logs:
            r['metadata'] = _parse_json_field(r.pop('metadata_json', {}), {})
        return {
            'service_status': 'healthy',
            'database_mode': 'supabase',
            'aggregate_counts': {'organizations': len(orgs), 'workspaces': len(ws), 'teams': len(teams), 'users': len(users)},
            'privacy_notice': 'ผู้ดูแลแพลตฟอร์มเห็นเฉพาะสถิติรวมและ Audit Logs เชิงปฏิบัติการ ไม่สามารถเข้าถึงบันทึกส่วนตัวหรือคำตอบแบบประเมินรายบุคคล',
            'recent_audit_logs': logs,
        }


# ---------------------------------------------------------------------------
# FastAPI Application Factory
# ---------------------------------------------------------------------------

def create_app(data_dir=None, *, supabase_url=None, supabase_key=None, supabase_transport=None):
    app = FastAPI(title='BurningUpp API')

    in_pytest = 'PYTEST_CURRENT_TEST' in os.environ
    dotenv_disabled = os.environ.get('PYTHON_DOTENV_DISABLED') == '1'
    if data_dir is None and not in_pytest and not dotenv_disabled:
        _load_dotenv_file(Path(__file__).resolve().parent.parent / '.env')

    admin_raw = os.environ.get('PLATFORM_ADMIN_EMAILS', '')
    admin_emails = {e.strip().lower() for e in admin_raw.split(',') if e.strip()}

    eff_sb_url = supabase_url or (os.environ.get('SUPABASE_URL', '').strip() if (data_dir is None and not in_pytest) else '')
    eff_sb_key = supabase_key or (
        (os.environ.get('SUPABASE_SECRET_KEY') or os.environ.get('SUPABASE_SERVICE_ROLE_KEY') or '').strip()
        if (data_dir is None and not in_pytest) else ''
    )

    if eff_sb_url and eff_sb_key:
        app.state.db_mode = 'supabase'
        app.state.db_path = None
        store = SupabaseStore(eff_sb_url, eff_sb_key, admin_emails, transport=supabase_transport)
    else:
        # Resolve independently for every factory call; never cache APP_DATA_DIR globally.
        directory = Path(data_dir) if data_dir is not None else Path(
            os.environ.get('APP_DATA_DIR') or Path(__file__).resolve().parent / 'data'
        )
        directory = directory.expanduser().resolve()
        directory.mkdir(parents=True, exist_ok=True)
        app.state.db_mode = 'sqlite'
        app.state.db_path = directory / 'burningupp.sqlite3'
        store = SqliteStore(app.state.db_path, admin_emails)

    app.state.store = store
    app.state.clock = utc_now
    app.state.platform_admin_emails = admin_emails
    # A valid dummy hash avoids skipping password derivation for unknown accounts.
    app.state.dummy_password_hash = hash_password(secrets.token_urlsafe(32))

    def require_user(request: Request):
        token = request.cookies.get(COOKIE)
        if not token or len(token) > 512:
            raise HTTPException(401, 'Unauthenticated')
        user = store.authenticate(token, iso(now_for(request.app)))
        if user is None:
            raise HTTPException(401, 'Unauthenticated')
        return user

    def owner_required(user):
        if user['org_role'] != 'owner':
            raise HTTPException(403, 'Owner required')

    def platform_admin_required(user):
        if user['org_role'] != 'platform_admin' and user['email'] not in app.state.platform_admin_emails:
            raise HTTPException(403, 'Platform administrator required')

    @app.exception_handler(RequestValidationError)
    async def invalid_payload(request, exc):
        return JSONResponse(status_code=422, content={'detail': 'Invalid request payload or parameters'})

    @app.middleware('http')
    async def mutation_guard(request, call_next):
        if request.url.path.startswith('/api/') and request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            origin = request.headers.get('origin')
            expected = f'{request.url.scheme}://{request.url.netloc}'
            if origin is not None and origin != expected:
                return JSONResponse(status_code=403, content={'detail': 'Origin not allowed'})
            raw_length = request.headers.get('content-length')
            try:
                has_body = bool(await request.body()) if raw_length is None else int(raw_length) != 0
            except ValueError:
                return JSONResponse(status_code=422, content={'detail': 'Invalid Content-Length'})
            if has_body:
                media_type = request.headers.get('content-type', '').split(';', 1)[0].strip().lower()
                if media_type != 'application/json':
                    return JSONResponse(status_code=415, content={'detail': 'Content-Type must be application/json'})
        response = await call_next(request)
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.get('/api/health')
    def health():
        return {
            'ok': True,
            'service': 'BurningUpp',
            'database_mode': app.state.db_mode,
            'supabase_configured': app.state.db_mode == 'supabase',
        }

    @app.post('/api/auth/register-organization', status_code=201)
    def register_organization(payload: RegisterOrganization, request: Request, response: Response):
        now = now_for(app)
        today = bangkok_date(now)
        result, token = store.register_organization(payload.organization_name, payload.email, hash_password(payload.password), payload.display_name, now, today)
        set_session(response, request, token)
        return result

    @app.post('/api/auth/register-member', status_code=201)
    def register_member(payload: RegisterMember, request: Request, response: Response):
        now = now_for(app)
        today = bangkok_date(now)
        result, token = store.register_member(payload.join_code, payload.email, hash_password(payload.password), payload.display_name, now, today)
        set_session(response, request, token)
        return result

    @app.post('/api/auth/login')
    def login(payload: Credentials, request: Request, response: Response):
        now = now_for(app)
        today = bangkok_date(now)
        result, token = store.login(payload.email, payload.password, app.state.dummy_password_hash, now, today)
        set_session(response, request, token)
        return result

    @app.post('/api/auth/logout')
    def logout(request: Request, response: Response, user=Depends(require_user)):
        store.logout(request.cookies[COOKIE], user, iso(now_for(app)))
        response.delete_cookie(COOKIE, path='/', secure=request.url.scheme == 'https', httponly=True, samesite='lax')
        return {'ok': True}

    @app.post('/api/auth/change-password')
    def change_password(payload: ChangePassword, request: Request, user=Depends(require_user)):
        return store.change_password(user, payload.current_password, payload.new_password, request.cookies.get(COOKIE), iso(now_for(app)))

    @app.post('/api/auth/password-reset/request')
    def password_reset_request(payload: PasswordResetRequest):
        return store.request_password_reset(payload.email, now_for(app))

    @app.post('/api/auth/password-reset/confirm')
    def password_reset_confirm(payload: PasswordResetConfirm):
        return store.confirm_password_reset(payload.token, payload.new_password, now_for(app))

    @app.get('/api/me')
    def me(user=Depends(require_user)):
        return store.get_me(user, bangkok_date(now_for(app)))

    @app.patch('/api/me')
    def update_me(payload: Profile, user=Depends(require_user)):
        return store.update_me(user, payload.display_name, payload.personal_goal, iso(now_for(app)))

    @app.patch('/api/me/privacy')
    def update_privacy(payload: PrivacyUpdate, user=Depends(require_user)):
        return store.update_privacy(user, payload.consent_analytics, iso(now_for(app)))

    @app.get('/api/me/export')
    def export_personal(user=Depends(require_user)):
        return store.export_personal_data(user)

    @app.delete('/api/me')
    def delete_account(payload: DeleteAccount, request: Request, response: Response, user=Depends(require_user)):
        result = store.delete_personal_account(user, payload.confirm_password, iso(now_for(app)))
        response.delete_cookie(COOKIE, path='/', secure=request.url.scheme == 'https', httponly=True, samesite='lax')
        return result

    @app.get('/api/me/dashboard')
    def member_dashboard(user=Depends(require_user)):
        return store.get_member_dashboard(user, bangkok_date(now_for(app)))

    @app.get('/api/workspaces')
    def list_workspaces(user=Depends(require_user)):
        return {'workspaces': store.list_workspaces(user)}

    @app.post('/api/workspaces', status_code=201)
    def create_workspace(payload: WorkspaceCreate, user=Depends(require_user)):
        owner_required(user)
        return store.create_workspace(user, payload.name, payload.description, iso(now_for(app)))

    @app.patch('/api/workspaces/{workspace_id}')
    def update_workspace(workspace_id: int, payload: WorkspaceUpdate, user=Depends(require_user)):
        owner_required(user)
        settings = {'anonymity_threshold': payload.anonymity_threshold, 'checkin_policy': payload.checkin_policy}
        return store.update_workspace(user, workspace_id, payload.name, payload.description, settings, iso(now_for(app)))

    @app.get('/api/teams')
    def list_teams(user=Depends(require_user)):
        return {'teams': store.list_teams(user)}

    @app.post('/api/teams', status_code=201)
    def create_team(payload: TeamName, user=Depends(require_user)):
        owner_required(user)
        now = now_for(app)
        return store.create_team(user, payload.workspace_id, payload.name, payload.description, now, bangkok_date(now))

    @app.patch('/api/teams/{team_id}')
    def update_team(team_id: int, payload: TeamUpdate, user=Depends(require_user)):
        return store.update_team(user, team_id, payload.name, payload.description, iso(now_for(app)))

    @app.delete('/api/teams/{team_id}')
    def delete_team(team_id: int, payload: TeamDelete, user=Depends(require_user)):
        owner_required(user)
        return store.delete_team(user, team_id, payload.confirm_name, iso(now_for(app)))

    @app.post('/api/teams/join')
    def join_team(payload: JoinTeam, user=Depends(require_user)):
        now = now_for(app)
        return store.join_team(user, payload.join_code, now, bangkok_date(now))

    @app.get('/api/teams/{team_id}/members')
    def members(team_id: int, user=Depends(require_user)):
        return {'members': store.list_members(user, team_id)}

    @app.patch('/api/teams/{team_id}/members/{user_id}')
    def update_member(team_id: int, user_id: int, payload: MemberRole, user=Depends(require_user)):
        return store.update_member_role(user, team_id, user_id, payload.role, iso(now_for(app)))

    @app.get('/api/teams/{team_id}/invitations')
    def list_invitations(team_id: int, user=Depends(require_user)):
        return {'invitations': store.list_invitations(user, team_id, iso(now_for(app)))}

    @app.post('/api/teams/{team_id}/invitations', status_code=201)
    def create_invitation(team_id: int, payload: InvitationCreate, user=Depends(require_user)):
        return store.create_invitation(user, team_id, payload.invited_email, payload.role, payload.expires_in_hours, payload.max_uses, now_for(app))

    @app.post('/api/teams/{team_id}/invitations/{invitation_id}/revoke')
    def revoke_invitation(team_id: int, invitation_id: int, user=Depends(require_user)):
        return store.revoke_invitation(user, team_id, invitation_id, iso(now_for(app)))

    @app.put('/api/checkins/today')
    def save_checkin(payload: Checkin, user=Depends(require_user)):
        now = now_for(app)
        return store.save_checkin(user, bangkok_date(now).isoformat(), payload.mood, payload.mood_tags, payload.activity, payload.private_note, iso(now))

    @app.get('/api/checkins')
    def history(from_: str | None = Query(None, alias='from'), to: str | None = Query(None), user=Depends(require_user)):
        today = bangkok_date(now_for(app))
        first, last = parse_range(from_, to, today)
        return store.get_checkins(user, first, last, (today - timedelta(days=13)).isoformat(), today)

    @app.get('/api/teams/{team_id}/dashboard')
    def dashboard(team_id: int, user=Depends(require_user)):
        return store.get_dashboard(user, team_id, bangkok_date(now_for(app)))

    @app.get('/api/teams/{team_id}/analytics')
    def team_analytics(team_id: int, period: Literal['weekly', 'monthly'] = Query('weekly'), user=Depends(require_user)):
        return store.get_team_analytics(user, team_id, period, bangkok_date(now_for(app)))

    @app.get('/api/teams/{team_id}/followups')
    def list_followups(team_id: int, user=Depends(require_user)):
        return {'followups': store.list_followups(user, team_id)}

    @app.post('/api/teams/{team_id}/followups', status_code=201)
    def create_followup(team_id: int, payload: NewFollowup, user=Depends(require_user)):
        resolved_scope = payload.scope or ('member' if payload.subject_user_id is not None else 'team')
        return store.create_followup(user, team_id, payload.subject_user_id, resolved_scope, payload.category, payload.action, payload.target_date, iso(now_for(app)))

    @app.patch('/api/teams/{team_id}/followups/{followup_id}')
    def update_followup(team_id: int, followup_id: int, payload: EditFollowup, user=Depends(require_user)):
        return store.update_followup(user, team_id, followup_id, payload.action, payload.status, payload.category, payload.target_date, iso(now_for(app)))

    @app.get('/api/teams/{team_id}/reports/monthly')
    def monthly_team_report(team_id: int, month: str | None = Query(None), user=Depends(require_user)):
        if month is not None:
            if not re.fullmatch(r'^\d{4}-(?:0[1-9]|1[0-2])$', month):
                raise HTTPException(422, 'Invalid month format (must be YYYY-MM)')
        else:
            month = bangkok_date(now_for(app)).strftime('%Y-%m')
        return store.get_monthly_report(user, team_id, month)

    @app.get('/api/teams/{team_id}/reports')
    def list_team_reports(team_id: int, user=Depends(require_user)):
        return {'reports': store.list_team_reports(user, team_id)}

    @app.post('/api/teams/{team_id}/reports', status_code=201)
    def create_team_report(team_id: int, payload: TeamReportCreate, user=Depends(require_user)):
        return store.save_team_report(user, team_id, payload.period_type, payload.period_key, now_for(app))

    @app.get('/api/assessment')
    def get_assessment(user=Depends(require_user)):
        return store.get_assessment(user)

    @app.post('/api/assessment', status_code=201)
    def submit_assessment(payload: AssessmentSubmission, user=Depends(require_user)):
        return store.submit_assessment(user, payload.answers, payload.team_id, payload.template_id, payload.schedule_id, now_for(app))

    @app.get('/api/assessment/history')
    def assessment_history(user=Depends(require_user)):
        return {'history': store.assessment_history(user)}

    @app.get('/api/teams/{team_id}/assessment-schedules')
    def list_assessment_schedules(team_id: int, user=Depends(require_user)):
        return {'schedules': store.list_assessment_schedules(user, team_id)}

    @app.post('/api/teams/{team_id}/assessment-schedules', status_code=201)
    def create_assessment_schedule(team_id: int, payload: AssessmentScheduleCreate, user=Depends(require_user)):
        return store.create_assessment_schedule(user, team_id, payload.title, payload.cadence, payload.due_date, iso(now_for(app)))

    @app.get('/api/organizations/audit-logs')
    def org_audit_logs(limit: int = Query(50, ge=1, le=200), user=Depends(require_user)):
        owner_required(user)
        return {'logs': store.list_org_audit_logs(user, limit)}

    @app.get('/api/admin/overview')
    def admin_overview(user=Depends(require_user)):
        platform_admin_required(user)
        return store.get_platform_admin_overview()

    # Exact static routes only; unknown /api paths remain API 404 responses.
    frontend = Path(__file__).resolve().parent.parent / 'frontend'

    @app.get('/', include_in_schema=False)
    def index():
        path = frontend / 'index.html'
        if not path.is_file():
            raise HTTPException(404, 'Frontend file not found')
        return FileResponse(path, media_type='text/html')

    @app.get('/styles.css', include_in_schema=False)
    def stylesheet():
        path = frontend / 'styles.css'
        if not path.is_file():
            raise HTTPException(404, 'Frontend file not found')
        return FileResponse(path, media_type='text/css')

    @app.get('/app.js', include_in_schema=False)
    def javascript():
        path = frontend / 'app.js'
        if not path.is_file():
            raise HTTPException(404, 'Frontend file not found')
        return FileResponse(path, media_type='text/javascript')

    return app


app = create_app()
