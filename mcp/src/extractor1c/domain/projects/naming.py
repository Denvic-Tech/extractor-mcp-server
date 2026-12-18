"""Именование приёмника по настройкам Экстрактора для объектного источника."""
import re

from ..identifiers import TABLE_NAME_PATTERN


# Названия видов объектов и правила транслитерации из Экстрактора.
_OBJECT_KINDS = (
    ("Справочник", "Справочники", "Catalog", "Catalogs"),
    ("Документ", "Документы", "Document", "Documents"),
    ("ПланВидовХарактеристик", "ПланыВидовХарактеристик",
     "ChartOfCharacteristicTypes", "ChartsOfCharacteristicTypes"),
    ("ПланСчетов", "ПланыСчетов", "ChartOfAccounts", "ChartsOfAccounts"),
    ("ПланВидовРасчета", "ПланыВидовРасчета", "ChartOfCalculationTypes", "ChartsOfCalculationTypes"),
    ("РегистрСведений", "РегистрыСведений", "InformationRegister", "InformationRegisters"),
    ("РегистрНакопления", "РегистрыНакопления", "AccumulationRegister", "AccumulationRegisters"),
    ("РегистрБухгалтерии", "РегистрыБухгалтерии", "AccountingRegister", "AccountingRegisters"),
    ("РегистрРасчета", "РегистрыРасчета", "CalculationRegister", "CalculationRegisters"),
    ("Константа", "Константы", "Constant", "Constants"),
    ("Перечисление", "Перечисления", "Enum", "Enums"),
    ("Задача", "Задачи", "Task", "Tasks"),
    ("БизнесПроцесс", "БизнесПроцессы", "BusinessProcess", "BusinessProcesses"),
    ("ПланОбмена", "ПланыОбмена", "ExchangePlan", "ExchangePlans"),
)
_KIND_NAMES = {
    alias.casefold(): plural
    for ru, ru_plural, en, en_plural in _OBJECT_KINDS
    for alias, plural in ((ru, ru_plural), (ru_plural, ru_plural), (en, en_plural), (en_plural, en_plural))
}
_TRANSLIT = dict(zip(
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
    ("a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p",
     "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya"),
    strict=True,
))
_TRANSLIT_TABLE = str.maketrans({**_TRANSLIT, **{key.upper(): value.upper() for key, value in _TRANSLIT.items()}})
_CAPITALS_AFTER_FIRST = re.compile(r"(?<=.)[A-ZА-Я]")


def name_from_metadata(object_path: str, settings: dict) -> str:
    """Собрать физическое имя для способа «Имя» и проверить общий формат."""
    kind, *parts = object_path.split(".")
    variant = _setting(settings, "ВариантИменованияНовогоОбъекта")
    if variant == "ВидИмя":
        plural = _KIND_NAMES.get(kind.casefold())
        if plural is None:
            raise ValueError("Unknown 1C object kind for automatic naming; specify tableName")
        parts.insert(0, plural)
    elif variant != "":
        raise ValueError("Unknown Extractor naming variant; specify tableName")

    delimiter = _setting(settings, "РазделительИмениНовогоОбъекта", ".")
    name = _convert_case(delimiter.join(parts), _setting(settings, "ФункцияПреобразованияИмени"))
    transliterate = settings.get("ТранслитерацияОбъектов", False)
    if type(transliterate) is not bool:
        raise ValueError("Invalid Extractor transliteration setting; specify tableName")
    if transliterate:
        name = name.translate(_TRANSLIT_TABLE)
    name = _setting(settings, "ПрефиксОбъектов") + name + _setting(settings, "ПостфиксОбъектов")
    if len(name) > 100 or not re.fullmatch(TABLE_NAME_PATTERN, name):
        raise ValueError("Extractor settings produced an invalid receiver name; specify tableName")
    return name


def _setting(settings: dict, name: str, default: str = "") -> str:
    value = settings.get(name, default)
    if not isinstance(value, str):
        raise ValueError(f"Invalid Extractor setting {name}; specify tableName")
    return value


def _convert_case(name: str, mode: str) -> str:
    if mode == "":
        return name
    if mode == "НРег":
        return name.lower()
    if mode == "ВРег":
        return name.upper()
    words = _CAPITALS_AFTER_FIRST.sub(lambda match: " " + match[0].lower(), name)
    if mode == "SnakeCase":
        return words.replace(" ", "_").lower()
    if mode == "ScreamingSnakeCase":
        return words.replace(" ", "_").upper()
    if mode in {"camelCase", "PascalCase"}:
        first, *rest = words.split()
        if mode == "camelCase":
            first = first.lower()
        else:
            first = first[:1].upper() + first[1:]
        return first + "".join(word[:1].upper() + word[1:] for word in rest)
    raise ValueError("Unknown Extractor name case conversion; specify tableName")
