"""Modo campo (ticket #18): acesso, lugar, áreas protegidas, declive e export.

O modo campo é **aditivo**: lê o `reaches.geojson` publicado (v4) e produz um
artefato separado, `field.json`, indexado pelo `id` do trecho. Nenhum score,
banda, componente, estatística ou geometria da v4 é recalculado ou alterado.

As funções geométricas aqui são puras e usam só a biblioteca padrão (projeção
equiretangular local), para rodar no job offline e na API web sem shapely.
A entrada OSM é o JSON do Overpass (`out geom`); o DEM entra como um sampler
`(lon, lat) -> elevação (m)` injetado pelo job, o que mantém o cálculo de
declive testável sem rede.
"""

from __future__ import annotations

import math
import statistics
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape, quoteattr

EARTH_RADIUS_M = 6371008.8

# Classes de via que dão acesso físico ao trecho (ticket #18; a issue lista
# track/unclassified/service e o protocolo de campo também usa residential).
ACCESS_HIGHWAYS = ("track", "unclassified", "service", "residential")
ACCESS_LABELS = {
    "track": "trilha/estrada vicinal",
    "unclassified": "estrada não classificada",
    "service": "via de serviço",
    "residential": "rua residencial",
}

PLACE_TYPES = (
    "city",
    "town",
    "village",
    "hamlet",
    "locality",
    "isolated_dwelling",
)
PLACE_LABELS = {
    "city": "cidade",
    "town": "município",
    "village": "vila",
    "hamlet": "povoado",
    "locality": "localidade",
    "isolated_dwelling": "domicílio isolado",
}
MUNICIPALITY_TYPES = ("city", "town")

PROTECTED_CATEGORIES = ("protected_area", "nature_reserve")
PROTECTED_LABELS = {
    "protected_area": "Área protegida",
    "nature_reserve": "Reserva natural",
}

SLOPE_PLANO_MAX = 3.0   # % de declive médio
SLOPE_SUAVE_MAX = 8.0   # % de declive médio

OSM_ATTRIBUTION = "© OpenStreetMap contributors (ODbL 1.0)"
DEM_ATTRIBUTION = "Mapzen Terrain Tiles / SRTM (~30 m) — CC-BY 4.0"


# ---------------------------------------------------------------------------
# Geometria local (equiretangular, suficiente para trechos de ~500 m e
# raios de alguns quilômetros)


def _local_xy(lon: float, lat: float, lon0: float, lat0: float) -> Tuple[float, float]:
    x = math.radians(lon - lon0) * EARTH_RADIUS_M * math.cos(math.radians(lat0))
    y = math.radians(lat - lat0) * EARTH_RADIUS_M
    return x, y


def _lonlat_from_xy(
    x: float, y: float, lon0: float, lat0: float
) -> Tuple[float, float]:
    lon = lon0 + math.degrees(x / (EARTH_RADIUS_M * math.cos(math.radians(lat0))))
    lat = lat0 + math.degrees(y / EARTH_RADIUS_M)
    return lon, lat


def haversine_m(a: Sequence[float], b: Sequence[float]) -> float:
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(min(1.0, h)))


def _round_coord(coord: Sequence[float]) -> List[float]:
    return [round(float(coord[0]), 6), round(float(coord[1]), 6)]


def geometry_parts(geometry: Any) -> List[List[List[float]]]:
    """Normaliza LineString/MultiLineString/Point em listas de coordenadas.

    Aceita também o formato GeoJSON já decodificado. Retorna uma lista de
    partes, cada parte uma lista de [lon, lat].
    """
    if not geometry:
        return []
    if isinstance(geometry, dict):
        gtype = geometry.get("type")
        coords = geometry.get("coordinates")
        if gtype == "LineString":
            return [[list(c) for c in coords or []]]
        if gtype == "MultiLineString":
            return [[list(c) for c in part] for part in coords or []]
        if gtype == "Point":
            return [[list(coords)]] if coords else []
        if gtype == "Polygon":
            return [[list(c) for c in ring] for ring in coords or []]
        if gtype == "MultiPolygon":
            return [
                [list(c) for c in ring]
                for polygon in coords or []
                for ring in polygon
            ]
        raise ValueError(f"geometria não suportada: {gtype}")
    # Já é uma lista de coordenadas (LineString) ou lista de partes.
    if not geometry:
        return []
    first = geometry[0]
    if (
        isinstance(first, (list, tuple))
        and first
        and isinstance(first[0], (int, float))
    ):
        return [[list(c) for c in geometry]]
    return [[list(c) for c in part] for part in geometry]


def _line_vertices(parts: List[List[List[float]]]) -> List[List[float]]:
    return [c for part in parts for c in part]


def _bbox(
    points: Sequence[Sequence[float]], pad: float = 0.0
) -> Tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def _bbox_gap(a, b) -> float:
    """Distância entre dois bboxes (0 se se tocam/sobrepõem)."""
    dx = max(0.0, b[0] - a[2], a[0] - b[2])
    dy = max(0.0, b[1] - a[3], a[1] - b[3])
    return math.hypot(dx, dy)


def _point_segment_distance(
    p: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float]
) -> Tuple[float, Tuple[float, float]]:
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay), (ax, ay)
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    qx, qy = ax + t * dx, ay + t * dy
    return math.hypot(px - qx, py - qy), (qx, qy)


def _orientation(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a, b, p) -> bool:
    eps = 1e-9
    return (
        min(a[0], b[0]) - eps <= p[0] <= max(a[0], b[0]) + eps
        and min(a[1], b[1]) - eps <= p[1] <= max(a[1], b[1]) + eps
    )


def _segments_intersection(a, b, c, d) -> Optional[Tuple[float, float]]:
    """Interseção de dois segmentos (inclui toque nas pontas), ou None."""
    o1 = _orientation(a, b, c)
    o2 = _orientation(a, b, d)
    o3 = _orientation(c, d, a)
    o4 = _orientation(c, d, b)
    eps = 1e-12
    if ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)) and (
        (o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)
    ):
        den = (a[0] - b[0]) * (c[1] - d[1]) - (a[1] - b[1]) * (c[0] - d[0])
        if abs(den) < eps:
            return a
        t = (
            (a[0] - c[0]) * (c[1] - d[1])
            - (a[1] - c[1]) * (c[0] - d[0])
        ) / den
        return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
    if abs(o1) <= eps and _on_segment(a, b, c):
        return c
    if abs(o2) <= eps and _on_segment(a, b, d):
        return d
    if abs(o3) <= eps and _on_segment(c, d, a):
        return a
    if abs(o4) <= eps and _on_segment(c, d, b):
        return b
    return None


def _point_line_distance(
    p: Tuple[float, float], parts: List[List[Tuple[float, float]]]
) -> Tuple[float, Tuple[float, float]]:
    best_d = math.inf
    best_q = p
    for part in parts:
        for a, b in zip(part, part[1:]):
            d, q = _point_segment_distance(p, a, b)
            if d < best_d:
                best_d, best_q = d, q
    return best_d, best_q


def _line_line_distance(
    a_parts: List[List[Tuple[float, float]]],
    b_parts: List[List[Tuple[float, float]]],
) -> Tuple[float, Tuple[float, float], Tuple[float, float]]:
    best_d = math.inf
    best_a = (0.0, 0.0)
    best_b = (0.0, 0.0)
    for apart in a_parts:
        for bpart in b_parts:
            for a1, a2 in zip(apart, apart[1:]):
                for b1, b2 in zip(bpart, bpart[1:]):
                    crossing = _segments_intersection(a1, a2, b1, b2)
                    if crossing is not None:
                        return 0.0, crossing, crossing
                    # distância entre dois segmentos: mínimo dos quatro
                    # ponto→segmento.
                    for p, seg in ((a1, (b1, b2)), (a2, (b1, b2)),
                                   (b1, (a1, a2)), (b2, (a1, a2))):
                        d, q = _point_segment_distance(p, seg[0], seg[1])
                        if d < best_d:
                            best_d = d
                            if p in (a1, a2):
                                best_a, best_b = p, q
                            else:
                                best_a, best_b = q, p
    return best_d, best_a, best_b


def _interpolate_local(
    parts: List[List[List[float]]], lon0: float, lat0: float
) -> Tuple[List[List[Tuple[float, float]]], float]:
    local_parts = [
        [_local_xy(c[0], c[1], lon0, lat0) for c in part]
        for part in parts
    ]
    total = 0.0
    for part in local_parts:
        for a, b in zip(part, part[1:]):
            total += math.hypot(b[0] - a[0], b[1] - a[1])
    return local_parts, total


def _point_at_fraction(
    parts: List[List[List[float]]], fraction: float
) -> Optional[List[float]]:
    """Ponto a uma fração do comprimento (0=início, 1=fim), em [lon, lat]."""
    if not parts:
        return None
    fraction = max(0.0, min(1.0, fraction))
    lon0, lat0 = parts[0][0][0], parts[0][0][1]
    local_parts, total = _interpolate_local(parts, lon0, lat0)
    if total <= 0:
        return _round_coord(parts[0][0])
    target = fraction * total
    walked = 0.0
    for part in local_parts:
        for a, b in zip(part, part[1:]):
            seg = math.hypot(b[0] - a[0], b[1] - a[1])
            if walked + seg >= target and seg > 0:
                t = (target - walked) / seg
                x = a[0] + t * (b[0] - a[0])
                y = a[1] + t * (b[1] - a[1])
                lon, lat = _lonlat_from_xy(x, y, lon0, lat0)
                return [round(lon, 6), round(lat, 6)]
            walked += seg
    return _round_coord(parts[-1][-1])


def _centroid(parts: List[List[List[float]]]) -> Optional[List[float]]:
    pts = _line_vertices(parts)
    if not pts:
        return None
    return [
        round(sum(p[0] for p in pts) / len(pts), 6),
        round(sum(p[1] for p in pts) / len(pts), 6),
    ]


def reach_coords(geometry: Any) -> Dict[str, Optional[List[float]]]:
    """Início, meio, fim e centroide do trecho, em WGS84 [lon, lat]."""
    parts = geometry_parts(geometry)
    return {
        "start": _point_at_fraction(parts, 0.0),
        "middle": _point_at_fraction(parts, 0.5),
        "end": _point_at_fraction(parts, 1.0),
        "centroid": _centroid(parts),
    }


# ---------------------------------------------------------------------------
# Acesso por estrada/trilha


def nearest_access(
    reach_geometry: Any,
    ways: Iterable[Dict[str, Any]],
    *,
    max_distance_m: float = 20_000.0,
) -> Optional[Dict[str, Any]]:
    """Estrada/trilha de acesso mais próxima do trecho.

    `ways` itens: `{"osm_id", "highway", "name", "geometry"}` onde geometry é
    uma lista [lon, lat] (LineString). Só entram as classes de
    `ACCESS_HIGHWAYS`. A distância principal é a menor distância entre a linha
    do trecho e a linha da via; o ponto de acesso é o par mais próximo.
    `centroid_distance_m` é a distância do centroide à mesma via.
    """
    parts = geometry_parts(reach_geometry)
    if not parts:
        return None
    centroid = _centroid(parts)
    if centroid is None:
        return None
    lon0, lat0 = centroid[0], centroid[1]
    reach_local = [
        [_local_xy(c[0], c[1], lon0, lat0) for c in part] for part in parts
    ]
    reach_pts = [p for part in reach_local for p in part]
    if not reach_pts:
        return None
    reach_bbox = _bbox(reach_pts)
    reach_length = sum(
        math.hypot(b[0] - a[0], b[1] - a[1])
        for part in reach_local
        for a, b in zip(part, part[1:])
    )
    centroid_xy = (0.0, 0.0)

    best: Optional[Dict[str, Any]] = None
    best_d = math.inf
    for way in ways:
        highway = str(way.get("highway") or "")
        if highway not in ACCESS_HIGHWAYS:
            continue
        way_parts = geometry_parts(way.get("geometry"))
        if not way_parts:
            continue
        way_local = [
            [_local_xy(c[0], c[1], lon0, lat0) for c in part]
            for part in way_parts
        ]
        way_pts = [p for part in way_local for p in part]
        if not way_pts:
            continue
        # Pré-filtro conservador por bbox: se a via está mais longe que o
        # melhor achado + comprimento do trecho, ela não pode vencer.
        if _bbox_gap(reach_bbox, _bbox(way_pts)) > best_d + reach_length:
            continue
        d_min, p_reach, p_way = _line_line_distance(reach_local, way_local)
        if d_min >= best_d:
            continue
        best_d = d_min
        best = {
            "highway": highway,
            "name": (way.get("name") or None),
            "osm_id": way.get("osm_id"),
            "way_local": way_local,
            "snap_local": p_reach,
            "point_local": p_way,
        }
    if best is None or best_d > max_distance_m:
        return None
    # Distância do centroide até a via escolhida (referência de aproximação).
    d_centroid, _ = _point_line_distance(centroid_xy, best["way_local"])
    snap_lon, snap_lat = _lonlat_from_xy(
        best["snap_local"][0], best["snap_local"][1], lon0, lat0
    )
    access_lon, access_lat = _lonlat_from_xy(
        best["point_local"][0], best["point_local"][1], lon0, lat0
    )
    return {
        "distance_m": round(best_d, 1),
        "centroid_distance_m": round(d_centroid, 1),
        "min_distance_m": round(best_d, 1),
        "highway": best["highway"],
        "highway_label": ACCESS_LABELS.get(best["highway"], best["highway"]),
        "name": best["name"],
        "osm_id": best["osm_id"],
        "point": _round_coord([access_lon, access_lat]),
        "snap": _round_coord([snap_lon, snap_lat]),
        "walk_geometry": [
            _round_coord([snap_lon, snap_lat]),
            _round_coord([access_lon, access_lat]),
        ],
    }


# ---------------------------------------------------------------------------
# Localidades e áreas protegidas


def nearest_place(
    centroid: Sequence[float],
    places: Iterable[Dict[str, Any]],
    *,
    place_types: Sequence[str] = PLACE_TYPES,
    max_distance_m: float = 50_000.0,
) -> Optional[Dict[str, Any]]:
    """Localidade nomeada mais próxima do centroide (WGS84)."""
    best = None
    best_d = math.inf
    for place in places:
        name = (place.get("name") or "").strip()
        ptype = str(place.get("place") or "")
        if not name or ptype not in place_types:
            continue
        point = place.get("point")
        if not point or len(point) < 2:
            continue
        d = haversine_m(centroid, point)
        if d < best_d and d <= max_distance_m:
            best_d = d
            best = {
                "name": name,
                "type": ptype,
                "type_label": PLACE_LABELS.get(ptype, ptype),
                "distance_m": round(d, 1),
                "point": _round_coord(point),
                "osm_id": place.get("osm_id"),
            }
    return best


def _point_in_ring(point: Sequence[float], ring: Sequence[Sequence[float]]) -> bool:
    """Ray casting em lon/lat; anel pode vir aberto (fecha implicitamente)."""
    if len(ring) < 3:
        return False
    x, y = point[0], point[1]
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y):
            x_cross = (xj - xi) * (y - yi) / (yj - yi + 1e-30) + xi
            if x < x_cross:
                inside = not inside
        j = i
    return inside


def protected_areas_near(
    reach_geometry: Any,
    areas: Iterable[Dict[str, Any]],
    *,
    max_distance_m: float = 2_000.0,
) -> List[Dict[str, Any]]:
    """Áreas protegidas que contêm ou ficam a `max_distance_m` do trecho.

    Cada área tem `rings` (lista de anéis/linhas). A interseção é aproximada
    pelo centroide/vertices dentro do anel e pela distância às bordas — enough
    para o aviso de campo, não para cálculo de área.
    """
    parts = geometry_parts(reach_geometry)
    if not parts:
        return []
    pts = _line_vertices(parts)
    centroid = _centroid(parts)
    out: List[Dict[str, Any]] = []
    for area in areas:
        rings = area.get("rings") or []
        if not rings:
            continue
        inside = bool(
            centroid
            and any(_point_in_ring(centroid, ring) for ring in rings)
        ) or any(_point_in_ring(p, ring) for p in pts for ring in rings)
        d = 0.0
        if not inside:
            d = min(
                (line_line_distance_m(parts, [ring]) for ring in rings),
                default=math.inf,
            )
        if not inside and d > max_distance_m:
            continue
        category = area.get("category") or "protected_area"
        out.append({
            "osm_type": area.get("osm_type"),
            "osm_id": area.get("osm_id"),
            "name": area.get("name") or None,
            "label": PROTECTED_LABELS.get(category, "Área protegida"),
            "category": category,
            "protect_class": area.get("protect_class"),
            "inside": inside,
            "distance_m": round(d, 1),
        })
    out.sort(key=lambda a: (a["distance_m"], a.get("name") or ""))
    return out


def line_line_distance_m(a_geom: Any, b_geom: Any) -> float:
    """Distância mínima entre duas geometrias de linha (metros)."""
    a_parts = geometry_parts(a_geom)
    b_parts = geometry_parts(b_geom)
    if not a_parts or not b_parts:
        return math.inf
    lon0, lat0 = a_parts[0][0][0], a_parts[0][0][1]
    a_local = [[_local_xy(c[0], c[1], lon0, lat0) for c in p] for p in a_parts]
    b_local = [[_local_xy(c[0], c[1], lon0, lat0) for c in p] for p in b_parts]
    d, _, _ = _line_line_distance(a_local, b_local)
    return d


# ---------------------------------------------------------------------------
# Declive (DEM injetado)


def slope_class(mean_pct: float) -> str:
    if mean_pct < SLOPE_PLANO_MAX:
        return "plano"
    if mean_pct < SLOPE_SUAVE_MAX:
        return "suave"
    return "ingreme"


def slope_profile(
    geometry: Any,
    sampler: Optional[Callable[[float, float], Optional[float]]],
    *,
    step_m: float = 25.0,
) -> Dict[str, Any]:
    """Perfil de declive ao longo da linha, amostrando o DEM a cada `step_m`.

    `sampler(lon, lat)` devolve elevação em metros ou None. Sem DEM (ou sem
    amostras suficientes), retorna `status="unavailable"` e
    `pending_ticket=24`, sem inventar declive.
    """
    if sampler is None:
        return {
            "status": "unavailable",
            "reason": "dem_unavailable",
            "pending_ticket": 24,
            "step_m": step_m,
        }
    parts = geometry_parts(geometry)
    if not parts:
        return {
            "status": "unavailable",
            "reason": "no_geometry",
            "pending_ticket": 24,
            "step_m": step_m,
        }
    lon0, lat0 = parts[0][0][0], parts[0][0][1]
    local_parts, total = _interpolate_local(parts, lon0, lat0)
    if total <= 0:
        return {
            "status": "unavailable",
            "reason": "zero_length",
            "pending_ticket": 24,
            "step_m": step_m,
        }
    # Amostra ao longo de cada parte (trechos são LineStrings de ~500 m).
    samples: List[Tuple[float, float]] = []
    walked = 0.0
    for part in local_parts:
        for a, b in zip(part, part[1:]):
            seg = math.hypot(b[0] - a[0], b[1] - a[1])
            if seg <= 0:
                continue
            n = max(1, int(math.ceil(seg / step_m)))
            for k in range(n):
                t = k / n
                x = a[0] + t * (b[0] - a[0])
                y = a[1] + t * (b[1] - a[1])
                lon, lat = _lonlat_from_xy(x, y, lon0, lat0)
                z = sampler(lon, lat)
                if z is not None and math.isfinite(float(z)):
                    samples.append((walked + t * seg, float(z)))
            walked += seg
    # Fecha com o último ponto.
    last = local_parts[-1][-1]
    lon, lat = _lonlat_from_xy(last[0], last[1], lon0, lat0)
    z = sampler(lon, lat)
    if z is not None and math.isfinite(float(z)):
        samples.append((total, float(z)))

    if len(samples) < 2:
        return {
            "status": "unavailable",
            "reason": "dem_missing",
            "pending_ticket": 24,
            "step_m": step_m,
            "n_samples": len(samples),
        }
    grades = []
    for (d1, z1), (d2, z2) in zip(samples, samples[1:]):
        run = d2 - d1
        if run <= 0:
            continue
        grades.append(abs(z2 - z1) / run * 100.0)
    if not grades:
        return {
            "status": "unavailable",
            "reason": "dem_missing",
            "pending_ticket": 24,
            "step_m": step_m,
            "n_samples": len(samples),
        }
    # O DEM ~30 m pode ter descontinuidade de tile/edificação em um único
    # par de amostras. A mediana é o declive dominante (usado na classe); a
    # média e o pico bruto ficam publicados para transparência.
    median_pct = round(statistics.median(grades), 1)
    mean_pct = round(sum(grades) / len(grades), 1)
    elevation_start = samples[0][1]
    elevation_end = samples[-1][1]
    elevations = [z for _, z in samples]
    return {
        "status": "ok",
        "median_pct": median_pct,
        "mean_pct": mean_pct,
        "max_pct": round(max(grades), 1),
        "class": slope_class(median_pct),
        "elevation_start_m": round(elevation_start, 1),
        "elevation_end_m": round(elevation_end, 1),
        "elevation_min_m": round(min(elevations), 1),
        "elevation_max_m": round(max(elevations), 1),
        "n_samples": len(samples),
        "step_m": step_m,
        "source": "dem_30m",
    }


def access_slope(
    access: Optional[Dict[str, Any]],
    sampler: Optional[Callable[[float, float], Optional[float]]],
) -> Optional[Dict[str, Any]]:
    """Declive do caminho reto entre o ponto de acesso e o trecho."""
    if not access or not access.get("snap") or not access.get("point"):
        return None
    line = {
        "type": "LineString",
        "coordinates": [access["snap"], access["point"]],
    }
    prof = slope_profile(line, sampler)
    if prof.get("status") != "ok":
        return {
            "status": "unavailable",
            "reason": prof.get("reason", "dem_unavailable"),
            "pending_ticket": 24,
        }
    return {
        "status": "ok",
        "median_pct": prof["median_pct"],
        "mean_pct": prof["mean_pct"],
        "max_pct": prof["max_pct"],
        "class": prof["class"],
        "length_m": round(haversine_m(access["snap"], access["point"]), 1),
        "elevation_start_m": prof["elevation_start_m"],
        "elevation_end_m": prof["elevation_end_m"],
    }


# ---------------------------------------------------------------------------
# Leitura do OSM (Overpass `out geom`)


def parse_overpass(
    elements: Iterable[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Separa ways de acesso, localidades e áreas protegidas do OSM."""
    ways: List[Dict[str, Any]] = []
    places: List[Dict[str, Any]] = []
    protected: List[Dict[str, Any]] = []

    for el in elements:
        tags = el.get("tags") or {}
        etype = el.get("type")
        osm_id = el.get("id")
        if etype == "node":
            place = tags.get("place")
            if place in PLACE_TYPES and tags.get("name"):
                lat = el.get("lat")
                lon = el.get("lon")
                if lat is not None and lon is not None:
                    places.append({
                        "osm_id": osm_id,
                        "name": tags.get("name"),
                        "place": place,
                        "point": [lon, lat],
                    })
            continue

        geometry = el.get("geometry")
        if etype == "way" and geometry:
            coords = [[p["lon"], p["lat"]] for p in geometry]
            highway = tags.get("highway")
            if highway in ACCESS_HIGHWAYS:
                ways.append({
                    "osm_id": osm_id,
                    "highway": highway,
                    "name": tags.get("name"),
                    "geometry": coords,
                })
            category = None
            if tags.get("boundary") == "protected_area":
                category = "protected_area"
            elif tags.get("leisure") == "nature_reserve":
                category = "nature_reserve"
            if category:
                protected.append({
                    "osm_type": "way",
                    "osm_id": osm_id,
                    "name": tags.get("name"),
                    "category": category,
                    "protect_class": tags.get("protect_class"),
                    "rings": [coords],
                })
            continue

        # Relação: as geometrias dos membros vêm em `members[].geometry`.
        if etype == "relation":
            category = None
            if tags.get("boundary") == "protected_area":
                category = "protected_area"
            elif tags.get("leisure") == "nature_reserve":
                category = "nature_reserve"
            if not category:
                continue
            rings = []
            for member in el.get("members") or []:
                mg = member.get("geometry")
                if not mg:
                    continue
                rings.append([[p["lon"], p["lat"]] for p in mg])
            if rings:
                protected.append({
                    "osm_type": "relation",
                    "osm_id": osm_id,
                    "name": tags.get("name"),
                    "category": category,
                    "protect_class": tags.get("protect_class"),
                    "rings": rings,
                })
    return {"ways": ways, "places": places, "protected": protected}


# ---------------------------------------------------------------------------
# Montagem do artefato


def _field_reach(
    feature: Dict[str, Any],
    ways: List[Dict[str, Any]],
    places: List[Dict[str, Any]],
    protected: List[Dict[str, Any]],
    sampler: Optional[Callable[[float, float], Optional[float]]],
    *,
    access_max_m: float,
    protected_max_m: float,
) -> Dict[str, Any]:
    geometry = feature.get("geometry") or {}
    coords = reach_coords(geometry)
    access = nearest_access(geometry, ways, max_distance_m=access_max_m)
    centroid = coords.get("centroid") or [0.0, 0.0]
    place = nearest_place(centroid, places)
    municipality = nearest_place(
        centroid, places, place_types=MUNICIPALITY_TYPES, max_distance_m=80_000
    )
    areas = protected_areas_near(
        geometry, protected, max_distance_m=protected_max_m
    )
    slope = slope_profile(geometry, sampler)
    access["slope"] = access_slope(access, sampler) if access else None
    return {
        "coords": coords,
        "access": access,
        "place": place,
        "municipality": municipality,
        "protected_areas": areas,
        "slope": slope,
    }


def build_field_payload(
    reaches_fc: Dict[str, Any],
    osm_elements: Iterable[Dict[str, Any]],
    *,
    basin: str,
    version: str,
    dem_sampler: Optional[Callable[[float, float], Optional[float]]] = None,
    generated_at: Optional[str] = None,
    osm_meta: Optional[Dict[str, Any]] = None,
    dem_meta: Optional[Dict[str, Any]] = None,
    access_max_m: float = 20_000.0,
    protected_max_m: float = 2_000.0,
) -> Dict[str, Any]:
    """Monta o `field.json` aditivo a partir do GeoJSON e dos dados OSM/DEM."""
    parsed = parse_overpass(osm_elements)
    reaches: Dict[str, Any] = {}
    methods_version = None
    for feature in reaches_fc.get("features") or []:
        props = feature.get("properties") or {}
        rid = props.get("id")
        if not rid:
            continue
        if methods_version is None:
            methods_version = props.get("methods_version")
        reaches[rid] = _field_reach(
            feature,
            parsed["ways"],
            parsed["places"],
            parsed["protected"],
            dem_sampler,
            access_max_m=access_max_m,
            protected_max_m=protected_max_m,
        )

    slope_ok = sum(
        1 for r in reaches.values() if r.get("slope", {}).get("status") == "ok"
    )
    access_ok = sum(1 for r in reaches.values() if r.get("access"))
    place_ok = sum(1 for r in reaches.values() if r.get("place"))
    protected_ok = sum(
        1 for r in reaches.values() if r.get("protected_areas")
    )
    dem_status = "ok" if slope_ok else "unavailable"
    osm_meta = dict(osm_meta or {})
    dem_meta = dict(dem_meta or {})
    return {
        "schema_version": 1,
        "kind": "orbee-field-mode",
        "basin": basin,
        "version": version,
        "methods_version": methods_version,
        "generated_at": generated_at or datetime.now(timezone.utc).isoformat(),
        "sources": {
            "osm": {
                "url": osm_meta.get("url", "https://www.openstreetmap.org"),
                "queried_at": osm_meta.get("queried_at"),
                "timestamp_osm_base": osm_meta.get("timestamp_osm_base"),
                "license": "ODbL 1.0",
                "attribution": OSM_ATTRIBUTION,
                "classes": list(ACCESS_HIGHWAYS),
                "place_types": list(PLACE_TYPES),
                "protected_categories": list(PROTECTED_CATEGORIES),
            },
            "dem": {
                "name": dem_meta.get("name", "Mapzen Terrain Tiles (Terrarium)"),
                "url": dem_meta.get("url", "https://registry.opendata.aws/terrain-tiles/"),
                "attribution": DEM_ATTRIBUTION,
                "license": dem_meta.get("license", "CC-BY 4.0"),
                "zoom": dem_meta.get("zoom"),
                "status": dem_status,
                "pending_ticket": None if dem_status == "ok" else 24,
            },
        },
        "methods": {
            "access": {
                "highway_classes": list(ACCESS_HIGHWAYS),
                "distance_definition": (
                    "caminhada do ponto da via mais próxima do centroide até o "
                    "ponto correspondente do trecho; min_distance_m é a menor "
                    "distância entre as linhas"
                ),
                "max_search_m": access_max_m,
            },
            "place": {
                "types": list(PLACE_TYPES),
                "distance_definition": "haversine do centroide ao nó place",
            },
            "protected_areas": {
                "categories": list(PROTECTED_CATEGORIES),
                "max_distance_m": protected_max_m,
                "definition": (
                    "contém o trecho (inside=true) ou borda a até "
                    f"{int(protected_max_m)} m"
                ),
            },
            "slope": {
                "source": "DEM ~30 m (Mapzen Terrarium/SRTM)",
                "step_m": 25,
                "mean_definition": (
                    "mediana de |Δz|/Δd ao longo do trecho (declive "
                    "dominante); média e pico bruto também publicados"
                ),
                "classes": {
                    "plano": f"< {SLOPE_PLANO_MAX:.0f}%",
                    "suave": f"{SLOPE_PLANO_MAX:.0f}–{SLOPE_SUAVE_MAX:.0f}%",
                    "ingreme": f"≥ {SLOPE_SUAVE_MAX:.0f}%",
                },
                "fallback": "sem DEM, slope.status=unavailable e pending_ticket=24",
            },
            "exports": {
                "gpx": "GPX 1.1 com waypoints início/meio/fim/centroide/acesso",
                "geojson": (
                    "FeatureCollection com a geometria do trecho e apenas os "
                    "campos de campo (sem score/banda)"
                ),
            },
        },
        "counts": {
            "reaches": len(reaches),
            "with_access": access_ok,
            "with_place": place_ok,
            "with_protected_area": protected_ok,
            "with_slope": slope_ok,
        },
        "attribution": f"{OSM_ATTRIBUTION}; DEM: {DEM_ATTRIBUTION}",
        "reaches": reaches,
    }


# ---------------------------------------------------------------------------
# Export GPX / GeoJSON de campo (sem score/banda — o kit é cego à banda)


def _export_properties(
    feature: Dict[str, Any],
    field_reach: Dict[str, Any],
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    p = feature.get("properties") or {}
    meta = meta or {}
    return {
        "id": p.get("id"),
        "kind": "orbee-field-reach",
        "river": p.get("river"),
        "length_m": p.get("length_m"),
        "coords": field_reach.get("coords") or reach_coords(feature.get("geometry")),
        "access": field_reach.get("access"),
        "place": field_reach.get("place"),
        "municipality": field_reach.get("municipality"),
        "protected_areas": field_reach.get("protected_areas") or [],
        "slope": field_reach.get("slope"),
        "generated_at": meta.get("generated_at"),
        "attribution": meta.get("attribution")
        or f"{OSM_ATTRIBUTION}; DEM: {DEM_ATTRIBUTION}",
    }


def field_geojson(
    feature: Dict[str, Any],
    field_reach: Dict[str, Any],
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """GeoJSON de campo de um trecho (sem score, banda ou stats)."""
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": _export_properties(feature, field_reach, meta),
            "geometry": feature.get("geometry"),
        }],
    }


def _access_description(field_reach: Dict[str, Any]) -> str:
    access = field_reach.get("access") or {}
    place = field_reach.get("place") or {}
    slope = field_reach.get("slope") or {}
    bits = []
    if access:
        label = access.get("highway_label") or access.get("highway")
        name = access.get("name")
        dist = access.get("distance_m")
        if name:
            label = f"{label} ({name})"
        bits.append(
            f"Acesso: {label} a {dist:.0f} m" if isinstance(dist, (int, float))
            else f"Acesso: {label}"
        )
    if place:
        bits.append(f"Localidade: {place.get('name')}")
    if slope.get("status") == "ok":
        pct = slope.get("median_pct", slope.get("mean_pct"))
        bits.append(f"Declive dominante: {pct}% ({slope.get('class')})")
    elif slope:
        bits.append("Declive: DEM indisponível (pendente #24)")
    return "; ".join(bits)


def field_gpx(
    feature: Dict[str, Any],
    field_reach: Dict[str, Any],
    meta: Optional[Dict[str, Any]] = None,
) -> str:
    """GPX 1.1 de campo do trecho, com waypoints e track.

    O GPX não leva banda, score, rank nem stats — só navegação e medição.
    """
    meta = meta or {}
    p = feature.get("properties") or {}
    rid = str(p.get("id") or "trecho")
    river = str(p.get("river") or "rio")
    coords = field_reach.get("coords") or reach_coords(feature.get("geometry"))
    access = field_reach.get("access") or {}
    desc = escape(_access_description(field_reach))
    now = meta.get("generated_at") or datetime.now(timezone.utc).isoformat()
    parts = geometry_parts(feature.get("geometry"))
    track_points = [c for part in parts for c in part]

    waypoints = []
    for label, key in (
        ("Início", "start"),
        ("Meio", "middle"),
        ("Fim", "end"),
        ("Centroide", "centroid"),
    ):
        pt = coords.get(key)
        if pt:
            waypoints.append((label, pt, desc))
    if access.get("point"):
        waypoints.append(("Acesso", access["point"], desc))

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<gpx version="1.1" creator="OrBee.Online" '
        'xmlns="http://www.topografix.com/GPX/1/1" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xsi:schemaLocation="http://www.topografix.com/GPX/1/1 '
        'http://www.topografix.com/GPX/1/1/gpx.xsd">',
        "  <metadata>",
        f"    <name>{escape(f'OrBee trecho {rid}')}</name>",
        f"    <desc>{desc}</desc>",
        f"    <time>{escape(now)}</time>",
        "  </metadata>",
    ]
    for label, pt, wdesc in waypoints:
        lines.append(
            f"  <wpt lat={quoteattr(str(pt[1]))} lon={quoteattr(str(pt[0]))}>"
            f"<name>{escape(label)}</name><desc>{escape(wdesc)}</desc>"
            "</wpt>"
        )
    lines.append("  <trk>")
    lines.append(f"    <name>{escape(f'{rid} ({river})')}</name>")
    lines.append(f"    <desc>{desc}</desc>")
    lines.append("    <trkseg>")
    for pt in track_points:
        lines.append(
            f"      <trkpt lat={quoteattr(str(pt[1]))} lon={quoteattr(str(pt[0]))}/>"
        )
    lines.append("    </trkseg>")
    lines.append("  </trk>")
    lines.append("</gpx>")
    return "\n".join(lines) + "\n"
