import shutil
from pathlib import Path

import pytest

from se_team.crew.performance import FileBundle, ProposedFile, apply_bundle, source_map
from se_team.office.import_project import import_website
from se_team.office.manager import changes_between
from se_team.office.store import Store
from se_team.tools import profile
from se_team.tools.sandbox import SandboxManager

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / 'websites' / 'BurningUpp-next'


def make_site(tmp_path):
    site = tmp_path / 'site'
    (site / 'src/app/api/x').mkdir(parents=True)
    (site / 'src/app/auth/callback').mkdir(parents=True)
    (site / 'src/components').mkdir(parents=True)
    (site / 'src/lib').mkdir(parents=True)
    (site / 'src/__tests__').mkdir(parents=True)
    (site / 'supabase/migrations').mkdir(parents=True)
    (site / 'node_modules/pkg').mkdir(parents=True)
    (site / 'package.json').write_text('{"dependencies":{"next":"15.0.0"}}')
    (site / 'src/app/page.tsx').write_text('export default function P(){return null}\n')
    (site / 'src/app/globals.css').write_text('body{}\n')
    (site / 'src/app/api/x/route.ts').write_text('export const GET = () => 1\n')
    (site / 'src/app/auth/callback/route.ts').write_text('export const GET = () => 2\n')
    (site / 'src/components/A.tsx').write_text('export const A = 1\n')
    (site / 'src/lib/util.ts').write_text('export const u = 1\n')
    (site / 'src/middleware.ts').write_text('export const m = 1\n')
    (site / 'src/__tests__/util.test.ts').write_text('// t\n')
    (site / 'supabase/migrations/001.sql').write_text('select 1;\n')
    (site / 'node_modules/pkg/index.js').write_text('x')
    (site / '.env.local').write_text('SECRET=1')
    return site


def test_detection_keeps_python_layout_and_recognises_nextjs(tmp_path):
    site = make_site(tmp_path)
    assert profile.detect(site) == profile.NEXTJS
    py = tmp_path / 'py'
    (py / 'frontend').mkdir(parents=True)
    (py / 'frontend/index.html').write_text('x')
    (py / 'package.json').write_text('{}')
    assert profile.detect(py) == profile.PYTHON
    assert profile.detect(tmp_path / 'missing') == profile.PYTHON


@pytest.mark.parametrize('path,owner', [
    ('src/app/page.tsx', 'frontend'), ('src/app/globals.css', 'frontend'), ('src/components/A.tsx', 'frontend'),
    ('src/app/api/x/route.ts', 'backend'), ('src/app/auth/callback/route.ts', 'backend'),
    ('src/lib/util.ts', 'backend'), ('src/types/db.ts', 'backend'), ('src/middleware.ts', 'backend'),
    ('supabase/migrations/001.sql', 'backend'), ('src/__tests__/a.test.ts', 'tests'),
    ('package.json', None), ('.env.local', None), ('node_modules/x/index.js', None),
])
def test_nextjs_ownership(path, owner):
    assert profile.owner_of(profile.NEXTJS, path) == owner


def test_source_map_excludes_secrets_and_dependencies(tmp_path):
    box = SandboxManager(make_site(tmp_path))
    names = set(source_map(box))
    assert 'src/lib/util.ts' in names and 'supabase/migrations/001.sql' in names
    assert not any(n.startswith('node_modules') or n.endswith('.env.local') or n == 'package.json' for n in names)
    assert set(changes_between({}, box.base_dir)[i]['path'] for i in range(len(names))) == names


def test_agents_can_only_write_their_own_area(tmp_path):
    box = SandboxManager(make_site(tmp_path))
    ok = FileBundle(summary='s', files=[ProposedFile(path='src/components/B.tsx', content='export const B = 1\n')])
    apply_bundle(ok, 'frontend', box)
    assert (box.base_dir / 'src/components/B.tsx').is_file()
    for owner, path in [('frontend', 'src/lib/x.ts'), ('backend', 'src/components/B.tsx'),
                        ('frontend', 'src/app/api/y/route.ts'), ('backend', '.env.local'),
                        ('frontend', 'package.json'), ('tests', 'src/lib/x.ts'),
                        ('backend', 'node_modules/pkg/index.js')]:
        with pytest.raises(ValueError):
            apply_bundle(FileBundle(summary='s', files=[ProposedFile(path=path, content='x')]), owner, box)


def test_qa_cannot_add_live_integration_tests_or_runner_config(tmp_path):
    box = SandboxManager(make_site(tmp_path))
    apply_bundle(FileBundle(summary='s', files=[ProposedFile(path='src/__tests__/new.test.ts', content='// ok\n')]), 'tests', box)
    for path in ('src/__tests__/live.integration.test.ts', 'src/__tests__/data.json', 'src/__tests__/setup.py'):
        with pytest.raises(ValueError):
            apply_bundle(FileBundle(summary='s', files=[ProposedFile(path=path, content='x')]), 'tests', box)


def test_symlink_cannot_cross_roles(tmp_path):
    site = make_site(tmp_path)
    (site / 'src/components/link').symlink_to(site / 'src/lib')
    with pytest.raises(ValueError):
        apply_bundle(FileBundle(summary='s', files=[ProposedFile(path='src/components/link/x.ts', content='x')]), 'frontend', SandboxManager(site))


def test_nextjs_prompt_sections_replace_python_rules(tmp_path):
    env, boundaries = profile.prompt_sections(make_site(tmp_path))
    assert 'Node.js' in env and '"next": "15.0.0"' in env
    assert 'Vitest' in boundaries and 'never *.integration.test.*' in boundaries
    assert profile.prompt_sections(tmp_path / 'nothing') is None


def test_vitest_missing_dependencies_is_reported_not_passed(tmp_path):
    result = SandboxManager(make_site(tmp_path)).run_tests(test_path='tests')
    assert not result['passed'] and result['tests_executed'] == 0 and 'npm ci' in result['output']


@pytest.mark.skipif(not (SITE / 'node_modules/.bin/vitest').is_file(), reason='npm dependencies are not installed')
def test_real_vitest_run_counts_unit_tests_and_skips_live_integration(tmp_path, monkeypatch):
    monkeypatch.setenv('NEXT_PUBLIC_SUPABASE_URL', 'https://must-not-leak.invalid')
    box = SandboxManager(SITE, retain_artifacts=False)
    result = box.run_tests(test_path='tests', timeout=120)
    assert result['passed'], result['output'][-3000:]
    assert result['tests_executed'] > 0 and result['tests_failed'] == 0
    assert 'integration' not in result['output'].lower().replace('--exclude', '')


@pytest.mark.skipif(not SITE.is_dir(), reason='site not present')
def test_import_nextjs_website_registers_spec_without_running_models(tmp_path):
    websites = tmp_path / 'websites'
    websites.mkdir()
    shutil.copytree(SITE, websites / 'BurningUpp-next', ignore=shutil.ignore_patterns('node_modules', '.next', '.office-layout.json', '.env.local', 'preview.log'))
    store = Store(tmp_path / 'office', websites)
    project = import_website(store, websites / 'BurningUpp-next')
    assert project['name'] == 'BurningUpp (Next.js)' and project['folder_name'] == 'BurningUpp-next'
    assert import_website(store, websites / 'BurningUpp-next')['id'] == project['id']
