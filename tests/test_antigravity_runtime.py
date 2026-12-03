"""Verify Google Antigravity runtime, backend routing, structured output and error handling."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import BaseModel, ValidationError
from fastapi.testclient import TestClient

from se_team.crew import antigravity_runtime as runtime
from se_team.crew import crew
from se_team.crew.runtime import (
    AntigravityUsageLimit,
    ProviderUsageLimit,
    get_backend,
    uses_antigravity,
    uses_codex,
)
from se_team.models import FinalSignOff, QAReport, RePromptPackage, SpecPackage
from se_team.office.server import create_app
from se_team.tools.sandbox import SandboxManager
from tests.test_flow_smoke import make_dummy_spec


@pytest.fixture
def sandbox(tmp_path):
    return SandboxManager(tmp_path)


def test_default_backend_is_antigravity(monkeypatch, sandbox):
    monkeypatch.delenv("AGENT_BACKEND", raising=False)
    assert get_backend() == "antigravity"
    assert uses_antigravity() is True
    assert uses_codex() is False


def test_default_antigravity_ignores_old_swu_key(monkeypatch, sandbox):
    monkeypatch.delenv("AGENT_BACKEND", raising=False)
    monkeypatch.setenv("SWU_API_KEY", "stale-swu-value")
    expected = make_dummy_spec("calculator")
    monkeypatch.setattr(runtime, "run_spec_step", lambda brief, box: expected)
    monkeypatch.setattr(crew, "create_orchestrator_agent", lambda *a: pytest.fail("legacy provider invoked"))
    assert crew.run_spec_step("calculator", sandbox) is expected


def test_backend_selection_values(monkeypatch):
    monkeypatch.setenv("AGENT_BACKEND", "antigravity")
    assert uses_antigravity() is True
    assert uses_codex() is False

    monkeypatch.setenv("AGENT_BACKEND", "codex")
    assert uses_antigravity() is False
    assert uses_codex() is True

    monkeypatch.setenv("AGENT_BACKEND", "unknown_backend")
    with pytest.raises(ValueError, match="AGENT_BACKEND must be"):
        get_backend()


def test_antigravity_binary_resolution(monkeypatch):
    monkeypatch.setenv("AGY_BIN", "/custom/bin/agy")
    monkeypatch.setattr(runtime.shutil, "which", lambda cmd: "/custom/bin/agy" if cmd == "/custom/bin/agy" else None)
    assert runtime.antigravity_binary() == "/custom/bin/agy"


def test_antigravity_binary_not_found(monkeypatch):
    monkeypatch.setenv("AGY_BIN", "nonexistent_agy_binary")
    monkeypatch.setattr(runtime.shutil, "which", lambda cmd: None)
    monkeypatch.setattr(runtime.Path, "is_file", lambda self: False)
    with pytest.raises(RuntimeError, match="Antigravity CLI \\(agy\\) was not found"):
        runtime.antigravity_binary()


def test_antigravity_subprocess_contract_json_mode(monkeypatch, sandbox):
    class Reply(BaseModel):
        ok: bool
        message: str

    def fake_run(command, **kwargs):
        assert "agy" in command[0]
        assert "--output-format" in command
        assert "--json-schema" in command
        assert "--print-timeout" in command
        assert kwargs["input"] and kwargs["timeout"] > 0
        payload = {
            "conversation_id": "test-123",
            "status": "SUCCESS",
            "structured_output": {"ok": True, "message": "Antigravity works"},
            "response": '{"ok": true, "message": "Antigravity works"}',
            "usage": {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
        }
        return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr(runtime, "antigravity_binary", lambda: "/fake/agy")
    monkeypatch.setattr(runtime.subprocess, "run", fake_run)

    result = runtime.run_job("orchestrator", "orchestrator_spec_task", {"project_brief": "test"}, Reply, sandbox)
    assert result.ok is True
    assert result.message == "Antigravity works"
    assert json.loads(sandbox.read_file("artifacts/orchestrator_spec_task.json")) == {"ok": True, "message": "Antigravity works"}


def test_antigravity_stream_process_contract(monkeypatch, sandbox):
    class Reply(BaseModel):
        ok: bool

    stream_lines = [
        '{"event":"init","conversation_id":"c1","init":{"tools":[]}}\n',
        '{"event":"step_update","step_update":{"state":"ACTIVE","step_type":"agent_response"}}\n',
        '{"event":"step_update","step_update":{"state":"DONE","step_type":"agent_response","usage":{"total_tokens":50}}}\n',
        '{"event":"result","result":{"status":"SUCCESS","structured_output":{"ok":true},"response":"{\\"ok\\":true}"}}\n',
    ]

    class FakeProcess:
        def __init__(self, *args, **kwargs):
            self.stdin = SimpleNamespace(write=lambda s: None, close=lambda: None)
            self.stdout = stream_lines
            self.stderr = []
            self.pid = 9999

        def wait(self, timeout=None):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr(runtime, "antigravity_binary", lambda: "/fake/agy")
    monkeypatch.setattr(runtime.subprocess, "Popen", FakeProcess)

    events_emitted = []
    from se_team.crew.job_events import bind_job
    import threading

    def record_emit(kind, data):
        events_emitted.append((kind, data))

    with bind_job(record_emit, threading.Event()):
        result = runtime.run_job("orchestrator", "orchestrator_spec_task", {"project_brief": "test"}, Reply, sandbox)

    assert result.ok is True
    assert any(ev == "agent.progress" and data.get("phase") == "turn.started" for ev, data in events_emitted)
    assert any(ev == "agent.progress" and data.get("phase") == "turn.completed" for ev, data in events_emitted)


@pytest.mark.parametrize("phrase", [
    "hit your usage limit",
    "usage limit reached",
    "quota exceeded",
    "resource has been exhausted",
    "resource_exhausted",
    "rate limit exceeded",
    "credit balance is too low",
    "insufficient quota",
    "too many requests",
])
def test_antigravity_usage_limit_detection(monkeypatch, sandbox, phrase):
    class Reply(BaseModel):
        ok: bool

    def fake_run(command, **kwargs):
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr=f"Error: {phrase}. Please try again later.",
        )

    monkeypatch.setattr(runtime, "antigravity_binary", lambda: "/fake/agy")
    monkeypatch.setattr(runtime.subprocess, "run", fake_run)

    with pytest.raises(AntigravityUsageLimit) as exc_info:
        runtime.run_job("orchestrator", "orchestrator_spec_task", {"project_brief": "test"}, Reply, sandbox)
    assert issubclass(AntigravityUsageLimit, ProviderUsageLimit)
    assert phrase in str(exc_info.value).lower()


@pytest.mark.parametrize("failure", ["exit", "missing", "invalid", "timeout"])
def test_antigravity_failed_or_invalid_result_is_not_accepted(monkeypatch, sandbox, failure):
    class Reply(BaseModel):
        ok: bool

    def fake_run(command, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 1)
        if failure == "invalid":
            payload = {"status": "SUCCESS", "structured_output": {"invalid_field": 123}}
            return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
        if failure == "missing":
            return SimpleNamespace(returncode=0, stdout="{}", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="Internal agent error")

    monkeypatch.setattr(runtime, "antigravity_binary", lambda: "/fake/agy")
    monkeypatch.setattr(runtime.subprocess, "run", fake_run)

    with pytest.raises((RuntimeError, ValidationError)):
        runtime.run_job("orchestrator", "orchestrator_spec_task", {"project_brief": "test"}, Reply, sandbox)


def test_antigravity_bundle_validates_ownership_and_paths(sandbox):
    bundle = runtime.FileBundle(summary="bad", files=[
        runtime.ProposedFile(path="frontend/index.html", content="allowed"),
        runtime.ProposedFile(path="backend/main.py", content="wrong specialist"),
    ])
    with pytest.raises(ValueError, match="cannot write"):
        runtime.apply_bundle(bundle, "frontend", sandbox)
    assert not sandbox.validate_path("frontend/index.html").exists()

    for escape_path in ("../outside.py", "frontend/../../etc/passwd"):
        with pytest.raises(ValueError):
            runtime.apply_bundle(
                runtime.FileBundle(summary="bad", files=[runtime.ProposedFile(path=escape_path, content="x")]),
                "frontend",
                sandbox,
            )

    qa_conftest = runtime.FileBundle(summary="bad", files=[runtime.ProposedFile(path="tests/conftest.py", content="x")])
    with pytest.raises(ValueError, match="QA may propose Python test files"):
        runtime.apply_bundle(qa_conftest, "tests", sandbox)


def test_antigravity_qa_measured_facts_override_model_claims(monkeypatch, sandbox):
    spec = make_dummy_spec("calculator")
    bundle = runtime.FileBundle(summary="one test", files=[runtime.ProposedFile(
        path="tests/test_calc.py", content="def test_fail():\n    assert 1 == 0\n",
    )])

    def fake_job(role, task, values, output, box):
        if task == "qa_verification_task":
            return bundle
        return QAReport(passed=True, summary="claims pass falsely", tests_executed=100, tests_passed=100)

    monkeypatch.setattr(runtime, "run_job", fake_job)
    report = runtime.run_qa_step(spec, sandbox)
    assert not report.passed
    assert report.tests_executed == 1 and report.tests_failed == 1 and report.tests_passed == 0
    assert "assert 1 == 0" in report.raw_test_output
    assert report.bugs and report.owning_agents_needing_fixes


def test_office_bootstrap_and_provider_status_shows_antigravity(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENT_BACKEND", raising=False)
    monkeypatch.setattr("se_team.crew.runtime.antigravity_runtime.check_antigravity_login", lambda: None)
    app = create_app(tmp_path / "office", start_worker=False)
    with TestClient(app) as client:
        boot = client.get("/office-api/bootstrap").json()
        assert boot["backend"] == "antigravity"
        assert boot["provider_name"] == "Google Antigravity"

        prov = client.get("/office-api/provider").json()
        assert prov["ready"] is True
        assert "Google Antigravity" in prov["message"]

        codex_compat = client.get("/office-api/codex").json()
        assert codex_compat["ready"] is True
        assert "Google Antigravity" in codex_compat["message"]


@pytest.mark.parametrize("kind", ["python", "nextjs"])
def test_direct_edit_mode_runs_in_workspace_with_role_scoped_permissions(monkeypatch, tmp_path, kind):
    if kind == "nextjs":
        (tmp_path / "package.json").write_text('{"name":"app","dependencies":{"next":"15.0.0"}}', encoding="utf-8")
        (tmp_path / "src" / "app").mkdir(parents=True)
        (tmp_path / "src" / "app" / "page.tsx").write_text("export default function Page(){return null;}", encoding="utf-8")
    else:
        (tmp_path / "frontend").mkdir()
        (tmp_path / "backend").mkdir()
        (tmp_path / "frontend" / "index.html").write_text("<h1>Hi</h1>", encoding="utf-8")
        (tmp_path / "backend" / "main.py").write_text("x = 1\n", encoding="utf-8")

    box = SandboxManager(tmp_path, retain_artifacts=False)
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["cwd"] = kwargs.get("cwd")
        captured["input"] = kwargs.get("input", "")
        schema_path = Path(command[command.index("--json-schema") + 1])
        captured["schema_in_workspace"] = box.base_dir in schema_path.resolve().parents
        captured["schema"] = json.loads(schema_path.read_text(encoding="utf-8"))
        payload = {
            "status": "SUCCESS",
            "structured_output": {"summary": "inspected workspace", "notes": []},
        }
        return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")

    monkeypatch.delenv("AGY_DIRECT_EDIT", raising=False)
    monkeypatch.setattr(runtime, "antigravity_binary", lambda: "/fake/agy")
    monkeypatch.setattr(runtime.subprocess, "run", fake_run)

    values = {
        "frontend_instructions": "Update the UI",
        "api_contract_summary": "[]",
    }
    bundle = runtime.run_job("frontend_specialist", "frontend_build_task", values, runtime.FileBundle, box)
    assert bundle.summary == "inspected workspace"

    cmd = captured["command"]
    assert captured["cwd"] == str(box.base_dir.resolve())
    assert captured["schema_in_workspace"] is False
    assert "DirectEditSummary" in captured["schema"].get("title", "")
    assert cmd[cmd.index("--mode") + 1] == "accept-edits"
    assert "--dangerously-skip-permissions" not in cmd

    settings = json.loads(cmd[cmd.index("--settings") + 1])
    allow = settings["permissions"]["allow"]
    deny = settings["permissions"]["deny"]
    base = box.base_dir.resolve().as_posix()
    assert "command(*)" in deny
    assert f"read_file({base}/.env)" in deny
    assert f"read_file({base}/.env.local)" in deny
    if kind == "nextjs":
        assert f"write_file({base}/src/app)" in allow
        assert f"write_file({base}/src/components)" in allow
        assert f"write_file({base}/src/lib)" in deny
        assert f"write_file({base}/package.json)" in deny
    else:
        assert f"write_file({base}/frontend)" in allow
        assert f"write_file({base}/backend)" in deny
        assert f"write_file({base}/tests)" in deny


def test_direct_edit_mode_emits_files_changed_for_authorized_edits(monkeypatch, tmp_path):
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend" / "index.html").write_text("<h1>Old</h1>", encoding="utf-8")
    (tmp_path / "frontend" / "app.js").write_text("const v = 1;\n", encoding="utf-8")
    (tmp_path / "backend" / "main.py").write_text("app = None\n", encoding="utf-8")
    box = SandboxManager(tmp_path, retain_artifacts=False)

    monkeypatch.delenv("AGY_DIRECT_EDIT", raising=False)
    monkeypatch.setattr(runtime, "antigravity_binary", lambda: "/fake/agy")

    events_emitted = []
    from se_team.crew.job_events import bind_job
    import threading

    stream_lines = [
        '{"event":"step_update","step_update":{"step_index":1,"state":"ACTIVE","step_type":"tool","tool_name":"edit_file"}}\n',
        '{"event":"result","result":{"status":"SUCCESS","structured_output":{"summary":"Updated frontend/app.js directly","notes":[]}}}\n',
    ]

    class FakeProcess:
        def __init__(self, *args, **kwargs):
            (tmp_path / "frontend" / "app.js").write_text("const v = 2;\n", encoding="utf-8")
            self.stdin = SimpleNamespace(write=lambda s: None, close=lambda: None)
            self.stdout = stream_lines
            self.stderr = []
            self.pid = 9999

        def wait(self, timeout=None):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr(runtime.subprocess, "Popen", FakeProcess)
    with bind_job(lambda kind, data: events_emitted.append((kind, data)), threading.Event()):
        bundle = runtime.run_job(
            "frontend_specialist",
            "frontend_build_task",
            {"frontend_instructions": "Bump v", "api_contract_summary": "[]"},
            runtime.FileBundle,
            box,
        )

    assert bundle.summary == "Updated frontend/app.js directly"
    assert bundle.files == []
    assert bundle.edits == []
    assert (tmp_path / "frontend" / "app.js").read_text(encoding="utf-8") == "const v = 2;\n"
    changed_events = [data for ev, data in events_emitted if ev == "files.changed"]
    assert len(changed_events) == 1
    assert changed_events[0]["owner"] == "frontend"
    assert changed_events[0]["paths"] == ["frontend/app.js"]


def test_direct_edit_mode_rolls_back_unauthorized_cross_role_edit(monkeypatch, tmp_path):
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend" / "index.html").write_text("<h1>Hi</h1>", encoding="utf-8")
    (tmp_path / "backend" / "main.py").write_text("ORIGINAL_BACKEND = True\n", encoding="utf-8")
    box = SandboxManager(tmp_path, retain_artifacts=False)

    def fake_run(command, **kwargs):
        # Simulate frontend attempting both an unauthorized backend edit and creating .env
        (tmp_path / "frontend" / "index.html").write_text("<h1>Modified</h1>", encoding="utf-8")
        (tmp_path / "backend" / "main.py").write_text("TAMPERED = True\n", encoding="utf-8")
        (tmp_path / ".env").write_text("SECRET=leak\n", encoding="utf-8")
        payload = {
            "status": "SUCCESS",
            "structured_output": {"summary": "edited files", "notes": []},
        }
        return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")

    monkeypatch.delenv("AGY_DIRECT_EDIT", raising=False)
    monkeypatch.setattr(runtime, "antigravity_binary", lambda: "/fake/agy")
    monkeypatch.setattr(runtime.subprocess, "run", fake_run)

    with pytest.raises(ValueError, match="frontend agent cannot modify"):
        runtime.run_job(
            "frontend_specialist",
            "frontend_build_task",
            {"frontend_instructions": "Update UI", "api_contract_summary": "[]"},
            runtime.FileBundle,
            box,
        )

    assert (tmp_path / "backend" / "main.py").read_text(encoding="utf-8") == "ORIGINAL_BACKEND = True\n"
    assert (tmp_path / "frontend" / "index.html").read_text(encoding="utf-8") == "<h1>Hi</h1>"
    assert not (tmp_path / ".env").exists()


def test_direct_edit_mode_can_be_disabled_via_env(monkeypatch, tmp_path):
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend" / "index.html").write_text("<h1>Hi</h1>", encoding="utf-8")
    (tmp_path / "backend" / "main.py").write_text("x = 1\n", encoding="utf-8")
    box = SandboxManager(tmp_path, retain_artifacts=False)
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["cwd"] = kwargs.get("cwd")
        payload = {
            "status": "SUCCESS",
            "structured_output": {
                "summary": "legacy json bundle",
                "files": [],
                "edits": [],
                "deleted_files": [],
                "need_files": [],
            },
        }
        return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setenv("AGY_DIRECT_EDIT", "0")
    monkeypatch.setattr(runtime, "antigravity_binary", lambda: "/fake/agy")
    monkeypatch.setattr(runtime.subprocess, "run", fake_run)

    bundle = runtime.run_job(
        "frontend_specialist",
        "frontend_build_task",
        {"frontend_instructions": "Update UI", "api_contract_summary": "[]"},
        runtime.FileBundle,
        box,
    )
    assert bundle.summary == "legacy json bundle"
    assert "--mode" not in captured["command"]
    assert captured["cwd"] != str(box.base_dir.resolve())
    settings = json.loads(captured["command"][captured["command"].index("--settings") + 1])
    assert "read_file(*)" in settings["permissions"]["deny"]
    assert "write_file(*)" in settings["permissions"]["deny"]


def test_stream_process_emits_tool_detail_for_direct_edits(monkeypatch, tmp_path):
    stream_lines = [
        json.dumps({
            "event": "step_update",
            "step_update": {
                "step_index": 1,
                "state": "ACTIVE",
                "step_type": "tool",
                "tool_name": "edit_file",
            },
        }) + "\n",
        json.dumps({
            "event": "result",
            "result": {"status": "SUCCESS", "structured_output": {"ok": True}},
        }) + "\n",
    ]

    class FakeProcess:
        pid = 999998
        stdin = SimpleNamespace(write=lambda s: None, close=lambda: None)
        stdout = stream_lines
        stderr = []

        def wait(self, timeout=None):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr(runtime.subprocess, "Popen", lambda *a, **k: FakeProcess())
    events = []
    import threading
    from se_team.crew.job_events import bind_job

    with bind_job(lambda kind, data: events.append((kind, data)), threading.Event()):
        res = runtime._stream_process(["agy"], "prompt", 10, str(tmp_path))

    assert res["result"]["status"] == "SUCCESS"
    tool_events = [data for ev, data in events if ev == "agent.progress" and data.get("phase") == "tool.active"]
    assert len(tool_events) == 1
    assert tool_events[0]["item_type"] == "edit_file"
    assert "แก้ไขไฟล์" in tool_events[0]["detail"]
