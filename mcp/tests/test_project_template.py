"""Closed versioned template inputs and reuse of the existing preview/write contract."""
import json
from pathlib import Path
from unittest.mock import PropertyMock, patch

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError

from extractor1c.domain.projects.naming import name_from_metadata
from extractor1c.domain.projects.template import ProjectTemplateRequest, project_template_schema
from extractor1c.mcp_server import validate_project_template, _preview_project_definition
from extractor1c.infrastructure.operation_store import OperationStore


def request():
    return {"schemaVersion": 1, "definition": {
        "object": "Документ.ЗаказКлиента", "projectName": "test_order",
        "tableName": "test_order", "connectionName": "receiver",
        "segmentation": [{"field": "Ссылка", "segment": "По значению",
                          "regular": True, "extended": False, "initialization": False}],
        "maxItemsPerBatch": 1000,
    }}


@pytest.mark.parametrize("change", [
    lambda x: x.update(schemaVersion=True),
    lambda x: x.update(schemaVersion="1"),
    lambda x: x.update(schemaVersion=2),
    lambda x: x.update(sql="SELECT 1"),
    lambda x: x["definition"].update(object="Документ.ЗаказКлиента.Товары.ЕщеЧасть"),
    lambda x: x["definition"].update(object="РегистрСведений.КурсыВалют;Удалить"),
    lambda x: x["definition"].update(maxItemsPerBatch=1),
    lambda x: x["definition"].update(selectedFields=["Ссылка", "Ссылка"]),
    lambda x: x["definition"].update(handler="Выполнить(...)"),
    lambda x: x["definition"]["segmentation"][0].update(regular=False),
    lambda x: x["definition"]["segmentation"][0].update(regular="true"),
    lambda x: x["definition"]["segmentation"].append(x["definition"]["segmentation"][0].copy()),
])
def test_reject_unsafe_or_inconsistent_input(change):
    value = request()
    change(value)
    with pytest.raises(ValidationError):
        ProjectTemplateRequest.model_validate(value)


def test_schema_matches_published_file():
    actual = project_template_schema()
    published = json.loads((Path(__file__).parents[1] / "schemas/project-template-request-v1.schema.json").read_text(encoding="utf-8"))
    assert actual == published
    assert actual["additionalProperties"] is False
    definition = actual["$defs"]["TemplateDefinition"]
    assert definition["additionalProperties"] is False
    assert definition["properties"]["tableName"]["type"] == "string"
    assert definition["anyOf"] == [
        {"required": ["tableName"]},
        {"properties": {"inheritExtractorSettings": {"not": {"const": False}}}},
    ]
    assert len(actual["$defs"]["Segmentation"]["anyOf"]) == 3


@pytest.mark.parametrize("source,grouping,periodicity", [
    ("РегистрСведений.КурсыВалют", "Период", None),
    ("РегистрСведений.КурсыВалют.СрезПоследних", "Период", None),
    ("РегистрНакопления.ТоварыНаСкладах", "Период", None),
    ("РегистрНакопления.ТоварыНаСкладах.Обороты", "Период", "День"),
    ("ПланВидовХарактеристик.ВидыСубконтоХозрасчетные", "Ссылка", None),
    ("Справочник.Номенклатура.ДрагоценныеМатериалы", "Ссылка", None),
    ("Документ.ЗаказКлиента.Товары", "Ссылка", None),
    ("Перечисление.ABCКлассификация", "Порядок", None),
    ("ПланСчетов.Хозрасчетный", "Ссылка", None),
    ("РегистрБухгалтерии.Хозрасчетный", "Период", None),
])
def test_native_source_profiles_preserve_source_and_periodicity(source, grouping, periodicity):
    value = request()
    value["definition"].update(object=source, periodicity=periodicity)
    value["definition"]["segmentation"][0].update(
        field=grouping, segment="День" if grouping == "Период" else "По значению")
    native = ProjectTemplateRequest.model_validate(value).native_definition().model_dump(exclude_none=True)
    assert native["object"] == source
    if periodicity is not None:
        assert native["periodicity"] == periodicity
    else:
        assert "periodicity" not in native


def test_empty_grouping_array_is_preserved_for_unpartitioned_source():
    value = request()
    value["definition"].update(object="Перечисление.ABCКлассификация", segmentation=[])
    assert ProjectTemplateRequest.model_validate(value).native_definition().segmentation == []


def test_validation_is_local_and_not_a_ready_plan():
    with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=AssertionError("No upstream call")):
        result = validate_project_template(ProjectTemplateRequest.model_validate(request()))
    assert result["valid"]
    assert result["metadataChecked"] is False
    assert result["planId"] is None
    assert "schemaVersion" not in result["definition"]
    assert "segment" not in result["definition"]


def test_template_reuses_native_preview_and_create_plan(tmp_path):
    definition = ProjectTemplateRequest.model_validate(request()).native_definition()
    store = OperationStore(tmp_path / "ops.sqlite")
    seen = []
    def backend(route, payload):
        seen.append((route, payload))
        if route == "connections/list":
            return [{"name": "receiver"}]
        if route == "service/readiness":
            return {"capabilities": ["extractor_settings_full"]}
        assert route == "projects/preview"
        return {"projectName": "test_order", "source": "Документ.ЗаказКлиента",
                "table": "test_order", "fields": [{"source": "Ссылка", "target": "id", "type": "String"}],
                "errors": [], "warnings": []}
    with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=backend), \
         patch("extractor1c.interface.mcp.runtime.operation_store", return_value=store):
        result = _preview_project_definition(definition)
    assert result["approved"]
    assert result["action"] == "create"
    assert result["planId"]
    assert [r for r, _ in seen] == ["connections/list", "service/readiness", "projects/preview"]
    assert seen[-1][1] == definition.model_dump(exclude_none=True)


def test_native_storage_preview_pins_returned_name(tmp_path):
    value = request()
    value["definition"].pop("tableName")
    value["definition"]["inheritExtractorSettings"] = True
    definition = ProjectTemplateRequest.model_validate(value).native_definition()
    store = OperationStore(tmp_path / "ops.sqlite")

    def backend(route, payload):
        if route == "service/readiness":
            return {"capabilities": ["extractor_settings", "project_creation_defaults"]}
        if route == "settings/get":
            return {"settings": {"СпособИменованияОбъектов": "SQL"}}
        if route == "connections/list":
            return [{"name": "receiver"}]
        assert route == "projects/preview"
        assert "tableName" not in payload
        assert payload["inheritExtractorSettings"] is True
        assert "includeGuids" not in payload and "includeMetadataTypes" not in payload
        return {"object": definition.object, "projectName": definition.projectName,
                "table": "storage-_Document76", "tableExists": False, "projectExists": False,
                "fields": [{"source": "Номер", "target": "_Number", "type": "String"}]}

    with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=backend), \
         patch("extractor1c.interface.mcp.runtime.operation_store", return_value=store):
        result = _preview_project_definition(definition)

    assert result["approved"] is True
    assert store.get_plan(result["planId"]).payload["tableName"] == "storage-_Document76"


@pytest.mark.parametrize("explicit_inheritance", [False, True])
def test_dcc_storage_preview_pins_only_the_native_name(tmp_path, explicit_inheritance):
    value = request()
    value["definition"].pop("tableName")
    if explicit_inheritance:
        value["definition"]["inheritExtractorSettings"] = True
    definition = ProjectTemplateRequest.model_validate(value).native_definition()
    store = OperationStore(tmp_path / "ops.sqlite")
    seen = []

    def backend(route, payload):
        if route == "service/readiness":
            return {"capabilities": ["project_creation_defaults_inherited"]}
        if route == "connections/list":
            return [{"name": "receiver"}]
        assert route == "projects/preview"
        assert "inheritExtractorSettings" not in payload
        assert "includeGuids" not in payload and "includeMetadataTypes" not in payload
        seen.append(payload["tableName"])
        return {"table": payload["tableName"], "nativeStorageName": "_Document76",
                "projectName": definition.projectName, "source": definition.object,
                "extractorSettingsInherited": True, "tableExists": False, "projectExists": False,
                "fields": [{"source": "Номер", "target": "Номер", "type": "String"}]}

    with patch("extractor1c.interface.mcp.context.RuntimeContext.transport", new_callable=PropertyMock, return_value="dcc"), \
         patch("extractor1c.interface.mcp.runtime.call_api", side_effect=backend), \
         patch("extractor1c.interface.mcp.runtime.read_connector_settings",
               return_value={"settings": {"СпособИменованияОбъектов": "SQL"}, "source": {}}), \
         patch("extractor1c.interface.mcp.runtime.operation_store", return_value=store):
        result = _preview_project_definition(definition)

    assert len(seen) == 2 and seen[0].startswith("mcp_") and seen[1] == "_Document76"
    assert result["approved"] is True
    plan = store.get_plan(result["planId"])
    assert plan.payload["tableName"] == "_Document76"
    assert "inheritExtractorSettings" not in plan.payload
    assert plan.preview["extractorSettingsInherited"] is True


def test_old_epa_is_not_asked_to_build_columns_without_honoring_inheritance():
    value = request()
    value["definition"]["inheritExtractorSettings"] = True
    definition = ProjectTemplateRequest.model_validate(value).native_definition()

    with patch("extractor1c.interface.mcp.runtime.call_api", return_value={"capabilities": []}) as backend:
        with pytest.raises(ToolError, match="project_creation_defaults"):
            _preview_project_definition(definition)

    backend.assert_called_once_with("service/readiness", {})


@pytest.mark.parametrize("transport", ["direct_http", "dcc"])
def test_preview_without_table_uses_extractor_metadata_naming(tmp_path, transport):
    value = request()
    value["definition"].pop("tableName")
    value["definition"]["object"] = "Документ.ЗаказКлиента.Товары"
    definition = ProjectTemplateRequest.model_validate(value).native_definition()
    store = OperationStore(tmp_path / "ops.sqlite")
    settings = {
        "СпособИменованияОбъектов": "",
        "ВариантИменованияНовогоОбъекта": "ВидИмя",
        "РазделительИмениНовогоОбъекта": "-",
        "ФункцияПреобразованияИмени": "ВРег",
        "ТранслитерацияОбъектов": True,
        "ПрефиксОбъектов": "p_",
        "ПостфиксОбъектов": "_s",
    }
    expected = "p_DOKUMENTY-ZAKAZKLIENTA-TOVARY_s"
    proposed = []

    def backend(route, payload):
        if route == "service/readiness":
            return {"capabilities": ["extractor_settings", "project_creation_defaults_inherited"]}
        if route == "settings/get":
            assert transport == "direct_http"
            return {"settings": settings}
        if route == "connections/list":
            return [{"name": "receiver"}]
        assert route == "projects/preview"
        proposed.append(payload["tableName"])
        return {"table": payload["tableName"], "nativeStorageName": "_Document76",
                "tableExists": False, "projectExists": False,
                "fields": [{"source": "Номер", "target": "Номер", "type": "String"}]}

    with patch("extractor1c.interface.mcp.context.RuntimeContext.transport", new_callable=PropertyMock,
               return_value=transport), \
         patch("extractor1c.interface.mcp.runtime.call_api", side_effect=backend), \
         patch("extractor1c.interface.mcp.runtime.read_connector_settings",
               return_value={"settings": settings, "source": {}}) as snapshot, \
         patch("extractor1c.interface.mcp.runtime.operation_store", return_value=store):
        result = _preview_project_definition(definition)

    assert snapshot.call_count == (transport == "dcc")
    assert proposed == [expected]
    assert result["approved"] is True
    assert result["summary"]["rows"][0]["table"] == expected
    assert store.get_plan(result["planId"]).payload["tableName"] == expected


@pytest.mark.parametrize("mode", [None, "unknown"])
def test_preview_without_table_does_not_guess_unknown_naming_mode(mode):
    value = request()
    value["definition"].pop("tableName")
    definition = ProjectTemplateRequest.model_validate(value).native_definition()
    settings = {} if mode is None else {"СпособИменованияОбъектов": mode}
    responses = [{"capabilities": ["extractor_settings"]}, {"settings": settings}]
    with patch("extractor1c.interface.mcp.runtime.call_api", side_effect=responses) as backend:
        with pytest.raises(ToolError, match="naming mode is missing or unknown"):
            _preview_project_definition(definition)
    assert [call.args[0] for call in backend.call_args_list] == ["service/readiness", "settings/get"]


@pytest.mark.parametrize(("object_path", "convert_case", "expected"), [
    ("Справочник.Валюты", "", "Валюты"),
    ("Справочник.Валюты", "НРег", "валюты"),
    ("Документ.ЗаказКлиента", "camelCase", "заказКлиента"),
    ("Документ.ЗаказКлиента", "PascalCase", "ЗаказКлиента"),
    ("Документ.ЗаказКлиента", "SnakeCase", "заказ_клиента"),
    ("Документ.ЗаказКлиента", "ScreamingSnakeCase", "ЗАКАЗ_КЛИЕНТА"),
    ("РегистрСведений.КурсыВалют.СрезПоследних", "", "КурсыВалют.СрезПоследних"),
])
def test_metadata_name_uses_extractor_format(object_path, convert_case, expected):
    assert name_from_metadata(object_path, {"ФункцияПреобразованияИмени": convert_case}) == expected


def test_tester_naming_format_preserves_cyrillic_prefix_and_suffix():
    settings = {
        "ВариантИменованияНовогоОбъекта": "ВидИмя",
        "РазделительИмениНовогоОбъекта": "-",
        "ФункцияПреобразованияИмени": "ВРег",
        "ТранслитерацияОбъектов": False,
        "ПрефиксОбъектов": "va245093_b_a341d001_",
        "ПостфиксОбъектов": "_kind",
    }
    assert name_from_metadata("Справочник.Валюты", settings) == "va245093_b_a341d001_СПРАВОЧНИКИ-ВАЛЮТЫ_kind"
