"""Чтение и изменение настроек CSV в S3, предпросмотр без записи проекта."""
from typing import Any

from ..domain.projects.payloads import uses_iceberg_receiver
from ..domain.projects.s3_csv import MetadataFile, S3Change, S3Connection, S3Options, S3Preview, S3Set
from .capabilities import require_capabilities
from .errors import ApplicationError
from .ports import AppContext
from .state_tokens import PREFIX, resolve_state


def get_connection(ctx: AppContext, name: str) -> dict[str, Any]:
    payload = S3Connection(connectionName=name).model_dump()
    require_capabilities(ctx.call, "s3_csv_connection_read")
    response = ctx.call("connections/s3/get", payload)
    if not isinstance(response, dict) or response.get("connectionName") != name or response.get("dataFormat") != "CSV":
        raise ApplicationError("Invalid S3 CSV connection response")
    # Общие реквизиты подключения и ключи доступа не входят в публичный ответ.
    result = {key: response[key] for key in (
        "connectionName", "dataFormat", "metadataEnabled", "metadataFormat", "hierarchy"
    ) if key in response}
    csv = response.get("csv")
    if isinstance(csv, dict):
        result["csv"] = {key: csv[key] for key in (
            "encoding", "delimiter", "quote", "header", "nullValue", "lineEnding", "decimalSeparator"
        ) if key in csv}
    return result


def preview_connection(ctx: AppContext, change: S3Change) -> dict[str, Any]:
    payload = change.model_dump(exclude_none=True)
    require_capabilities(ctx.call, "s3_csv_connection_preview")
    preview = ctx.call("connections/s3/preview", payload)
    if not isinstance(preview, dict) or preview.get("connectionName") != change.connectionName:
        raise ApplicationError("Invalid S3 connection preview")
    summary = {key: preview[key] for key in (
        "connectionName", "approved", "affectedProjects", "warnings", "blockers"
    ) if key in preview}
    result = {"approved": False, "action": "s3_connection", "planId": None, "summary": summary}
    if preview.get("approved") is not True or preview.get("blockers"):
        return result
    try:
        echoed = S3Options.model_validate(preview.get("requested"))
        request = S3Set(**payload, expectedConnectionState=preview.get("expectedConnectionState"))
    except ValueError:
        raise ApplicationError("Invalid S3 connection state or settings; no plan was created") from None
    if echoed.model_dump(exclude_none=True) != payload["settings"]:
        raise ApplicationError("S3 connection preview did not confirm the requested settings")
    summary["requested"] = payload["settings"]
    plan = ctx.operations.create_plan("s3_connection", request.model_dump(exclude_none=True), summary,
                                      ctx.plan_ttl_seconds)
    return {**result, "approved": True, "planId": plan.plan_id, "expiresAt": plan.expires_at}


def preview_csv(ctx: AppContext, request: S3Preview) -> dict[str, Any]:
    payload = request.model_dump(exclude_none=True)
    if uses_iceberg_receiver(payload["project"]):
        raise ApplicationError("S3 CSV preview does not accept Iceberg receiver settings")
    capabilities = ["s3_csv_preview"]
    if request.includeMetadata:
        capabilities.append("s3_csv_metadata")
    require_capabilities(ctx.call, *capabilities)
    if payload["project"].get("expectedState", "").startswith(PREFIX):
        try:
            payload["project"] = resolve_state(payload["project"], ctx.call, ctx.state_scope)
        except ValueError as exc:
            raise ApplicationError(str(exc)) from None
    result = ctx.call("projects/s3/preview", payload)
    if (not isinstance(result, dict) or result.get("projectName") != request.project.projectName
            or type(result.get("valid")) is not bool):
        raise ApplicationError("Invalid S3 CSV project preview")
    response = {key: result[key] for key in ("projectName", "valid", "datasets", "errors", "warnings") if key in result}
    if request.includeMetadata and result["valid"]:
        try:
            response["metadata"] = MetadataFile.model_validate(result.get("metadata")).model_dump()
        except ValueError:
            raise ApplicationError("Invalid S3 metadata file or SHA-256 mismatch") from None
    return response
