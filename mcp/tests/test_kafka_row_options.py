"""Настройки строки Kafka и имена физических объектов на обоих маршрутах."""
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from extractor1c.application.capabilities import require_kafka_schemas
from extractor1c.application.errors import ApplicationError
from extractor1c.application.project_preview import preview_project_definition
from extractor1c.domain.decisions import confirm_saved
from extractor1c.domain.epa.contract import validate_request
from extractor1c.domain.epa.errors import ProjectsApiError
from extractor1c.domain.projects.changes import ProjectKafkaChange
from extractor1c.domain.projects.payloads import uses_kafka_schema
from extractor1c.domain.projects.summaries import summarize_project
from extractor1c.domain.projects.template import ProjectTemplateRequest
from tests.test_transport import client as legacy_client
from extractor1c.infrastructure.dcc import DccClient

ROW = {"projectName": "demo", "tableName": "events", "object": "Справочник.Организации",
       "connectionName": "Kafka", "segmentation": []}
PATCH = {"projectName": "demo", "rowIdentifier": 17, "expectedState": "snapshot", "valueSubject": "custom-value"}
EPA = {"methodsVersion": "3.3.7", "capabilities": ["kafka_schemas"]}


@pytest.mark.parametrize("route", ["projects/create", "projects/preview"])
def test_row_options(route):
    assert "valueSubject" not in validate_request(route, ROW)
    row = {**ROW, "valueSubject": "1cbso.custom-value", "valueSchemaType": "AVRO",
           "valueSubjectCompatibility": "BACKWARD_TRANSITIVE"}
    assert validate_request(route, row)["valueSubject"] == row["valueSubject"]
    group = {"projectName": "demo", "rows": [ROW, {**row, "tableName": "events2"}]}
    rows = validate_request(route, group)["rows"]
    assert "valueSubject" not in rows[0] and rows[1]["valueSchemaType"] == "AVRO"


@pytest.mark.parametrize("change", [{"rowIdentifier": None}, {"rowIdentifier": True}, {"rowIdentifier": 0},
                                    {"rowIdentifier": 10000}, {"valueSubject": ""}, {"valueSubject": "a/b"},
                                    {"valueSchemaType": "bad"}, {"valueSchemaType": None}, {"valueSubjct": "x"},
                                    {"valueSubjectCompatibility": "bad"}, {"directSql": True}])
def test_bad_changes_rejected(change):
    with pytest.raises(ValidationError):
        validate_request("projects/update", PATCH | change)


def test_preview_identity_and_verification():
    assert validate_request("projects/update", PATCH) == PATCH
    assert validate_request("projects/list", {}) == {}
    assert validate_request("projects/list", {"includeKafkaSchemas": True}) == {"includeKafkaSchemas": True}
    preview = {"projectName": "demo", "rowIdentifier": 17, "approved": True, "conflict": False,
               "stateMatches": True, "changes": {"valueSubject": "custom-value", "valueSchemaType": "AVRO"}}
    ctx = Mock()
    ctx.plan_ttl_seconds = 30
    ctx.call.side_effect = [EPA, preview, EPA, {**preview, "rowIdentifier": 18}]
    assert preview_project_definition(ctx, ProjectKafkaChange(**PATCH))["approved"]
    with pytest.raises(ApplicationError):
        preview_project_definition(ctx, ProjectKafkaChange(**PATCH))
    ctx.operations.create_plan.assert_called_once()
    saved = {"projectName": "demo", "rows": [{"rowIdentifier": 17, "table": "events", **preview["changes"]},
                                              {"rowIdentifier": 18, "table": "events", "valueSubject": "old"}]}
    assert summarize_project(saved, "demo")["rows"][0]["valueSubject"] == "custom-value"
    assert not confirm_saved(PATCH, saved)["differences"]
    assert confirm_saved({**PATCH, "rowIdentifier": 18}, saved)["status"] == "mismatch"


@pytest.mark.parametrize("version,accepted", [("3.3.6", False), ("3.3.7", True), ("3.3.10", True), (None, False)])
def test_epa_version(version, accepted):
    call = Mock(return_value={**EPA, "methodsVersion": version})
    if accepted:
        require_kafka_schemas(call)
    else:
        with pytest.raises(ApplicationError):
            require_kafka_schemas(call)
    with pytest.raises(ApplicationError):
        require_kafka_schemas(Mock(return_value={"methodsVersion": "3.3.7"}))


@pytest.mark.parametrize("version,allowed", [("2.1.0", False), ("2.1.1", False), ("2.1.2", True), ("2.10.0", True), (None, False)])
def test_dcc_requires_version_before_kafka_submission(version, allowed):
    client = Mock()
    client._request.return_value = {"version": version}
    client._path.side_effect = StopIteration
    with pytest.raises(StopIteration if allowed else ProjectsApiError):
        DccClient.call(client, "test", "projects/update", PATCH)
    assert client._path.called == allowed


@pytest.mark.parametrize("target", ["КодПоОКАТО", "Тест.Имя", "客户", "Имя поля", "2-Отчёт"])
def test_physical_identifiers(target):
    request = {"projectName": "TestExport", "rowIdentifier": 1, "expectedState": "snapshot",
               "fieldChanges": [{"source": "КодПоОКАТО", "target": target, "add": True}], "directSql": True}
    assert validate_request("projects/update", request)["fieldChanges"][0]["target"] == target
    assert validate_request("projects/update", {**request, "fieldChanges": [
        {"source": "КодПоОКАТО", "noExport": False}]})["fieldChanges"][0]["noExport"] is False
    definition = {**ROW, "tableName": "ext_dwh.Организации", "columnNames": {"Код": target}}
    assert validate_request("projects/create", definition)["columnNames"]["Код"] == target


def test_previous_dcc_requests_need_no_version_probe_or_new_parameters():
    operation = str(uuid4())
    api, session = legacy_client([{"data": {"operation_id": operation, "task_id": operation, "status": "queued"}},
                                  {"data": {"operation_id": operation, "task_id": operation, "status": "completed",
                                            "result_ready": True, "http_status": 200, "result": ["demo"]}}])
    assert api.call("base", "projects/list", {}, operation) == ["demo"]
    assert session.calls[1][2]["json"] == {"operation_id": operation, "method": "projects/list", "payload": {}}
    assert [m for m, _, _ in session.calls] == ["POST", "POST", "GET"]


def test_template_v1_preserves_legacy_wire_and_new_options():
    legacy = ProjectTemplateRequest(schemaVersion=1, definition=ROW).native_definition().model_dump()
    for key in ("valueSubject", "valueSubjectCompatibility", "valueSchemaType"):
        assert key not in legacy
    row = {**ROW, "valueSubject": "custom-value", "valueSchemaType": "AVRO"}
    new = ProjectTemplateRequest(schemaVersion=1, definition=row).native_definition().model_dump()
    assert new == {**legacy, "valueSubject": "custom-value", "valueSchemaType": "AVRO"}


def test_missing_capability_stops_before_preview_or_write():
    ctx = Mock()
    ctx.call.return_value = {"methodsVersion": "3.3.6", "capabilities": ["field_mapping"]}
    with pytest.raises(ApplicationError, match="kafka_schemas"):
        preview_project_definition(ctx, ProjectKafkaChange(**PATCH))
    ctx.call.assert_called_once_with("service/readiness", {})
    ctx.operations.create_plan.assert_not_called()


@pytest.mark.parametrize("name", [" bad", "x..y", "x;DROP", "a\tb", "x--y", ".x", "x" * 101])
def test_bad_physical_name_rejected_in_sql_changes(name):
    with pytest.raises(ValidationError):
        validate_request("projects/update", {"projectName": "demo", "rowIdentifier": 1, "expectedState": "snapshot",
                                               "fieldChanges": [{"source": "Код", "target": name, "add": True}]})


@pytest.mark.parametrize("negative", [{"blockers": ["incompatible"]}, {"stateMatches": False},
                                      {"conflict": True}, {"approved": False}])
def test_no_plan_for_blocked_or_stale_kafka_change(negative):
    ctx = Mock()
    ctx.call.side_effect = [EPA, {"projectName": "demo", "rowIdentifier": 17, "approved": True,
                                  "stateMatches": True, "conflict": False,
                                  "changes": {"valueSubject": "custom-value"}, **negative}]
    result = preview_project_definition(ctx, ProjectKafkaChange(**PATCH))
    assert result["approved"] is False and result["planId"] is None
    ctx.operations.create_plan.assert_not_called()


def test_kafka_options_detected_in_nested_definitions_only_on_requested_rows():
    assert not uses_kafka_schema({"definition": {"rows": [ROW]}})
    assert uses_kafka_schema({"definition": {"rows": [ROW, {**ROW, "valueSchemaType": "AVRO"}]}})
    assert not uses_kafka_schema({"columnNames": {"valueSubject": "Код"}})
