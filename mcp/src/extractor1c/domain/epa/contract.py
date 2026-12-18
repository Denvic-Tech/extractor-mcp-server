"""Опубликованный контракт EPA: закрытая схема запроса для каждого маршрута."""
from typing import Any, Literal

from pydantic import Field, StrictBool, TypeAdapter, model_validator

from ..execution.requests import (
    ProjectExportCancel, ProjectExportCancelRef, ProjectExportRef, ProjectExportStart, ProjectExportStatus,
    ProjectReceiverInspect,
)
from ..metadata.requests import AccountAnalyticsRequest, DescribeObjectRequest
from ..projects.changes import (
    ProjectChange, ProjectFieldMappingChange, ProjectPreview, ProjectReceiverRepair, ProjectRowChange,
    ProjectRowSettingsChange, ProjectRowsAppend, ProjectUpdate,
)
from ..projects.definition import GroupProjectDefinition, ProjectDefinition, ProjectName
from ..projects.s3_csv import S3Change, S3Connection, S3Preview, S3Set
from ..projects.payloads import uses_kafka_schema, uses_s3_partitions
from ..projects.refs import ProjectScheduleRef
from ..requests import EmptyRequest, StrictRequest
from ..schedules import ProjectSchedulePreview, ProjectScheduleSet
from .routes import ROUTES


class ProjectListRequest(StrictRequest):
    includeKafkaSchemas: StrictBool | None = None

    @model_validator(mode="after")
    def require_boolean(self):
        if "includeKafkaSchemas" in self.model_fields_set and self.includeKafkaSchemas is None:
            raise ValueError("includeKafkaSchemas must be Boolean")
        return self


class DirectSqlRequest(StrictRequest):
    """Internal wire marker; public tool definitions never accept this override."""
    directSql: Literal[True]

    @model_validator(mode="before")
    @classmethod
    def strict_direct_marker(cls, value: object) -> object:
        if isinstance(value, dict) and value.get("directSql") is not True:
            raise ValueError("directSql must be Boolean true")
        if isinstance(value, dict) and uses_kafka_schema(value):
            raise ValueError("Kafka settings cannot be used with directSql")
        if isinstance(value, dict) and uses_s3_partitions(value):
            raise ValueError("S3 CSV partitions require a preview plan")
        return value


class DirectProjectDefinition(ProjectDefinition, DirectSqlRequest):
    pass


class DirectGroupProjectDefinition(GroupProjectDefinition, DirectSqlRequest):
    pass


class DirectProjectUpdate(ProjectUpdate, DirectSqlRequest):
    pass


class DirectProjectRowsAppend(ProjectRowsAppend, DirectSqlRequest):
    pass


class DirectProjectRowChange(ProjectRowChange, DirectSqlRequest):
    pass


class DirectProjectReceiverRepair(ProjectReceiverRepair, DirectSqlRequest):
    pass


class DirectProjectRowSettingsChange(ProjectRowSettingsChange, DirectSqlRequest):
    pass


class DirectProjectFieldMappingChange(ProjectFieldMappingChange, DirectSqlRequest):
    pass


class DirectProjectStart(ProjectExportRef, DirectSqlRequest):
    # SQL starts calculate the native plan inside the operation. An explicit
    # state, when supplied by an internal caller, still requests native CAS.
    expectedProjectState: str | None = Field(default=None, min_length=1, max_length=524288)


DirectProjectChange = (DirectProjectUpdate | DirectProjectRowsAppend | DirectProjectRowChange
                       | DirectProjectReceiverRepair | DirectProjectRowSettingsChange
                       | DirectProjectFieldMappingChange)


SCHEMAS = {"metadata/list": EmptyRequest, "metadata/describe": DescribeObjectRequest,
           "service/readiness": EmptyRequest, "settings/get": EmptyRequest,
           "accounts/subconto/describe": AccountAnalyticsRequest,
           "connections/list": EmptyRequest, "projects/list": ProjectListRequest,
           "connections/s3/get": S3Connection, "connections/s3/preview": S3Change,
           "connections/s3/set": S3Set, "projects/s3/preview": S3Preview,
           "projects/preview": ProjectPreview,
           "projects/create": ProjectDefinition | GroupProjectDefinition | DirectProjectDefinition | DirectGroupProjectDefinition,
           "projects/update": ProjectChange | DirectProjectChange, "projects/verify": ProjectName,
           "projects/schedule/get": ProjectScheduleRef,
           "projects/schedule/preview": ProjectSchedulePreview,
           "projects/schedule/set": ProjectScheduleSet,
           "projects/export/preview": ProjectExportRef,
           "projects/export/start": ProjectExportStart | DirectProjectStart,
           "projects/export/status": ProjectExportStatus,
           "projects/initialization/preview": ProjectExportRef,
           "projects/initialization/start": ProjectExportStart | DirectProjectStart,
           "projects/export/cancel/preview": ProjectExportCancelRef,
           "projects/export/cancel": ProjectExportCancel,
           "projects/receiver/inspect": ProjectReceiverInspect}


def validate_request(route: str, body: Any) -> dict[str, Any]:
    """Проверить тело запроса закрытой схемой маршрута и вернуть полезную нагрузку для 1С."""
    if route not in ROUTES:
        raise ValueError("Unknown API operation")
    payload = TypeAdapter(SCHEMAS[route]).validate_python(body).model_dump(exclude_none=True)
    if route == "projects/create" and "rows" not in payload and "tableName" not in payload:
        raise ValueError("Native storage naming requires preview_project and plan_id")
    return payload
