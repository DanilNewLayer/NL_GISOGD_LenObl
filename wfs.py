# -*- coding: utf-8 -*-
"""WFS-выборка ГИСОГД ЛО по охвату (имитация «поиска в полигоне»).

Портал ищет объекты тем же запросом WFS 1.1.0 «Intersects» с фильтром по
полигону. GetFeature требует Basic-авторизацию (открытая учётная запись
портала), а GetCapabilities и DescribeFeatureType публичны. Плотные фрагменты
дробятся адаптивно, чтобы не упереться в лимит объектов на запрос.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

import requests

from . import config, credentials
from .catalog import Layer

BBox = Tuple[float, float, float, float]


class WfsError(Exception):
    pass


HEADERS = {
    "User-Agent": config.USER_AGENT,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
    "Referer": config.SITE_URL,
    "Origin": config.API_BASE,
}


# --------------------------------------------------------------------------
# CQL → OGC. В каталоге портала встречается простой фильтр «docgd_actuality = true».
# --------------------------------------------------------------------------

def _value_literal(value: str) -> str:
    value = value.strip()
    lowered = value.lower()
    if lowered in ("true", "false"):
        return lowered
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _clause_ogc(expr: str) -> str:
    match = re.match(r"^\s*([A-Za-z_][\w]*)\s*(=|!=|>=|<=|>|<)\s*(.+?)\s*$", expr)
    if not match:
        return ""
    field, op, value = match.group(1), match.group(2), match.group(3)
    op_tag = {
        "=": "PropertyIsEqualTo",
        "!=": "PropertyIsNotEqualTo",
        ">": "PropertyIsGreaterThan",
        "<": "PropertyIsLessThan",
        ">=": "PropertyIsGreaterThanOrEqualTo",
        "<=": "PropertyIsLessThanOrEqualTo",
    }.get(op, "PropertyIsEqualTo")
    return (
        f"<ogc:{op_tag}>"
        f"<ogc:PropertyName>{field}</ogc:PropertyName>"
        f"<ogc:Literal>{_value_literal(value)}</ogc:Literal>"
        f"</ogc:{op_tag}>"
    )


def cql_to_ogc(cql: Optional[str]) -> str:
    """Переводит простой CQL-фильтр слоя в OGC-Filter XML."""
    if not cql or not cql.strip():
        return ""
    parts = re.split(r"\s+(AND|OR)\s+", cql.strip(), flags=re.IGNORECASE)
    exprs = [parts[0]]
    ops: List[str] = []
    for i in range(1, len(parts), 2):
        ops.append(parts[i].upper())
        exprs.append(parts[i + 1])
    clauses = [_clause_ogc(expr) for expr in exprs]
    if not ops:
        return clauses[0]
    result = clauses[0]
    for op, clause in zip(ops, clauses[1:]):
        tag = "And" if op == "AND" else "Or"
        result = f"<ogc:{tag}>{result}{clause}</ogc:{tag}>"
    return result


# --------------------------------------------------------------------------
# XML-запрос GetFeature
# --------------------------------------------------------------------------

def _ring_poslist(bbox: BBox) -> str:
    xmin, ymin, xmax, ymax = bbox
    return " ".join(
        f"{value:.6f}"
        for value in (
            xmin, ymin, xmax, ymin, xmax, ymax, xmin, ymax, xmin, ymin,
        )
    )


def build_getfeature_xml(
    type_name: str,
    geometry_field: str,
    bbox: BBox,
    max_features: int,
    cql_filter: Optional[str] = None,
) -> str:
    extra = cql_to_ogc(cql_filter)
    ring = _ring_poslist(bbox)
    return f"""<wfs:GetFeature xmlns:gml="http://www.opengis.net/gml"
xmlns:ogc="http://www.opengis.net/ogc"
xmlns:wfs="http://www.opengis.net/wfs"
xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
xsi:schemaLocation="http://www.opengis.net/wfs ../wfs/1.1.0/WFS.xsd"
service="WFS" maxFeatures="{max_features}" outputFormat="application/json"
version="1.1.0">
<wfs:Query typeName="{type_name}" srsName="EPSG:3857">
<ogc:Filter>
<ogc:And>
<Intersects>
<PropertyName>{geometry_field}</PropertyName>
<gml:Polygon>
<gml:exterior>
<gml:LinearRing>
<gml:posList srsDimension="2">{ring}</gml:posList>
</gml:LinearRing>
</gml:exterior>
</gml:Polygon>
</Intersects>
{extra}
</ogc:And>
</ogc:Filter>
</wfs:Query>
</wfs:GetFeature>"""


def split_bbox(bbox: BBox) -> List[BBox]:
    xmin, ymin, xmax, ymax = bbox
    mid_x = (xmin + xmax) / 2.0
    mid_y = (ymin + ymax) / 2.0
    return [
        (xmin, ymin, mid_x, mid_y),
        (mid_x, ymin, xmax, mid_y),
        (xmin, mid_y, mid_x, ymax),
        (mid_x, mid_y, xmax, ymax),
    ]


def feature_key(feature: dict) -> Tuple[str, str]:
    props = feature.get("properties") or {}
    for key in ("id", "globalid"):
        value = props.get(key)
        if value is not None:
            return (key, str(value))
    feature_id = feature.get("id")
    if feature_id is not None:
        return ("fid", str(feature_id))
    payload = json.dumps(
        [feature.get("geometry"), props],
        sort_keys=True,
        ensure_ascii=False,
    )
    return ("hash", hashlib.sha256(payload.encode("utf-8")).hexdigest())


# --------------------------------------------------------------------------
# Клиент
# --------------------------------------------------------------------------

class WfsClient:
    """Потокобезопасный клиент WFS: у каждого потока своя Session."""

    def __init__(self, timeout: int = None):
        self.timeout = timeout or config.REQUEST_TIMEOUT
        self._local = threading.local()
        self._geom_lock = threading.Lock()
        self._geom_cache: Dict[str, str] = {}

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update(HEADERS)
            self._local.session = session
        return session

    def geometry_field(self, type_name: str) -> str:
        """Определяет имя поля геометрии (обычно ``geom``) через DescribeFeatureType."""
        with self._geom_lock:
            cached = self._geom_cache.get(type_name)
        if cached:
            return cached
        field = config.GEOMETRY_FIELD
        url = (
            config.WFS_URL
            + "?service=wfs&version=2.0.0&request=DescribeFeatureType"
            + f"&outputFormat=application/json&typeName={type_name}"
        )
        try:
            response = self._session().get(url, timeout=30, verify=True)
            if response.status_code == 200:
                payload = response.json()
                feature_types = payload.get("featureTypes") or []
                if feature_types:
                    for prop in feature_types[0].get("properties", []):
                        if "gml" in (prop.get("type") or "").lower():
                            field = prop.get("name") or field
                            break
        except (requests.RequestException, ValueError, TypeError):
            field = config.GEOMETRY_FIELD
        with self._geom_lock:
            self._geom_cache[type_name] = field
        return field

    def fetch(
        self,
        layer: Layer,
        bbox: BBox,
        count: int = None,
        geometry_field: Optional[str] = None,
    ) -> Tuple[List[dict], int]:
        count = count or config.FEATURE_LIMIT
        geom = geometry_field or self.geometry_field(layer.name)
        xml = build_getfeature_xml(
            layer.name, geom, bbox, count, layer.cql_filter
        )
        try:
            auth = credentials.authorization_header()
        except credentials.CredentialsError as exc:
            raise WfsError(str(exc)) from exc
        error = None
        for _attempt in range(2):
            try:
                response = self._session().post(
                    config.WFS_URL,
                    data=xml.encode("utf-8"),
                    headers={
                        "Content-Type": "application/xml",
                        "Authorization": auth,
                    },
                    timeout=self.timeout,
                    verify=True,
                )
                if response.status_code == 401:
                    raise WfsError(
                        "WFS вернул 401: авторизация GeoServer недоступна"
                    )
                if response.status_code != 200:
                    snippet = response.text[:200].replace("\n", " ")
                    raise WfsError(f"WFS HTTP {response.status_code}: {snippet}")
                data = response.json()
                features = data.get("features") or []
                matched = data.get("numberMatched")
                if matched is None:
                    matched = data.get("totalFeatures")
                if matched is None:
                    matched = len(features)
                return features, int(matched)
            except (requests.RequestException, ValueError, WfsError) as exc:
                error = exc
        raise WfsError(str(error) if error else "не удалось запросить WFS")


# --------------------------------------------------------------------------
# Адаптивное дробление
# --------------------------------------------------------------------------

@dataclass
class TileResult:
    features: List[dict] = field(default_factory=list)
    requests: int = 0
    capped_tiles: int = 0
    incomplete: bool = False
    errors: List[str] = field(default_factory=list)

    def summary(self) -> str:
        parts = [f"{len(self.features)} объектов", f"{self.requests} запросов"]
        if self.capped_tiles:
            parts.append(f"{self.capped_tiles} плотных фрагментов")
        if self.incomplete:
            parts.append("охват сокращён")
        return ", ".join(parts)


def fetch_layer(
    client: WfsClient,
    layer: Layer,
    bbox: BBox,
    on_progress: Optional[Callable[[int, int, int], None]] = None,
) -> TileResult:
    """Скачивает слой фрагментами, дробит плотные фрагменты, дедуплицирует."""
    result = TileResult()
    geometry_field = client.geometry_field(layer.name)
    queue: List[Tuple[BBox, int]] = [(tuple(bbox), 0)]
    seen: Dict[Tuple[str, str], dict] = {}

    with ThreadPoolExecutor(max_workers=config.WORKERS) as pool:
        while queue:
            if result.requests >= config.MAX_REQUESTS_PER_LAYER:
                result.incomplete = True
                break
            wave = queue[: config.WORKERS]
            del queue[: config.WORKERS]
            futures = {
                pool.submit(
                    client.fetch, layer, tile, config.FEATURE_LIMIT, geometry_field
                ): (tile, depth)
                for tile, depth in wave
            }
            for future in as_completed(futures):
                tile, depth = futures[future]
                result.requests += 1
                try:
                    features, matched = future.result()
                except WfsError as exc:
                    message = str(exc)
                    if message not in result.errors:
                        result.errors.append(message)
                    continue
                for feature in features:
                    key = feature_key(feature)
                    if key not in seen:
                        seen[key] = feature

                capped = (
                    len(features) >= config.SPLIT_THRESHOLD
                    or matched > len(features)
                )
                xmin, ymin, xmax, ymax = tile
                can_split = (
                    depth < config.MAX_DEPTH
                    and (xmax - xmin) > config.MIN_TILE_SIZE
                    and (ymax - ymin) > config.MIN_TILE_SIZE
                )
                if capped:
                    result.capped_tiles += 1
                    if can_split:
                        queue.extend(
                            (part, depth + 1) for part in split_bbox(tile)
                        )
                    else:
                        result.incomplete = True

                if on_progress is not None:
                    on_progress(result.requests, len(queue), len(seen))

    result.features = list(seen.values())
    return result
