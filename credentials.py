# -*- coding: utf-8 -*-
"""Открытая учётная запись GeoServer портала, загружаемая во время работы.

Портал сам публикует её в открытом каталоге слоёв (/api/layers/7) и отдаёт
любому посетителю. Плагин не хранит учётные данные в исходном коде: он один
раз получает их из публичного каталога и кеширует. Это учётная запись только
для чтения открытых данных.
"""

from __future__ import annotations

import base64
import threading

import requests

from . import config

_lock = threading.Lock()
_cache = None


class CredentialsError(Exception):
    """Не удалось получить открытую учётную запись портала."""


def _fetch():
    response = requests.get(
        config.CATALOG_URL,
        headers={
            "User-Agent": config.USER_AGENT,
            "Accept": "application/json, text/plain, */*",
        },
        timeout=config.REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    layers = response.json()
    for layer in layers:
        login = layer.get("serviceLogin")
        value = layer.get("servicePassword")
        if login and value:
            return login, value
    raise CredentialsError(
        "каталог портала не содержит открытой учётной записи GeoServer"
    )


def get_credentials():
    """Логин и пароль открытой учётной записи GeoServer (с кешем)."""
    global _cache
    with _lock:
        if _cache is None:
            try:
                _cache = _fetch()
            except (requests.RequestException, ValueError, TypeError) as exc:
                raise CredentialsError(
                    "не удалось получить доступ к каталогу портала: "
                    f"{exc}"
                ) from exc
        return _cache


def authorization_header() -> str:
    """Значение заголовка Authorization (Basic) для запросов WFS."""
    login, value = get_credentials()
    encoded = base64.b64encode(
        f"{login}:{value}".encode("utf-8")
    ).decode("ascii")
    return "Basic " + encoded
