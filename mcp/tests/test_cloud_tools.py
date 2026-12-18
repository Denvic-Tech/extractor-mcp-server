from types import SimpleNamespace

import pytest

from extractor1c.application.metadata import describe_object_page, search_metadata
from extractor1c.application.project_reading import verify_project_summary


def test_metadata_search_and_field_paging():
    def api(route, body):
        if route == "metadata/list":
            return ["Справочник.Валюты", "Документ.Заказ", "Справочник.Контрагенты"]
        return [
            {"name": "Ссылка", "type": "CatalogRef", "kind": "СтандартныйРеквизит",
             "metadataTargets": ["Справочник.Валюты"], "synonym": "Ссылка на валюту"},
            {"name": "Код", "type": "String", "kind": "СтандартныйРеквизит", "metadataTargets": []},
        ]
    result = search_metadata(api, "конт", ["Справочник"], 0, 10)
    assert result["items"] == ["Справочник.Контрагенты"]
    fields = describe_object_page(api, "Справочник.Валюты", reference_only=True)
    assert [item["name"] for item in fields["items"]] == ["Ссылка"]
    assert fields["items"][0]["synonym"] == "Ссылка на валюту"


def test_direct_field_usage_stays_separate_from_tabular_section_usage():
    def api(route, body):
        if body["object"].endswith(".Строки"):
            return [{"name": "Количество", "tabularSectionUse": "ForFolder", "metadataTargets": []}]
        return [{"name": "Артикул", "use": "ForItem"}, {"name": "Код"}]

    root = describe_object_page(api, "Справочник.Тест")
    assert root["items"] == [{"name": "Артикул", "use": "ForItem"}, {"name": "Код"}]
    assert "use" not in root
    table = describe_object_page(api, "Справочник.Тест.Строки")
    assert table["use"] == "ForFolder" and "use" not in table["items"][0]
    empty = describe_object_page(api, "Справочник.Тест.Строки", reference_only=True)
    assert empty["items"] == [] and empty["use"] == "ForFolder"


@pytest.mark.parametrize("guid_type", ["UUID", "uuid", "uniqueidentifier"])
def test_verify_summary_replaces_large_state_token(guid_type):
    state = {"projectName": "P", "projectRef": "guid", "fieldsMapped": 1, "rows": [{
        "source": "Справочник.Валюты", "table": "Currencies", "fields": [
            {"source": "СсылкаГуид", "target": "CurrencyGuid", "type": guid_type}
        ],
    }]}
    context = SimpleNamespace(call=lambda route, body: {**state, "stateToken": "x" * 100_000}, state_scope="test")
    result = verify_project_summary(context, "P")
    assert result["stateToken"].startswith("mcp-state-v1:")
    assert len(result["stateToken"]) < 100
    assert result["rows"][0]["guidFieldCount"] == 1
    assert "guidFields" not in result["rows"][0]
    detailed = verify_project_summary(context, "P", table_name="Currencies", include_guid_fields=True)
    assert detailed["rows"][0]["guidFields"][0]["target"] == "CurrencyGuid"
    assert detailed["rows"][0]["guidFields"][0]["type"] == guid_type
    assert result["stateToken"] == detailed["stateToken"]
