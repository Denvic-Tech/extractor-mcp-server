"""Compact agent responses; full state stays within server-side scenarios."""
from typing import Any

from ..domain.decisions import plan_decision
from ..domain.epa.errors import public_error_details
from ..domain.identifiers import is_uuid
from ..domain.projects.summaries import state_from_verify, summarize_project
from .ports import AppContext
from .state_tokens import short_token


_ERROR_DIAGNOSTIC_KEYS = ("errorId", "errorDetails", "errorDetailsRedacted", "errorDetailsTruncated")


def _add_public_error_diagnostics(result: dict[str, Any], value: dict[str, Any]) -> None:
    for key in _ERROR_DIAGNOSTIC_KEYS:
        result.pop(key, None)
    if is_uuid(value.get("errorId")):
        result["errorId"] = value["errorId"]

    original = value.get("errorDetails")
    details = public_error_details(value)
    if details is not None:
        result.update(details)
        if not details["errorDetailsRedacted"]:
            return
    elif original is None:
        for key in ("errorDetailsRedacted", "errorDetailsTruncated"):
            if type(value.get(key)) is bool:
                result[key] = value[key]

    # EPA may append the same detail to the summary. Do not expose it there
    # when filtering or rejecting the structured diagnostic.
    message = result.get("error")
    if isinstance(original, str) and original and isinstance(message, str) and original in message:
        result["error"] = message.split(original, 1)[0].rstrip(": ") or "1C operation failed"


def _guard_failed_project_verification(result: dict[str, Any]) -> None:
    verification = result.get("verification")
    if (result.get("ok") is False and isinstance(verification, dict)
            and verification.get("nextAction") == "choose_initialization_or_export"):
        result["verification"] = {**verification, "nextAction": "inspect_project_receiver"}


def project_response(ctx: AppContext, value: Any, project_name: str, *, details: bool = False,
                      table_name: str = "", include_guid_fields: bool = True) -> Any:
    if not isinstance(value, dict):
        return value
    native = value.get("stateToken")
    full = "fields" in value or isinstance(value.get("rows"), list)
    result = (summarize_project(state_from_verify(value), project_name, table_name,
                                include_guid_fields=include_guid_fields)
              if full and not details else dict(value))
    for key in ("ok", "stateMatches", "conflict", "changes", "error", "code", "verification", "rowIdentifier",
                "currentTableName", "settingsPreserved", "tableExists"):
        if key in value:
            result[key] = value[key]
    _add_public_error_diagnostics(result, value)
    _guard_failed_project_verification(result)
    if isinstance(native, str) and native:
        result["stateToken"] = short_token(native, ctx.state_scope, project_name)
    else:
        result.pop("stateToken", None)
    return result

def operation_response(ctx: AppContext, value: Any) -> Any:
    """Apply the same projection to durable results and DCC envelopes."""
    if isinstance(value, list):
        return [operation_response(ctx, item) for item in value]
    if not isinstance(value, dict):
        return value
    if isinstance(value.get("projectName"), str) and (
            "fields" in value or "rows" in value or "stateToken" in value):
        return project_response(ctx, value, value["projectName"])
    result = {key: operation_response(ctx, item) for key, item in value.items()}
    if any(key in value for key in _ERROR_DIAGNOSTIC_KEYS):
        _add_public_error_diagnostics(result, value)
    _guard_failed_project_verification(result)
    return result

def preview_response(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    selection = value.get("connectionSelection")
    if isinstance(selection, dict) and selection.get("status") != "selected":
        return {**value, "decision": {"status": "choice_required", "blockers": ["CONNECTION_SELECTION_REQUIRED"],
                                      "nextAction": "choose_connection"}}
    summary = value.get("summary", {})
    evidence = {**summary, "approved": value.get("approved")} if isinstance(summary, dict) else summary
    return {**value, "decision": plan_decision(evidence)}
