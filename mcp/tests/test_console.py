"""Проверки CLI без сервера и доступа к рабочим базам."""
import asyncio
import io
import json
from uuid import uuid4

import pytest

from extractor1c.interface import console
from extractor1c.interface.mcp import registry, runtime


def test_cli_exposes_public_tools_and_schema(capsys):
    tools = asyncio.run(registry.mcp.list_tools())
    assert set(console.commands) == {tool.name for tool in tools}
    for tool in tools:
        command = console.commands[tool.name]
        assert set(command.arguments.model_fields) == set(tool.inputSchema["properties"])
        assert command.write == (not tool.annotations.readOnlyHint)
    assert console.main(["--exec", "--schema"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert schema["required"] == ["operation_id"]
    assert schema["additionalProperties"] is False


def test_cli_template_from_stdin_keeps_typed_definition(monkeypatch, capsys):
    data = {"request": {"schemaVersion": 1, "definition": {
        "projectName": "Валюты", "tableName": "currencies",
        "object": "Справочник.Валюты", "segmentation": [],
    }}}
    source = io.BytesIO(json.dumps(data, ensure_ascii=False).encode("utf-8-sig"))
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(source))
    assert console.main(["validate_project_template", "--input", "-", "--json"]) == 0
    response = json.loads(capsys.readouterr().out)
    assert response["valid"] and response["definition"]["projectName"] == "Валюты"


@pytest.mark.parametrize("data", [
    '{"unknown": "private-value"}', '{"project_guid":"private-value"}',
    '{"operation_id":"private-value","operation_id":"another"}', '[]', 'invalid',
])
def test_cli_rejects_bad_input_before_base_selection(data, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(runtime, "select_target", lambda _: pytest.fail("unexpected base selection"))
    path = tmp_path / "request.json"
    path.write_text(data, encoding="utf-8")
    assert console.main(["--exec", "--input", str(path), "--project-guid", str(uuid4())]) == 2
    output = capsys.readouterr()
    assert not output.out and "private-value" not in output.err
    assert json.loads(output.err)["error"]


def test_cli_graph_view_checks_transport_before_base_lookup(tmp_path, monkeypatch, capsys):
    config = tmp_path / ".env"
    config.write_text("", encoding="utf-8")
    monkeypatch.setattr(runtime, "resolve_target", lambda *_: pytest.fail("unexpected base lookup"))
    args = ["analyze_reference_graph", "--object", "Справочник.Валюты", "--view", "summary",
            "--env-file", str(config), "--route", "web", "--base-id", "demo", "--expected-transport", "dcc"]
    assert console.main(args) == 1
    assert "Requested transport=dcc" in json.loads(capsys.readouterr().err)["error"]
    assert runtime._local_settings.get() is None


def test_cli_rejects_repeated_target():
    with pytest.raises(SystemExit) as exc:
        console.main(["--exec", "--base-id", "one", "--base-id", "two"])
    assert exc.value.code == 2


def test_cli_export_replay_from_another_directory(tmp_path, monkeypatch, capsys):
    config = tmp_path / ".env"
    config.write_text("EXTRACTOR_PROJECTS_BASES_FILE=bases.yaml\nEXTRACTOR_PROJECTS_TRANSPORT=dcc\n",
                      encoding="utf-8")
    (tmp_path / "bases.yaml").write_text("bases:\n- base_id: demo\n  name: Demo\n", encoding="utf-8")
    operation = str(uuid4())
    project = str(uuid4())
    task = str(uuid4())
    calls = []

    def backend(route, body):
        calls.append(route)
        if route == "service/readiness":
            return {"capabilities": ["direct_sql_operations"]}
        assert runtime._operation_id.get() == operation
        assert body == {"projectGuid": project, "directSql": True}
        return {"launchStatus": "already_running", "taskId": task}

    monkeypatch.setattr(runtime, "call_api", backend)
    common = ["--env-file", str(config), "--route", "web", "--base-id", "demo", "--operation-id", operation]
    args = ["--exec", "--project-guid", project, *common]
    assert console.main(args) == 0
    assert json.loads(capsys.readouterr().out)["result"]["taskId"] == task
    monkeypatch.chdir(tmp_path)
    assert console.main(args) == 0
    assert json.loads(capsys.readouterr().out)["replayed"] is True
    assert console.main(["get_operation_status", *common]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "completed"
    assert calls == ["service/readiness", "projects/export/start"]
    assert runtime._target.get() is None
    assert runtime._local_settings.get() is None
