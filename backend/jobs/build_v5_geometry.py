#!/usr/bin/env python3
"""Build da v5-geometria (ticket #20, Fase 2).

Integra o prefactor ripário (#19) ao build publicado:
- hidrografia ANA/BHO 1:250.000 como base e OSM como fallback/verificação;
- trechos de ~500 m na bacia inteira (cobertura) e um piloto pontuado
  (baixo Taquari + afluentes) com estatísticas Sentinel-2 reais;
- buffer variável pela largura medida no OSM (``waterway=riverbank`` /
  ``natural=water`` / ``water``) e fallback fixo de 200 m;
- HAND do Copernicus DEM GLO-30 (30 m) e máscaras de água/urbano/estrada/
  infraestrutura (OSM; MapBiomas opcional por ``--mapbiomas``);
- relatório de cobertura, ablação v4×v5-geometria e gate V14.

A v4 não é tocada: o build lê a v4 apenas para a ablação e grava em
``v5-geometria``. Sem rede, use ``--synthetic N`` (contrato/testes) ou
``--no-s2`` (publica máscaras e cobertura, sem estatísticas inventadas).

Uso real (dados já preparados por ``/tmp/orbee-jobs/geometry/prep.py``):

    /tmp/orbee-jobs/bin/python backend/jobs/build_v5_geometry.py \
      --basin taquari --workers 2 --publish

Uso sintético (testes, sem geo/rede):

    python backend/jobs/build_v5_geometry.py --synthetic 12 --out /tmp/v5
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import random
import re
import shutil
import sys
import tempfile
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# Shapely 2.2 avisa em cada reprojeção; o job faz milhares e o ruído esconde
# progresso/erros. O comportamento (shapely.ops.transform) é o mesmo.
warnings.filterwarnings("ignore", category=DeprecationWarning)

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

METHODS_VERSION = "v5-geometria-2026-11"
FALLBACK_BUFFER_M = 200.0
DEFAULT_HAND_M = 5.0
DEM_RESOLUTION_M = 30.0
STATS_RESOLUTION_M = 10.0
DEFAULT_PILOT_BBOX = (-52.70, -29.95, -51.65, -29.05)
DEFAULT_CACHE = Path.home() / ".cache" / "orbee-jobs" / "geometry"

WINDOWS = {
    "baseline": ("2023-06-01", "2023-08-31"),
    "pre": ("2024-01-01", "2024-03-31"),
    "pos": ("2024-06-01", "2024-08-31"),
    "regen_2025": ("2025-06-01", "2025-08-31"),
    "regen": ("2026-06-01", "2026-08-31"),
}

MAIN_STEM_NAMES = ("rio taquari", "rio das antas")
PRIORITY_TRIBUTARIES = (
    "rio forqueta", "rio pardinho", "rio turvo", "rio carreiro",
    "rio guaporé", "rio da prata", "rio tainhas", "rio ituim",
    "rio capingui", "arroio castelhano", "arroio taquari-mirim",
)
# Nomes de outros sistemas que podem encostar na borda do DMI; não entram no
# piloto pontuado (a cobertura ANA da bacia continua contando o comprimento).
EXCLUDED_RIVER_NAMES = {
    "rio jacuí", "rio pelotas", "rio caí", "rio dos sinos", "rio pardo",
}


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Build v5-geometria (ticket #20)")
    p.add_argument("--basin", default="taquari")
    p.add_argument("--out", default=None,
                   help="Diretório de saída (default: backend/data/basins/<b>/v5-geometria)")
    p.add_argument("--synthetic", type=int, default=0, metavar="N",
                   help="Gera N trechos sintéticos (sem rede/geo)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--no-s2", action="store_true",
                   help="Não consulta Sentinel-2; publica só geometria/cobertura "
                        "(as stats ficam declaradas como pendentes)")
    p.add_argument("--workers", type=int, default=2,
                   help="Threads de consulta S2 (default 2; memória ~0.5 GB/thread)")
    p.add_argument("--limit", type=int, default=0,
                   help="0 = todos; N > 0 limita os trechos (debug)")
    p.add_argument("--max-main", type=int, default=64,
                   help="Trechos amostrados no leito principal (Taquari/Antas)")
    p.add_argument("--max-trib", type=int, default=40,
                   help="Trechos amostrados nos afluentes")
    p.add_argument("--hand-threshold", type=float, default=DEFAULT_HAND_M)
    p.add_argument("--min-restorable-px", type=int, default=30,
                   help="Descarta trecho com máscara restaurável menor que N "
                        "pixels de 10 m (default 30 = 0.3 ha)")
    p.add_argument("--pilot-bbox", nargs=4, type=float, default=list(DEFAULT_PILOT_BBOX),
                   metavar=("MINX", "MINY", "MAXX", "MAXY"))
    p.add_argument("--ana-gpkg", default=str(DEFAULT_CACHE / "ana" / "ana_bho250_pilot.gpkg"),
                   help="BHO250 recortada ao piloto (prep.py)")
    p.add_argument("--ana-basin-gpkg",
                   default=str(DEFAULT_CACHE / "ana" / "ana_bho250_basin.gpkg"),
                   help="BHO250 recortada à bacia (cobertura)")
    p.add_argument("--basin-geojson",
                   default=str(DEFAULT_CACHE / "basin" / "taquari_antas.geojson"))
    p.add_argument("--osm-water", default="/tmp/orbee-jobs/geometry/osm/water.json")
    p.add_argument("--osm-built", default="/tmp/orbee-jobs/geometry/osm/built.json")
    p.add_argument("--dem-dir", default=str(DEFAULT_CACHE / "dem"))
    p.add_argument("--mapbiomas", default=None,
                   help="COG/GeoTIFF de classes MapBiomas (opcional; sem ele "
                        "as máscaras usam só OSM/ANA e o manifest declara)")
    p.add_argument("--s2-cache", default="/tmp/orbee-jobs/geometry/s2_cache")
    p.add_argument("--refresh-s2", action="store_true")
    p.add_argument("--cloud-max", type=int, default=20)
    p.add_argument("--top-n", type=int, default=3)
    p.add_argument("--publish", action="store_true",
                   help="Copia os artefatos para frontend/public/data/basins/...")
    p.add_argument("--publish-dir", default=None)
    p.add_argument("--quiet", action="store_true")
    return p.parse_args(argv)


def log(msg: str, quiet: bool = False) -> None:
    if not quiet:
        print(msg, flush=True)


def _write_json(path: Path, obj) -> None:
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return s[:40] or "rio_sem_nome"


def _methods_version() -> str:
    return METHODS_VERSION


# ---------------------------------------------------------------------------
# Geografia comum


def _utm_epsg(lon: float, lat: float) -> int:
    zone = int((lon + 180.0) / 6.0) + 1
    return (32700 if lat < 0 else 32600) + zone


def _project(lon: float, lat: float, epsg: int):
    from pyproj import Transformer

    return Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True).transform(
        lon, lat
    )


def _transform_geom(geom, src: str, dst: str):
    from pyproj import Transformer
    from shapely.ops import transform as shp_transform

    fwd = Transformer.from_crs(src, dst, always_xy=True)
    return shp_transform(fwd.transform, geom)


def _bbox_polygon(bbox):
    from shapely.geometry import box

    return box(*bbox)


def _project_bbox_area_km2(bbox, epsg: int) -> float:
    from shapely.geometry import box

    poly = _transform_geom(box(*bbox), "EPSG:4326", f"EPSG:{epsg}")
    return float(poly.area) / 1e6


def _clip_line(geom, bbox):
    from shapely.geometry import box

    if geom is None or geom.is_empty:
        return None
    clipped = geom.intersection(box(*bbox))
    if clipped.is_empty or clipped.length <= 1.0:
        return None
    return clipped


def _line_parts(geom):
    if geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom]
    if geom.geom_type in ("MultiLineString", "GeometryCollection"):
        out = []
        for part in geom.geoms:
            out.extend(_line_parts(part))
        return out
    return []


def _segment_line(line, step_m: float):
    from shapely.ops import substring

    out = []
    for part in _line_parts(line):
        total = part.length
        if total <= 0:
            continue
        d = 0.0
        while d < total:
            seg = substring(part, d, min(d + step_m, total))
            if not seg.is_empty and seg.length >= 50.0:
                out.append(seg)
            d += step_m
    return out


def _centroid_lonlat(geom_utm, epsg: int):
    from shapely.geometry import Point
    from pyproj import Transformer

    c = geom_utm.centroid
    inv = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)
    lon, lat = inv.transform(c.x, c.y)
    return round(float(lon), 6), round(float(lat), 6)


def _geom_to_wgs84(geom, epsg: int):
    return _transform_geom(geom, f"EPSG:{epsg}", "EPSG:4326")


def _geojson(geom):
    from shapely.geometry import mapping

    return mapping(geom)


# ---------------------------------------------------------------------------
# OSM


def _load_osm_json(path: Path) -> dict:
    if not path or not Path(path).is_file():
        return {"elements": []}
    return json.loads(Path(path).read_text())


def _osm_coord(point):
    """Aceita ``{"lon":..,"lat":..}`` (Overpass) e ``[lon, lat]`` (cache)."""
    if isinstance(point, dict):
        return (float(point["lon"]), float(point["lat"]))
    return (float(point[0]), float(point[1]))


def _osm_way_points(coords):
    """Aceita lista de pontos ou lista de anéis (primeiro anel)."""
    if not coords:
        return []
    first = coords[0]
    if (isinstance(first, (list, tuple)) and first
            and isinstance(first[0], (list, tuple))):
        coords = first
    return [_osm_coord(p) for p in coords if p]


def _osm_way_geom(el):
    from shapely.geometry import LineString, Polygon

    coords = el.get("geometry") or []
    pts = _osm_way_points(coords)
    if len(pts) < 2:
        return None
    tags = el.get("tags") or {}
    closed = len(pts) >= 4 and pts[0] == pts[-1]
    is_area = (
        tags.get("natural") == "water"
        or tags.get("waterway") == "riverbank"
        or tags.get("water")
        or tags.get("landuse") in ("reservoir", "basin", "residential",
                                   "commercial", "industrial", "quarry",
                                   "landfill")
    )
    if closed and is_area:
        poly = Polygon(pts)
        if poly.is_valid and poly.area > 0:
            return poly
        from shapely.validation import make_valid

        poly = make_valid(poly)
        return poly if not poly.is_empty else None
    return LineString(pts)


def _relation_geom(el):
    from shapely.geometry import LineString, Polygon
    from shapely.ops import polygonize, unary_union

    tags = el.get("tags") or {}
    if not (tags.get("natural") == "water" or tags.get("water")
            or tags.get("landuse") in ("reservoir", "basin", "residential",
                                       "commercial", "industrial", "quarry",
                                       "landfill")):
        return None
    outer, inner = [], []
    for member in el.get("members") or []:
        pts = _osm_way_points(member.get("geometry") or [])
        if len(pts) < 2:
            continue
        line = LineString(pts)
        if member.get("role") == "inner":
            inner.append(line)
        else:
            outer.append(line)
    if not outer:
        return None
    polys = list(polygonize(unary_union(outer)))
    if not polys:
        return None
    poly = unary_union(polys)
    if inner:
        cut = unary_union([p for p in polygonize(unary_union(inner))])
        poly = poly.difference(cut)
    if poly.is_empty:
        return None
    if poly.geom_type == "Polygon":
        return poly
    return poly


class OsmData:
    """Feições OSM separadas por papel (água, urbano, estrada, infraestrutura)."""

    def __init__(self, water_doc: dict, built_doc: dict):
        from shapely.strtree import STRtree

        self.water_polys = []
        self.water_lines = []
        self.roads = []
        self.urban = []
        self.infra = []
        elements = list((water_doc or {}).get("elements") or []) + list(
            (built_doc or {}).get("elements") or []
        )
        for el in elements:
            tags = el.get("tags") or {}
            if el.get("type") == "relation":
                geom = _relation_geom(el)
                if geom is None:
                    continue
                if tags.get("natural") == "water" or tags.get("water") or tags.get(
                    "landuse") in ("reservoir", "basin"):
                    self.water_polys.append(geom)
                elif tags.get("landuse") in ("residential", "commercial",
                                             "industrial", "quarry", "landfill"):
                    self.urban.append(geom)
                continue
            geom = _osm_way_geom(el)
            if geom is None:
                continue
            if tags.get("waterway") in ("river", "stream", "canal", "drain",
                                        "riverbank"):
                if tags.get("waterway") == "riverbank" and geom.geom_type in (
                    "Polygon", "MultiPolygon"
                ):
                    self.water_polys.append(geom)
                elif geom.geom_type in ("LineString", "MultiLineString"):
                    self.water_lines.append(geom)
            if tags.get("natural") == "water" or tags.get("water"):
                if geom.geom_type in ("Polygon", "MultiPolygon"):
                    self.water_polys.append(geom)
            if tags.get("landuse") in ("reservoir", "basin"):
                if geom.geom_type in ("Polygon", "MultiPolygon"):
                    self.water_polys.append(geom)
            if tags.get("landuse") in ("residential", "commercial", "industrial",
                                       "quarry", "landfill"):
                if geom.geom_type in ("Polygon", "MultiPolygon"):
                    self.urban.append(geom)
            if tags.get("highway") and geom.geom_type in ("LineString",
                                                          "MultiLineString"):
                self.roads.append(geom)
            if (tags.get("railway") or tags.get("power") in ("line", "minor_line")
                    or tags.get("man_made") in ("pipeline", "storage_tank",
                                                "wastewater_plant", "water_tower")
                    or tags.get("aeroway")):
                if geom.geom_type in ("LineString", "MultiLineString",
                                      "Polygon", "MultiPolygon"):
                    self.infra.append(geom)
        self._trees = {
            "water_polys": STRtree(self.water_polys) if self.water_polys else None,
            "water_lines": STRtree(self.water_lines) if self.water_lines else None,
            "roads": STRtree(self.roads) if self.roads else None,
            "urban": STRtree(self.urban) if self.urban else None,
            "infra": STRtree(self.infra) if self.infra else None,
        }
        self._utm_cache = {}

    def water_polys_utm(self, epsg: int):
        """Polígonos d'água e STRtree em CRS projetado (cache por EPSG)."""
        from pyproj import Transformer
        from shapely.ops import transform as shp_transform
        from shapely.strtree import STRtree

        key = int(epsg)
        if key not in self._utm_cache:
            fwd = Transformer.from_crs("EPSG:4326", f"EPSG:{key}", always_xy=True)
            geoms = [shp_transform(fwd.transform, g) for g in self.water_polys]
            self._utm_cache[key] = (
                geoms, STRtree(geoms) if geoms else None
            )
        return self._utm_cache[key]

    def within(self, bbox, layer: str):
        tree = self._trees.get(layer)
        geoms = getattr(self, layer)
        if tree is None:
            return []
        from shapely.geometry import box

        idx = tree.query(box(*bbox))
        return [geoms[int(i)] for i in idx]

    def stats(self) -> dict:
        return {
            "water_polygons": len(self.water_polys),
            "water_lines": len(self.water_lines),
            "roads": len(self.roads),
            "urban_polygons": len(self.urban),
            "infrastructure": len(self.infra),
        }


# ---------------------------------------------------------------------------
# ANA


def _read_ana(path: Path):
    import pyogrio

    if not path or not Path(path).is_file():
        raise FileNotFoundError(f"BHO250 recortada ausente: {path}")
    return pyogrio.read_dataframe(path, layer="trechos")


def _select_reaches(ana_pilot, pilot_bbox, epsg: int, *, max_main: int,
                    max_trib: int, seed: int) -> list[dict]:
    """Seleciona trechos de ~500 m no leito principal e nos afluentes.

    A amostragem é determinística: candidatos ordenados por rio e latitude,
    seleção uniforme por posição. O leito principal (Taquari/Antas) entra
    inteiro; os afluentes entram proporcionais ao comprimento, com mínimo de
    um trecho por rio e prioridade explícita para Forqueta/Pardinho. As linhas
    são recortadas ao bbox do piloto antes de segmentar (nunca publica trecho
    fora do recorte).
    """
    import numpy as np
    from shapely.geometry import box

    gdf = ana_pilot.copy()
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty]
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4674")
    utm = gdf.to_crs(f"EPSG:{epsg}")
    pilot_utm = _transform_geom(box(*pilot_bbox), "EPSG:4326", f"EPSG:{epsg}")
    rows = []
    for (idx, row), geom_utm in zip(gdf.iterrows(), utm.geometry):
        name = str(row.get("noriocomp") or row.get("nooriginal") or "")
        name = name.strip() or "rio_sem_nome"
        try:
            strahler = int(row.get("nustrahler") or 0)
        except (TypeError, ValueError):
            strahler = 0
        clipped = geom_utm.intersection(pilot_utm)
        if clipped.is_empty:
            continue
        for i, seg in enumerate(_segment_line(clipped, 500.0)):
            c = seg.centroid
            if not pilot_utm.contains(c):
                continue
            geom_wgs = _geom_to_wgs84(seg, epsg)
            c_wgs = geom_wgs.centroid
            lon, lat = round(float(c_wgs.x), 6), round(float(c_wgs.y), 6)
            rows.append({
                "name": name,
                "river_key": _slug(name),
                "strahler": strahler,
                "cotrecho": row.get("cotrecho"),
                "nuordemcda": row.get("nuordemcda"),
                "length_m": round(float(seg.length), 1),
                "centroid": [lon, lat],
                "geometry_utm": seg,
                "geometry": _geojson(geom_wgs),
                "x": float(c.x), "y": float(c.y),
            })
    if not rows:
        raise ValueError("nenhum trecho ANA no piloto")

    def take(group, n):
        if n <= 0 or not group:
            return []
        order = sorted(range(len(group)), key=lambda i: (-group[i]["y"], group[i]["x"]))
        if n >= len(order):
            return [group[i] for i in order]
        pos = np.linspace(0, len(order) - 1, n).round().astype(int)
        return [group[order[i]] for i in sorted(set(pos.tolist()))]

    by_name = {}
    for r in rows:
        by_name.setdefault(r["name"], []).append(r)
    main = []
    for name, group in by_name.items():
        if name.lower() in MAIN_STEM_NAMES:
            main.extend(group)
    # Remove duplicata de nome main stem; ordena N→S (y decrescente).
    main = sorted(main, key=lambda r: (-r["y"], r["x"]))
    chosen = take(main, max_main)

    tribs = []
    for name, group in by_name.items():
        if name.lower() in MAIN_STEM_NAMES:
            continue
        if name == "rio_sem_nome" or name.lower() in EXCLUDED_RIVER_NAMES:
            continue
        if max((g["strahler"] for g in group), default=0) < 3:
            continue
        tribs.append((name, group))
    tribs.sort(key=lambda kv: (-sum(g["length_m"] for g in kv[1]), kv[0]))
    if max_trib > 0 and tribs:
        total_len = sum(sum(g["length_m"] for g in group) for _, group in tribs)
        alloc = {}
        remaining = max_trib
        for i, (name, group) in enumerate(tribs):
            glen = sum(g["length_m"] for g in group)
            if i == len(tribs) - 1:
                n = remaining
            else:
                n = max(1, int(round(max_trib * glen / max(total_len, 1e-9))))
                n = min(n, remaining)
            alloc[name] = n
            remaining -= n
            if remaining <= 0:
                break
        # Prioridade explícita: Forqueta/Pardinho ganham pelo menos 3.
        for name in ("Rio Forqueta", "Rio Pardinho"):
            if name in by_name and alloc.get(name, 0) < 3:
                alloc[name] = min(3, len(by_name[name]))
        for name, n in alloc.items():
            chosen.extend(take(by_name[name], n))

    # Ordem sequencial por rio (não por ordem ANA, que é a ordem do curso).
    by_river = {}
    for r in chosen:
        by_river.setdefault(r["river_key"], []).append(r)
    out = []
    for river_key, group in by_river.items():
        group.sort(key=lambda r: (-r["y"], r["x"]))
        for order, r in enumerate(group):
            from app.services.reaches_service import stable_reach_id

            rid = stable_reach_id(r["river_key"], order, r["centroid"][0],
                                  r["centroid"][1])
            out.append({
                **r,
                "id": rid,
                "order": order,
                "geometry_source": "ana_bho250",
                "ana": {
                    "name": r["name"],
                    "cotrecho": r["cotrecho"],
                    "strahler": r["strahler"],
                    "nuordemcda": r["nuordemcda"],
                },
            })
    # Determinismo por id.
    out.sort(key=lambda r: r["id"])
    return out


def _osm_fallback_reaches(ana_pilot, v4_fc, epsg: int, max_distance_m=100.0):
    """Mantém trechos v4 do leito principal que a ANA não cobre (fallback OSM)."""
    from shapely.strtree import STRtree

    from shapely.geometry import shape

    ana_lines = [
        _transform_geom(row.geometry, ana_pilot.crs or "EPSG:4674", f"EPSG:{epsg}")
        for _, row in ana_pilot.iterrows()
        if row.geometry is not None and not row.geometry.is_empty
    ]
    tree = STRtree(ana_lines) if ana_lines else None
    out = []
    for f in (v4_fc or {}).get("features") or []:
        p = f.get("properties") or {}
        geom = f.get("geometry")
        if not geom:
            continue
        g = shape(geom)
        g_utm = _transform_geom(g, "EPSG:4326", f"EPSG:{epsg}")
        if tree is not None:
            idx = int(tree.nearest(g_utm.centroid))
            if float(ana_lines[idx].distance(g_utm.centroid)) <= max_distance_m:
                continue
        c = g.centroid
        out.append({
            "id": p.get("id"),
            "river_key": p.get("river") or "rio_taquari",
            "order": int(p.get("order") or 0),
            "length_m": round(float(g_utm.length), 1),
            "centroid": [round(c.x, 6), round(c.y, 6)],
            "geometry": geom,
            "geometry_utm": g_utm,
            "geometry_source": "osm_v4_fallback",
            "ana": None,
            "v4_stats": p,
        })
    return out


# ---------------------------------------------------------------------------
# DEM / HAND


def _dem_tile_paths(dem_dir: Path, bbox):
    paths = []
    for lat in range(math.floor(bbox[1]), math.ceil(bbox[3]) + 1):
        for lon in range(math.floor(bbox[0]), math.ceil(bbox[2]) + 1):
            # A tile de 1° cobre [lon, lon+1) × [lat, lat+1); só inclui se
            # intersecta o bbox (evita baixar W051 quando o piloto termina em
            # -51.65).
            if lon + 1 <= bbox[0] or lon >= bbox[2]:
                continue
            if lat + 1 <= bbox[1] or lat >= bbox[3]:
                continue
            ns = f"S{abs(lat):02d}" if lat < 0 else f"N{lat:02d}"
            ew = f"W{abs(lon):03d}" if lon < 0 else f"E{lon:03d}"
            name = f"Copernicus_DSM_COG_10_{ns}_00_{ew}_00_DEM.tif"
            p = dem_dir / name
            if p.is_file():
                paths.append(p)
    return paths


def _build_hand_raster(pilot_bbox, dem_dir: Path, ana_pilot, osm: OsmData,
                       epsg: int, hand_threshold: float):
    """Monta DEM/HAND no piloto e devolve caminho do GeoTIFF e metadados."""
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import Resampling, reproject
    from shapely.geometry import box

    margin_m = 2000.0
    bbox_poly = _transform_geom(box(*pilot_bbox), "EPSG:4326", f"EPSG:{epsg}")
    minx, miny, maxx, maxy = bbox_poly.bounds
    minx -= margin_m
    miny -= margin_m
    maxx += margin_m
    maxy += margin_m
    width = int(math.ceil((maxx - minx) / DEM_RESOLUTION_M))
    height = int(math.ceil((maxy - miny) / DEM_RESOLUTION_M))
    transform = from_origin(minx, maxy, DEM_RESOLUTION_M, DEM_RESOLUTION_M)
    dem = np.full((height, width), np.nan, dtype="float32")
    used = []
    for path in _dem_tile_paths(Path(dem_dir), pilot_bbox):
        with rasterio.open(path) as ds:
            tmp = np.full((height, width), np.nan, dtype="float32")
            reproject(
                source=rasterio.band(ds, 1),
                destination=tmp,
                src_transform=ds.transform,
                src_crs=ds.crs,
                dst_transform=transform,
                dst_crs=f"EPSG:{epsg}",
                resampling=Resampling.bilinear,
                src_nodata=ds.nodata,
                dst_nodata=np.nan,
            )
            ok = np.isfinite(tmp)
            dem[ok] = tmp[ok]
            used.append(path.name)
    if not used:
        raise FileNotFoundError(f"nenhuma tile DEM em {dem_dir} para {pilot_bbox}")

    from app.services.riparian_geometry import rasterize_line_mask

    line_features = []
    for _, row in ana_pilot.iterrows():
        line_features.append({"geometry": row.geometry.__geo_interface__})
    for line in osm.water_lines:
        line_features.append({"geometry": line.__geo_interface__})
    drainage = rasterize_line_mask(
        line_features, (height, width), transform,
        crs=f"EPSG:{epsg}", source_crs="EPSG:4326",
    )
    from app.services.riparian_geometry import hand_raster
    from app.services.v5_geometry import hand_sensitivity

    hand = hand_raster(dem, drainage, sampling=(DEM_RESOLUTION_M, DEM_RESOLUTION_M))
    sens = hand_sensitivity(hand)
    out = Path("/tmp/orbee-jobs/geometry/hand_pilot.tif")
    out.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        out, "w", driver="GTiff", height=height, width=width, count=1,
        dtype="float32", crs=f"EPSG:{epsg}", transform=transform,
        nodata=float("nan"), compress="deflate",
    ) as ds:
        ds.write(hand.astype("float32"), 1)
    meta = {
        "path": str(out),
        "transform": list(transform)[:6],
        "crs": f"EPSG:{epsg}",
        "shape": [height, width],
        "resolution_m": DEM_RESOLUTION_M,
        "margin_m": margin_m,
        "source": "Copernicus DEM GLO-30 Public (2024_1)",
        "license": "COPERNICUS DEM GLO-30 (© DLR/Airbus, atribuição)",
        "tiles": used,
        "hand_sensitivity": sens,
        "threshold_m": hand_threshold,
    }
    return out, meta


# ---------------------------------------------------------------------------
# Máscaras por trecho


def _rasterize_geoms(geoms, shape, transform, epsg, *, buffer_m=0.0,
                     all_touched=False):
    import numpy as np
    import rasterio.features

    if not geoms:
        return np.zeros(shape, dtype=bool)
    buffered = []
    for geom in geoms:
        if geom.is_empty:
            continue
        g = _transform_geom(geom, "EPSG:4326", f"EPSG:{epsg}")
        if buffer_m > 0:
            g = g.buffer(buffer_m)
        if not g.is_empty:
            buffered.append(g)
    if not buffered:
        return np.zeros(shape, dtype=bool)
    burned = rasterio.features.rasterize(
        [(g, 1) for g in buffered],
        out_shape=shape,
        transform=transform,
        fill=0,
        all_touched=all_touched,
        dtype="uint8",
    )
    return burned.astype(bool)


def _hand_mask_on_grid(hand_path: Path, ndvi, epsg: int, threshold_m: float):
    import numpy as np
    import rasterio
    from rasterio.warp import Resampling, reproject

    from app.services.buffer_geometry import _grid_transform

    transform, shape = _grid_transform(ndvi)
    out = np.full(shape, np.nan, dtype="float32")
    with rasterio.open(hand_path) as ds:
        reproject(
            source=rasterio.band(ds, 1),
            destination=out,
            src_transform=ds.transform,
            src_crs=ds.crs,
            dst_transform=transform,
            dst_crs=f"EPSG:{epsg}",
            resampling=Resampling.nearest,
            src_nodata=ds.nodata,
            dst_nodata=np.nan,
        )
    return np.isfinite(out) & (out <= threshold_m)


def _buffer_masks(ndvi, line_geojson, width_m, epsg):
    from app.services.riparian_geometry import riparian_buffer_mask
    from app.services.buffer_geometry import _grid_transform

    transform, shape = _grid_transform(ndvi)
    variable = riparian_buffer_mask(
        [{"geometry": line_geojson, "width_m": width_m}],
        shape, transform, crs=f"EPSG:{epsg}", source_crs="EPSG:4326",
    )
    v4 = riparian_buffer_mask(
        [{"geometry": line_geojson, "width_m": None}],
        shape, transform, crs=f"EPSG:{epsg}", source_crs="EPSG:4326",
    )
    return variable, v4, transform, shape


def _declare_no_valid(stats: dict) -> dict:
    """Janela sem pixel válido: NDVI vira null explícito, nunca NaN/zero."""
    if int(stats.get("n_pixels_validos") or 0) == 0:
        for key in ("ndvi_mean", "ndvi_min", "ndvi_max"):
            stats[key] = None
        stats["valid_status"] = "no_valid_pixels"
    return stats


def _reach_window_worker(job: dict) -> dict:
    """Uma janela S2 de um trecho: composite, máscaras e stats."""
    from app.services.s2_service import S2Error, composite_rgbn
    from app.services.buffer_geometry import search_bbox
    from app.services.v5_geometry import compose_restorable_mask, mask_stats

    cache_path = Path(job["cache_path"])
    if cache_path.is_file() and not job["refresh"]:
        return json.loads(cache_path.read_text())
    line = job["geometry"]
    width = job["width_m"]
    buffer_m = job["buffer_m"]
    bbox = search_bbox(line, max(buffer_m, FALLBACK_BUFFER_M), 30.0)
    comp = composite_rgbn(
        bbox, job["start"], job["end"], job["cloud_max"], job["top_n"]
    )
    red = comp.bands["B04"].where(comp.valid) / 10000.0
    nir = comp.bands["B08"].where(comp.valid) / 10000.0
    ndvi = ((nir - red) / (nir + red)).where((nir + red) != 0)
    variable, v4_mask, transform, shape = _buffer_masks(
        ndvi, line, width, comp.epsg
    )
    hand = _hand_mask_on_grid(Path(job["hand_path"]), ndvi, comp.epsg,
                              job["hand_threshold"])
    osm = job.get("osm") or OsmData(job["water_doc"], job["built_doc"])
    water_polys = osm.within(bbox, "water_polys")
    water_lines = osm.within(bbox, "water_lines")
    roads = osm.within(bbox, "roads")
    urban = osm.within(bbox, "urban")
    infra = osm.within(bbox, "infra")
    exclusions = {
        "water": (
            _rasterize_geoms(water_polys, shape, transform, comp.epsg)
            | _rasterize_geoms(water_lines, shape, transform, comp.epsg,
                               buffer_m=max(3.0, (width or 0.0) / 2.0),
                               all_touched=True)
        ),
        "urban": _rasterize_geoms(urban, shape, transform, comp.epsg),
        "road": _rasterize_geoms(roads, shape, transform, comp.epsg,
                                 buffer_m=3.0, all_touched=True),
        "infrastructure": _rasterize_geoms(infra, shape, transform, comp.epsg,
                                           buffer_m=3.0, all_touched=True),
    }
    composed = compose_restorable_mask(
        variable, hand_mask=hand, exclusions=exclusions
    )
    valid = comp.valid
    stats = _declare_no_valid(mask_stats(ndvi, valid, composed["mask"]))
    v4_stats = _declare_no_valid(mask_stats(ndvi, valid, v4_mask))
    stats["n_cenas"] = comp.n_scenes
    v4_stats["n_cenas"] = comp.n_scenes
    import numpy as np

    arr = np.asarray(ndvi, dtype="float64")
    ok = np.asarray(valid, dtype=bool) & np.isfinite(arr) & composed["mask"]
    samples = arr[ok].astype("float64").tolist()
    out = {
        "window": job["window"],
        "reach_id": job["reach_id"],
        "n_cenas": comp.n_scenes,
        "bbox": list(bbox),
        "epsg": comp.epsg,
        "stats": stats,
        "v4_stats": v4_stats,
        "mask": {
            "n_pixels_buffer": composed["n_pixels_buffer"],
            "n_pixels_excluded": composed["n_pixels_excluded"],
            "n_pixels_restorable": composed["n_pixels_restorable"],
            "n_pixels_hand": composed["n_pixels_hand"],
            "frac_restorable": composed["frac_restorable"],
            "frac_excluded": composed["frac_excluded"],
            "counts": composed["counts"],
            "sources": composed["sources"],
            "hand_applied": composed["hand_applied"],
        },
        "samples": samples,
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(out, ensure_ascii=False))
    return out


# ---------------------------------------------------------------------------
# Build sintético (contrato/testes)


def run_synthetic(args, epsg: int = 32722):
    import numpy as np

    from app.services.reaches_service import stable_reach_id

    rng = random.Random(args.seed)
    lon0, lat0 = -52.55, -29.45
    reaches = []
    n = max(int(args.synthetic), 1)
    for i in range(n):
        mx = lon0 + i * 0.006
        my = lat0 + (rng.random() - 0.5) * 0.01
        coords = [[mx, my], [mx + 0.00517, my + 0.0008]]
        c_lon = sum(c[0] for c in coords) / len(coords)
        c_lat = sum(c[1] for c in coords) / len(coords)
        rid = stable_reach_id("rio_taquari", i, c_lon, c_lat)
        width = None if i % 3 else 20.0 + i
        buffer_m = 200.0 if width is None else width / 2.0 + 50.0
        buffer_area_m2 = (1000.0 * 2 * buffer_m + math.pi * buffer_m ** 2)
        n_buffer = max(1, int(buffer_area_m2 / 100.0))
        search_bbox = [
            round(min(c[0] for c in coords) - 0.003, 6),
            round(min(c[1] for c in coords) - 0.003, 6),
            round(max(c[0] for c in coords) + 0.003, 6),
            round(max(c[1] for c in coords) + 0.003, 6),
        ]
        n_restorable = max(1, int(n_buffer * (0.82 + rng.random() * 0.1)))
        n_valid = max(1, int(n_restorable * 0.96))
        base_mean = 0.55 + rng.random() * 0.1
        degraded = i % 4 == 0
        stats = {}
        for w, (start, end) in WINDOWS.items():
            if w == "baseline":
                mean = base_mean + 0.02
            elif w == "pre":
                mean = base_mean
            elif w == "pos":
                mean = base_mean - (0.12 if degraded else 0.02)
            elif w == "regen_2025":
                mean = base_mean - (0.09 if degraded else 0.0)
            else:
                mean = base_mean - (0.06 if degraded else 0.0)
            crit = 0.05 if degraded and w in ("pos", "regen") else 0.005
            stats[w] = {
                "n_cenas": 3,
                "ndvi_mean": round(mean, 3),
                "ndvi_min": round(mean - 0.3, 3),
                "ndvi_max": round(min(1.0, mean + 0.3), 3),
                "frac_validos": round(n_valid / n_buffer, 4),
                "frac_critico": crit,
                "frac_moderado": 0.25,
                "n_pixels_buffer": n_buffer,
                "n_pixels_restorable": n_restorable,
                "n_pixels_validos": n_valid,
                "bbox": search_bbox,
                "mask_method": "variable_riparian_buffer_hand_masked",
            }
        reaches.append({
            "id": rid,
            "river_key": "rio_taquari",
            "order": i,
            "length_m": 500.0,
            "area_ha": round(buffer_area_m2 * n_restorable / n_buffer / 10000.0, 3),
            "centroid": [round(c_lon, 6), round(c_lat, 6)],
            "geometry": {"type": "LineString", "coordinates": coords},
            "geometry_source": "synthetic",
            "mask_method": "variable_riparian_buffer_hand_masked",
            "search_bbox": search_bbox,
            "width_m": width,
            "buffer_m": round(buffer_m, 1),
            "buffer_area_m2": round(buffer_area_m2, 1),
            "buffer_area_ha": round(buffer_area_m2 / 10000.0, 3),
            "v4_buffer_area_ha": round(buffer_area_m2 / 10000.0, 3),
            "stats_baseline": stats["baseline"],
            "stats_pre": stats["pre"],
            "stats_pos": stats["pos"],
            "stats_regen_2025": stats["regen_2025"],
            "stats_regen": stats["regen"],
            "v4_stats_baseline": stats["baseline"],
            "v4_stats_pre": stats["pre"],
            "v4_stats_pos": stats["pos"],
            "v4_stats_regen_2025": stats["regen_2025"],
            "v4_stats_regen": stats["regen"],
            "geometry_v5": {
                "buffer_method": "variable_width" if width else "fixed_fallback",
                "buffer_m": round(buffer_m, 1),
                "buffer_area_m2": round(buffer_area_m2, 1),
                "buffer_area_ha": round(buffer_area_m2 / 10000.0, 3),
                "width_m": width,
                "width_source": "synthetic" if width else "fallback",
                "n_pixels_buffer": n_buffer,
                "n_pixels_restorable": n_restorable,
                "n_pixels_validos": n_valid,
                "frac_restorable": round(n_restorable / n_buffer, 4),
                "n_pixels_excluded": n_buffer - n_restorable,
                "mask_counts": {
                    "n_pixels_water": int(n_buffer * 0.03),
                    "n_pixels_urban": int(n_buffer * 0.02),
                    "n_pixels_road": int(n_buffer * 0.01),
                    "n_pixels_infrastructure": 0,
                },
                "hand": {"applied": True, "threshold_m": args.hand_threshold},
                "legal_app": {
                    "status": "synthetic",
                    "frac": 0.15 if width else None,
                },
            },
            "_bootstrap": {},
        })
    coverage = _synthetic_coverage(n, reaches)
    return reaches, coverage


def _synthetic_coverage(n: int, reaches: list[dict]) -> dict:
    from app.services.v5_geometry import summarize_pilot

    n_width = sum(1 for r in reaches if r["width_m"])
    summary = summarize_pilot(
        basin_area_km2_value=27169.0,
        ana_length_km=5000.0,
        pilot_area_km2_value=10000.0,
        n_ana_trechos=100,
        n_reaches=n,
        n_reaches_scored=n,
        n_reaches_with_width=n_width,
        n_reaches_with_hand=n,
        n_reaches_with_osm=n,
        legal_fraction_mean=0.15,
        mask_fractions={"water": 0.03, "urban": 0.02, "road": 0.01},
    )
    return {
        "synthetic": True,
        "basin": {
            "name": "taquari",
            "area_km2": 27169.0,
            "source": "sintético (contrato)",
        },
        "ana": {
            "scale": "1:250.000",
            "version": "sintética",
            "n_trechos": 100,
            "network_length_km": 5000.0,
            "by_order": [],
            "by_river": [],
        },
        "pilot": {
            "bbox": list(DEFAULT_PILOT_BBOX),
            "area_km2": 10000.0,
            "fraction_of_basin": 0.368,
        },
        "reaches": {
            "n_reaches": n,
            "n_reaches_scored": n,
            "scored_fraction": 1.0,
            "n_dropped_no_scenes": 0,
            "n_dropped_small_mask": 0,
            "n_reaches_with_width": sum(1 for r in reaches if r["width_m"]),
            "n_reaches_with_hand": n,
            "n_reaches_with_osm_match": sum(1 for r in reaches if r["width_m"]),
            "n_reaches_osm_fallback": 0,
        },
        "buffer": {
            "method": "variable_width",
            "fallback_m": FALLBACK_BUFFER_M,
            "n_width_measured": sum(1 for r in reaches if r["width_m"]),
            "width_m": {
                "min": min((r["width_m"] for r in reaches if r["width_m"]),
                          default=None),
                "median": 22.0,
                "max": max((r["width_m"] for r in reaches if r["width_m"]),
                          default=None),
            },
            "legal_app": {
                "n_measured": sum(1 for r in reaches if r["width_m"]),
                "mean_frac": 0.15,
                "median_frac": 0.15,
                "min_frac": 0.10,
                "max_frac": 0.20,
            },
        },
        "masks": {
            "pixels_buffer": sum(r["geometry_v5"]["n_pixels_buffer"] for r in reaches),
            "pixels_restorable": sum(r["geometry_v5"]["n_pixels_restorable"] for r in reaches),
            "frac_restorable": 0.88,
            "by_source": {
                "water": 0.03, "urban": 0.02, "road": 0.01,
                "infrastructure": 0.0,
            },
            "frac_by_source": {
                "water": 0.03, "urban": 0.02, "road": 0.01,
                "infrastructure": 0.0,
            },
            "mapbiomas": {"available": False, "status": "synthetic"},
        },
        "hand": {
            "applied": True,
            "threshold_m": DEFAULT_HAND_M,
            "source": "synthetic",
            "resolution_m": DEM_RESOLUTION_M,
        },
        "osm_completeness": {
            "ana_length_km_checked": 5000.0,
            "n_ana_segments_checked": 100,
            "ana_length_with_osm_line_km": 3500.0,
            "n_ana_with_osm_line": 70,
            "frac_with_osm_line": 0.70,
            "ana_length_with_width_km": 1650.0,
            "n_ana_with_width": 33,
            "frac_with_width": 0.33,
            "threshold_m": 50.0,
        },
        "summary": summary,
        "limitations": ["cobertura sintética (teste de contrato); não publicar"],
    }


# ---------------------------------------------------------------------------
# Build real


def _load_basin(path: Path):
    from shapely.geometry import shape

    doc = json.loads(Path(path).read_text())
    feats = doc.get("features") or []
    if not feats:
        raise ValueError(f"bacia sem feição: {path}")
    return shape(feats[0]["geometry"]), feats[0].get("properties") or {}


def _osm_completeness(ana_pilot, osm: OsmData, epsg: int, threshold_m=50.0):
    """Completude do OSM contra a rede ANA do piloto (comprimento e largura)."""
    from shapely.geometry import box
    from shapely.strtree import STRtree

    from app.services.v5_geometry import measure_channel_width

    if osm.water_lines:
        osm_utm = [_transform_geom(g, "EPSG:4326", f"EPSG:{epsg}")
                   for g in osm.water_lines]
        tree = STRtree(osm_utm)
    else:
        osm_utm, tree = [], None
    water_utm, water_tree = osm.water_polys_utm(epsg)
    total = matched = width = 0.0
    n = matched_n = width_n = 0
    crs_src = ana_pilot.crs or "EPSG:4674"
    for _, row in ana_pilot.iterrows():
        g = _transform_geom(row.geometry, crs_src, f"EPSG:{epsg}")
        length = float(g.length)
        total += length
        n += 1
        has_osm = False
        if tree is not None:
            idx = int(tree.nearest(g.centroid))
            d = osm_utm[idx].distance(g.centroid)
            has_osm = bool(float(d) <= threshold_m)
        if not has_osm and water_tree is not None:
            nearby = water_tree.query(box(*g.buffer(threshold_m).bounds))
            has_osm = any(water_utm[int(i)].intersects(g) for i in nearby)
        if has_osm:
            matched += length
            matched_n += 1
        polys = []
        if water_tree is not None:
            idx = water_tree.query(box(*g.buffer(300.0).bounds))
            polys = [water_utm[int(i)] for i in idx]
        out = measure_channel_width(
            g, polys, crs=f"EPSG:{epsg}",
            source_crs=f"EPSG:{epsg}", water_crs=f"EPSG:{epsg}",
        )
        if out.get("width_m"):
            width += length
            width_n += 1
    return {
        "ana_length_km_checked": round(total / 1000.0, 3),
        "n_ana_segments_checked": n,
        "ana_length_with_osm_line_km": round(matched / 1000.0, 3),
        "n_ana_with_osm_line": matched_n,
        "frac_with_osm_line": round(matched / total, 4) if total else None,
        "ana_length_with_width_km": round(width / 1000.0, 3),
        "n_ana_with_width": width_n,
        "frac_with_width": round(width / total, 4) if total else None,
        "threshold_m": threshold_m,
        "method": "distância do centroide ANA à linha OSM mais próxima; "
                  "largura por área/comprimento de polígono d'água",
    }


def _read_v4(basin: str):
    v4 = REPO_ROOT / "backend" / "data" / "basins" / basin / "v4"
    fc_path = v4 / "reaches.geojson"
    fc = json.loads(fc_path.read_text()) if fc_path.is_file() else {"features": []}
    methods = {}
    if (v4 / "methods.json").is_file():
        methods = json.loads((v4 / "methods.json").read_text())
    return fc, methods


def _v4_band(score, cutoffs):
    from app.services.bands import band_for_score

    return band_for_score(score, cutoffs)


def run_real(args, out: Path):
    import numpy as np

    from app.services.bands import (
        ABSOLUTE_CUTOFFS,
        BAND_METHOD,
        BAND_METHOD_ABSOLUTE,
        BAND_ORDER,
        BAND_SHARES,
        assign_bands,
        band_metadata,
        percentile_cutoffs,
    )
    from app.services.confidence import confidence_rule
    from app.services.reaches_service import score_all, score_reach, to_geojson
    from app.services.sensitivity import (
        annotate_rank_stability,
        sensitivity_metadata,
        sensitivity_report,
    )
    from app.services.v5_geometry import (
        buffer_legal_fraction,
        coverage_by,
        match_reaches_by_distance,
        measure_channel_width,
        summarize_pilot,
    )

    bbox = tuple(args.pilot_bbox)
    epsg = _utm_epsg((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    log(f"piloto {bbox} UTM {epsg}", args.quiet)

    basin_geom, basin_meta = _load_basin(Path(args.basin_geojson))
    from app.services.v5_geometry import basin_area_km2

    basin_km2 = basin_area_km2(basin_geom, crs=f"EPSG:{epsg}")
    ana_pilot = _read_ana(Path(args.ana_gpkg))
    ana_basin = _read_ana(Path(args.ana_basin_gpkg)) if Path(
        args.ana_basin_gpkg).is_file() else ana_pilot
    osm = OsmData(_load_osm_json(Path(args.osm_water)),
                  _load_osm_json(Path(args.osm_built)))
    log(f"OSM: {osm.stats()}", args.quiet)

    reaches = _select_reaches(
        ana_pilot, bbox, epsg, max_main=args.max_main,
        max_trib=args.max_trib, seed=args.seed,
    )
    v4_fc, v4_methods = _read_v4(args.basin)
    fallback = _osm_fallback_reaches(ana_pilot, v4_fc, epsg)
    reaches.extend(fallback)
    if args.limit:
        reaches = reaches[: args.limit]
    log(f"trechos: {len(reaches)} ({len(fallback)} fallback OSM)", args.quiet)

    # Largura do leito e buffers por trecho.
    water_polys_utm, water_tree_utm = osm.water_polys_utm(epsg)
    for r in reaches:
        line_utm = r.get("geometry_utm")
        if line_utm is None:
            from shapely.geometry import shape

            line_utm = _transform_geom(shape(r["geometry"]), "EPSG:4326",
                                       f"EPSG:{epsg}")
        from shapely.geometry import box

        bb = line_utm.buffer(300.0).bounds
        if water_tree_utm is not None:
            idx = water_tree_utm.query(box(*bb))
            polys = [water_polys_utm[int(i)] for i in idx]
        else:
            polys = []
        width_out = measure_channel_width(
            r["geometry"], polys, crs=f"EPSG:{epsg}", source_crs="EPSG:4326",
            water_crs=f"EPSG:{epsg}",
        )
        width = width_out.get("width_m")
        r["width_m"] = width
        r["width_source"] = width_out.get("status")
        from app.services.riparian_geometry import buffer_from_centerline_m

        r["buffer_m"] = round(buffer_from_centerline_m(width), 1)
        buffer_geom = _buffer_polygon(r["geometry"], r["buffer_m"], epsg)
        r["buffer_area_m2"] = round(float(buffer_geom.area), 1)
        r["buffer_area_ha"] = round(float(buffer_geom.area) / 10000.0, 3)
        r["buffer_geometry"] = _geojson(buffer_geom)
        v4_buffer = _buffer_polygon(r["geometry"], FALLBACK_BUFFER_M, epsg)
        r["v4_buffer_area_ha"] = round(float(v4_buffer.area) / 10000.0, 3)
        if width:
            legal = buffer_legal_fraction(
                _geojson(v4_buffer), _geojson(buffer_geom),
                crs=f"EPSG:{epsg}", source_crs=f"EPSG:{epsg}",
            )
            r["legal_app"] = {
                "status": "measured",
                "frac": round(legal["frac"], 4) if legal["frac"] is not None else None,
                **{k: legal[k] for k in ("buffer_area_m2", "legal_area_m2",
                                         "overlap_area_m2")},
            }
        else:
            r["legal_app"] = {
                "status": "no_width",
                "frac": None,
                "note": "largura ausente no OSM; APP legal não mensurável",
            }

    # HAND no piloto (margem de 2 km; recorte de borda documentado).
    hand_path, hand_meta = _build_hand_raster(
        bbox, Path(args.dem_dir), ana_pilot, osm, epsg, args.hand_threshold
    )
    log(f"HAND: {hand_meta['shape']} ({hand_meta['tiles']})", args.quiet)

    # S2 por trecho/janela, com cache e threads.
    cache_dir = Path(args.s2_cache)
    jobs = []
    for r in reaches:
        for w, (start, end) in WINDOWS.items():
            jobs.append({
                "reach_id": r["id"], "window": w, "start": start, "end": end,
                "geometry": r["geometry"], "width_m": r.get("width_m"),
                "buffer_m": r.get("buffer_m") or FALLBACK_BUFFER_M,
                "hand_path": str(hand_path), "hand_threshold": args.hand_threshold,
                "cloud_max": args.cloud_max, "top_n": args.top_n,
                "water_doc": {"elements": []}, "built_doc": {"elements": []},
                "cache_path": str(cache_dir / f"{r['id']}_{w}.json"),
                "refresh": args.refresh_s2,
                "osm": osm,
            })
    # Evita reabrir OSM inteiro em cada thread: o worker usa os docs em disco.
    water_doc = _load_osm_json(Path(args.osm_water))
    built_doc = _load_osm_json(Path(args.osm_built))
    for job in jobs:
        job["water_doc"] = water_doc
        job["built_doc"] = built_doc
    results = {}
    if args.no_s2:
        log("S2 desabilitado (--no-s2): stats pendentes", args.quiet)
    else:
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {pool.submit(_reach_window_worker, job): job for job in jobs}
            done = 0
            for fut in as_completed(futures):
                job = futures[fut]
                try:
                    res = fut.result()
                    results[(job["reach_id"], job["window"])] = res
                except Exception as exc:  # noqa: BLE001
                    log(f"  S2 falhou {job['reach_id']}/{job['window']}: {exc}",
                        args.quiet)
                done += 1
                if done % 20 == 0 or done == len(jobs):
                    elapsed = time.time() - t0
                    eta = elapsed / done * (len(jobs) - done)
                    log(f"  S2 {done}/{len(jobs)} "
                        f"({elapsed / 60:.1f} min, ETA {eta / 60:.1f} min)",
                        args.quiet)

    scored_reaches = []
    dropped = []
    dropped_small = []
    for r in reaches:
        windows = {}
        v4_windows = {}
        ok = True
        for w in WINDOWS:
            res = results.get((r["id"], w))
            if res is None:
                ok = False
                break
            windows[w] = res["stats"]
            v4_windows[w] = res["v4_stats"]
            if res.get("mask"):
                r.setdefault("_mask_accum", []).append(res["mask"])
        if not ok:
            if not args.no_s2:
                dropped.append(r["id"])
            windows = {}
            v4_windows = {}
        if windows:
            for w, s in windows.items():
                s["mask_method"] = "variable_riparian_buffer_hand_masked"
                r[f"stats_{w}"] = s
            for w, s in v4_windows.items():
                r[f"v4_stats_{w}"] = s
            r["_bootstrap"] = {
                w: results[(r["id"], w)]["samples"]
                for w in ("baseline", "pos", "regen")
                if (r["id"], w) in results
            }
            # Contagens da máscara: usa a janela regen; as demais devem ser
            # idênticas (mesma geometria) e a diferença é reportada.
            regen_mask = results[(r["id"], "regen")]["mask"]
            if int(regen_mask["n_pixels_restorable"]) < int(args.min_restorable_px):
                dropped_small.append(r["id"])
                continue
            r["search_bbox"] = results[(r["id"], "regen")]["bbox"]
            for w in WINDOWS:
                if f"stats_{w}" in r:
                    r[f"stats_{w}"]["bbox"] = r["search_bbox"]
            r["geometry_v5"] = {
                "buffer_method": "variable_width" if r.get("width_m") else "fixed_fallback",
                "buffer_m": r["buffer_m"],
                "buffer_area_m2": r["buffer_area_m2"],
                "buffer_area_ha": r["buffer_area_ha"],
                "width_m": r.get("width_m"),
                "width_source": r.get("width_source"),
                "n_pixels_buffer": regen_mask["n_pixels_buffer"],
                "n_pixels_excluded": regen_mask["n_pixels_excluded"],
                "n_pixels_restorable": regen_mask["n_pixels_restorable"],
                "n_pixels_validos": int(r.get("stats_regen", {}).get("n_pixels_validos") or 0),
                "n_pixels_hand": regen_mask["n_pixels_hand"],
                "frac_restorable": regen_mask["frac_restorable"],
                "mask_counts": regen_mask["counts"],
                "hand": {
                    "applied": True,
                    "threshold_m": args.hand_threshold,
                    "source": hand_meta["source"],
                    "resolution_m": hand_meta["resolution_m"],
                },
                "legal_app": r.get("legal_app") or {"status": "no_width",
                                                    "frac": None},
                "geometry_source": r.get("geometry_source"),
                "ana": r.get("ana"),
            }
            r["mask_method"] = "variable_riparian_buffer_hand_masked"
            r["area_ha"] = round(
                (r["buffer_area_m2"] / 10000.0) * regen_mask["frac_restorable"], 3
            )
            scored_reaches.append(r)
    log(f"trechos pontuados: {len(scored_reaches)}; descartados: "
        f"{len(dropped)} sem cena + {len(dropped_small)} máscara pequena",
        args.quiet)
    if not scored_reaches:
        raise RuntimeError("nenhum trecho com stats S2; use --synthetic/--no-s2")

    # Ablação: mesmo trecho, mesma janela, buffer 200 m vs geometria v5.
    pairs = []
    for r in scored_reaches:
        if not all(f"v4_stats_{w}" in r for w in WINDOWS):
            continue
        v4_score = score_reach(
            r.get("v4_stats_pre") or {}, r.get("v4_stats_pos") or {},
            r.get("v4_stats_regen") or {},
            reach_area_ha=float(r.get("v4_buffer_area_ha")
                               or r["buffer_area_m2"] / 10000.0),
            stats_baseline=r.get("v4_stats_baseline"),
        )
        v5_score = score_reach(
            r.get("stats_pre") or {}, r.get("stats_pos") or {},
            r.get("stats_regen") or {},
            reach_area_ha=float(r["area_ha"]),
            stats_baseline=r.get("stats_baseline"),
        )
        pairs.append({
            "v4_id": r["id"], "v5_id": r["id"],
            "v4_score": v4_score["score"], "v5_score": v5_score["score"],
            "v4_components": v4_score["components"],
            "v5_components": v5_score["components"],
        })
    if pairs:
        from app.services.bands import percentile_cutoffs as _pc

        common_cut = _pc([p["v4_score"] for p in pairs])
        for p in pairs:
            p["v4_band"] = _v4_band(p["v4_score"], common_cut)
            p["v5_band"] = _v4_band(p["v5_score"], common_cut)
    from app.services.v5_geometry import ablation_summary

    ablation = ablation_summary(pairs, top_k=min(20, len(pairs))) if pairs else {
        "method": "paired_v4_v5_geometry", "n_pairs": 0,
        "note": "sem pares (--no-s2 ou menos de 1 trecho)",
    }

    # Score/bandas/confiança publicados.
    scored = score_all(scored_reaches, bootstrap_seed=args.seed)
    cutoffs = assign_bands(scored)
    sensitivity = sensitivity_report(scored, seed=args.seed)
    annotate_rank_stability(scored, sensitivity)
    fc = to_geojson(scored)
    # Adiciona o bloco de geometria v5 e a proveniência por feição.
    by_id = {r["id"]: r for r in scored_reaches}
    for f in fc["features"]:
        p = f["properties"]
        r = by_id.get(p.get("id"))
        if r:
            p["geometry_v5"] = r.get("geometry_v5")
            p["geometry_source"] = r.get("geometry_source")
            p["width_m"] = r.get("width_m")
            p["buffer_m"] = r.get("buffer_m")
            p["buffer_area_ha"] = r.get("buffer_area_ha")
            p["legal_app"] = r.get("legal_app")
            p["ana"] = r.get("ana")
    bands = {label: 0 for label in BAND_ORDER}
    for r in scored:
        bands[r["band"]] = bands.get(r["band"], 0) + 1
    confidence_counts = {"low": 0, "medium": 0, "high": 0}
    for r in scored:
        if r.get("confidence") in confidence_counts:
            confidence_counts[r["confidence"]] += 1

    # Cobertura.
    ana_basin_len = float(ana_basin["nucomptrec"].sum()) if "nucomptrec" in ana_basin else 0.0
    coverage = _coverage_report(
        args, scored_reaches, ana_basin, ana_pilot, osm, basin_km2,
        hand_meta, epsg, dropped, dropped_small,
    )
    coverage["masks"] = _mask_coverage(scored_reaches)
    coverage["summary"]["mask_fractions"] = coverage["masks"]["frac_by_source"]
    coverage["buffer"]["legal_app"] = _legal_app_coverage(scored_reaches)
    coverage["osm_completeness"] = _osm_completeness(ana_pilot, osm, epsg)
    from app.services.v5_geometry import assert_coverage_consistent

    assert_coverage_consistent({**coverage["summary"],
                                "mask_fractions": coverage["masks"]["frac_by_source"]})

    summary = {
        "basin": args.basin,
        "version": "v5-geometria",
        "n_reaches": len(scored),
        "bands": bands,
        "band_counts": bands,
        "band_method": BAND_METHOD,
        "confidence_counts": confidence_counts,
        "score_mean": round(sum(r["score"] for r in scored) / max(len(scored), 1), 4),
        "frac_critical_reaches": round(
            sum(1 for r in scored if r["band"] in ("Urgente", "Alta"))
            / max(len(scored), 1), 4),
        "coverage": {
            "basin_area_km2": coverage["summary"]["basin_area_km2"],
            "pilot_fraction_of_basin": coverage["summary"]["pilot_fraction_of_basin"],
            "scored_fraction": coverage["summary"]["scored_fraction"],
            "legal_app_fraction_mean": coverage["summary"]["legal_app_fraction_mean"],
        },
    }

    methods = {
        "methods_version": _methods_version(),
        "weights": {
            "severity": 0.35, "no_regen": 0.25, "connectivity": 0.2,
            "risk": 0.15, "cost": 0.05,
        },
        "text": _methods_text(v4_methods.get("text") or ""),
        "geometry": _geometry_metadata(args, hand_meta, coverage),
        "buffer": {
            "buffer_m": FALLBACK_BUFFER_M,
            "buffer_method": "variable_width",
            "fallback_m": FALLBACK_BUFFER_M,
            "bbox_margin_m": 30.0,
            "bbox_method": "buffer_bounds_plus_margin",
            "mask_method": "variable_riparian_buffer_hand_masked",
            "stats_relative_to": "restorable_buffer_pixels",
            "resolution_m": STATS_RESOLUTION_M,
        },
        "baseline_window": list(WINDOWS["baseline"]),
        "windows": {w: list(v) for w, v in WINDOWS.items()},
        "confidence": confidence_rule(),
        "band_method": BAND_METHOD,
        "band_shares": dict(BAND_SHARES),
        "band_cutoffs": cutoffs,
        "band_method_absolute": BAND_METHOD_ABSOLUTE,
        "band_cutoffs_absolute": dict(ABSOLUTE_CUTOFFS),
        "bands": band_metadata(cutoffs),
        "sensitivity": sensitivity_metadata(sensitivity),
        "coverage": coverage["summary"],
        "ablation": ablation,
    }
    manifest = {
        "basin": args.basin,
        "version": "v5-geometria",
        "preview": True,
        "built_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "methods_version": _methods_version(),
        "region": "Bacia do Taquari-Antas (ANA DMI 10943228)",
        "buffer_m": FALLBACK_BUFFER_M,
        "buffer_margin_m": 30.0,
        "bbox_method": "buffer_bounds_plus_margin",
        "mask_method": "variable_riparian_buffer_hand_masked",
        "stats_relative_to": "restorable_buffer_pixels",
        "baseline_window": list(WINDOWS["baseline"]),
        "windows": {w: list(v) for w, v in WINDOWS.items()},
        "confidence": {**confidence_rule(), "seed": args.seed},
        "band_method": BAND_METHOD,
        "band_cutoffs": cutoffs,
        "reach_length_m": 500.0,
        "cloud_max": args.cloud_max,
        "top_n": args.top_n,
        "pilot_bbox": list(bbox),
        "n_reaches": len(scored),
        "synthetic": False,
        "search_bbox": _union_bbox(fc["features"]),
        "geometry": methods["geometry"],
        "coverage": coverage["summary"],
        "ablation": ablation,
        "files": [
            "reaches.geojson", "summary.json", "methods.json",
            "manifest.json", "coverage.json", "ablation.json",
        ],
    }
    return {
        "fc": fc, "summary": summary, "methods": methods,
        "manifest": manifest, "coverage": coverage, "ablation": ablation,
        "scored": scored, "basin_len_km": ana_basin_len / 1000.0,
    }


def _buffer_polygon(line_geojson, distance_m, epsg):
    from shapely.geometry import shape
    from pyproj import Transformer
    from shapely.ops import transform as shp_transform

    line = shape(line_geojson)
    fwd = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    line_utm = shp_transform(fwd.transform, line)
    return line_utm.buffer(distance_m, quad_segs=16, cap_style="round",
                           join_style="round")


def _union_bbox(features):
    lons, lats = [], []
    for f in features:
        geom = f.get("geometry") or {}

        def walk(c):
            if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
                lons.append(float(c[0]))
                lats.append(float(c[1]))
            elif isinstance(c, (list, tuple)):
                for x in c:
                    walk(x)

        walk(geom.get("coordinates") or [])
    if not lons:
        return None
    return [round(min(lons), 6), round(min(lats), 6),
            round(max(lons), 6), round(max(lats), 6)]


def _coverage_report(args, reaches, ana_basin, ana_pilot, osm, basin_km2,
                     hand_meta, epsg, dropped, dropped_small=None):
    from app.services.v5_geometry import basin_area_km2, coverage_by, summarize_pilot

    pilot_area = _project_bbox_area_km2(tuple(args.pilot_bbox), epsg)
    n_width = sum(1 for r in reaches if r.get("width_m"))
    n_hand = sum(1 for r in reaches if (r.get("geometry_v5") or {}).get("hand"))
    n_osm_fallback = sum(
        1 for r in reaches if r.get("geometry_source") == "osm_v4_fallback")
    n_osm_match = sum(
        1 for r in reaches
        if (r.get("geometry_v5") or {}).get("width_source")
        == "measured_osm_water_polygon")
    legal = _legal_app_coverage(reaches)
    by_order = []
    if "nuordemcda" in ana_basin:
        gdf = ana_basin.copy()
        gdf["length_m"] = gdf["nucomptrec"].astype(float) * 1000.0
        by_order = coverage_by(
            [{"order": str(int(v)) if v == v else "sem_ordem",
              "length_m": float(km) * 1000.0}
             for v, km in ana_basin.groupby("nuordemcda")["nucomptrec"].sum().items()],
            "order",
        )
    by_river = []
    if "noriocomp" in ana_basin:
        by_river = coverage_by(
            [{"river": str(name), "length_m": float(km) * 1000.0}
             for name, km in ana_basin.groupby("noriocomp")["nucomptrec"].sum().items()],
            "river",
        )
    summary = summarize_pilot(
        basin_area_km2_value=basin_km2,
        ana_length_km=float(ana_basin["nucomptrec"].sum()) if "nucomptrec" in ana_basin else 0.0,
        pilot_area_km2_value=pilot_area,
        n_ana_trechos=len(ana_basin),
        n_reaches=(len(reaches) + len(dropped)
                   + len(dropped_small or [])),
        n_reaches_scored=len(reaches),
        n_reaches_with_width=n_width,
        n_reaches_with_hand=n_hand,
        n_reaches_with_osm=n_osm_match,
        legal_fraction_mean=legal.get("mean_frac"),
        mask_fractions={},
    )
    return {
        "synthetic": False,
        "basin": {
            "name": "taquari_antas",
            "area_km2": round(basin_km2, 3),
            "source": "ANA/SNIRH — Micro Região Hidrográfica Taquari/Antas "
                      "(DMI 10943228)",
            "ana_version": str(ana_basin["dsversao"].iloc[0])
            if "dsversao" in ana_basin and len(ana_basin) else None,
        },
        "ana": {
            "scale": "1:250.000",
            "product": "BHO 2017 v2.3 (geoft_bho_trecho_drenagem)",
            "n_trechos": int(len(ana_basin)),
            "network_length_km": round(float(ana_basin["nucomptrec"].sum()), 3)
            if "nucomptrec" in ana_basin else 0.0,
            "by_order": by_order,
            "by_river": by_river[:30],
        },
        "pilot": {
            "bbox": list(args.pilot_bbox),
            "area_km2": round(pilot_area, 3),
            "fraction_of_basin": round(pilot_area / basin_km2, 4),
            "n_ana_trechos": int(len(ana_pilot)),
            "ana_length_km": round(float(ana_pilot["nucomptrec"].sum()), 3)
            if "nucomptrec" in ana_pilot else 0.0,
        },
        "reaches": {
            "n_reaches": (len(reaches) + len(dropped)
                          + len(dropped_small or [])),
            "n_reaches_scored": len(reaches),
            "scored_fraction": round(
                len(reaches) / max(len(reaches) + len(dropped)
                                   + len(dropped_small or []), 1), 4),
            "n_dropped_no_scenes": len(dropped),
            "n_dropped_small_mask": len(dropped_small or []),
            "n_reaches_with_width": n_width,
            "n_reaches_with_hand": n_hand,
            "n_reaches_with_osm_match": n_osm_match,
            "n_reaches_osm_fallback": n_osm_fallback,
        },
        "buffer": {
            "method": "variable_width",
            "fallback_m": FALLBACK_BUFFER_M,
            "n_width_measured": n_width,
            "width_m": _width_distribution(reaches),
            "legal_app": legal,
        },
        "masks": {},
        "hand": {
            "applied": True,
            "threshold_m": args.hand_threshold,
            "source": hand_meta["source"],
            "license": hand_meta["license"],
            "resolution_m": hand_meta["resolution_m"],
            "margin_m": hand_meta["margin_m"],
            "tiles": hand_meta["tiles"],
            "sensitivity": hand_meta["hand_sensitivity"],
        },
        "osm": osm.stats(),
        "osm_completeness": {},
        "summary": summary,
        "limitations": [
            "piloto de pontuação no baixo Taquari + afluentes; a bacia inteira "
            "entra na cobertura da rede ANA, não no HAND/score por trecho",
            "ANA/BHO é unifilar e não traz largura; a largura medida no OSM "
            "cobre só trechos com polígono d'água",
            "HAND euclidiano (sem roteamento de fluxo), DEM GLO-30 (DSM) "
            "inclui dossel/edificações; limiar publicado e sensibilidade 2/5/10 m",
            "máscaras OSM/ANA; MapBiomas não entrou nesta build (COG público "
            "indisponível sem credencial), declarado no manifest",
            "janelas sem pixel válido publicam NDVI null + "
            "valid_status=no_valid_pixels; não viram zero silencioso",
            "sem verdade de campo: cobertura e ablação não são acurácia",
        ],
    }


def _width_distribution(reaches):
    import statistics

    vals = [float(r["width_m"]) for r in reaches if r.get("width_m")]
    if not vals:
        return {"n": 0, "min": None, "median": None, "max": None}
    return {
        "n": len(vals),
        "min": round(min(vals), 2),
        "median": round(statistics.median(vals), 2),
        "max": round(max(vals), 2),
    }


def _legal_app_coverage(reaches):
    import statistics

    vals = []
    total_buf = total_overlap = 0.0
    for r in reaches:
        legal = r.get("legal_app") or {}
        if legal.get("frac") is None:
            continue
        vals.append(float(legal["frac"]))
        total_buf += float(legal.get("buffer_area_m2") or 0.0)
        total_overlap += float(legal.get("overlap_area_m2") or 0.0)
    if not vals:
        return {"n_measured": 0, "mean_frac": None, "median_frac": None,
                "min_frac": None, "max_frac": None, "weighted_frac": None}
    return {
        "n_measured": len(vals),
        "mean_frac": round(sum(vals) / len(vals), 4),
        "median_frac": round(statistics.median(vals), 4),
        "min_frac": round(min(vals), 4),
        "max_frac": round(max(vals), 4),
        "weighted_frac": round(total_overlap / total_buf, 4) if total_buf else None,
    }


def _mask_coverage(reaches):
    totals = {
        "water": 0, "urban": 0, "road": 0, "infrastructure": 0,
    }
    n_buffer = n_restorable = n_excluded = n_hand = 0
    for r in reaches:
        g = r.get("geometry_v5") or {}
        n_buffer += int(g.get("n_pixels_buffer") or 0)
        n_restorable += int(g.get("n_pixels_restorable") or 0)
        n_excluded += int(g.get("n_pixels_excluded") or 0)
        n_hand += int(g.get("n_pixels_hand") or 0)
        for name, value in (g.get("mask_counts") or {}).items():
            key = name.replace("n_pixels_", "")
            if key in totals:
                totals[key] += int(value)
    return {
        "pixels_buffer": n_buffer,
        "pixels_restorable": n_restorable,
        "pixels_excluded": n_excluded,
        "pixels_hand": n_hand,
        "pixels_outside_hand": max(0, n_buffer - n_hand),
        "frac_restorable": round(n_restorable / n_buffer, 4) if n_buffer else 0.0,
        "frac_excluded": round(n_excluded / n_buffer, 4) if n_buffer else 0.0,
        "frac_hand": round(n_hand / n_buffer, 4) if n_buffer else 0.0,
        "by_source": totals,
        "frac_by_source": {
            k: round(v / n_buffer, 4) if n_buffer else 0.0
            for k, v in totals.items()
        },
        "mapbiomas": {
            "available": False,
            "status": "not_used_public_cog_unavailable",
            "note": "as máscaras usam OSM/ANA; o bloco MapBiomas fica "
                    "declarado e pode ser ativado com --mapbiomas",
        },
    }


def _geometry_metadata(args, hand_meta, coverage):
    return {
        "buffer_method": "variable_width",
        "app_table": "Lei 12.651/2012, art. 4º, I (largura do leito)",
        "fallback_m": FALLBACK_BUFFER_M,
        "width_sources": ["osm_water_polygon", "osm_width", "fallback"],
        "hand": {
            "method": "euclidean_nearest_drainage",
            "threshold_m": args.hand_threshold,
            "sensitivity_thresholds_m": [2.0, 5.0, 10.0],
            "source": hand_meta["source"],
            "license": hand_meta["license"],
            "resolution_m": hand_meta["resolution_m"],
            "margin_m": hand_meta["margin_m"],
            "sensitivity": hand_meta["hand_sensitivity"],
        },
        "masks": {
            "sources": ["water", "urban", "road", "infrastructure"],
            "mapbiomas": {
                "available": False,
                "status": "not_used_public_cog_unavailable",
                "classes": {"water": [33], "urban": [24], "mining": [30],
                            "aquaculture": [31]},
            },
        },
        "ana": {
            "scale": "1:250.000",
            "product": "BHO 2017 v2.3",
            "role": "hidrografia primária; OSM como fallback/comparação",
        },
        "osm": {
            "license": "ODbL 1.0 © OpenStreetMap contributors",
            "role": "largura, máscaras e completude; não é verdade ecológica",
        },
        "coverage": coverage["summary"],
        "limitations": coverage["limitations"],
    }


def _methods_text(v4_text: str) -> str:
    return (v4_text.rstrip() + "\n\n"
            "Geometria v5 (ticket #20 / Fase 2):\n"
            "- Hidrografia primária ANA/BHO 2017 1:250.000 (rede unifilar); "
            "OSM entra como fallback, comparação de completude e fonte de "
            "largura (waterway=riverbank, natural=water, water).\n"
            "- Buffer variável pela largura do leito: largura/2 + faixa do "
            "art. 4º, I (30/50/100/200/500 m). Sem largura medida/declarada, "
            "fallback fixo de 200 m da linha (baseline da v4), declarado no "
            "manifest; o fallback não é faixa legal.\n"
            "- HAND = z - z(drenagem mais próxima) no Copernicus DEM GLO-30 "
            "(30 m), distância euclidiana sem roteamento de fluxo; limiar "
            "publicado (default 5 m) e sensibilidade 2/5/10 m. O DEM é DSM "
            "(inclui dossel/edificações) e o HAND é recortado com margem de "
            "2 km para reduzir borda.\n"
            "- Máscara restaurável = buffer ∩ HAND ≤ limiar ∩ fora de água/"
            "urbano/estrada/infraestrutura. Água: polígonos OSM + linha do "
            "canal; urbano: landuse residencial/comercial/industrial; estrada: "
            "highway; infraestrutura: ferrovia, linha de transmissão, duto e "
            "aeródromo. MapBiomas fica declarado como fonte opcional "
            "(--mapbiomas); sem COG público a build usa OSM/ANA e reporta.\n"
            "- Cobertura: a bacia inteira (ANA DMI Taquari/Antas) é medida na "
            "rede ANA; a pontuação é um piloto no baixo Taquari + afluentes. "
            "O coverage.json declara o recorte, a fração da bacia, a "
            "completude OSM e as limitações; nada é extrapolado para a bacia.\n"
            "- Ablação v4×v5: mesma janela S2 e mesmo trecho, comparando o "
            "buffer fixo de 200 m (v4) com o buffer variável ∩ HAND ∩ máscaras "
            "(v5). O relatório publica delta de escore, migração de banda, "
            "rank e top-k; a v4 publicada não é recalculada nem alterada.\n")


# ---------------------------------------------------------------------------
# Main


def _publish(args, out: Path, result: dict):
    pub_dir = Path(args.publish_dir) if args.publish_dir else (
        REPO_ROOT / "frontend" / "public" / "data" / "basins" / args.basin
        / "v5-geometria"
    )
    pub_dir.mkdir(parents=True, exist_ok=True)
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json"):
        src = out / name
        if src.is_file():
            (pub_dir / name).write_text(src.read_text())
    basins_json = REPO_ROOT / "frontend" / "public" / "data" / "basins" / "basins.json"
    if basins_json.is_file():
        doc = json.loads(basins_json.read_text())
        found = False
        for b in doc:
            if b.get("basin") == args.basin:
                versions = list(b.get("versions") or [])
                if "v5-geometria" not in versions:
                    versions.append("v5-geometria")
                b["versions"] = versions
                b["latest"] = "v4"
                b["preview"] = "v5-geometria"
                found = True
        if not found:
            doc.append({"basin": args.basin,
                        "versions": ["v1", "v2", "v3", "v4", "v5-geometria"],
                        "latest": "v4", "preview": "v5-geometria"})
        basins_json.write_text(json.dumps(doc, ensure_ascii=False) + "\n")
    log(f"publicado: {pub_dir}", args.quiet)


def main(argv=None) -> int:
    args = parse_args(argv)
    out = Path(args.out) if args.out else (
        REPO_ROOT / "backend" / "data" / "basins" / args.basin / "v5-geometria"
    )
    if args.synthetic:
        reaches, coverage = run_synthetic(args)
        # Reaproveita o pipeline de score/bandas com stats sintéticas.
        from app.services.bands import (
            ABSOLUTE_CUTOFFS, BAND_METHOD, BAND_METHOD_ABSOLUTE, BAND_ORDER,
            BAND_SHARES, assign_bands, band_metadata,
        )
        from app.services.confidence import confidence_rule
        from app.services.reaches_service import score_all, to_geojson
        from app.services.sensitivity import (
            annotate_rank_stability, sensitivity_metadata, sensitivity_report,
        )
        from app.services.v5_geometry import ablation_summary

        scored = score_all(reaches, bootstrap_seed=args.seed)
        cutoffs = assign_bands(scored)
        sensitivity = sensitivity_report(scored, seed=args.seed)
        annotate_rank_stability(scored, sensitivity)
        fc = to_geojson(scored)
        by_id = {r["id"]: r for r in reaches}
        for f in fc["features"]:
            p = f["properties"]
            r = by_id.get(p.get("id"))
            if r:
                p["geometry_v5"] = r["geometry_v5"]
                p["geometry_source"] = r["geometry_source"]
                p["width_m"] = r.get("width_m")
                p["buffer_m"] = r.get("buffer_m")
                p["buffer_area_ha"] = r.get("buffer_area_ha")
                p["legal_app"] = r["geometry_v5"].get("legal_app")
        pairs = [{
            "v4_id": r["id"], "v5_id": r["id"],
            "v4_score": max(0.0, min(1.0, r["geometry_v5"]["legal_app"]["frac"]
                                       if r["geometry_v5"]["legal_app"]["frac"]
                                       else 0.5)),
            "v5_score": max(0.0, min(1.0, r["geometry_v5"]["legal_app"]["frac"]
                                       if r["geometry_v5"]["legal_app"]["frac"]
                                       else 0.5)),
            "v4_band": "Média", "v5_band": "Média",
        } for r in reaches]
        # Ablação sintética precisa de variação real para exercitar o contrato.
        for i, p in enumerate(pairs):
            p["v4_score"] = round(0.2 + i / max(len(pairs), 1) * 0.6, 4)
            p["v5_score"] = round(min(1.0, p["v4_score"] + 0.05), 4)
            p["v4_band"] = "Baixa" if p["v4_score"] < 0.5 else "Média"
            p["v5_band"] = "Baixa" if p["v5_score"] < 0.5 else "Média"
        ablation = ablation_summary(pairs, top_k=min(20, len(pairs)))
        bands = {label: 0 for label in BAND_ORDER}
        for r in scored:
            bands[r["band"]] = bands.get(r["band"], 0) + 1
        conf = {"low": 0, "medium": 0, "high": 0}
        for r in scored:
            if r.get("confidence") in conf:
                conf[r["confidence"]] += 1
        summary = {
            "basin": args.basin, "version": "v5-geometria",
            "n_reaches": len(scored), "bands": bands, "band_counts": bands,
            "band_method": BAND_METHOD, "confidence_counts": conf,
            "score_mean": round(sum(r["score"] for r in scored) / max(len(scored), 1), 4),
            "frac_critical_reaches": round(
                sum(1 for r in scored if r["band"] in ("Urgente", "Alta"))
                / max(len(scored), 1), 4),
            "coverage": {
                "basin_area_km2": coverage["basin"]["area_km2"],
                "pilot_fraction_of_basin": coverage["pilot"]["fraction_of_basin"],
                "scored_fraction": 1.0,
                "legal_app_fraction_mean": coverage["buffer"]["legal_app"]["mean_frac"],
            },
        }
        methods = {
            "methods_version": _methods_version(),
            "weights": {"severity": 0.35, "no_regen": 0.25, "connectivity": 0.2,
                        "risk": 0.15, "cost": 0.05},
            "text": _methods_text("(texto v4 herdado no build real)"),
            "geometry": _geometry_metadata(args, {
                "source": "synthetic", "license": "synthetic",
                "resolution_m": DEM_RESOLUTION_M, "margin_m": 0.0,
                "hand_sensitivity": {}, "tiles": [],
            }, coverage),
            "buffer": {
                "buffer_m": FALLBACK_BUFFER_M, "buffer_method": "variable_width",
                "fallback_m": FALLBACK_BUFFER_M, "bbox_margin_m": 30.0,
                "bbox_method": "buffer_bounds_plus_margin",
                "mask_method": "variable_riparian_buffer_hand_masked",
                "stats_relative_to": "restorable_buffer_pixels",
                "resolution_m": STATS_RESOLUTION_M,
            },
            "baseline_window": list(WINDOWS["baseline"]),
            "windows": {w: list(v) for w, v in WINDOWS.items()},
            "confidence": confidence_rule(),
            "band_method": BAND_METHOD, "band_shares": dict(BAND_SHARES),
            "band_cutoffs": cutoffs, "band_method_absolute": BAND_METHOD_ABSOLUTE,
            "band_cutoffs_absolute": dict(ABSOLUTE_CUTOFFS),
            "bands": band_metadata(cutoffs),
            "sensitivity": sensitivity_metadata(sensitivity),
            "coverage": coverage["summary"], "ablation": ablation,
        }
        manifest = {
            "basin": args.basin, "version": "v5-geometria", "preview": True,
            "built_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "methods_version": _methods_version(),
            "region": "sintético (teste de contrato)",
            "buffer_m": FALLBACK_BUFFER_M, "buffer_margin_m": 30.0,
            "bbox_method": "buffer_bounds_plus_margin",
            "mask_method": "variable_riparian_buffer_hand_masked",
            "stats_relative_to": "restorable_buffer_pixels",
            "baseline_window": list(WINDOWS["baseline"]),
            "windows": {w: list(v) for w, v in WINDOWS.items()},
            "confidence": {**confidence_rule(), "seed": args.seed},
            "band_method": BAND_METHOD, "band_cutoffs": cutoffs,
            "reach_length_m": 500.0, "cloud_max": args.cloud_max,
            "top_n": args.top_n, "pilot_bbox": list(args.pilot_bbox),
            "n_reaches": len(scored), "synthetic": True,
            "search_bbox": _union_bbox(fc["features"]),
            "geometry": methods["geometry"], "coverage": coverage["summary"],
            "ablation": ablation,
            "files": ["reaches.geojson", "summary.json", "methods.json",
                      "manifest.json", "coverage.json", "ablation.json"],
        }
        result = {"fc": fc, "summary": summary, "methods": methods,
                  "manifest": manifest, "coverage": coverage,
                  "ablation": ablation}
    else:
        result = run_real(args, out)

    tmp = Path(tempfile.mkdtemp(prefix="build_v5_geometry_"))
    try:
        (tmp / "reaches.geojson").write_text(
            json.dumps(result["fc"], ensure_ascii=False) + "\n")
        _write_json(tmp / "summary.json", result["summary"])
        _write_json(tmp / "methods.json", result["methods"])
        _write_json(tmp / "manifest.json", result["manifest"])
        _write_json(tmp / "coverage.json", result["coverage"])
        _write_json(tmp / "ablation.json", result["ablation"])
        if out.exists():
            shutil.rmtree(out)
        shutil.move(str(tmp), str(out))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"OK: {result['summary']['n_reaches']} trechos → {out}", args.quiet)
    if args.publish:
        _publish(args, out, result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
