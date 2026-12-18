"""Ошибки EPA: подтверждённые отказы до записи и безопасная публичная диагностика."""
import json
import re
from typing import Any

from ..identifiers import is_uuid
from .routes import ACTION_ROUTES, GUARDED_WRITE_ROUTES, LICENSED_WRITE_ROUTES


LICENSE_ERRORS = {
    "LICENSE_REQUIRED": (403, "Требуется лицензия Экстрактора 1С."),
    "LICENSE_INVALID": (403, "Лицензия Экстрактора 1С не прошла штатную проверку."),
    "SUPPORT_REQUIRED": (403, "Для записи проекта требуется действующий срок поддержки dateDue."),
    "SUPPORT_EXPIRED": (403, "Срок поддержки лицензии истек. Продлите поддержку для записи проекта."),
    "LICENSE_CHECK_UNAVAILABLE": (503, "Не удалось подтвердить право записи через штатные методы лицензирования."),
}

PREWRITE_ERRORS = {
    **LICENSE_ERRORS,
    "S3_CONNECTION_STATE_CHANGED": (409, "S3 settings changed; preview the connection again."),
    "PROJECT_ALREADY_EXISTS": (409, "A project with this name already exists. Open it or choose another name."),
    "PROJECT_CREATE_BUSY": (409, "Project creation lock could not be acquired; no project or receiver changes were made. Inspect error details before retry."),
    "DIRECT_SQL_RECEIVER_REQUIRED": (422, "Direct operations require a native SQL receiver; use preview for message receivers."),
    "DIRECT_SQL_STATE_CHANGED": (412, "Native project or SQL receiver changed before the operation; verify current state."),
}


PUBLIC_API_ERRORS = {
    "INVALID_JSON": "1C could not parse the request JSON.",
    "INVALID_REQUEST_SCHEMA": "1C rejected the structure or values of the request.",
    "UNKNOWN_OPERATION": "This operation is unavailable through the selected 1C API.",
    "HTTP_METHOD_UNSUPPORTED": "The 1C API accepts POST requests.",
    "JSON_CONTENT_TYPE_REQUIRED": "The 1C API requires application/json.",
    "REQUEST_TOO_LARGE": "The 1C API request exceeds the allowed size.",
    "DCC_V2_REQUIRED": "This operation requires a DCC v2 connector.",
    "SCHEDULE_STATE_CHANGED": "The saved schedule changed after preview.",
    "EXPORT_TASK_NOT_FOUND": "The specified export task was not found for the selected project.",
    "EXPORT_TASK_STATE_CHANGED": "The export task changed after preview.",
    "EXPORT_CANCEL_FORBIDDEN": "The current user lacks access to stop the export.",
    "EXPORT_CANCEL_BLOCKED": "The export stopped being eligible for cancellation.",
    "QUERY_NATIVE_SINGLE_AXIS_REQUIRED": "The query source requires exactly one native segmentation axis.",
    "QUERY_NATIVE_SUBSTRING_OWNER_UNSUPPORTED": "The selected query segmentation uses an unsupported owner path.",
    "QUERY_SELECTED_ENTITY_REQUIRED": "The query needs a selected 1C metadata entity for this segmentation.",
    "QUERY_SELECTED_ENTITY_NOT_FOUND": "The selected metadata entity was not found in the query source.",
    "QUERY_SELECTED_ENTITY_AMBIGUOUS": "The selected metadata entity matches more than one source.",
    "SOURCE_CHANGE_NOT_SUPPORTED": "This operation cannot change the saved source of the project row.",
    "SELECTED_FIELD_EXCLUDED_BY_SETTINGS": "An explicitly selected field matches a name exclusion.",
    "SELECTED_FIELD_TYPE_EXCLUDED_BY_SETTINGS": "An explicitly selected field has no allowed types.",
    "SEGMENT_FIELD_EXCLUDED_BY_SETTINGS": "The extractor settings exclude a required segmentation field.",
    "EXCLUDED_FIELD_OVERRIDE_INVALID": "A name-exclusion override must match an explicitly selected source field.",
    "NATIVE_STORAGE_TABLE_NAME_UNAVAILABLE": "The native storage table name is unavailable for this source.",
    "NATIVE_STORAGE_TABLE_PREVIEW_REQUIRED": "Obtain a preview with the native storage name before creating the project.",
    "OPERATION_FAILED": "1C operation failed; verify project and receiver state before retry",
    **{code: "Field mapping change failed; verify saved mapping and receiver schema before retry"
       for code in (
           "FIELD_MAPPING_STATE_CONFLICT", "FIELD_MAPPING_RECEIVER_UNSUPPORTED",
           "FIELD_MAPPING_TABLE_ABSENT", "FIELD_MAPPING_SOURCE_UNKNOWN_OR_AMBIGUOUS",
           "FIELD_MAPPING_SEGMENT_REQUIRED", "FIELD_MAPPING_TARGET_TOO_LONG",
           "FIELD_MAPPING_TARGET_EXISTS", "FIELD_MAPPING_COLUMN_ABSENT",
           "FIELD_MAPPING_COLUMN_TYPE_CONFLICT", "FIELD_MAPPING_TARGET_DUPLICATE",
           "FIELD_MAPPING_DDL_INDETERMINATE",
       )},
    "RECEIVER_PROJECT_NOT_FOUND": "Receiver inspection project not found",
    "RECEIVER_ROW_NOT_FOUND": "Receiver inspection project row not found",
    "RECEIVER_ROW_SELECTION_REQUIRED": "Select a saved project row for receiver inspection",
    "RECEIVER_ACCESS_DENIED": "Receiver inspection access denied",
    "RECEIVER_ADDRESS_UNSUPPORTED": "Saved receiver address is unsupported",
    "RECEIVER_NON_SQL_UNSUPPORTED": "Receiver inspection requires a supported SQL receiver",
    "RECEIVER_REQUEST_INVALID": "Invalid receiver inspection request",
    "RECEIVER_SAMPLE_FIELD_UNKNOWN": "Sample field was not found in the saved mapping",
    "RECEIVER_SAMPLE_FIELD_AMBIGUOUS": "Sample field is ambiguous in the saved mapping",
    "RECEIVER_SAMPLE_TYPE_UNSUPPORTED": "Mapped sample field type is unsupported",
    "RECEIVER_RESPONSE_TOO_LARGE": "Receiver inspection response exceeds the bounded limit",
    "RECEIVER_TABLE_ABSENT": "Saved receiver table does not exist",
    "RECEIVER_QUERY_FAILED": "Receiver observation failed; inspect the diagnostic identifier",
    "RECEIVER_INSPECTION_FAILED": "Receiver inspection failed; inspect the diagnostic identifier",
    "SQL_ROW_EXECUTION_UNRESOLVED": "Project execution is active or unknown; resolve the original task before changing columns",
    "SQL_ROW_DDL_INDETERMINATE": "SQL columns may have changed; reconcile the schema and project before retry",
    "SQL_ROW_COLUMN_CONFLICT": "Receiver columns conflict with the requested project mapping",
    "SQL_ROW_SCHEMA_UNAVAILABLE": "Receiver schema could not be verified; no column change was approved",
    "MYSQL_RECEIVER_TEXT_COLUMN_UNSUPPORTED": "Selected receiver column does not support the requested TEXT mapping",
    "MYSQL_RECEIVER_TABLE_EXISTS": "Receiver table already exists; missing-table repair refused",
    "MYSQL_RECEIVER_CREATE_FAILED": "Receiver table creation failed; inspect the diagnostic identifier and receiver schema before retry",
    "MYSQL_RECEIVER_REPAIR_UNSUPPORTED": "Saved MySQL receiver repair is unsupported",
    "PERIOD_FIELD_UNAVAILABLE": "Period field is unavailable; choose source periodicity or another segment field",
    "PROJECT_NOT_FOUND": "Project not found",
    "PROJECT_NAME_AMBIGUOUS": "Multiple projects in 1C have this name. "
                              "Give them unique names and retry with the intended project name.",
    "CONNECTION_NOT_FOUND": "The selected 1C connection is missing or unavailable. "
                            "Restore access or select an available connection.",
    "SCHEDULE_UNSUPPORTED_PLATFORM": "Project scheduling API requires 1C 8.3.7 or later. "
                                     "Configure the schedule in 1C.",
    "PROJECT_CHANGED": "Project changed; preview again",
    "SCHEMA_CHANGE_UNSUPPORTED": "Column changes for this receiver must be configured in 1C",
    "MULTI_ROW_UPDATE_UNSUPPORTED": "This operation does not support multiple project rows",
    "GUID_COLUMN_REQUIRED": "The selected source field must be a GUID column",
    "FIELD_NOT_FOUND": "The requested field was not found",
}


HTTP_FAILURE_ADVICE = {
    400: "Correct the request fields indicated by errorDetails and the tool schema.",
    401: "Check access to the selected base and refresh its authentication before retrying.",
    403: "Check the rights or license of the account used for the selected base.",
    404: "Use list_bases and the relevant project or metadata listing to confirm the target.",
    405: "Use the published JSON POST route for this operation.",
    408: "Check health for the selected base. For a write, verify the original operation before retrying.",
    409: "Review errorDetails and read the current state in MCP before retrying.",
    412: "Read the current state and recreate the preview or plan before retrying.",
    413: "Reduce the number of rows or fields in the request and retry with a smaller request.",
    415: "Send JSON with Content-Type application/json.",
    422: "Review errorDetails and check the operation parameters against the tool schema.",
    429: "Wait for the rate limit to clear and verify the original write operation before retrying.",
    501: "Check the selected base's platform and published API capabilities.",
}

CODE_ADVICE = {
    "PROJECT_ALREADY_EXISTS": "Use verify_project_summary or choose a different project name.",
    "PROJECT_NAME_AMBIGUOUS": "Use list_projects and select a unique project name.",
    "CONNECTION_NOT_FOUND": "Use list_connections to find an available connection.",
    "PROJECT_NOT_FOUND": "Use list_projects on the same base and verify the project name and id.",
    "PROJECT_CHANGED": "Use verify_project_summary and run a fresh preview before retrying.",
    "SELECTED_FIELD_EXCLUDED_BY_SETTINGS": "Remove the field, or obtain explicit user approval for that path before passing includeExcludedFields to preview_project.",
    "NATIVE_STORAGE_TABLE_NAME_UNAVAILABLE": "Verify the Extractor naming mode and source, or specify a confirmed physical tableName.",
    "NATIVE_STORAGE_TABLE_PREVIEW_REQUIRED": "Call preview_project and use its plan_id.",
    "SCHEDULE_STATE_CHANGED": "Use get_project_schedule and run preview_project_schedule again.",
    "EXPORT_TASK_NOT_FOUND": "Use get_project_export_status on the same project and confirm the task id.",
    "EXPORT_TASK_STATE_CHANGED": "Use get_project_export_status before preparing a fresh cancellation preview.",
    "EXPORT_CANCEL_BLOCKED": "Use preview_project_export_cancellation to read the blockers before retrying.",
    "EXPORT_CANCEL_FORBIDDEN": "Use an account with rights to stop this export, or contact the administrator.",
    "DCC_V2_REQUIRED": "Use list_bases and verify that the selected connector supports DCC v2.",
    "SCHEDULE_UNSUPPORTED_PLATFORM": "Use a base on 1C 8.3.7 or later, or configure the schedule in 1C.",
}

PROJECT_ROUTE_ADVICE = {
    "projects/preview": "Check the source with describe_object_fields and the destination with list_connections.",
    "projects/create": "Use verify_project_summary and inspect the receiver before retrying the write.",
    "projects/update": "Use verify_project_summary and the appropriate preview before retrying the write.",
    "projects/schedule/set": "Use get_project_schedule and preview_project_schedule before retrying.",
    "projects/export/start": "Use get_project_export_status to check the original launch before retrying.",
    "projects/initialization/start": "Use get_project_export_status to check the original initialization before retrying.",
    "projects/export/cancel": "Use get_project_export_status and preview_project_export_cancellation before retrying.",
    "projects/receiver/inspect": "Verify the saved project and row with verify_project_summary.",
}


def failure_advice(route: str | None, status: int, code: str | None = None) -> str | None:
    """Suggest a read or input correction without claiming an upstream write was rejected."""
    if code in LICENSE_ERRORS:
        return None
    if code in CODE_ADVICE:
        return CODE_ADVICE[code]
    if status in {409, 412, 422} and route in PROJECT_ROUTE_ADVICE:
        return PROJECT_ROUTE_ADVICE[route]
    if status in HTTP_FAILURE_ADVICE:
        return HTTP_FAILURE_ADVICE[status]
    if 500 <= status < 600 and route in ACTION_ROUTES.values():
        return ("Check health and the original operation with get_operation_status before retrying. "
                "Read the project, schedule or task state for the affected operation.")
    if 400 <= status < 600:
        return "Check health for the selected base and use errorDetails and errorId to diagnose the failure."
    return None


class ProjectsApiError(RuntimeError):
    def __init__(self, status, message, *, code=None, write_applied=None, error_id=None,
                 error_details: dict[str, str | bool] | None = None,
                 diagnostic_id: str | None = None, operation_state: str | None = None,
                 next_action: str | None = None):
        self.status = status
        self.code = code
        self.write_applied = write_applied
        self.error_id = error_id
        self.error_details = error_details
        self.diagnostic_id = diagnostic_id
        self.operation_state = operation_state
        self.next_action = next_action
        super().__init__(message)

    @property
    def rejected_before_write(self):
        return (self.code in PREWRITE_ERRORS and self.write_applied is False
                and self.status == PREWRITE_ERRORS[self.code][0])

    def diagnostic_fields(self, route: str | None = None) -> dict[str, str]:
        values = {
            "code": self.code,
            "errorId": self.error_id,
            "diagnosticId": self.diagnostic_id,
            "operationState": self.operation_state,
            "nextAction": self.next_action or failure_advice(route, self.status, self.code),
        }
        return {key: value for key, value in values.items() if value}

    def describe(self, route: str | None = None) -> str:
        parts = [str(self)]
        parts.extend(f"{key}={value}" for key, value in self.diagnostic_fields(route).items())
        if self.error_details:
            parts.append(json.dumps(self.error_details, ensure_ascii=False))
        return "; ".join(parts)

    def rejection(self):
        message = str(self)
        if self.error_details and not self.error_details["errorDetailsRedacted"]:
            description = self.error_details["errorDetails"]
            if description:
                message = f"{message}: {description}"
        return {"httpStatus": self.status, "code": self.code,
                "error": message, "writeApplied": False,
                **({"errorId": self.error_id} if self.error_id else {}),
                **({"diagnosticId": self.diagnostic_id} if self.diagnostic_id else {}),
                **({"nextAction": self.next_action} if self.next_action else {}),
                **(self.error_details or {})}


_HIDDEN_FRAGMENT = "[REDACTED]"
_SENSITIVE_FIELD = re.compile(
    r"(?i)\b(?:password|passphrase|passwd|пароль|pwd|(?:(?:access|refresh|auth)[_ -]?)?token|токен|api[_ -]?key|"
    r"(?:client[_ -]?)?secret|секрет|authorization|cookie|connection[_ ]string|строка (?:подключения|соединения)|"
    r"dsn|server|host|database|user(?:name| id)?|uid|srvr|ref|usr|логин|"
    r"фио|full[_ -]?name|email|e-mail|почта|телефон|phone|паспорт|снилс|"
    r"query parameters|параметры запроса|payload|request body|тело запроса)\b[\"']?[ \t]*[:=]"
    r"|\b(?:bearer|basic)[ \t]+(?=[A-Za-z0-9+/_.-]{8,})"
)
_SENSITIVE_LINE = re.compile(
    r"(?i)://|[\w.+-]+@[\w.-]+|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
    r"|(?:\+7|\+8)[ \t(]*\d{3}[ \t)-]*\d{3}[ \t-]*\d{2}[ \t-]*\d{2}"
)


def _mask_native_error_details(text: str) -> str:
    """Keep diagnostic lines and the prefix before a sensitive assignment or credential."""
    safe_lines = []
    for line in text.split("\n"):
        if "-----BEGIN" in line and "PRIVATE KEY-----" in line:
            safe_lines.append(_HIDDEN_FRAGMENT)
            break
        secret = _SENSITIVE_FIELD.search(line)
        if secret:
            prefix = line[:secret.start()]
            if prefix.endswith(('"', "'")):
                prefix = prefix[:-1]
            safe_lines.append(_HIDDEN_FRAGMENT if _SENSITIVE_LINE.search(prefix) else prefix + _HIDDEN_FRAGMENT)
            value = line[secret.end():].strip()
            if (not value or (value.startswith(("{", "[")) and not value.endswith(("}", "]")))
                    or any(value.count(quote) % 2 for quote in ('"', "'"))):
                # Continuation boundaries are unknown for multiline values.
                break
        else:
            safe_lines.append(_HIDDEN_FRAGMENT if _SENSITIVE_LINE.search(line) else line)
    return "\n".join(safe_lines)


def public_error_details(result: Any) -> dict[str, str | bool] | None:
    """Accept explicit EPA diagnostics, hiding sensitive text before truncation."""
    if not isinstance(result, dict):
        return None
    text = result.get("errorDetails")
    redacted = result.get("errorDetailsRedacted")
    truncated = result.get("errorDetailsTruncated")
    if not isinstance(text, str) or type(redacted) is not bool or type(truncated) is not bool:
        return None
    if result.get("errorDetailsFormat") == "masked_native_v1":
        safe = _mask_native_error_details(text)
        return {"errorDetails": safe[:4000], "errorDetailsRedacted": redacted or safe != text,
                "errorDetailsTruncated": truncated or len(text) > 4000 or len(safe) > 4000}
    lower = " ".join(text.casefold().split())
    markers = (
        "password", "пароль", "pwd", "token", "токен", "apikey", "api_key",
        "secret", "секрет", "authorization", "bearer ", "://", "connection string",
        "строка соединения", "server=", "host=", "database=", "user id=", "uid=",
        "srvr=", "ref=", "usr=", "select ", "insert ", "update ", "delete ",
        "drop ", "alter ", "create table", "values", "выбрать ", "'", '"',
        "connection", "соединени", "подключени", "dsn", "user=", "вызватьисключение",
        "параметры", "parameters", "payload", "request body", "тело запроса", "sql", "=",
    )
    redacted = redacted or any(marker in lower for marker in markers)
    return {
        "errorDetails": "[REDACTED: sensitive native error]" if redacted else text[:4000],
        "errorDetailsRedacted": redacted,
        "errorDetailsTruncated": truncated or len(text) > 4000,
    }


def public_api_error(status: int, result: Any, default_message: str, *,
                     route: str | None = None) -> ProjectsApiError:
    """Preserve published reasons, UUIDs and explicitly sanitized EPA details."""
    error_id = result.get("errorId") if isinstance(result, dict) else None
    if not is_uuid(error_id):
        error_id = None
    code = result.get("code") if isinstance(result, dict) else None
    if not isinstance(code, str) or code not in PUBLIC_API_ERRORS:
        code = None
    diagnostic_id = result.get("diagnosticId") if isinstance(result, dict) else None
    operation_state = result.get("operationState") if isinstance(result, dict) else None
    return ProjectsApiError(
        status, PUBLIC_API_ERRORS.get(code, default_message), code=code, error_id=error_id,
        error_details=public_error_details(result),
        diagnostic_id=diagnostic_id if is_uuid(diagnostic_id) else None,
        operation_state=operation_state if operation_state == "indeterminate" else None,
        next_action=failure_advice(route, status, code),
    )


class DccOperationPending(ProjectsApiError):
    """Waiting expired or submission outcome is unknown; resume the same ID."""
    def __init__(self, operation_id: str, task_id: str | None = None,
                 last_error: ProjectsApiError | None = None):
        self.operation_id = operation_id
        self.task_id = task_id
        self.last_error = last_error
        super().__init__(202, "DCC operation pending; query the same operation ID before retry")


def upstream_failure(route: str, status: int, result: Any, default_message: str) -> ProjectsApiError:
    """Классифицировать отказ 1С одинаково для прямого HTTP и для результата DCC.

    Подтверждённым отказом до записи считается только известный код с точным
    HTTP-статусом и ``writeApplied: false`` на маршруте, где EPA его публикует.
    Произвольный текст 1С наружу не передаётся.
    """
    code = result.get("code") if isinstance(result, dict) else None
    known = PREWRITE_ERRORS.get(code) if isinstance(code, str) else None
    if known is not None and status == known[0] and result.get("writeApplied") is False:
        allowed = LICENSED_WRITE_ROUTES if code in LICENSE_ERRORS else GUARDED_WRITE_ROUTES
        if code == "S3_CONNECTION_STATE_CHANGED":
            allowed = {"connections/s3/set"}
        if route in allowed:
            diagnostic = public_api_error(status, result, known[1], route=route)
            return ProjectsApiError(status, known[1], code=code, write_applied=False,
                                    error_id=diagnostic.error_id, error_details=diagnostic.error_details,
                                    diagnostic_id=diagnostic.diagnostic_id,
                                    next_action=failure_advice(route, status, code))
    return public_api_error(status, result, default_message, route=route)
