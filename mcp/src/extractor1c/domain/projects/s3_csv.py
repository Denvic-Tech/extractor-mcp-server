"""Контракт API 1С для общих настроек подключения и схемы всего проекта."""
from hashlib import sha256
from typing import Literal

from pydantic import Field, StrictBool, model_validator

from ..requests import StrictRequest
from .changes import ProjectPreview
from .definition import ProjectConnection, ProjectName


class S3Connection(ProjectConnection):
    connectionName: str = Field(min_length=1, max_length=150)


class S3Options(StrictRequest):
    metadataEnabled: StrictBool | None = None
    metadataFormat: Literal["YAML", "JSON"] | None = None
    hierarchy: Literal["segments", "flat", "partitions"] | None = None

    @model_validator(mode="after")
    def explicit_options(self):
        if not self.model_fields_set or any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Specify S3 CSV settings and omit unchanged options")
        return self


class S3Change(S3Connection):
    settings: S3Options


class S3Set(S3Change):
    expectedConnectionState: str = Field(min_length=1, max_length=524288)


class S3Preview(StrictRequest):
    project: ProjectName | ProjectPreview
    includeMetadata: StrictBool = True


class MetadataFile(StrictRequest):
    fileName: str = Field(pattern=r"^[^/\\:*?\"<>|\x00-\x1f]+\.(yaml|json)$")
    content: str = Field(min_length=1)
    sha256: str = Field(pattern="^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def check_digest(self):
        if sha256(self.content.encode("utf-8")).hexdigest() != self.sha256:
            raise ValueError("S3 metadata SHA-256 mismatch")
        return self
