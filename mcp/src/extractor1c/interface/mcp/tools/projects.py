"""Чтение, планирование и запись проектов через общие сценарии MCP и CLI.

Согласованный план передаётся по plan_id. Для прямой SQL-записи вызывающий
передаёт definition или change и собственный operation_id. Диалог возвращает
следующее действие и идентификаторы для продолжения в другом вызове.
"""
from typing import Any

from pydantic import Field, StrictBool

from ....application.capabilities import require_kafka_schemas

from ....application import project_preview, project_reading, row_schema
from ....application import project_scenarios
from ....application.errors import ApplicationError
from ....application.responses import preview_response
from ....domain.projects.changes import ProjectChange, ProjectPreview, ProjectUpdate
from ....domain.projects.definition import GroupProjectDefinition, ProjectDefinition
from ....domain.projects.template import ProjectTemplateRequest, project_template_schema
from ....domain.projects.scenario import ScenarioInput
from ..context import CONTEXT
from .. import runtime
from ..registry import READ, WRITE, base_tool, threaded_tool
from ._shared import _preview_project_definition, _write_project


@threaded_tool(annotations=READ)
@base_tool
def list_connections() -> Any:
    """Read live connections of all types. None: ask to configure 1C. One: use it. Many: ask and reuse the user's choice in this conversation."""
    return CONTEXT.call("connections/list", {})


@threaded_tool(annotations=READ)
@base_tool
def list_projects(include_kafka_schemas: StrictBool = False) -> Any:
    """List visible projects, optionally with per-row Kafka settings and row identifiers."""
    if include_kafka_schemas:
        require_kafka_schemas(CONTEXT.call)
        return CONTEXT.call("projects/list", {"includeKafkaSchemas": True})
    return CONTEXT.call("projects/list", {})


@threaded_tool(annotations=READ)
@base_tool
def verify_project(project_name: str | None = None, details: bool = False, *,
                   row: row_schema.DccProjectRow | None = None) -> Any:
    """Read a 1C project by name, or pass row={projectId,rowIdentifier} for saved DCC Kafka settings."""
    if row is not None:
        if project_name is not None:
            raise ApplicationError("Specify either project_name or row")
        return row_schema.read(CONTEXT, row)
    if project_name is None:
        raise ApplicationError("Specify project_name or row")
    return project_reading.verify_project_summary(CONTEXT, project_name, details=details, include_guid_fields=True)


@threaded_tool(annotations=READ)
@base_tool
def verify_project_summary(project_name: str, table_name: str = "", include_guid_fields: bool = False) -> Any:
    """Read a project summary and a short scoped state token; opt in to GUID mappings."""
    return project_reading.verify_project_summary(
        CONTEXT, project_name, table_name, include_guid_fields=include_guid_fields,
    )


@threaded_tool(annotations=READ)
@base_tool
def preview_project(definition: ProjectPreview | row_schema.DccSchemaUpdate | None = None, metadata_snapshot_id: str | None = None,
                    scenario: ScenarioInput | None = None) -> Any:
    """Preview a native project, a DCC row receiverSettings patch or a scenario choice."""
    if isinstance(definition, row_schema.DccSchemaUpdate):
        if metadata_snapshot_id is not None or scenario is not None:
            raise ApplicationError("DCC template settings require only definition")
        return row_schema.preview(CONTEXT, definition)
    if scenario is not None:
        if metadata_snapshot_id is not None:
            raise ApplicationError("Scenario metadata is resolved in the selected base; do not override its snapshot")
        return _scenario_response(project_scenarios.scenario(CONTEXT, scenario, definition))
    if definition is None:
        raise ApplicationError("Specify a project definition or an existing scenario choice")
    return _preview_project_definition(definition, metadata_snapshot_id)


@threaded_tool(annotations=READ)
def get_project_template_schema() -> dict:
    """Return JSON Schema for template requests; does not access a base or create a plan."""
    return project_template_schema()


@threaded_tool(annotations=READ)
def validate_project_template(request: ProjectTemplateRequest) -> dict:
    """Validate JSON syntax/semantics only; metadata and receiver need target preview."""
    return {"valid": True, "schemaVersion": 1, "validationLevel": "request",
            "metadataChecked": False, "planId": None,
            "definition": request.native_definition().model_dump(),
            "nextStep": "preview_project_template"}


@threaded_tool(annotations=READ)
@base_tool
def preview_project_template(request: ProjectTemplateRequest, metadata_snapshot_id: str | None = None) -> Any:
    """Validate in target 1C through configured transport, reusing ordinary create plans."""
    return _preview_project_definition(request.native_definition(), metadata_snapshot_id)


@threaded_tool(annotations=READ)
@base_tool
def preview_project_properties(update: ProjectUpdate, scenario: ScenarioInput | None = None) -> Any:
    """Preview a project-property update and bind it to the verified state."""
    if scenario is not None:
        return _scenario_response(project_scenarios.scenario(CONTEXT, scenario, update))
    return preview_response(project_preview.preview_project_properties(CONTEXT, update))


@threaded_tool(annotations=READ)
@base_tool
def get_project_plan(plan_id: str, cursor: int = 0, limit: int = 100, details: bool = False) -> Any:
    """Read plan readiness and blockers; details=true includes paged preview fields."""
    if plan_id.startswith("scenario:"):
        return _scenario_response(project_scenarios.read_scenario(CONTEXT, plan_id))
    return project_reading.project_plan(CONTEXT, plan_id, cursor, limit, details)


def _scenario_response(value: dict[str, Any]) -> dict[str, Any]:
    """Закрепить базу в подсказках для ответа и следующего вызова клиента."""
    target = runtime._target.get()
    if target is not None:
        for name in ("nextCall", "reply"):
            if name in value:
                value[name]["arguments"]["base_id"] = target.base_id
    return value


@threaded_tool(annotations=WRITE, forbid_unknown=True)
@base_tool
def create_project(plan_id: str | None = None, operation_id: str = Field(...), *,
                   definition: ProjectDefinition | GroupProjectDefinition | None = None) -> Any:
    """Create a SQL definition directly or an approved plan; operation_id is required."""
    return _write_project("create", plan_id, operation_id, definition)


@threaded_tool(annotations=WRITE, forbid_unknown=True)
@base_tool
def update_project(plan_id: str | None = None, operation_id: str = Field(...), *,
                   change: ProjectChange | row_schema.DccSchemaUpdate | None = None) -> Any:
    """Apply an approved plan, a SQL change with expectedState or DCC receiverSettings with expectedVersion."""
    return _write_project("update", plan_id, operation_id, change)
