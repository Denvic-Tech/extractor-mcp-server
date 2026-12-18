"""Запись в 1С: выполнение одобренного плана или прямой SQL-операции.

Каждая запись имеет ``operationId``. Журнал фиксирует полезную нагрузку до
обращения к 1С, поэтому повтор с тем же идентификатором только воспроизводит
результат, а неизвестный исход блокирует новые попытки до сверки.
"""
from typing import Any

from pydantic import TypeAdapter

from ..domain.decisions import confirm_saved
from ..domain.identifiers import is_uuid
from ..domain.epa.capabilities import CAPABILITY_REQUIRED, PublishedEpa
from ..domain.execution.outcomes import (
    EXTERNAL_RESOURCES_WARNING, execution_result_problem, external_resources_blocked,
)
from ..domain.execution.requests import ProjectExportRef
from ..domain.operations.errors import OperationStoreError
from ..domain.operations.plan import Action
from ..domain.projects.changes import ProjectChange, ProjectRowsAppend, ProjectReceiverChange
from ..domain.projects.connections import bind_project_connection
from ..domain.projects.definition import GroupProjectDefinition, ProjectDefinition
from ..domain.projects.payloads import (
    missing_project_setting_flags, project_definition_rows, uses_column_names, uses_dotted_field_addition,
    uses_iceberg_receiver, uses_kafka_schema, uses_project_creation_defaults, uses_query_source,
    uses_s3_partitions,
)
from .capabilities import project_settings_payload, require_capabilities, require_kafka_schemas
from .errors import ApplicationError, GatewayError, LicenseRejected
from .ports import AppContext
from .responses import project_response
from .state_tokens import PREFIX, resolve_state
from .row_schema import DccSchemaUpdate, apply_schema


def write_project(ctx: AppContext, action: Action, plan_id: str | None, operation_id: str, direct: Any,
                  *, confirm_external_resources: bool = False) -> Any:
    """Select exactly one closed input contract, before journal or network work."""
    if (plan_id is None) == (direct is None):
        raise ApplicationError("Specify exactly one of plan_id or the direct operation input")
    if plan_id is not None:
        return commit(ctx, plan_id, operation_id, action, confirm_external_resources=confirm_external_resources)
    if confirm_external_resources:
        raise ApplicationError("External resources confirmation requires a plan_id from execution preview")
    if action == "update" and isinstance(direct, DccSchemaUpdate):
        if ctx.transport != "dcc":
            raise ApplicationError("Project template rows require DCC transport")
        return commit(ctx, None, operation_id, action, direct_payload=direct.payload())
    try:
        if action == "create":
            request = TypeAdapter(ProjectDefinition | GroupProjectDefinition).validate_python(direct)
            if isinstance(request, ProjectDefinition) and request.tableName is None:
                raise ValueError("Native storage naming requires preview_project and plan_id")
        elif action == "update":
            request = TypeAdapter(ProjectChange).validate_python(direct)
            if isinstance(request, ProjectReceiverChange):
                raise ValueError("Receiver changes require preview_project and plan_id")
        else:
            request = ProjectExportRef(projectGuid=direct)
        # The caller cannot set this marker in definition/change. It is added
        # after strict validation, frozen in the journal, and checked against
        # the actual native receiver immediately before any write or start.
        payload = {**request.model_dump(exclude_none=True), "directSql": True}
        if uses_project_creation_defaults(payload) and ctx.transport == "dcc":
            raise ValueError("Omit inheritExtractorSettings for DCC direct writes; the Extractor applies its defaults")
        if uses_kafka_schema(payload):
            raise ValueError("Kafka changes require preview_project and plan_id")
        if uses_s3_partitions(payload):
            raise ValueError("S3 CSV partitions require preview_project and plan_id")
        if isinstance(request, (GroupProjectDefinition, ProjectRowsAppend)):
            # EPA проверяет подключение всего запроса и каждой строки. Прямой
            # маршрут тоже связывает явный выбор до фиксации неизменяемого payload.
            name = request.connectionName or next(
                (row.connectionName for row in request.rows if row.connectionName), ""
            )
            if name:
                bind_project_connection(payload, name)
    except ValueError as exc:
        raise ApplicationError(str(exc)) from None
    return commit(ctx, None, operation_id, action, direct_payload=payload)


def commit(ctx: AppContext, plan_id: str | None, operation_id: str, action: Action,
           *, direct_payload: dict[str, Any] | None = None,
           confirm_external_resources: bool = False) -> dict[str, Any]:
    """Выполнить запись один раз и зафиксировать её исход в журнале."""
    try:
        store = ctx.operations
        if plan_id is not None and action in {"export", "initialization"}:
            pending = store.get_plan(plan_id)
            if pending.action == action:
                needs_confirmation = pending.payload.get("externalResourcesConfirmed") is True
                if needs_confirmation and confirm_external_resources is not True:
                    raise ApplicationError(EXTERNAL_RESOURCES_WARNING + " Подтвердите запуск по этому плану.")
                if confirm_external_resources and not needs_confirmation:
                    raise ApplicationError("This execution plan does not request external resources confirmation")
        plan, replay = (store.begin(plan_id, operation_id, action) if direct_payload is None
                        else store.begin_direct(action, direct_payload, operation_id))
    except OperationStoreError as exc:
        raise ApplicationError(str(exc)) from None
    if replay is not None:
        return {"planId": plan.plan_id, "operationId": operation_id,
                "replayed": True, "result": project_response(ctx, replay, plan.payload.get("projectName", ""))}
    if action == "update" and "dccRowSchema" in plan.payload:
        return apply_schema(ctx, plan, operation_id)
    if uses_kafka_schema(plan.payload):
        try:
            require_kafka_schemas(ctx.call)
        except Exception:
            store.reject(operation_id, {"code": "KAFKA_SCHEMAS_UNAVAILABLE", "writeApplied": False})
            raise
    epa = None
    if direct_payload is not None and _must_confirm_direct_capabilities(ctx, direct_payload):
        # Replay above is entirely local, including when 1C is offline. Only a
        # newly frozen request needs the native SQL guard capability. A failed
        # readiness read cannot have applied the later business operation.
        try:
            epa = _confirm_direct_capabilities(ctx, direct_payload)
        except Exception:
            store.reject(operation_id, {"code": "DIRECT_SQL_CAPABILITY_UNAVAILABLE",
                         "error": "Native direct SQL capability could not be confirmed.", "writeApplied": False})
            raise
    s3_capability = None
    if action == "s3_connection":
        s3_capability = "s3_csv_connection_write"
    elif uses_s3_partitions(plan.payload):
        s3_capability = "s3_csv_partitions_write"
    elif action == "export" and isinstance(plan.preview, dict) and plan.preview.get("s3Csv"):
        s3_capability = "s3_csv_export"
    if s3_capability:
        try:
            require_capabilities(ctx.call, s3_capability)
        except Exception:
            store.reject(operation_id, {"code": "S3_CSV_UNAVAILABLE", "writeApplied": False})
            raise
    if "receiverChange" in plan.payload:
        try:
            require_capabilities(ctx.call, "receiver_change")
        except Exception:
            store.reject(operation_id, {"code": "RECEIVER_CHANGE_UNAVAILABLE", "writeApplied": False})
            raise
    if uses_iceberg_receiver(plan.payload):
        try:
            require_capabilities(ctx.call, "iceberg_projects")
        except Exception:
            store.reject(operation_id, {"code": "ICEBERG_PROJECTS_UNAVAILABLE",
                         "error": "Native Iceberg capability could not be confirmed.", "writeApplied": False})
            raise
    if uses_query_source(plan.payload):
        try:
            if epa is None:
                epa = require_capabilities(ctx.call, "query_sources")
            elif not epa.supports("query_sources"):
                raise ApplicationError(CAPABILITY_REQUIRED["query_sources"])
        except Exception:
            store.reject(operation_id, {"code": "QUERY_SOURCES_UNAVAILABLE",
                         "error": "Native query source capability could not be confirmed.", "writeApplied": False})
            raise
    defaults_capability = None
    if uses_project_creation_defaults(plan.payload):
        defaults_capability = "project_creation_defaults"
    elif isinstance(plan.preview, dict) and any(
        row.get("extractorSettingsInherited") is True for row in project_definition_rows(plan.preview)
    ):
        defaults_capability = "project_creation_defaults_inherited"
    if defaults_capability is not None:
        try:
            if epa is None:
                epa = require_capabilities(ctx.call, defaults_capability)
            elif not epa.supports(defaults_capability):
                raise ApplicationError(CAPABILITY_REQUIRED[defaults_capability])
        except Exception:
            store.reject(operation_id, {"code": "PROJECT_CREATION_DEFAULTS_UNAVAILABLE", "writeApplied": False})
            raise
    try:
        # A retry returns the saved result before any capability request.
        # Existing preview plans already contain the exact approved flags.
        wire_payload = (project_settings_payload(plan.payload, ctx.call, epa)
                        if direct_payload is not None else plan.payload)
        if str(wire_payload.get("expectedState", "")).startswith(PREFIX):
            wire_payload = resolve_state(wire_payload, ctx.call, ctx.state_scope)
    except ValueError as exc:
        store.reject(operation_id, {"code": "PROJECT_STATE_CONFLICT", "error": str(exc), "writeApplied": False})
        raise ApplicationError(str(exc)) from None
    except Exception:
        store.reject(operation_id, {"code": "STATE_VERIFICATION_UNAVAILABLE",
                     "error": "Could not read native state; no write performed", "writeApplied": False})
        raise
    try:
        result = ctx.execute_operation(action, wire_payload, operation_id)
    except LicenseRejected as exc:
        ctx.operations.reject(operation_id, exc.result)
        raise
    except GatewayError as exc:
        ctx.operations.mark_indeterminate(operation_id)
        raise GatewayError(
            f"{exc}. MCP operation {operation_id} is indeterminate. Reconcile its state before retrying.",
            status=exc.status, code=exc.code, error_id=exc.error_id,
        ) from None
    except Exception:
        ctx.operations.mark_indeterminate(operation_id)
        raise
    require_definite_outcome(ctx, action, plan.payload, operation_id, result)
    if action in {"export", "initialization"} and external_resources_blocked(result):
        result = {**result, "warning": EXTERNAL_RESOURCES_WARNING}
    if (action in {"create", "update"} and isinstance(result, dict)
            and is_uuid(result.get("projectRef"))):
        try:
            saved = ctx.read_saved_project(plan.payload["projectName"])
            if not isinstance(saved, dict) or saved.get("projectRef") != result["projectRef"]:
                verification = {"status": "unavailable", "reason": "SAVED_PROJECT_IDENTITY_UNCONFIRMED"}
            else:
                verification = confirm_saved(
                    wire_payload, saved, update_result=result if action == "update" else None,
                    creation_preview=plan.preview if direct_payload is None else result,
                )
                result = {**result, **saved}
        except (ApplicationError, OSError):
            verification = {"status": "unavailable", "reason": "READBACK_UNAVAILABLE",
                            "nextAction": "verify_project_summary"}
        except (ValueError, TypeError, KeyError):
            verification = {"status": "unavailable", "reason": "INVALID_SAVED_STATE",
                            "nextAction": "verify_project_summary"}
        result = {**result, "verification": verification}
    ctx.operations.complete(operation_id, result)
    return {"planId": plan.plan_id, "operationId": operation_id,
            "replayed": False, "result": project_response(ctx, result, plan.payload.get("projectName", ""))}


def require_definite_outcome(ctx: AppContext, action: str, payload: dict[str, Any],
                             operation_id: str, result: Any) -> None:
    """Ответ, который нельзя считать исходом, оставляет операцию неопределённой."""
    problem = execution_result_problem(action, payload, result)
    if problem is not None:
        ctx.operations.mark_indeterminate(operation_id, result)
        raise ApplicationError(problem)


def _must_confirm_direct_capabilities(ctx: AppContext, payload: dict[str, Any]) -> bool:
    return (not ctx.direct_capability.has() or "fieldChanges" in payload or uses_column_names(payload)
            or missing_project_setting_flags(payload))


def _confirm_direct_capabilities(ctx: AppContext, payload: dict[str, Any]) -> PublishedEpa:
    readiness = ctx.call("service/readiness", {})
    published = PublishedEpa.from_readiness(readiness)
    required = ["direct_sql_operations"]
    if "fieldChanges" in payload:
        required.append("field_mapping")
        if "rowIdentifier" in payload:
            required.append("field_selection")
        if uses_dotted_field_addition(payload):
            required.append("field_selection_paths")
    if uses_column_names(payload):
        required.append("column_names")
    missing = published.first_missing(*required)
    if missing is not None:
        raise ApplicationError(CAPABILITY_REQUIRED[missing])
    ctx.direct_capability.remember(readiness)
    return published
