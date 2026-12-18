# //(Денис 2026-10-03. Версия MCP 1.2.0
# Протокол общего анализа с account_scope и новой версией readiness.
"""Exercise the MCP wire protocol and the preview-bound write flow."""
import json
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from extractor1c.mcp_server import app, get_project_plan, preview_project, update_project
from extractor1c.infrastructure.dcc import DccClient
from extractor1c.infrastructure.onec_http import ProjectsApiClient
from extractor1c.infrastructure.operation_store import OperationStore
from extractor1c.infrastructure.settings import ApiSettings
from extractor1c.domain.projects.changes import ProjectRowChange, ProjectRowsAppend

TOKEN = "secret-token"
BEARER = "Bearer " + TOKEN


GRAPH_SCENARIOS = [
    ({"object": "РегистрНакопления.ВыручкаИСебестоимостьПродаж",
      "expand_paths": ["АналитикаУчетаНоменклатуры.Номенклатура", "АналитикаУчетаПоПартнерам",
                       "АналитикаУчетаПартий", "АналитикаУчетаНаборов"]},
     "АналитикаУчетаНоменклатуры.Номенклатура.ЕдиницаИзмерения"),
    ({"object": "Документ.ЗаказКлиента"}, "Товары.Номенклатура"),
]


def check_direct_sql_over_mcp(http):
    """Exercise the actual registered schemas, not only Python wrappers."""
    project = str(uuid.uuid4())
    task = str(uuid.uuid4())
    cases = [
        ("create_project", "definition", {"object": "Справочник.Валюты", "projectName": "SQL", "tableName": "currency"}, {"ok": True}),
        ("update_project", "change", {"projectName": "SQL", "expectedState": "state", "comment": "x"}, {"ok": True}),
        ("start_project_export", "project_guid", project, {"launchStatus": "already_running", "taskId": task}),
        ("initialize_project_queue", "project_guid", project, {"launchStatus": "finished", "taskId": task, "status": "succeeded"}),
    ]
    with TemporaryDirectory() as directory, patch("extractor1c.interface.mcp.runtime.operation_store", return_value=OperationStore(Path(directory) / "ops.sqlite")):
        for index, (name, key, value, response) in enumerate(cases):
            arguments = {key: value, "operation_id": str(uuid.uuid4())}
            for invalid in ({key: value}, {**arguments, "plan_id": str(uuid.uuid4())},
                            {**arguments, "directSql": True}, {**arguments, "sql": "SELECT 1"}):
                with patch("extractor1c.interface.mcp.runtime.call_api") as backend:
                    result = rpc(http, "tools/call", {"name": name, "arguments": invalid})
                assert result["isError"]
                backend.assert_not_called()
            responses = ([{"capabilities": ["direct_sql_operations"]}] if index == 0 else []) + [response]
            with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=responses) as backend:
                result = rpc(http, "tools/call", {"name": name, "arguments": arguments})
            assert not result["isError"], result
            assert backend.call_count == (2 if index == 0 else 1)
            assert backend.call_args.args[1]["directSql"] is True
            assert all("preview" not in call.args[0] for call in backend.call_args_list)
            with patch("extractor1c.interface.mcp.runtime.call_api") as backend:
                replay = rpc(http, "tools/call", {"name": name, "arguments": arguments})
            assert not replay["isError"]
            assert json.loads(replay["content"][0]["text"])["replayed"] is True
            backend.assert_not_called()


def check_create_failure_over_mcp(http):
    text = ('Ошибка при вызове метода контекста (Записать)\n'
            '{Справочник.Экс_Проекты.МодульОбъекта(3)}: ПередЗаписью\n'
            '{ОбщийМодуль.УдалениеПомеченныхОбъектовСлужебный.Модуль(5)}: '
            'Если ВыполняетсяУдалениеОбъектов = "Тест" Тогда\nНарушение прав доступа!')
    route = "projects/create"
    for transport in ("direct_http", "dcc"):
        for with_details in (True, False):
            operation_id, error_id, task_id = (str(uuid.uuid4()) for _ in range(3))
            native = {"code": "OPERATION_FAILED", "errorId": error_id, "error": "password=private-value"}
            if with_details:
                native.update(errorDetails=text + '\npassword="private-value";token=private-token',
                              errorDetailsFormat="masked_native_v1", errorDetailsRedacted=False,
                              errorDetailsTruncated=False)
            relay = {"status": "failed", "result_ready": True, "http_status": 409, "result": native,
                     "operation_id": operation_id, "method": route, "task_id": task_id}
            response = Mock(status_code=409, headers={})
            response.json.return_value = native
            session = Mock()
            session.post.return_value = response
            http_api = ProjectsApiClient(ApiSettings(url="https://example.test/hs/extractor-projects/v1",
                                                     user="operator"), session)

            def upstream(target, method, body, *, operation_id, on_accepted):
                assert target.settings.transport == transport
                if method == "service/readiness":
                    assert body == {}
                    return {"capabilities": ["direct_sql_operations", "extractor_settings_full"]}
                assert method == route
                if transport == "dcc":
                    on_accepted(operation_id, method, task_id)
                    return DccClient._result(relay, method)
                return http_api.call(method, body)

            target = Mock(settings=Mock(transport=transport))
            with TemporaryDirectory() as directory:
                store = OperationStore(Path(directory) / "ops.sqlite")
                with (patch("extractor1c.interface.mcp.runtime.select_target", return_value=target),
                      patch("extractor1c.interface.mcp.runtime.operation_store", return_value=store),
                      patch("extractor1c.interface.mcp.runtime._has_direct_capability", return_value=True),
                      patch("extractor1c.interface.mcp.runtime.call_target", side_effect=upstream),
                      patch("extractor1c.interface.mcp.runtime.relay_operation", return_value=relay)):
                    failure = rpc(http, "tools/call", {"name": "create_project", "arguments": {
                        "operation_id": operation_id, "definition": {
                            "object": "Справочник.Валюты", "projectName": "Check", "tableName": "currency",
                        },
                    }})
                    status = rpc(http, "tools/call", {"name": "get_operation_status", "arguments": {
                        "operation_id": operation_id,
                    }})
            assert failure["isError"] and not status["isError"]
            tool_error = failure["content"][0]["text"]
            store_status = json.loads(status["content"][0]["text"])
            assert "HTTP 409" in tool_error and "OPERATION_FAILED" in tool_error and error_id in tool_error
            assert operation_id in tool_error and "indeterminate" in tool_error
            assert store_status["status"] == "indeterminate"
            assert (json.dumps(text, ensure_ascii=False)[1:-1] in tool_error) is with_details
            assert "private-value" not in tool_error and "private-token" not in tool_error
            if transport == "dcc":
                assert store_status["dcc"]["result"]["errorId"] == error_id
                assert "private-value" not in str(store_status) and "private-token" not in str(store_status)


def check_reference_graph_scenarios_over_mcp(http):
    metadata = json.loads((Path(__file__).parent / "fixtures/reference_graph_erp.json").read_text(encoding="utf-8"))["metadata"]

    def backend(route, body):
        if route == "metadata/list":
            return sorted(metadata)
        assert route == "metadata/describe"
        return metadata[body["object"]]

    # The MCP session manager can only start once; reuse the protocol test's client.
    for arguments, expected_path in GRAPH_SCENARIOS:
        with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=backend):
            result = rpc(http, "tools/call", {"name": "analyze_reference_graph", "arguments": {**arguments, "details": True}})
        assert not result["isError"]
        graph = json.loads(result["content"][0]["text"])
        assert graph["complete"]
        assert any(e["path"] == expected_path for e in graph["edges"])


def check_partition_scenarios_over_mcp(http):
    captured = json.loads((Path(__file__).parent / "fixtures/project_segments_erp.json").read_text(encoding="utf-8"))["cases"]
    for case in captured:
        definition = case["definition"]

        def backend(route, body):
            if route == "connections/list":
                return [{"name": definition["connectionName"]}]
            assert route == "projects/preview"
            assert body == definition
            return case["preview"]

        with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=backend):
            result = rpc(http, "tools/call", {"name": "preview_project", "arguments": {"definition": definition}})
        assert not result["isError"]
        preview = json.loads(result["content"][0]["text"])
        assert preview["approved"]
        settings = preview["summary"]["rows"][0]["sourceSettings"]
        assert settings["maxItemsPerBatch"] == definition["maxItemsPerBatch"]
        assert settings["grouping"] == case["preview"]["sourceSettings"]["grouping"]
        result = rpc(http, "tools/call", {"name": "get_project_plan", "arguments": {"plan_id": preview["planId"]}})
        assert not result["isError"]
        plan = json.loads(result["content"][0]["text"])
        assert plan["summary"]["rows"][0]["sourceSettings"] == settings


@pytest.fixture(autouse=True)
def _configure_auth(tmp_path):
    store = OperationStore(tmp_path / "operations.sqlite3")
    with (
        patch("extractor1c.interface.http.auth.current_tokens", return_value={TOKEN}),
        patch("extractor1c.interface.mcp.runtime.operation_store", return_value=store),
    ):
        yield store


def rpc(http, method, params, request_id=1):
    response = http.post("/mcp", json={
        "jsonrpc": "2.0", "id": request_id, "method": method, "params": params,
    }, headers={"Accept": "application/json, text/event-stream", "Authorization": BEARER})
    assert response.status_code == 200, response.text
    return response.json()["result"]


def test_mcp_protocol_and_backend_dispatch():
    assert isinstance(app, FastAPI)
    with TestClient(app, base_url="http://127.0.0.1:8001") as http:
        initialized = rpc(http, "initialize", {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        })
        assert initialized["serverInfo"]["name"] == "extractor1c"
        assert initialized["serverInfo"]["version"] == "3.3.16"
        assert "preview_project" in initialized["instructions"]
        assert "list_skills" in initialized["instructions"]
        assert "get_skill" in initialized["instructions"]
        assert 'document="SKILL.md"' in initialized["instructions"]
        assert "references/10-mcp-projects.md" in initialized["instructions"]
        assert "base_id and expected_transport to readiness and every base-specific call" in initialized["instructions"]
        assert "Get user confirmation before switching transport" in initialized["instructions"]
        check_reference_graph_scenarios_over_mcp(http)
        check_partition_scenarios_over_mcp(http)
        with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=lambda route, body:
                   {"methodsVersion": "1.2.0", "capabilities": ["account_subconto_settings"]}
                   if route == "service/readiness" else [{"name": "test"}]):
            ready_result = rpc(http, "tools/call", {"name": "readiness", "arguments": {
                "base_id": "default", "expected_transport": "direct_http",
            }})
        assert not ready_result["isError"]
        ready = json.loads(ready_result["content"][0]["text"])
        assert ready["ready"] is True
        assert ready["connectionCount"] == 1
        assert ready["oneCMethodsVersion"] == "1.2.0"
        assert ready["baseId"] == "default" and ready["transport"] == "direct_http"
        assert ready["message"] in initialized["instructions"]
        listed = rpc(http, "tools/list", {})
        tools = {tool["name"]: tool for tool in listed["tools"]}
        assert len(tools) == 40
        assert tools["get_extractor_settings"]["annotations"]["readOnlyHint"] is True
        repair_schema = tools["preview_project"]["inputSchema"]["$defs"]["ProjectReceiverRepair"]
        assert repair_schema["additionalProperties"] is False
        assert set(repair_schema["properties"]) == {
            "projectName", "expectedState", "currentTableName", "receiverRepair", "textColumns",
        }
        for invalid_repair in (
            {"sql": "CREATE TABLE x"}, {"code": "Выполнить(Вход)"},
            {"connectionName": "another"}, {"textColumns": ["x", "X"]},
            {"textColumns": ["x;DROP"]},
        ):
            with patch("extractor1c.interface.mcp.runtime.call_api") as repair_backend:
                rejected_repair = rpc(http, "tools/call", {"name": "preview_project", "arguments": {
                    "definition": {"projectName": "Existing", "expectedState": "saved",
                                   "currentTableName": "Articles", "receiverRepair": "create_missing_mysql",
                                   "textColumns": ["Description"], **invalid_repair},
                }})
            assert rejected_repair["isError"]
            repair_backend.assert_not_called()
        assert tools["inspect_project_receiver"]["annotations"]["readOnlyHint"] is True
        assert tools["inspect_project_receiver"]["inputSchema"]["additionalProperties"] is False
        assert set(tools["inspect_project_receiver"]["inputSchema"]["properties"]) == {
            "project_guid", "project_row_id", "checks", "sample_fields", "sample_limit", "details", "base_id",
            "expected_transport",
        }
        with patch("extractor1c.interface.mcp.runtime.call_api") as receiver_backend:
            invalid_receiver = rpc(http, "tools/call", {"name": "inspect_project_receiver", "arguments": {
                "project_guid": str(uuid.uuid4()), "sample_limit": True,
            }})
        assert invalid_receiver["isError"]
        receiver_backend.assert_not_called()
        with patch("extractor1c.interface.mcp.runtime.call_api") as receiver_backend:
            unknown_receiver_argument = rpc(http, "tools/call", {"name": "inspect_project_receiver", "arguments": {
                "project_guid": str(uuid.uuid4()), "sql": "SELECT 1",
            }})
        assert unknown_receiver_argument["isError"]
        receiver_backend.assert_not_called()
        with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=[
            {"methodsVersion": "3.3.0", "capabilities": ["receiver_inspection"]},
            {"sourceEqualityVerified": False, "checks": {"count": {"status": "ok", "result": {"count": "9223372036854775807", "exact": True}}}},
        ]) as receiver_backend:
            receiver_result = rpc(http, "tools/call", {"name": "inspect_project_receiver", "arguments": {
                "project_guid": str(uuid.uuid4()), "checks": ["count"],
            }})
        assert not receiver_result["isError"]
        assert json.loads(receiver_result["content"][0]["text"])["sourceEqualityVerified"] is False
        assert [call.args[0] for call in receiver_backend.call_args_list] == ["service/readiness", "projects/receiver/inspect"]
        assert tools["preview_project_export_cancellation"]["annotations"]["readOnlyHint"] is True
        assert tools["cancel_project_export"]["annotations"]["readOnlyHint"] is False
        assert set(tools["cancel_project_export"]["inputSchema"]["properties"]) == {
            "plan_id", "operation_id", "base_id", "expected_transport",
        }
        assert "get_metadata_snapshot" in tools
        assert {"get_project_template_schema", "validate_project_template", "preview_project_template"} <= set(tools)
        schema_result = rpc(http, "tools/call", {"name": "get_project_template_schema", "arguments": {}})
        assert not schema_result["isError"]
        assert json.loads(schema_result["content"][0]["text"])["$id"] == "urn:denvic:extractor1c:project-template-request:1"
        assert "analyze_accumulation_register" not in tools
        assert tools["analyze_reference_graph"]["annotations"]["readOnlyHint"] is True
        assert set(tools["analyze_reference_graph"]["inputSchema"]["properties"]) == {
            "object", "expand_paths", "max_depth", "max_nodes", "max_edges", "include_tabular_sections", "account_scope", "snapshot_id", "details", "base_id", "expected_transport",
            "view", "path", "cursor", "limit", "max_response_chars",
        }
        with patch("extractor1c.interface.mcp.runtime.call_api", return_value=[]):
            graph_result = rpc(http, "tools/call", {
                "name": "analyze_reference_graph", "arguments": {"object": "Справочник.Номенклатура", "details": True},
            })
        assert not graph_result["isError"]
        graph = json.loads(graph_result["content"][0]["text"])
        assert graph["object"] == "Справочник.Номенклатура"
        assert graph["nodes"][0]["expanded"] is True
        with patch("extractor1c.interface.mcp.runtime.call_api", return_value=[
            {"name": "Код", "type": "Строка", "metadataTargets": []},
        ]) as graph_backend:
            compact_graph = rpc(http, "tools/call", {"name": "analyze_reference_graph", "arguments": {
                "object": "Справочник.Номенклатура", "view": "summary", "max_response_chars": 1000,
            }})
        assert not compact_graph["isError"]
        graph_page = json.loads(compact_graph["content"][0]["text"])
        assert graph_page["items"] == [{"name": "Код", "type": "Строка", "referenceCount": 0}]
        assert [call.args[0] for call in graph_backend.call_args_list] == ["metadata/describe"]
        assert tools["preview_project_initialization"]["annotations"]["readOnlyHint"] is True
        assert tools["initialize_project_queue"]["annotations"]["readOnlyHint"] is False
        assert set(tools["initialize_project_queue"]["inputSchema"]["properties"]) == {
            "plan_id", "operation_id", "project_guid", "base_id", "expected_transport", "confirm_external_resources",
        }
        assert tools["get_project_export_status"]["annotations"]["readOnlyHint"] is True
        assert tools["get_project_export_status"]["inputSchema"]["additionalProperties"] is False
        assert set(tools["get_project_export_status"]["inputSchema"]["properties"]) == {
            "project_guid", "task_id", "include_diagnostics", "details", "wait_seconds", "include_s3_csv", "base_id", "expected_transport",
        }
        for bad_status_arguments in (
            {"include_diagnostics": {"sql": "SELECT 1"}},
            {"include_diagnostics": "true"},
            {"sql": "SELECT 1"},
        ):
            with patch("extractor1c.interface.mcp.runtime.call_api") as status_backend:
                invalid_status = rpc(http, "tools/call", {
                    "name": "get_project_export_status",
                    "arguments": {"project_guid": str(uuid.uuid4()), **bad_status_arguments},
                })
            assert invalid_status["isError"]
            status_backend.assert_not_called()
        assert tools["preview_project_export"]["annotations"]["readOnlyHint"] is True
        assert tools["start_project_export"]["annotations"]["readOnlyHint"] is False
        assert set(tools["start_project_export"]["inputSchema"]["properties"]) == {
            "plan_id", "operation_id", "project_guid", "base_id", "expected_transport", "confirm_external_resources",
        }
        assert tools["get_project_schedule"]["annotations"]["readOnlyHint"] is True
        assert tools["preview_project_schedule"]["annotations"]["readOnlyHint"] is True
        assert tools["set_project_schedule"]["annotations"]["readOnlyHint"] is False
        assert set(tools["set_project_schedule"]["inputSchema"]["properties"]) == {
            "plan_id", "operation_id", "base_id", "expected_transport",
        }
        assert tools["list_skills"]["annotations"]["readOnlyHint"] is True
        assert tools["get_skill"]["annotations"]["readOnlyHint"] is True
        assert tools["search_metadata"]["annotations"]["readOnlyHint"] is True
        assert tools["create_project"]["annotations"]["readOnlyHint"] is False
        assert tools["create_project"]["annotations"]["idempotentHint"] is True
        check_direct_sql_over_mcp(http)
        check_create_failure_over_mcp(http)
        assert tools["preview_project"]["annotations"]["readOnlyHint"] is True
        with TemporaryDirectory() as directory, patch("extractor1c.infrastructure.skill_catalog.SKILL_ROOT", Path(directory)):
            user_skill = Path(directory) / ".user-skills" / "company-rules"
            user_skill.mkdir(parents=True)
            (user_skill / "SKILL.md").write_text("# Company rules", encoding="utf-8")
            catalog = rpc(http, "tools/call", {"name": "list_skills", "arguments": {}})
            assert not catalog["isError"]
            assert json.loads(catalog["content"][0]["text"])["skills"][0]["id"] == ".user-skills/company-rules"
            custom = rpc(http, "tools/call", {"name": "get_skill", "arguments": {
                "skill_id": ".user-skills/company-rules",
            }})
            assert not custom["isError"]
            assert json.loads(custom["content"][0]["text"])["content"] == "# Company rules"
        listed_skills = rpc(http, "tools/call", {"name": "list_skills", "arguments": {}})
        assert not listed_skills["isError"]
        skills = json.loads(listed_skills["content"][0]["text"])["skills"]
        local = next(item for item in skills if item["id"] == "extractor1c")
        assert "SKILL.md" in local["documents"]
        assert "references/10-mcp-projects.md" in local["documents"]
        forbidden = set("→←↔↓—–‑…")
        local["description"].encode("cp1251")
        assert forbidden.isdisjoint(local["description"])
        for document in local["documents"]:
            published = rpc(http, "tools/call", {"name": "get_skill", "arguments": {
                "skill_id": local["id"], "document": document,
            }})
            published_text = json.loads(published["content"][0]["text"])["content"]
            published_text.encode("cp1251")
            assert forbidden.isdisjoint(published_text)
        read = rpc(http, "tools/call", {"name": "get_skill", "arguments": {
            "skill_id": local["id"], "document": "SKILL.md",
        }})
        assert not read["isError"]
        assert "# Экстрактор 1С" in json.loads(read["content"][0]["text"])["content"]
        reference = rpc(http, "tools/call", {"name": "get_skill", "arguments": {
            "skill_id": local["id"], "document": "references/10-mcp-projects.md",
        }})
        assert not reference["isError"]
        assert json.loads(reference["content"][0]["text"])["document"] == "references/10-mcp-projects.md"
        segmentation = rpc(http, "tools/call", {"name": "get_skill", "arguments": {
            "skill_id": local["id"], "document": "references/15-accumulation-registers.md",
        }})
        segmentation_text = json.loads(segmentation["content"][0]["text"])["content"]
        assert "`0` для сегментов по периоду" in segmentation_text
        assert "`0` для сегментов по префиксу строки" in segmentation_text
        assert "`500` для регулярного сегмента `По значению`" in segmentation_text
        assert "Пересеки список кандидатов с фактическими именами полей" in segmentation_text
        assert "Если поле `Дата` существует и имеет тип `Дата`" in segmentation_text
        assert "`maxItemsPerBatch: 0`" in segmentation_text
        rejected = rpc(http, "tools/call", {"name": "get_skill", "arguments": {
            "skill_id": local["id"], "document": "../../.env",
        }})
        assert rejected["isError"]
        with patch("extractor1c.interface.mcp.runtime.call_api", return_value={"objects": ["Catalog.Test"]}) as backend:
            result = rpc(http, "tools/call", {"name": "list_metadata", "arguments": {}})
            assert not result["isError"]
            assert json.loads(result["content"][0]["text"]) == {"objects": ["Catalog.Test"]}
            backend.assert_called_once_with("metadata/list", {})
        with patch("extractor1c.interface.mcp.runtime.call_api") as backend:
            result = rpc(http, "tools/call", {"name": "create_project", "arguments": {
                "definition": {"code": "unapproved code"},
            }})
            assert result["isError"]
            backend.assert_not_called()


def test_preview_binds_payload_and_completed_operation_replays():
    row = {
        "object": "Справочник.Номенклатура", "projectName": "Project",
        "connectionName": "demo Clickhouse - erp_25_demo_denis",
        "tableName": "Articles", "segment": "",
    }
    append = ProjectRowsAppend(
        projectName="Project", connectionName=row["connectionName"],
        expectedState="state", rows=[row],
    )
    preview_value = {"projectName": "Project", "stateMatches": True, "rows": [{
        "object": row["object"], "table": "Articles", "fields": [{"target": "ArticleGuid"}],
        "tableExists": False, "projectTableExists": False,
    }]}
    with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=lambda route, body: (
        [{"name": row["connectionName"]}] if route == "connections/list" else
        {"capabilities": ["extractor_settings_full"]} if route == "service/readiness" else
        {"connectionName": row["connectionName"]} if route == "projects/verify" else preview_value
    )) as backend:
        planned = preview_project(append)
        # Опциональная сегментация не отправляется как null старому API.
        backend.assert_called_with("projects/preview", append.model_dump(exclude_none=True))
    assert planned["approved"] is True
    operation_id = str(uuid.uuid4())
    with patch("extractor1c.interface.mcp.runtime.call_api", return_value={"ok": True}) as backend:
        first = update_project(planned["planId"], operation_id)
        second = update_project(planned["planId"], operation_id)
        # Новый необязательный параметр не меняет прежний payload записи.
        backend.assert_called_once_with("projects/update", append.model_dump(exclude_none=True))
    assert first["replayed"] is False
    assert second["replayed"] is True
    assert second["result"] == {"ok": True}


def test_row_update_preview_allows_its_existing_table():
    row = {
        "object": "Справочник.Партнеры", "projectName": "Project",
        "connectionName": "demo Clickhouse - erp_25_demo_denis",
        "tableName": "Partners", "segment": "",
    }
    change = ProjectRowChange(
        projectName="Project", currentTableName="Partners",
        expectedState="state", definition=row,
    )
    preview_value = {
        "projectName": "Project", "stateMatches": True, "conflict": False,
        "object": row["object"], "table": "Partners", "fields": [{"target": "PartnerGuid"}],
        "tableExists": True,
    }
    with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=lambda route, body: (
        [{"name": row["connectionName"]}] if route == "connections/list" else
        {"connectionName": row["connectionName"]} if route == "projects/verify" else preview_value
    )):
        planned = preview_project(change)
    assert planned["approved"] is True
    assert get_project_plan(planned["planId"])["summary"]["approved"] is True

    preview_value["stateMatches"] = False
    preview_value["conflict"] = True
    with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=lambda route, body: (
        [{"name": row["connectionName"]}] if route == "connections/list" else
        {"connectionName": row["connectionName"]} if route == "projects/verify" else preview_value
    )):
        rejected = preview_project(change)
    assert rejected["approved"] is False
# \\\Денис 2026-10-03. Версия MCP 1.2.0)
