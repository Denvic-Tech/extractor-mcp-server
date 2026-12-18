"""Настройки приёмника Iceberg с сохранением явно переданного null."""
from pydantic import Field, JsonValue, model_serializer, model_validator

from ..requests import StrictRequest


ICEBERG_FIELDS = ("namespace", "partitionSpec", "partitionSelection")


class IcebergReceiverSettings(StrictRequest):
    namespace: list[str] | None = Field(default=None, min_length=1)
    partitionSpec: dict[str, JsonValue] | None = None
    partitionSelection: dict[str, JsonValue] | None = None

    @model_validator(mode="after")
    def valid_namespace(self):
        if "namespace" in self.model_fields_set and (
            self.namespace is None or any(not part.strip() or "\x00" in part for part in self.namespace)
        ):
            raise ValueError("Iceberg namespace requires nonempty string components")
        return self

    def _iceberg_payload(self, payload: dict) -> dict:
        for name in ICEBERG_FIELDS:
            if name not in self.model_fields_set:
                payload.pop(name, None)
            elif getattr(self, name) is None:
                # null сбрасывает настройку; отсутствие ключа сохраняет прежнюю.
                payload[name] = None
        return payload

    @model_serializer(mode="wrap")
    def api_payload(self, handler):
        return self._iceberg_payload(handler(self))
