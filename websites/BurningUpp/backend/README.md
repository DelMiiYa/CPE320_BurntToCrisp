# BurningUpp Backend

Single-module FastAPI backend (`backend/main.py`) designed for dual-mode persistence (**SQLite** via `SqliteStore` and **Supabase PostgreSQL / PostgREST + RPC** via `SupabaseStore`) using only locked project dependencies (`fastapi`, `pydantic`, `httpx`, standard library `sqlite3`).

## Storage & Environment Configuration

| Variable | Description |
| --- | --- |
| `SUPABASE_URL` | Supabase project URL (e.g. `https://rsxrhfbirrqpspesxrlt.supabase.co`) |
| `SUPABASE_PUBLISHABLE_KEY` | Supabase publishable client key (optional metadata/client config) |
| `SUPABASE_SECRET_KEY` | Supabase `sb_secret_...` key (or legacy `SUPABASE_SERVICE_ROLE_KEY`). Sent via `apikey` header; `Authorization: Bearer` is added only for legacy `eyJ...` JWT keys. |
| `PLATFORM_ADMIN_EMAILS` | Comma-separated email allowlist granted `platform_admin` capabilities for `/api/admin/overview` |
| `APP_DATA_DIR` | Directory containing `burningupp.sqlite3` when running in SQLite mode |
| `PYTHON_DOTENV_DISABLED` | Set to `1` to skip auto-loading `websites/BurningUpp/.env` |

When `create_app(data_dir=None)` runs outside pytest (`PYTEST_CURRENT_TEST`) and both `SUPABASE_URL` and `SUPABASE_SECRET_KEY` are configured, `SupabaseStore` is selected (`database_mode: "supabase"`). When `data_dir` is passed explicitly, inside pytest, or without Supabase credentials, `SqliteStore` runs (`database_mode: "sqlite"`) with additive `migrate_sqlite_db()` preserving existing data.

## API Endpoints

### Health & Auth
- `GET /api/health` — Service status & active `database_mode` (`sqlite` or `supabase`)
- `POST /api/auth/register-organization` — Register organization, default workspace, owner, and session cookie
- `POST /api/auth/register-member` — Register using permanent team `join_code` or expiring/email-scoped invitation code
- `POST /api/auth/login`, `POST /api/auth/logout`
- `POST /api/auth/change-password` — Verifies current password and revokes other active sessions
- `POST /api/auth/password-reset/request`, `POST /api/auth/password-reset/confirm`

### Account, Privacy & Member Dashboard
- `GET /api/me`, `PATCH /api/me`
- `PATCH /api/me/privacy` — Manage analytics consent (`consent_analytics`)
- `GET /api/me/export` — Export personal profile, memberships, check-ins, and assessments
- `DELETE /api/me` — Password-confirmed account deletion (blocks owners while other active members exist)
- `GET /api/me/dashboard` — Member overview (7d/30d mood summary, recent series, top tags, upcoming schedules, resources)

### Workspaces, Teams, Members & Invitations
- `GET /api/workspaces`, `POST /api/workspaces`, `PATCH /api/workspaces/{workspace_id}`
- `GET /api/teams`, `POST /api/teams`, `PATCH /api/teams/{team_id}`, `DELETE /api/teams/{team_id}`
- `POST /api/teams/join`
- `GET /api/teams/{team_id}/members`, `PATCH /api/teams/{team_id}/members/{user_id}`
- `GET /api/teams/{team_id}/invitations`, `POST /api/teams/{team_id}/invitations`, `POST /api/teams/{team_id}/invitations/{invitation_id}/revoke`

### Mood Check-ins, Analytics, Follow-ups, Reports & Assessments
- `PUT /api/checkins/today` (supports `mood`, up to 5 `mood_tags`, `activity`, `private_note`), `GET /api/checkins?from=YYYY-MM-DD&to=YYYY-MM-DD`
- `GET /api/teams/{team_id}/dashboard`, `GET /api/teams/{team_id}/analytics?period=weekly|monthly`
- `GET /api/teams/{team_id}/followups`, `POST /api/teams/{team_id}/followups` (`scope`: `team` or `member`, `category`, `target_date`), `PATCH /api/teams/{team_id}/followups/{followup_id}` (`open`, `in_progress`, `done`)
- `GET /api/teams/{team_id}/reports/monthly?month=YYYY-MM`, `GET /api/teams/{team_id}/reports`, `POST /api/teams/{team_id}/reports`
- `GET /api/assessment`, `POST /api/assessment`, `GET /api/assessment/history`
- `GET /api/teams/{team_id}/assessment-schedules`, `POST /api/teams/{team_id}/assessment-schedules`

### Governance & Platform Operations
- `GET /api/organizations/audit-logs` — Organization owner audit trail
- `GET /api/admin/overview` — Platform admin service health, aggregate counts, and operational audit logs (no personal mood notes or individual assessment answers)
