"""Stack profiles: how Office reads, edits, tests and previews a website folder.

``python`` is the original layout (frontend/ + backend/main.py + tests/, pytest).
``nextjs`` is a Next.js + Supabase app (package.json + src/ + supabase/, Vitest).
The kind is detected from the folder itself, so both layouts work side by side.
"""
from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

PYTHON = 'python'
NEXTJS = 'nextjs'

_PY_SUFFIXES = {'.py', '.js', '.css', '.html', '.json', '.md', '.txt', '.svg'}
_NEXT_SUFFIXES = {'.ts', '.tsx', '.css', '.sql', '.json', '.md', '.svg'}
_NEXT_TEST_SUFFIXES = {'.ts', '.tsx'}
_NEXT_TEST_DIR = 'src/__tests__'
# Anything that talks to live Supabase must be run by a human, not by an agent.
_LIVE_TEST = re.compile(r'\.integration\.', re.IGNORECASE)


def detect(base: Path | str) -> str:
    base = Path(base)
    if ((base / 'package.json').is_file() and not (base / 'frontend' / 'index.html').is_file()
            and not (base / 'backend' / 'main.py').is_file()):
        return NEXTJS
    return PYTHON


def suffixes(kind: str) -> set[str]:
    return _NEXT_SUFFIXES if kind == NEXTJS else _PY_SUFFIXES


def owner_of(kind: str, rel: str | Path) -> str | None:
    """Which agent owns this relative path: frontend, backend, tests or None."""
    parts = PurePosixPath(Path(rel).as_posix()).parts
    if not parts:
        return None
    if kind != NEXTJS:
        return parts[0] if parts[0] in {'frontend', 'backend', 'tests'} else None
    if parts[0] == 'supabase':
        return 'backend'
    if parts[0] != 'src' or len(parts) < 2:
        return None
    if '__tests__' in parts:
        return 'tests'
    if parts[1] in {'lib', 'types'} or parts[1].startswith('middleware.') or parts[1:3] == ('app', 'api'):
        return 'backend'
    if PurePosixPath(parts[-1]).stem == 'route':
        return 'backend'
    return 'frontend'


def is_source(kind: str, rel: str | Path) -> bool:
    p = Path(rel)
    if owner_of(kind, p) is None or p.suffix not in suffixes(kind):
        return False
    return not any(part.startswith('.') or part in {'__pycache__', 'node_modules'} for part in p.parts)


def is_test_file(kind: str, rel: str | Path) -> bool:
    p = Path(rel)
    if owner_of(kind, p) != 'tests':
        return False
    return p.suffix in (_NEXT_TEST_SUFFIXES if kind == NEXTJS else {'.py'})


def check_test_proposal(kind: str, rel: str | Path) -> None:
    """QA may add test files only; never runner configuration or live-service tests."""
    p = Path(rel)
    if kind == NEXTJS:
        if p.suffix not in _NEXT_TEST_SUFFIXES or not p.as_posix().startswith(_NEXT_TEST_DIR + '/'):
            raise ValueError(f'QA may propose TypeScript test files under {_NEXT_TEST_DIR}/ only')
        if _LIVE_TEST.search(p.name):
            raise ValueError('QA may not create live-service integration tests; those are run manually')
    elif p.suffix != '.py' or p.name == 'conftest.py':
        raise ValueError('QA may propose Python test files, not pytest configuration overrides')


def is_cosmetic(kind: str, rel: str | Path) -> bool:
    p = Path(rel)
    if owner_of(kind, p) != 'frontend':
        return False
    return p.suffix in ({'.css', '.svg'} if kind == NEXTJS else {'.css', '.html', '.svg'})


def has_source(base: Path | str) -> bool:
    base = Path(base)
    if detect(base) == NEXTJS:
        return (base / 'src').is_dir()
    return (base / 'frontend' / 'index.html').is_file() and (base / 'backend' / 'main.py').is_file()


def previewable(base: Path | str) -> bool:
    base = Path(base)
    if detect(base) == NEXTJS:
        return (base / 'node_modules' / 'next' / 'dist' / 'bin' / 'next').is_file()
    return (base / 'frontend' / 'index.html').is_file()


def schema_pattern(kind: str, owner: str) -> str:
    """Coarse path pattern for structured output; the host re-validates ownership."""
    if kind == NEXTJS:
        return {'tests': r'^src/__tests__/.+\.tsx?$', 'backend': r'^(src|supabase)/.+'}.get(owner, r'^src/.+')
    return f'^{owner}/' + (r'.*\.py$' if owner == 'tests' else '.+')


def _package_versions(base: Path) -> dict:
    try:
        data = json.loads((base / 'package.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    deps = {**data.get('dependencies', {}), **data.get('devDependencies', {})}
    return {k: deps[k] for k in ('next', 'react', 'typescript', 'zod', '@supabase/supabase-js', 'vitest') if k in deps}


def prompt_sections(base: Path | str) -> tuple[str, str] | None:
    """(environment paragraph, boundary paragraph) for Next.js; None keeps the Python text."""
    base = Path(base)
    if detect(base) != NEXTJS:
        return None
    environment = (f'Installed execution environment: Node.js/TypeScript Next.js App Router project; '
                   f'{json.dumps(_package_versions(base))}. Use these APIs and versions. '
                   'Write strict TypeScript, use the "@/" alias for src/ imports, and follow existing code style.\n\n')
    boundaries = (
        'STACK OVERRIDE: this website is Next.js + React + TypeScript + Tailwind CSS with Supabase '
        '(PostgreSQL + Row Level Security). Any instruction above about plain HTML/CSS/JavaScript, FastAPI, '
        'SQLite, pytest, frontend/, backend/ or tests/ directories does not apply; use these boundaries instead. '
        'Frontend proposes files under src/app (pages, layouts, globals.css) and src/components only. '
        'Backend proposes src/lib, src/types, src/middleware.ts, src/app/api, route.ts handlers and '
        'supabase/migrations (add new migration files; never edit applied migrations or create seed data containing '
        'real personal data). QA proposes TypeScript Vitest files under src/__tests__ only '
        '(never *.integration.test.* files, never config files). The host runs "vitest run" for unit tests only: '
        'tests must be pure and deterministic, import from "@/lib/...", never call the network or Supabase, and '
        'never read environment secrets. Never write .env files, package.json or lockfiles; if a dependency is '
        'needed, report it in the summary instead.\n\n')
    return environment, boundaries
