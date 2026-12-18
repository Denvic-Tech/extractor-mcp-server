"""Правила размещения CSV в S3. Порядок уровней определяет порядок каталогов."""
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StrictInt, model_validator

from ..identifiers import FIELD_PATH_PATTERN, TABLE_NAME_PATTERN
from ..requests import StrictRequest
from .iceberg import ICEBERG_FIELDS


class Level(StrictRequest):
    name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")


class FieldLevel(Level):
    source: Literal["field"]
    field: str = Field(pattern=FIELD_PATH_PATTERN, max_length=512)


TimeUnit = Literal["year", "month", "week", "day", "hour"]


class DateLevel(FieldLevel):
    transform: TimeUnit


class PrefixLevel(FieldLevel):
    transform: Literal["prefix"]
    length: StrictInt = Field(gt=0)


class BucketLevel(FieldLevel):
    transform: Literal["bucket"]
    buckets: StrictInt = Field(ge=2, le=65536)


class ExportTimeLevel(Level):
    source: Literal["exportTime"]
    transform: TimeUnit


class TaskLevel(Level):
    source: Literal["taskId"]
    transform: Literal["identity"]


Partition = DateLevel | PrefixLevel | BucketLevel | ExportTimeLevel | TaskLevel


def unique_levels(levels: list[Partition]) -> list[Partition]:
    if len({level.name.casefold() for level in levels}) != len(levels):
        raise ValueError("Duplicate S3 partition name")
    return levels


Partitions = Annotated[list[Partition], AfterValidator(unique_levels)]


class S3RowSettings(StrictRequest):
    s3Partitions: Partitions = Field(
        default_factory=list, description="Ordered S3 CSV levels. Omit to keep them, [] clears inactive rules."
    )

    @model_validator(mode="after")
    def check_partition_request(self):
        if "s3Partitions" in self.model_fields_set and self.model_fields_set.intersection(ICEBERG_FIELDS):
            raise ValueError("S3 CSV partitions cannot be combined with Iceberg settings")
        return self


class S3PartitionPatch(StrictRequest):
    currentTableName: str = Field(pattern=TABLE_NAME_PATTERN, max_length=100)
    s3Partitions: Partitions
