"""Snapshot identity, fixed DCC routes and MCP transport isolation."""
from uuid import uuid4

import pytest

from extractor1c.infrastructure.dcc_metadata import DccMetadataClient
from extractor1c.domain.epa.errors import ProjectsApiError
from tests.test_transport import Session, settings

BASE = str(uuid4())
SNAPSHOT = str(uuid4())


def page(**overrides):
    return {"snapshotId": SNAPSHOT, "sourceVersions": {"Catalogs": 3}, "warnings": [],
            "receivedAt": None, "items": [], "total": 0, "nextCursor": None, **overrides}


def client(response):
    session = Session([{"data": {"access_token": "token"}}, {"data": response}])
    return DccMetadataClient(settings(), session=session), session


def test_snapshot_fields_preserve_compound_types_and_warnings():
    fields = [{"name": "Владелец", "types": [{"name": "CatalogRef.Партнеры"},
               {"name": "CatalogRef.Контрагенты"}], "metadataTargets": ["Справочник.Партнеры", "Справочник.Контрагенты"]}]
    payload = page(items=fields, total=1, metadataEnriched=False, objectWarnings=["unknown_type"])
    api, session = client(payload)
    assert api.read(BASE, "fields", snapshot_id=SNAPSHOT, params={"object": "Справочник.Номенклатура"}) == payload
    request = session.calls[-1]
    assert request[0] == "GET" and request[1].endswith(f"/{BASE}/metadata-browser/fields")
    assert request[2]["params"]["snapshot_id"] == SNAPSHOT
    assert all(url.startswith("https://dcc.test/api/") for _, url, _ in session.calls)


def test_mcp_fields_preserve_characteristics_from_old_platform(monkeypatch):
    """Missing modern characteristic properties must not erase older metadata."""
    from extractor1c import mcp_server as server
    from extractor1c.infrastructure.targets import Target

    target = Target(settings(), BASE, "identity")
    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: target)
    characteristic = {"CharacteristicType": "ПланВидовХарактеристик.Свойства"}
    payload = page(items=[{"name": "ДополнительныеРеквизиты",
                          "characteristics": [characteristic],
                          "types": [{"name": "CatalogRef.Номенклатура"}],
                          "metadataTargets": ["Справочник.Номенклатура"]}], total=1)
    calls = []

    def browser(resource, snapshot_id=None, **kwargs):
        calls.append((resource, snapshot_id, kwargs))
        return payload

    monkeypatch.setattr(server.runtime, "_read_dcc_metadata", browser)
    monkeypatch.setattr(server.runtime, "call_api", lambda *args: pytest.fail("No direct 1C fallback"))
    result = server.describe_object_fields("Справочник.Номенклатура", snapshot_id=SNAPSHOT, base_id=BASE)
    assert result["items"] == payload["items"]
    assert result["segmentChoices"][0]["eligible"] is True
    assert result["items"][0]["characteristics"] == [characteristic]
    assert calls[0][:2] == ("fields", SNAPSHOT)


def test_usage_in_mcp_and_cli_snapshot(monkeypatch, capsys):
    import json

    from extractor1c import mcp_server as server
    from extractor1c.infrastructure.targets import Target
    from extractor1c.interface import console

    owner = "Справочник.Тест"
    uses = {owner + ".Строки": "ForFolder"}
    payload = page(items=[{"name": "Код", "type": "String", "use": "ForFolderAndItem"}],
                   total=1, tabularSectionUses=uses)
    target = Target(settings(), BASE, "identity")
    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: target)
    monkeypatch.setattr(server.runtime, "_read_dcc_metadata", lambda *args, **kwargs: payload)
    result = server.describe_object_fields(owner, snapshot_id=SNAPSHOT, base_id=BASE)
    assert result["tabularSectionUses"] == uses and result["items"][0]["use"] == "ForFolderAndItem"
    assert console.main(["describe_object_fields", "--object", owner, "--base-id", BASE,
                         "--snapshot-id", SNAPSHOT, "--details", "--json"]) == 0
    detailed = json.loads(capsys.readouterr().out)
    assert detailed["tabularSectionUses"] == uses and detailed["items"] == result["items"]


def test_graph_snapshot_is_in_body_as_required_by_dcc():
    api, session = client(page(nodes=[], edges=[], tree={}, complete=False, truncated=True))
    api.read(BASE, "reference-graph", snapshot_id=SNAPSHOT, body={"object": "Документ.ЗаказКлиента"})
    request = session.calls[-1]
    assert request[0] == "POST"
    assert request[2]["json"]["snapshot_id"] == SNAPSHOT
    assert "snapshot_id" not in request[2]["params"]


def test_server_cannot_silently_switch_snapshot():
    api, _ = client(page(snapshotId=str(uuid4())))
    with pytest.raises(ProjectsApiError, match="snapshot mismatch"):
        api.read(BASE, "objects", snapshot_id=SNAPSHOT)


@pytest.mark.parametrize("overrides", [{"nextCursor": 0}, {"nextCursor": True},
                                       {"items": {}}, {"total": True}, {"sourceVersions": []}])
def test_malformed_page_is_rejected(overrides):
    api, _ = client(page(**overrides))
    with pytest.raises(ProjectsApiError):
        api.read(BASE, "objects")


def test_mcp_search_uses_browser_and_returns_compatible_names(monkeypatch):
    from extractor1c import mcp_server as server
    from extractor1c.infrastructure.targets import Target

    target = Target(settings(), BASE, "identity")
    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: target)
    calls = []
    def browser(resource, snapshot_id=None, **kwargs):
        calls.append((resource, snapshot_id, kwargs))
        return page(items=[{"fullName": "Справочник.Номенклатура", "kind": "Справочник"}], total=1)
    monkeypatch.setattr(server.runtime, "_read_dcc_metadata", browser)
    monkeypatch.setattr(server.runtime, "call_api", lambda *args: pytest.fail("No live task for snapshot search"))
    result = server.search_metadata(query="Номенклатура", snapshot_id=SNAPSHOT, base_id=BASE)
    assert result["items"] == ["Справочник.Номенклатура"]
    assert result["snapshotId"] == SNAPSHOT
    assert calls[0][:2] == ("objects", SNAPSHOT)


def test_direct_route_rejects_dcc_snapshot_id(monkeypatch):
    from extractor1c import mcp_server as server
    from extractor1c.infrastructure.settings import ApiSettings
    from extractor1c.infrastructure.targets import Target
    from mcp.server.fastmcp.exceptions import ToolError

    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: Target(ApiSettings(_env_file=None), "direct", "identity"))
    with pytest.raises(ToolError, match="requires DCC"):
        server.search_metadata(snapshot_id=SNAPSHOT, base_id="direct")


def test_source_count_uses_live_dcc_and_preserves_a_large_decimal_string(tmp_path, monkeypatch):
    from extractor1c import mcp_server as server
    from extractor1c.infrastructure import targets as transport
    from extractor1c.infrastructure.operation_store import OperationStore
    from extractor1c.infrastructure.targets import Target
    from tests.test_transport import Response

    config = settings()
    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: Target(config, BASE, "identity"))
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    store = OperationStore(tmp_path / "count.sqlite")
    monkeypatch.setattr(server.runtime, "operation_store", lambda: store)
    operations = {}
    source = "Справочник.Номенклатура"
    count = {"value": "9007199254740993", "exact": True, "scope": "readable_source_rows"}
    expected = [
        ("service/readiness", {}, {"methodsVersion": "3.3.6", "capabilities": ["metadata_source_count"]}),
        ("metadata/describe", {"object": source, "countOnly": True}, {"object": source, "sourceCount": count}),
        ("metadata/describe", {"object": source}, [{"name": "Код", "type": "String"}]),
    ]

    class RelaySession:
        def close(self):
            pass

        def request(self, method, url, **kwargs):
            assert url.startswith("https://dcc.test/api/")
            if url.endswith("/users/login"):
                return Response({"data": {"access_token": "token"}})
            assert f"/connectors/{BASE}/mcp/operations" in url
            if method == "POST":
                body = kwargs["json"]
                route, payload, result = expected.pop(0)
                assert (body["method"], body["payload"]) == (route, payload)
                identity = body["operation_id"]
                operations[identity] = {"operation_id": identity, "task_id": identity, "method": route,
                    "status": "completed", "result_ready": True, "http_status": 200, "result": result}
                return Response({"data": {"operation_id": identity, "task_id": identity, "status": "queued"}})
            return Response({"data": operations[url.rsplit("/", 1)[1]]})

    monkeypatch.setattr(transport.requests, "Session", RelaySession)
    monkeypatch.setattr(transport, "ProjectsApiClient", lambda *args, **kwargs: pytest.fail("No direct 1C route"))
    assert server.describe_object(source, count_only=True, base_id=BASE) == {"object": source, "sourceCount": count}
    assert server.describe_object(source, base_id=BASE) == [{"name": "Код", "type": "String"}]
    assert expected == []


@pytest.mark.parametrize(("capabilities", "value", "expected"), [
    ([], "0", "metadata_source_count"),
    (["metadata_source_count"], 0, "exact row count"),
    (["metadata_source_count"], "00", "exact row count"),
    (["metadata_source_count"], "0", None),
])
def test_source_count_never_converts_missing_or_noncanonical_values_to_zero(monkeypatch, capabilities, value, expected):
    from extractor1c import mcp_server as server
    from extractor1c.infrastructure.settings import ApiSettings
    from extractor1c.infrastructure.targets import Target
    from mcp.server.fastmcp.exceptions import ToolError

    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: Target(ApiSettings(_env_file=None), "direct", "identity"))
    source = "Документ.ЗаказКлиента.Товары"
    count = {"value": value, "exact": True, "scope": "readable_source_rows"}
    called = []

    def call(route, payload):
        called.append((route, payload))
        if route == "service/readiness":
            return {"methodsVersion": "3.3.6", "capabilities": capabilities}
        return {"object": source, "sourceCount": count}

    monkeypatch.setattr(server.runtime, "call_api", call)
    if expected:
        with pytest.raises(ToolError, match=expected):
            server.describe_object(source, count_only=True, base_id="direct")
    else:
        assert server.describe_object(source, count_only=True, base_id="direct")["sourceCount"]["value"] == "0"
    assert called == ([("service/readiness", {})] + (
        [("metadata/describe", {"object": source, "countOnly": True})] if capabilities else []
    ))


def test_preview_is_a_dcc_task_with_no_direct_1c_request(tmp_path, monkeypatch):
    from extractor1c import mcp_server as server
    from extractor1c.infrastructure import targets as transport
    from extractor1c.infrastructure.operation_store import OperationStore
    from extractor1c.domain.projects.definition import ProjectDefinition
    from extractor1c.infrastructure.targets import Target
    from tests.test_transport import Response

    config = settings(operation_db=str(tmp_path / "operations.sqlite"))
    target = Target(config, BASE, "identity")
    monkeypatch.setattr(server.runtime, "resolve_target", lambda *args: target)
    monkeypatch.setattr(server.runtime, "ApiSettings", lambda **kwargs: config)
    store = OperationStore(tmp_path / "plan.sqlite")
    monkeypatch.setattr(server.runtime, "operation_store", lambda: store)
    operations, calls = {}, []

    class RelaySession:
        def close(self):
            pass

        def request(self, method, url, **kwargs):
            calls.append((method, url, kwargs))
            assert url.startswith("https://dcc.test/api/")
            if url.endswith("/users/login"):
                return Response({"data": {"access_token": "token"}})
            if url.endswith("/metadata-browser/snapshot"):
                return Response({"data": page(complete=True)})
            if method == "POST":
                body = kwargs["json"]
                identity, route = body["operation_id"], body["method"]
                if route == "connections/list":
                    result = [{"name": "sink", "type": "PostgreSQL"}]
                elif route == "service/readiness":
                    result = {"methodsVersion": "3.3.5", "capabilities": []}
                else:
                    assert body["payload"]["includeGuids"] is False
                    assert body["payload"]["includeMetadataTypes"] is True
                    result = {"projectName": "Test", "fields": []}
                operations[identity] = {"operation_id": identity, "task_id": identity, "method": route,
                    "status": "completed", "result_ready": True, "http_status": 200, "result": result}
                return Response({"data": {"operation_id": identity, "task_id": identity, "status": "queued"}})
            return Response({"data": operations[url.rsplit("/", 1)[1]]})

    monkeypatch.setattr(transport.requests, "Session", RelaySession)
    monkeypatch.setattr(transport, "ProjectsApiClient", lambda *args, **kwargs: pytest.fail("No direct 1C route"))
    definition = ProjectDefinition(object="Справочник.Валюты", projectName="Test", tableName="currencies",
                                   segmentation=[], includeGuids=False)
    result = server.preview_project(definition, metadata_snapshot_id=SNAPSHOT, base_id=BASE)
    assert result["approved"] is True
    plan = store.get_plan(result["planId"])
    assert plan.preview["metadataEvidence"]["snapshotId"] == SNAPSHOT
    assert "metadataEvidence" not in plan.payload
    assert "snapshot_id" not in plan.payload
    assert plan.payload["includeGuids"] is False
    assert plan.payload["includeMetadataTypes"] is True
    assert server.get_project_plan(result["planId"], base_id=BASE)["metadataEvidence"]["snapshotId"] == SNAPSHOT
    operation_id = str(uuid4())
    assert server.create_project(plan_id=plan.plan_id, operation_id=operation_id, base_id=BASE)["replayed"] is False
    assert server.create_project(plan_id=plan.plan_id, operation_id=operation_id, base_id=BASE)["replayed"] is True
    assert [item["method"] for item in operations.values()] == [
        "connections/list", "service/readiness", "projects/preview", "projects/create",
    ]
