"""Предпросмотр создания и изменения проекта.

Предпросмотр ничего не меняет в 1С. Одобренный результат сохраняется как план:
точная полезная нагрузка, которую позже выполнит запись по ``planId``.
У каждого вида изменения свои правила сверки ответа 1С, поэтому сценарий
разделён на три ветви: сопоставление полей, настройки строки и изменения,
которым нужен приёмник.
"""
from typing import Any
from uuid import uuid4

from ..domain.epa.capabilities import PublishedEpa
from ..domain.identifiers import is_uuid, valid_receiver_name
from ..domain.projects.changes import (
    ProjectFieldMappingChange, ProjectPreview, ProjectReceiverRepair, ProjectRowChange, ProjectRowSettingsChange,
    ProjectUpdate, ProjectReceiverChange, ProjectPartitionChange, ProjectKafkaChange,
)
from ..domain.projects.definition import KAFKA_KEYS, GroupProjectDefinition, ProjectDefinition, RowSettings
from ..domain.projects.naming import name_from_metadata
from ..domain.projects.payloads import (
    matches_field_mapping_row, project_definition_rows, uses_column_names, uses_dotted_field_addition,
    uses_iceberg_receiver, uses_kafka_schema, uses_project_creation_defaults, uses_query_source,
    uses_s3_partitions,
)
from ..domain.projects.summaries import preview_summary
from .capabilities import project_settings_payload, require_capabilities, require_kafka_schemas
from .connections import resolve_project_connection
from .errors import ApplicationError, GatewayError
from .extractor_settings import NAMING_MODE_KEY, read_settings
from .ports import AppContext
from .state_tokens import PREFIX, resolve_state, short_token


def preview_project_definition(ctx: AppContext, definition: ProjectPreview,
                               metadata_snapshot_id: str | None = None) -> Any:
    """Resolve receiver and store the exact approved native preview input once."""
    raw_payload = definition.model_dump(exclude_none=True)
    if uses_kafka_schema(raw_payload):
        require_kafka_schemas(ctx.call)
        if isinstance(definition, ProjectKafkaChange):
            return _preview_kafka_change(ctx, raw_payload)
    if uses_iceberg_receiver(raw_payload):
        require_capabilities(ctx.call, "iceberg_projects")
    if isinstance(definition, ProjectReceiverChange):
        return _preview_receiver_change(ctx, raw_payload)
    if isinstance(definition, ProjectFieldMappingChange):
        return _preview_field_mapping(ctx, definition, raw_payload)
    required = []
    epa = None
    native_name = False
    if isinstance(definition, ProjectDefinition) and definition.tableName is None:
        if ctx.transport != "dcc":
            epa = require_capabilities(ctx.call, "extractor_settings")
        naming_settings = read_settings(ctx, epa=epa)["settings"]
        naming_mode = naming_settings.get(NAMING_MODE_KEY)
        if naming_mode == "Имя":
            try:
                raw_payload["tableName"] = name_from_metadata(definition.object, naming_settings)
            except ValueError as exc:
                raise ApplicationError(str(exc)) from exc
        elif naming_mode == "SQL":
            native_name = True
        else:
            raise ApplicationError("Extractor object naming mode is missing or unknown; specify tableName")
    explicit_inheritance = uses_project_creation_defaults(raw_payload)
    if (explicit_inheritance or native_name) and ctx.transport == "dcc":
        definitions = project_definition_rows(raw_payload)
        if any(row.get("inheritExtractorSettings") is False or row.get("includeExcludedFields") for row in definitions):
            raise ApplicationError("DCC uses the Extractor defaults and does not accept field exclusion overrides")
        required.append("project_creation_defaults_inherited")
        for row in definitions:
            row.pop("inheritExtractorSettings", None)
    elif explicit_inheritance:
        required.append("project_creation_defaults")
    elif native_name:
        required.append("project_creation_defaults_inherited")
    rows = raw_payload.get("rows", [raw_payload.get("definition", raw_payload)])
    uses_row_settings = isinstance(definition, ProjectRowSettingsChange) or any(
        "rowSettings" in row for row in rows
    )
    if uses_s3_partitions(raw_payload):
        required.append("s3_csv_partitions_preview")
    if uses_query_source(raw_payload):
        required.append("query_sources")
    if uses_column_names(raw_payload):
        required.append("column_names")
    if uses_row_settings:
        required.append("row_settings")
    if required:
        epa = require_capabilities(ctx.call, *required, epa=epa)
    if isinstance(definition, ProjectPartitionChange):
        preview = ctx.call("projects/preview", _resolve(ctx, raw_payload))
        if not isinstance(preview, dict) or preview.get("projectName") != definition.projectName:
            raise ApplicationError("Invalid S3 partition preview")
        result = {"approved": False, "action": "update", "summary": preview, "planId": None}
        if (preview.get("stateMatches") is not True or preview.get("conflict") is not False
                or preview.get("approved") is not True or preview.get("blockers")):
            return result
        if (preview.get("currentTableName") != definition.currentTableName
                or not is_uuid(preview.get("projectRef"))
                or preview.get("s3Partitions") != raw_payload["s3Partitions"]):
            raise ApplicationError("S3 partition preview does not match the requested row or levels")
        plan = ctx.operations.create_plan("update", raw_payload, preview, ctx.plan_ttl_seconds)
        return {**result, "approved": True, "planId": plan.plan_id, "expiresAt": plan.expires_at}
    if isinstance(definition, ProjectRowSettingsChange):
        return _preview_row_settings(ctx, definition, raw_payload)
    return _preview_with_receiver(ctx, definition, raw_payload, rows, uses_row_settings, metadata_snapshot_id, epa)


def _preview_kafka_change(ctx: AppContext, payload: dict[str, Any]) -> dict[str, Any]:
    preview = ctx.call("projects/preview", _resolve(ctx, payload))
    if not isinstance(preview, dict):
        raise ApplicationError("Invalid Kafka preview")
    summary = preview_summary(preview)
    if (preview.get("stateMatches") is not True or preview.get("conflict") is not False
            or preview.get("approved") is not True or preview.get("blockers")):
        summary["approved"] = False
        return {"approved": False, "action": "update", "summary": summary, "planId": None}
    changes = preview.get("changes")
    if (preview.get("projectName") != payload["projectName"]
            or str(preview.get("rowIdentifier")) != str(payload["rowIdentifier"])
            or not isinstance(changes, dict)
            or any(changes.get(key) != payload[key] for key in KAFKA_KEYS.intersection(payload))):
        raise ApplicationError("Kafka row identity or settings did not match; no plan was created")
    plan = ctx.operations.create_plan("update", payload, preview, ctx.plan_ttl_seconds)
    return {"approved": True, "action": "update", "summary": summary,
            "planId": plan.plan_id, "expiresAt": plan.expires_at}


def _preview_receiver_change(ctx: AppContext, payload: dict[str, Any]) -> dict[str, Any]:
    require_capabilities(ctx.call, "receiver_change")
    preview = ctx.call("projects/preview", _resolve(ctx, payload))
    requested = payload["receiverChange"]
    if (not isinstance(preview, dict)
            or preview.get("projectName") != payload["projectName"]
            or preview.get("currentTableName") != payload["currentTableName"]
            or preview.get("table") != requested["tableName"]
            or not is_uuid(preview.get("projectRef"))
            or type(preview.get("tableExists")) is not bool):
        raise ApplicationError("Invalid receiver change preview; no plan was created")
    exists = preview["tableExists"]
    approved = (preview.get("approved") is True and preview.get("stateMatches") is True
                and preview.get("conflict") is False
                and (not exists or requested["recreateExisting"] is True)
                and ("expectedTableExists" not in requested or requested["expectedTableExists"] is exists))
    result = {"approved": approved, "action": "update", "summary": preview, "planId": None}
    if not approved:
        return result
    payload["receiverChange"]["expectedTableExists"] = exists
    plan = ctx.operations.create_plan("update", payload, preview, ctx.plan_ttl_seconds)
    return {**result, "planId": plan.plan_id, "expiresAt": plan.expires_at}


def _preview_field_mapping(ctx: AppContext, definition: ProjectFieldMappingChange,
                           raw_payload: dict[str, Any]) -> dict[str, Any]:
    # A saved-field patch is already bound to its receiver. Never rebuild
    # the helper definition or add connection overrides to this contract.
    required = ["field_mapping"]
    if "rowIdentifier" in raw_payload:
        required.append("field_selection")
    if uses_dotted_field_addition(raw_payload):
        required.append("field_selection_paths")
    require_capabilities(ctx.call, *required)
    preview = ctx.call("projects/preview", _resolve(ctx, raw_payload))
    if (not isinstance(preview, dict)
            or preview.get("projectName") != definition.projectName
            or not matches_field_mapping_row(raw_payload, preview)
            or preview.get("requested") != raw_payload["fieldChanges"]):
        raise ApplicationError("Invalid native field mapping preview; no plan was created")
    summary = preview_summary(preview)
    summary["approved"] = (preview.get("stateMatches") is True and preview.get("conflict") is False
                           and preview.get("approved") is not False)
    if not summary["approved"]:
        return {"approved": False, "action": "update", "summary": summary, "planId": None}
    plan = ctx.operations.create_plan("update", raw_payload, preview, ctx.plan_ttl_seconds)
    return {"approved": True, "action": "update", "summary": summary,
            "planId": plan.plan_id, "expiresAt": plan.expires_at}


def _preview_row_settings(ctx: AppContext, definition: ProjectRowSettingsChange,
                          raw_payload: dict[str, Any]) -> dict[str, Any]:
    # This patch only changes saved row attributes. Do not discover or touch
    # a receiver, rebuild mappings, or inject connection overrides.
    preview = ctx.call("projects/preview", _resolve(ctx, raw_payload))
    if not isinstance(preview, dict):
        raise ApplicationError("Invalid native row settings preview; no plan was created")
    summary = preview_summary(preview)
    if (preview.get("stateMatches") is not True or preview.get("conflict") is not False
            or preview.get("approved") is False):
        summary["approved"] = False
        return {"approved": False, "action": "update", "summary": summary,
                "planId": None, "expiresAt": None}
    changes = preview.get("changes")
    change = changes.get("rowSettings", {}) if isinstance(changes, dict) else {}
    requested = raw_payload["rowSettings"]
    identity_valid = (
        preview.get("projectName") == definition.projectName
        and preview.get("currentTableName") == definition.currentTableName
        and is_uuid(preview.get("projectRef"))
        and isinstance(preview.get("rowIdentifier"), str) and bool(preview["rowIdentifier"].strip())
        and isinstance(preview.get("connectionName"), str)
    )
    try:
        echoed = RowSettings.model_validate(change["requested"]).model_dump()
        before = RowSettings.model_validate(change["before"]).model_dump()
        after = RowSettings.model_validate(change["after"]).model_dump()
        saved = RowSettings.model_validate(preview["rowSettings"]["saved"]).model_dump()
        settings_valid = (
            set(before) == set(RowSettings.model_fields)
            and set(after) == set(RowSettings.model_fields)
            and echoed == requested and saved == after
            and all(after[key] == value and type(after[key]) is type(value)
                    for key, value in requested.items())
            and all(after[key] == value for key, value in before.items() if key not in requested)
        )
    except (KeyError, TypeError, ValueError):
        settings_valid = False
    if not identity_valid or not settings_valid:
        raise ApplicationError("Invalid native row settings identity or changes; no plan was created")
    plan = ctx.operations.create_plan("update", raw_payload, preview, ctx.plan_ttl_seconds)
    return {"approved": True, "action": "update", "summary": summary,
            "connectionSelection": {"status": "selected", "connectionName": preview["connectionName"],
                                    "choices": [], "source": "saved_project"},
            "planId": plan.plan_id, "expiresAt": plan.expires_at}


def _preview_with_receiver(ctx: AppContext, definition: ProjectPreview, raw_payload: dict[str, Any],
                           rows: list[dict[str, Any]], uses_row_settings: bool,
                           metadata_snapshot_id: str | None, epa: PublishedEpa | None) -> dict[str, Any]:
    repair = isinstance(definition, ProjectReceiverRepair)
    if repair:
        require_capabilities(ctx.call, "mysql_receiver_repair")
    metadata_evidence = (ctx.read_snapshot("snapshot", metadata_snapshot_id)
                         if metadata_snapshot_id is not None else None)
    try:
        payload, selection = resolve_project_connection(raw_payload, ctx.call)
    except ValueError as exc:
        raise ApplicationError(str(exc)) from None
    if selection["status"] != "selected":
        return {"approved": False, "planId": None, "expiresAt": None,
                "connectionSelection": selection}
    if repair and not any(choice["name"] == selection["connectionName"]
                          and choice.get("type", "").casefold() == "mysql"
                          for choice in selection["choices"]):
        raise ApplicationError("Receiver repair requires the saved MySQL connection")
    # Keep the exact legacy or inherited settings agreed in this preview
    # when the client later applies the plan.
    payload = project_settings_payload(payload, ctx.call, epa)
    automatic_name = isinstance(definition, ProjectDefinition) and definition.tableName is None
    computed_name = raw_payload.get("tableName") if automatic_name else None
    native_name = automatic_name and computed_name is None
    storage_name = None
    if native_name and ctx.transport == "dcc":
        # Для DCC имя обязательно даже в запросе предпросмотра. Имя первого
        # запроса служит только для чтения подсказки и в план не попадает.
        probe = {**payload, "tableName": f"mcp_{uuid4().hex[:20]}"}
        suggested = ctx.call("projects/preview", _resolve(ctx, probe))
        storage_name = suggested.get("nativeStorageName") if isinstance(suggested, dict) else None
        if (not isinstance(storage_name, str) or len(storage_name) > 100
                or not valid_receiver_name(storage_name)):
            raise ApplicationError("Native API did not return a valid storage table name; no plan was created")
        payload["tableName"] = storage_name
    resolved_payload = _resolve(ctx, payload)
    try:
        preview = ctx.call("projects/preview", resolved_payload)
    except GatewayError as exc:
        if computed_name is None or exc.status != 422:
            raise
        raise GatewayError(f"Calculated tableName {computed_name!r} was refused; {exc}",
                           status=exc.status, code=exc.code, error_id=exc.error_id) from None
    if computed_name is not None and (not isinstance(preview, dict) or preview.get("table") != computed_name):
        raise ApplicationError("Native preview did not confirm the calculated tableName; no plan was created")
    if native_name:
        table = preview.get("table") if isinstance(preview, dict) else None
        if storage_name is not None and table != storage_name:
            raise ApplicationError("Native preview returned a different storage table name; no plan was created")
        if not isinstance(table, str) or len(table) > 100 or not valid_receiver_name(table):
            raise ApplicationError("Native API did not return a valid storage table name; no plan was created")
        payload["tableName"] = table
        rows[0]["tableName"] = table
    if repair and (not isinstance(preview, dict)
                   or preview.get("receiverRepair") != definition.receiverRepair
                   or preview.get("textColumns") != definition.textColumns
                   or preview.get("table") != definition.currentTableName):
        raise ApplicationError("Invalid receiver repair preview; no plan was created")
    for row in rows:
        requested = KAFKA_KEYS.intersection(row)
        if not requested:
            continue
        candidates = preview.get("rows", [preview]) if isinstance(preview, dict) else []
        if not isinstance(candidates, list) or preview.get("blockers"):
            raise ApplicationError("Invalid or blocked Kafka preview; no plan was created")
        matches = [item for item in candidates if isinstance(item, dict)
                   and (item.get("table") or item.get("tableName")) == row.get("tableName")]
        if len(matches) != 1 or any(matches[0].get(key) != row[key] for key in requested):
            raise ApplicationError("Kafka preview did not confirm the requested settings; no plan was created")
    if uses_row_settings:
        _require_row_settings_readback(preview, rows)
    if metadata_evidence is not None:
        # Provenance belongs to the approved plan, never to the 1C business payload.
        preview = {**preview, "metadataEvidence": metadata_evidence}
    summary = preview_summary(
        preview, allow_existing_table=isinstance(definition, (ProjectRowChange, ProjectReceiverRepair)),
        repair_missing_table=repair,
    )
    if uses_s3_partitions(payload):
        if (not isinstance(preview, dict) or preview.get("approved") is not True or preview.get("blockers")
                or preview.get("projectName") != definition.projectName
                or ("expectedState" in payload and preview.get("stateMatches") is not True)):
            summary["approved"] = False
        if summary["approved"]:
            for row in rows:
                if "s3Partitions" in row:
                    matches = [item.get("s3Partitions") for item in summary["rows"]
                               if item["table"] == row["tableName"]]
                    if matches != [row["s3Partitions"]]:
                        raise ApplicationError("S3 partition preview did not confirm the requested levels")
    action = "create" if isinstance(definition, (ProjectDefinition, GroupProjectDefinition)) else "update"
    summary["connectionName"] = selection["connectionName"]
    result = {"approved": summary["approved"], "action": action, "summary": summary,
              "connectionSelection": selection}
    if metadata_evidence is not None:
        result["metadataEvidence"] = metadata_evidence
    if summary["approved"]:
        plan = ctx.operations.create_plan(action, payload, preview, ctx.plan_ttl_seconds)
        result.update({"planId": plan.plan_id, "expiresAt": plan.expires_at})
    else:
        result.update({"planId": None, "expiresAt": None})
    return result


def _require_row_settings_readback(preview: Any, rows: list[dict[str, Any]]) -> None:
    """1С должна вернуть ровно те настройки строки, которые запросил пользователь."""
    preview_rows = preview.get("rows", [preview]) if isinstance(preview, dict) else []
    if not isinstance(preview_rows, list):
        raise ApplicationError("Invalid native row settings readback; no plan was created")
    for requested_row in rows:
        requested_settings = requested_row.get("rowSettings")
        if requested_settings is None:
            continue
        matching = [row for row in preview_rows if isinstance(row, dict)
                    and (row.get("table") or row.get("tableName")) == requested_row["tableName"]]
        try:
            if len(matching) != 1:
                raise ValueError("Missing unique row settings preview")
            native_row = matching[0]
            saved = RowSettings.model_validate(native_row["rowSettings"]["saved"]).model_dump()
            if (set(saved) != set(RowSettings.model_fields)
                    or any(saved[key] != value or type(saved[key]) is not type(value)
                           for key, value in requested_settings.items())):
                raise ValueError("Native row settings did not match the request")
            batch = native_row["sourceSettings"]["maxItemsPerBatch"]
            if ((batch is not None and type(batch) is not int)
                    or (0 if batch is None else batch) != saved["queueBatchSize"]):
                raise ValueError("Native queue batch alias is inconsistent")
        except (KeyError, TypeError, ValueError):
            raise ApplicationError("Invalid native row settings readback; no plan was created") from None


def preview_project_properties(ctx: AppContext, update: ProjectUpdate) -> dict[str, Any]:
    """Привязать изменение свойств проекта к проверенному состоянию."""
    verified = ctx.call("projects/verify", {"projectName": update.projectName})
    native = verified.get("stateToken") if isinstance(verified, dict) else None
    state_matches = isinstance(native, str) and (native == update.expectedState or (
        update.expectedState.startswith(PREFIX) and short_token(native, ctx.state_scope, update.projectName) == update.expectedState))
    preview = {
        "projectName": update.projectName,
        "stateMatches": state_matches,
        "changes": {key: value for key, value in update.model_dump().items()
                    if key not in {"projectName", "expectedState"}},
    }
    if not state_matches:
        return {"approved": False, "action": "update", "planId": None,
                "expiresAt": None, "summary": preview}
    plan = ctx.operations.create_plan("update", update.model_dump(), preview, ctx.plan_ttl_seconds)
    return {"approved": True, "action": "update", "planId": plan.plan_id,
            "expiresAt": plan.expires_at, "summary": preview}


def _resolve(ctx: AppContext, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return resolve_state(payload, ctx.call, ctx.state_scope) if str(payload.get("expectedState", "")).startswith(PREFIX) else payload
    except ValueError as exc:
        raise ApplicationError(str(exc)) from None
