"""Консольная точка входа extractor1c.

При импорте tools регистрирует общие обработчики. Консоль строит из их
моделей параметры argparse, вызывает один обработчик в текущем потоке
и завершает процесс. Состояние между запусками сохраняет журнал SQLite.
"""
import argparse
import inspect
import json
from pathlib import Path
import sqlite3
import sys
from typing import Literal, get_args, get_origin

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError

from .. import __version__
from ..infrastructure import settings
from .mcp import runtime
from .mcp import tools  # noqa: F401 (регистрация команд)
from .mcp.registry import Command, commands


class InputError(Exception):
    """Ошибка параметров команды без содержимого входных данных."""


def _unique_keys(pairs):
    """Проверить пары до сборки словаря, пока json.loads ещё видит повторы ключей."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError("Повторяющийся ключ в JSON")
        result[key] = value
    return result


def _read_input(source: str) -> dict:
    """Прочитать аргументы из файла или stdin (имя «-»).

    Читаем байты, чтобы кодировка консоли Windows не меняла имена полей.
    utf-8-sig принимает файлы с BOM и обычный UTF-8.
    """
    try:
        raw = sys.stdin.buffer.read() if source == "-" else Path(source).read_bytes()
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
    except (OSError, ValueError):
        raise InputError("Ожидается доступный файл или stdin с JSON в UTF-8") from None
    if not isinstance(value, dict):
        raise InputError("Входной JSON должен содержать объект аргументов")
    return value


class _SingleValue(argparse.Action):
    """Повторный флаг не должен незаметно заменить базу, проект или UUID."""

    def __call__(self, parser, namespace, values, option_string=None):
        """Сохранить первое значение флага. Повтор прерывает разбор до выбора базы."""
        if getattr(namespace, self.dest, None) is not None:
            raise argparse.ArgumentError(self, "параметр передан дважды")
        setattr(namespace, self.dest, values)


def _parser() -> argparse.ArgumentParser:
    """Построить подкоманды из реестра и добавить общие параметры консоли.

    Обязательность проверяет модель после объединения флагов с --input.
    SUPPRESS отличает пропущенное поле от явно переданного false или нуля.
    """
    parser = argparse.ArgumentParser(
        prog="extractor1c", allow_abbrev=False,
        description="Экстрактор 1С. Справка по команде: extractor1c ИМЯ --help",
        epilog=("Инструкции для агента: extractor1c list_skills --json, затем "
                "extractor1c get_skill --skill-id extractor1c --json. "
                "Для запуска выгрузки используйте start_project_export или --exec."),
    )
    parser.add_argument("--version", action="version", version=__version__)
    group = parser.add_subparsers(dest="command", required=True, metavar="команда")
    for name, command in sorted(commands.items()):
        description = inspect.getdoc(command.handler) or name
        label = "[запись] " if command.write else ""
        sub = group.add_parser(name, allow_abbrev=False, help=label + description.splitlines()[0],
                               description=label + description)
        sub.add_argument("--schema", action="store_true", help="Показать JSON Schema аргументов и выйти")
        sub.add_argument("--json", action="store_true", help="Компактный JSON для автоматизации")
        sub.add_argument("--input", action=_SingleValue, metavar="ФАЙЛ", help="Объект аргументов JSON, - для stdin")
        sub.add_argument("--env-file", action=_SingleValue, type=Path, help="Файл настроек установки")
        sub.add_argument("--route", action=_SingleValue, choices=["web", "dcc"], help="Маршрут к базе для этого вызова")
        for key, field in command.arguments.model_fields.items():
            option = "--" + key.replace("_", "-")
            hint = "обязательный" if field.is_required() else "необязательный"
            if field.annotation is bool:
                sub.add_argument(option, action=argparse.BooleanOptionalAction, default=argparse.SUPPRESS,
                                 help=hint)
            else:
                sub.add_argument(option, action=_SingleValue, default=argparse.SUPPRESS, help=hint)
    return parser


def _string_option(annotation, value: str) -> bool:
    """Распознать строки и строковые варианты Literal, в том числе необязательные."""
    if annotation in (str, str | None):
        return True
    variants = get_args(annotation) if type(None) in get_args(annotation) else (annotation,)
    return any(get_origin(item) is Literal and value in get_args(item) for item in variants)


def _arguments(command: Command, args: argparse.Namespace) -> dict:
    """Объединить JSON и флаги без переопределения значений и проверить общую модель.

    Имена и идентификаторы остаются строками, даже если состоят из цифр.
    Для списков, чисел и вложенных объектов сначала разбираем JSON.
    В обработчик передаются только аргументы инструмента.
    """
    payload = _read_input(args.input) if args.input is not None else {}
    fields = command.arguments.model_fields
    if payload.keys() - fields.keys():
        raise InputError("Неизвестный параметр в JSON. Проверьте --schema")
    for name, field in fields.items():
        if not hasattr(args, name):
            continue
        if name in payload:
            raise InputError(f"Параметр {name} передан дважды")
        value = getattr(args, name)
        if isinstance(value, str) and not _string_option(field.annotation, value):
            try:
                value = json.loads(value, object_pairs_hook=_unique_keys)
            except ValueError:
                raise InputError(f"Параметр {name} требует значение JSON. Проверьте --schema") from None
        payload[name] = value
    try:
        validated = command.arguments.model_validate(payload)
    except ValidationError as exc:
        # Входные данные могут содержать запросы и реквизиты подключения.
        issues = exc.errors(include_input=False, include_context=False)
        messages = [f"{'.'.join(map(str, issue['loc']))}: {issue['type']}" for issue in issues[:8]]
        raise InputError(", ".join(messages)) from None
    # Вложенные модели нужны обработчикам в типизированном виде.
    return dict(validated)


def _error(code: int, message: str) -> int:
    """Отправить диагностическое сообщение в stderr, оставив stdout для результата."""
    print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
    return code


def main(argv: list[str] | None = None) -> int:
    """Выполнить один вызов CLI или вывести схему без обращения к базе.

    argv содержит аргументы без имени программы. Код 0 означает получение
    ответа, 1 - ошибку выполнения, 2 - ошибку ввода. Результат фоновой задачи
    проверяют отдельно по taskId. Справку и ошибки синтаксиса обрабатывает argparse.
    """
    if argv is None:
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
    args = list(sys.argv[1:] if argv is None else argv)
    # Псевдоним только в позиции команды. UUID задаёт вызывающая сторона,
    # чтобы после потери ответа можно было проверить именно этот запрос.
    if args[:1] == ["--exec"]:
        args[0] = "start_project_export"
    options = _parser().parse_args(args)
    command = commands[options.command]
    if options.schema:
        result = {**command.arguments.model_json_schema(), "additionalProperties": False}
    else:
        try:
            arguments = _arguments(command, options)
            if options.env_file and not options.env_file.is_file():
                raise InputError("Файл настроек не найден")
            env_file = (options.env_file or settings.ENV_FILE).resolve()
            route = {"web": "direct_http", "dcc": "dcc"}.get(options.route)
            with runtime.local_settings(env_file, route):
                result = command.handler(**arguments)
        except InputError as exc:
            return _error(2, str(exc))
        except ToolError as exc:
            return _error(1, str(exc))
        except (ValueError, OSError, sqlite3.Error):
            return _error(1, "Проверьте параметры, настройки подключения и доступ к журналу операций")
    print(json.dumps(result, ensure_ascii=False, indent=None if options.json else 2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
