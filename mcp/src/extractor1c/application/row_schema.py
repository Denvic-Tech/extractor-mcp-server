"""Чтение и адресное изменение привязки Kafka к Schema Registry в шаблоне DCC."""
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..domain.identifiers import is_uuid
from .errors import ApplicationError, GatewayError
from ..domain.operations.plan import Plan
from .ports import AppContext


class RowSchemaChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    valueSubject: str | None = Field(None, min_length=1, max_length=512, pattern=r"^\S+$")
    valueSchemaType: Literal["AVRO"] | None = None
    valueSchema: str | None = Field(None, min_length=1, description="Avro record schema as a JSON string")

    @model_validator(mode="after")
    def check_fields(self):
        if not self.model_fields_set or any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Specify changes and omit unchanged fields")
        if self.valueSchema is not None:
            record = json.loads(self.valueSchema)
            if not isinstance(record, dict) or record.get("type") != "record" or not isinstance(record.get("fields"), list):
                raise ValueError("valueSchema must encode an Avro record")
        return self


class DccProjectRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    projectId: str = Field(description="DCC project UUID")
    rowIdentifier: int = Field(gt=0, description="ИдентификаторСтроки, not an array index or topic")

    @model_validator(mode="after")
    def check_project(self):
        if not is_uuid(self.projectId):
            raise ValueError("projectId must be a UUID")
        return self


class DccSchemaUpdate(DccProjectRow):
    expectedVersion: int = Field(gt=0, description="DCC project version from verify_project(row=...)")
    receiverSettings: RowSchemaChange
    triggerUpdate: bool = False

    def patch(self) -> dict:
        # Имена 1С сохраняются на границе REST. Пропущенные параметры не затираются.
        fields = self.receiverSettings.model_dump(exclude_none=True)
        return {key[0].upper() + key[1:]: value for key, value in fields.items()}

    def payload(self) -> dict:
        return {"dccRowSchema": self.model_dump(exclude_none=True)}


def read(ctx: AppContext, row: DccProjectRow) -> dict[str, Any]:
    if ctx.transport != "dcc":
        raise ApplicationError("Project template rows require DCC transport")
    return ctx.project_row_schema(row.projectId, row.rowIdentifier)


def preview(ctx: AppContext, change: DccSchemaUpdate) -> dict[str, Any]:
    current = read(ctx, change)
    fields = change.patch()
    blockers = []
    if current["version"] != change.expectedVersion:
        blockers.append("PROJECT_CHANGED")
    if fields.get("ValueSchemaType", current.get("ValueSchemaType")) != "AVRO":
        blockers.append("AVRO_REQUIRED")
    if not fields.get("ValueSubject", current.get("ValueSubject")):
        blockers.append("SUBJECT_REQUIRED")
    summary = {"approved": not blockers, "blockers": blockers, "current": current,
               "requested": fields, "triggerUpdate": change.triggerUpdate,
               "executionMode": "dcc_template", "projectId": change.projectId}
    result = {"approved": not blockers, "summary": summary, "action": "update", "planId": None}
    if not blockers:
        plan = ctx.operations.create_plan("update", change.payload(), summary, ctx.plan_ttl_seconds)
        result.update(planId=plan.plan_id, expiresAt=plan.expires_at)
    return result


def apply_schema(ctx: AppContext, plan: Plan, operation_id: str) -> dict[str, Any]:
    # Операция меняет только сохранённый шаблон. Не запускаем SQL или прямую запись EPA.
    try:
        change = DccSchemaUpdate.model_validate(plan.payload["dccRowSchema"])
        result = ctx.project_row_schema(
            change.projectId, change.rowIdentifier, operation_id=operation_id,
            changes={**change.patch(), "expected_version": change.expectedVersion},
            trigger_update=change.triggerUpdate,
        )
    except GatewayError as exc:
        if exc.status in {400, 401, 403, 404, 422}:
            ctx.operations.reject(operation_id, {"code": exc.code, "writeApplied": False})
        else:
            ctx.operations.mark_indeterminate(operation_id)
        raise
    except Exception:
        ctx.operations.mark_indeterminate(operation_id)
        raise
    ctx.operations.complete(operation_id, result)
    return {"planId": plan.plan_id, "operationId": operation_id, "replayed": False, "result": result}
