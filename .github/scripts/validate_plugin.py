#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка metadata.txt и ZIP-пакета QGIS перед публикацией.

Запуск из корня плагина:
    python .github/scripts/validate_plugin.py
    python .github/scripts/validate_plugin.py --zip NL_GISOGD_LenObl.zip

Скрипт использует только стандартную библиотеку и подходит для GitHub Actions.
"""

from __future__ import annotations

import argparse
import configparser
import struct
import sys
import zipfile
from pathlib import Path

REQUIRED = (
    "name",
    "qgisMinimumVersion",
    "qgisMaximumVersion",
    "description",
    "version",
    "author",
    "email",
    "about",
    "homepage",
    "repository",
    "tracker",
    "license",
    "tags",
    "category",
    "icon",
    "experimental",
    "deprecated",
    "server",
)

MAX_ZIP_BYTES = 25 * 1024 * 1024


def fail(message: str, errors: list[str]) -> None:
    errors.append(message)


def png_size(path: Path):
    data = path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def check_metadata(root: Path, expected_version: str, errors: list[str]) -> str:
    metadata = root / "metadata.txt"
    if not metadata.is_file():
        fail("нет metadata.txt", errors)
        return ""
    parser = configparser.ConfigParser()
    try:
        parser.read(metadata, encoding="utf-8")
    except configparser.Error as exc:
        fail(f"metadata.txt не читается: {exc}", errors)
        return ""
    if "general" not in parser:
        fail("в metadata.txt нет секции [general]", errors)
        return ""
    general = parser["general"]
    for key in REQUIRED:
        if not (general.get(key) or "").strip():
            fail(f"metadata.txt: пустое поле {key}", errors)

    name = (general.get("name") or "").strip()
    version = (general.get("version") or "").strip()
    if not name:
        fail("metadata.txt: не задан name", errors)
    if not version:
        fail("metadata.txt: не задан version", errors)
    if expected_version and version != expected_version:
        fail(
            f"версия {version!r} не совпадает с тегом {expected_version!r}",
            errors,
        )

    icon = root / (general.get("icon") or "icon.png")
    if not icon.is_file():
        fail(f"нет иконки {icon}", errors)
    else:
        size = png_size(icon)
        if size is None:
            fail("icon.png не является PNG", errors)
        elif size != (64, 64):
            fail(f"icon.png должен быть 64×64, а он {size[0]}×{size[1]}", errors)

    init_file = root / "__init__.py"
    if not init_file.is_file() or "classFactory" not in init_file.read_text(
        encoding="utf-8"
    ):
        fail("__init__.py не содержит classFactory", errors)

    license_file = root / "LICENSE"
    if not license_file.is_file():
        fail("нет LICENSE", errors)
    else:
        text = license_file.read_text(encoding="utf-8", errors="replace")
        if "GNU GENERAL PUBLIC LICENSE" not in text:
            fail("LICENSE не похож на GPL", errors)

    for required_file in ("README.md", "CHANGELOG.md"):
        if not (root / required_file).is_file():
            fail(f"нет {required_file}", errors)

    return name


def check_zip(path: Path, expected_name: str, errors: list[str]) -> None:
    if not path.is_file():
        fail(f"нет ZIP-файла {path}", errors)
        return
    if path.stat().st_size > MAX_ZIP_BYTES:
        fail("ZIP больше 25 МБ", errors)
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        fail(f"ZIP повреждён: {exc}", errors)
        return

    names = archive.namelist()
    if not names:
        fail("ZIP пуст", errors)
        return
    tops = {name.split("/", 1)[0] for name in names if name}
    if tops != {expected_name}:
        fail(
            f"в ZIP должна быть одна папка {expected_name!r}, а есть {sorted(tops)}",
            errors,
        )
    for required in ("metadata.txt", "__init__.py", "icon.png"):
        if f"{expected_name}/{required}" not in names:
            fail(f"в ZIP нет {expected_name}/{required}", errors)
    bad = [
        name for name in names
        if "__pycache__" in name
        or name.endswith((".pyc", ".pyo"))
        or name.startswith(f"{expected_name}/.git/")
        or name.startswith(f"{expected_name}/.github/")
    ]
    if bad:
        fail(f"в ZIP лишние файлы: {bad[:5]}", errors)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", default="")
    parser.add_argument("--expected-version", default="")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[2]
    errors: list[str] = []
    name = check_metadata(root, args.expected_version, errors)
    if args.zip:
        check_zip(Path(args.zip).resolve(), name or "NL_GISOGD_LenObl", errors)

    if errors:
        print("Проверка не пройдена:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print("Проверка пройдена.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
