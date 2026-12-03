# BurningUpp

Multi-tenant workplace mental well-being SaaS platform built with **FastAPI**, **Vanilla JavaScript (ES6 / no-framework DOM helpers)**, and a **Dual-Mode Persistence Layer** (**Supabase PostgreSQL / PostgREST + RPCs** in cloud mode, or **SQLite** for local preview, offline usage, and automated CI tests).

## Key Capabilities

1. **Multi-tenant Organization, Workspaces & Teams**
   - Self-serve organization registration (`POST /api/auth/register-organization`) automatically provisions a default workspace (`is_default: true`), owner account, and authenticated HTTP-only session.
   - Organizations can manage multiple workspaces with configurable settings (`anonymity_threshold` >= 3, `checkin_policy`: `daily` or `workdays`).
   - Team management supports creation, editing, confirmation-guarded deletion, permanent join codes, and expiring / email-scoped / revocable team invitations.
   - Password change (`POST /api/auth/change-password`) and token-based password recovery (`POST /api/auth/password-reset/request` & `/confirm`) revoke stale sessions.
2. **Daily Mood Tracking**
   - Daily check-ins (`0–4` mood scale, up to 5 optional mood tags, optional activity, and strictly private notes).
   - Personal history calendar, custom date-range filtering, 7-day vs previous 7-day trend comparisons, and member personal well-being dashboard (`/api/me/dashboard`).
   - Private notes and mood tags are isolated to the individual member and excluded from team leader dashboards and platform admin views.
3. **Periodic Burnout Assessment (`pending_validation`)**
   - Configurable `assessment_templates`, `assessment_questions`, `assessment_schedules`, and normalized per-question `assessment_responses`.
   - Default 12-question screening instrument (`burningupp_v1_pending`) covering exhaustion, cynicism, and inefficacy dimensions. Explicitly labeled as **pending clinical validation** (`pending_validation`) and not a medical diagnosis.
   - Small-team privacy guard (`anonymity_threshold >= 3`) suppresses aggregate burnout summaries until at least 3 members have completed assessments.
4. **Dashboards, Analytics, Reports & Follow-ups**
   - Role-scoped **Member Dashboard** and **Team Leader Dashboard** (`weekly` and `monthly` analytics windows, SVG mood trend charts, data completeness indicators, and real database records only).
   - Monthly reports with month-over-month deltas, immutable period snapshots (`POST /api/teams/{id}/reports`), and print/PDF styling (`@media print`).
   - Team-scoped and member-scoped follow-up actions (`open`, `in_progress`, `done`) with categories (`workload_review`, `wellbeing_activity`, `feedback_collection`, `counseling_referral`, `general`) and target dates.
5. **Privacy, Governance & Platform Operations**
   - Consent toggle (`PATCH /api/me/privacy`), full personal JSON export (`GET /api/me/export`), and password-confirmed self-service account deletion (`DELETE /api/me`).
   - Organization audit trail (`GET /api/organizations/audit-logs`) for owners and aggregate-only service telemetry (`GET /api/admin/overview`) for designated `PLATFORM_ADMIN_EMAILS` / `platform_admin` users.

## Quick Start

### Local Mode (SQLite — Zero Setup)
From the repository root (`CPE320_BurntToCrisp`):

```bash
.venv/bin/python -m se_team.office.preview
```

Or run BurningUpp directly with Uvicorn using `websites/BurningUpp/backend/main.py`. Without Supabase credentials, BurningUpp stores data in `APP_DATA_DIR/burningupp.sqlite3` (running idempotent additive schema migrations automatically).

### Cloud Mode (Supabase)
Migrations live under `websites/BurningUpp/supabase/migrations/` (`0001_core_multi_tenant_schema.sql` through `0005_composite_fk_indexes_and_pks.sql`) and are deployed to Supabase project `BurningUpp` (`rsxrhfbirrqpspesxrlt`).

To connect your local runtime to Supabase:
1. Copy `websites/BurningUpp/.env.example` to `websites/BurningUpp/.env`.
2. Fill in `SUPABASE_SECRET_KEY` (found in Supabase Dashboard -> Project Settings -> API Keys).
3. Optionally set `PLATFORM_ADMIN_EMAILS` (comma-separated) for `/api/admin/overview` access.
4. Ensure `APP_DATA_DIR` does not override cloud configuration when starting outside test suites (explicit `data_dir` or `PYTEST_CURRENT_TEST` continues to use isolated SQLite for offline tests).

## Verification & Checks

From `CPE320_BurntToCrisp`:

```bash
.venv/bin/python scripts/check_package.py
.venv/bin/python scripts/check.py --all
node --check websites/BurningUpp/frontend/app.js
```
