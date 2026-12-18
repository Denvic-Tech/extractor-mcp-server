"""Versioned JSON input for native project construction; no handwritten BSL/SQL."""
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, model_serializer, model_validator

from ..identifiers import OBJECT_NAME_PATTERN, PhysicalName
from ..requests import StrictRequest
from .definition import KAFKA_KEYS, KafkaRowOptions, ProjectConnection, ProjectDefinition, ProjectName, Segmentation
from .iceberg import IcebergReceiverSettings
from .s3 import S3RowSettings


class TemplateDefinition(ProjectName, ProjectConnection, IcebergReceiverSettings, S3RowSettings, KafkaRowOptions):
    """Native metadata source, including tabular sections and virtual tables."""

    object: str = Field(pattern=OBJECT_NAME_PATTERN, max_length=512)
    tableName: PhysicalName | None = None
    segmentation: list[Segmentation] = Field(max_length=500)
    periodicity: Literal["", "Час", "День", "Неделя", "Месяц", "Квартал", "Полугодие", "Период",
                         "Запись", "Регистратор", "Секунда", "Минута", "Декада", "Авто"] | None = None
    selectedFields: list[str] = Field(default_factory=list, max_length=500)
    includeGuids: StrictBool | None = None
    includeMetadataTypes: StrictBool | None = None
    inheritExtractorSettings: StrictBool | None = None
    includeExcludedFields: list[str] = Field(default_factory=list, max_length=500)
    guidColumnNames: dict[str, str] = Field(default_factory=dict)
    maxItemsPerBatch: StrictInt = Field(default=0, ge=0, le=1000000)

    @model_serializer(mode="wrap")
    def api_payload(self, handler):
        payload = handler(self)
        for key in KAFKA_KEYS - self.model_fields_set:
            payload.pop(key, None)
        if "s3Partitions" not in self.model_fields_set:
            payload.pop("s3Partitions", None)
        return self._iceberg_payload(payload)

    @model_validator(mode="after")
    def validate_native_definition(self):
        """Reuse native field/mapping validation and require unique grouping paths."""
        if "tableName" in self.model_fields_set and self.tableName is None:
            raise ValueError("Omit tableName to preview the name from Extractor settings")
        ProjectDefinition.model_validate(self.model_dump(exclude_none=True))
        paths = [s.field.casefold() for s in self.segmentation]
        if len(paths) != len(set(paths)):
            raise ValueError("Duplicate segmentation field")
        if any(s.segment == "По значению" and s.field == "Ссылка" for s in self.segmentation):
            if self.maxItemsPerBatch != 1000:
                raise ValueError("Reference segmentation requires maxItemsPerBatch=1000")
        return self


class ProjectTemplateRequest(StrictRequest):
    """JSON request, distinct from Extractor serialized Type/Value project data."""

    schemaVersion: Literal[1]
    definition: TemplateDefinition

    @model_validator(mode="before")
    @classmethod
    def strict_version(cls, value):
        if isinstance(value, dict) and type(value.get("schemaVersion")) is not int:
            raise ValueError("schemaVersion must be integer 1")
        return value

    def native_definition(self) -> ProjectDefinition:
        """Return an input for the existing preview/plan flow, without version envelope."""
        return ProjectDefinition.model_validate(self.definition.model_dump(exclude_none=True))


def project_template_schema() -> dict:
    """Publish validation-mode JSON Schema; semantic checks remain explicit."""
    schema = ProjectTemplateRequest.model_json_schema(mode="validation")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "urn:denvic:extractor1c:project-template-request:1"
    # Pydantic validators are not automatically represented by JSON Schema.
    grouping = schema["$defs"]["Segmentation"]
    grouping["anyOf"] = [
        {"properties": {role: {"const": True}}, "required": [role]}
        for role in ("regular", "extended", "initialization")
    ]
    definition = schema["$defs"]["TemplateDefinition"]
    definition["allOf"] = [{
        "if": {"properties": {"segmentation": {"contains": {
            "properties": {"field": {"const": "Ссылка"}, "segment": {"const": "По значению"}},
            "required": ["field", "segment"],
        }}}, "required": ["segmentation"]},
        "then": {"properties": {"maxItemsPerBatch": {"const": 1000}}, "required": ["maxItemsPerBatch"]},
    }]
    definition["properties"]["selectedFields"]["uniqueItems"] = True
    # При отсутствии имени штатный режим не может быть отключен явно.
    for key in ("tableName", *sorted(KAFKA_KEYS)):
        field = definition["properties"][key]
        field.update(field.pop("anyOf")[0])
        del field["default"]
    definition["anyOf"] = [
        {"required": ["tableName"]},
        {"properties": {"inheritExtractorSettings": {"not": {"const": False}}}},
    ]
    return schema
