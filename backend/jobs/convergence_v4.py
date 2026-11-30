#!/usr/bin/env python3
"""Convergência da v4 (ticket #17) — aquisição, artefato, relatório e figura.

Uso (rede habilitada; cache em /tmp/orbee-jobs/convergence por padrão)::

    python backend/jobs/convergence_v4.py \
        --reaches backend/data/basins/taquari/v4/reaches.geojson \
        --out v2_validation/convergencia_v4.json \
        --report docs/v5/06-convergencia-v4.md \
        --figure v2_validation/evidencias/convergencia_v4.png

Para reproduzir sem rede (cache já baixado)::

    python backend/jobs/convergence_v4.py ... --offline

O job **não escreve** em ``backend/data/basins/taquari/v4``. Dados brutos de
CAR/OSM/alerta ficam só no cache local; o JSON publicado contém apenas
agregados (CAR por bloco com k mínimo, sem código/limite de imóvel).

Fontes: MapBiomas Collection 11 (plataforma MapBiomas), MapBiomas Alerta
(GraphQL público), Hansen/GFW GFC-2024-v1.12 (GCS), CAR/SICAR (WFS público,
agregado), OSM/Overpass (contexto). SOS não é usada sem autorização;
GLAD/RADD não entram sem chave/footprint confirmado.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
from PIL import Image
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.windows import Window, transform as window_transform
from scipy.ndimage import convolve
from shapely import wkt
from shapely.geometry import box, shape
from shapely.ops import transform as shp_transform
from shapely.strtree import STRtree

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.convergence import spatial_blocks  # noqa: E402
from app.services.convergence_v4 import (  # noqa: E402
    AGRO_INTENSO_THRESHOLD,
    ALERT_RADII_M,
    BLOCK_SIZES_M,
    CAR_K_MIN,
    HANSEN_LOSS_THRESHOLD,
    MB_ALL_GROUPS,
    TRANSITION_THRESHOLD,
    build_artifact,
)

UA = "orbee-convergence/1.0 (ticket #17; research; +https://orbee.online)"
HTTP_HEADERS = {"User-Agent": UA}
MB_HEADERS = {**HTTP_HEADERS, "tenant-id": "mapbiomas"}

MAPBIOMAS_SUBTHEME = "coverage_coverage-30m-droufo"
MAPBIOMAS_LEGEND = "coverage-bypu14"
MAPBIOMAS_COLLECTION = 11
MAPBIOMAS_YEARS = (2023, 2025)
MAPBIOMAS_COLORS = {
    "#1F8D49": "floresta",
    "#007785": "floresta",
    "#7DC975": "floresta",
    "#228C70": "floresta",
    "#04381D": "floresta",
    "#02D659": "floresta",
    "#D6BC74": "campo",
    "#86B074": "campo",
    "#519799": "campo",
    "#81DBBF": "campo",
    "#FFAA5F": "campo",
    "#FC8114": "campo",
    "#AD5100": "campo",
    "#FFEFC3": "agro",
    "#EDDE8E": "agro",
    "#E974ED": "agro",
    "#C27BA0": "agro",
    "#F5B3C8": "agro",
    "#DB7093": "agro",
    "#C71585": "agro",
    "#FF69B4": "agro",
    "#F54CA9": "agro",
    "#D082DE": "agro",
    "#D68FE2": "agro",
    "#9932CC": "agro",
    "#9065D0": "agro",
    "#E6CCFF": "agro",
    "#7A5900": "silvicultura",
    "#D4271E": "nao_vegetado",
    "#FFA07A": "nao_vegetado",
    "#9C0027": "nao_vegetado",
    "#757272": "nao_vegetado",
    "#403D3E": "nao_vegetado",
    "#DB4D4F": "nao_vegetado",
    "#2532E4": "agua",
    "#091077": "agua",
}

GFW_HANSEN_BASE = (
    "https://storage.googleapis.com/earthenginepartners-hansen/"
    "GFC-2024-v1.12/Hansen_GFC-2024-v1.12_"
)
HANSEN_TILE = "20S_060W"

ALERT_START = "2023-06-01"
ALERT_END = "2026-08-31"
ALERT_GRAPHQL = "https://plataforma.alerta.mapbiomas.org/client/v2/graphql"
CAR_WFS = "https://geoserver.car.gov.br/geoserver/sicar/wfs"
OVERPASS = "https://overpass-api.de/api/interpreter"


# --- utilidades -----------------------------------------------------------


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def http_bytes(url: str, *, headers: Mapping[str, str] | None = None,
               timeout: int = 180) -> bytes:
    request = urllib.request.Request(url, headers=dict(headers or HTTP_HEADERS))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def http_json(url: str, *, headers: Mapping[str, str] | None = None,
              timeout: int = 180) -> Any:
    return json.loads(http_bytes(url, headers=headers, timeout=timeout))


def curl_json(url: str, *, timeout: int = 300) -> Any:
    """CAR WFS usa TLS que o urllib desta máquina recusa; curl funciona."""
    result = subprocess.run(
        ["curl", "-sSL", "-m", str(timeout), "-A", UA, url],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"curl falhou ({result.returncode}): "
            f"{result.stderr.decode('utf-8', 'replace')[:500]}"
        )
    return json.loads(result.stdout)


def centroid(geometry: Mapping[str, Any]) -> list[float]:
    point = shape(geometry).centroid
    return [float(point.x), float(point.y)]


def load_reaches(path: Path) -> list[dict[str, Any]]:
    doc = read_json(path)
    reaches: list[dict[str, Any]] = []
    for feature in doc.get("features", []):
        props = feature.get("properties") or {}
        geometry = feature.get("geometry")
        if not geometry:
            raise ValueError(f"trecho {props.get('id')!r} sem geometria")
        reaches.append(
            {
                "id": str(props["id"]),
                "band": str(props["band"]),
                "score": float(props["score"]),
                "geometry": geometry,
                "centroid": centroid(geometry),
                "properties": props,
            }
        )
    if not reaches:
        raise ValueError("reaches.geojson vazio")
    return reaches


def buffer_polygon(reach: Mapping[str, Any], radius_m: float,
                   to_local: Transformer, to_wgs: Transformer):
    geom = shape(reach["geometry"])
    local = shp_transform(to_local.transform, geom).buffer(float(radius_m))
    return shp_transform(to_wgs.transform, local)


def block_polygon(block: Mapping[str, Any], block_size_m: float,
                  reference_lat: float, to_local: Transformer):
    radius = 6_371_008.8
    x0 = block["ix"] * block_size_m
    x1 = (block["ix"] + 1) * block_size_m
    y0 = block["iy"] * block_size_m
    y1 = (block["iy"] + 1) * block_size_m
    lon0 = math.degrees(x0 / (radius * math.cos(math.radians(reference_lat))))
    lon1 = math.degrees(x1 / (radius * math.cos(math.radians(reference_lat))))
    lat0 = math.degrees(y0 / radius)
    lat1 = math.degrees(y1 / radius)
    return shp_transform(to_local.transform, box(lon0, lat0, lon1, lat1))


# --- MapBiomas ------------------------------------------------------------


def mapbiomas_image(
    year: int, bbox: Sequence[float], cache_dir: Path, *, dimension: int = 2000
) -> Image.Image:
    path = cache_dir / f"mapbiomas_{MAPBIOMAS_COLLECTION}_{year}.png"
    if path.exists():
        return Image.open(path).convert("RGBA")
    minx, miny, maxx, maxy = bbox
    params = {
        "subthemeKey": MAPBIOMAS_SUBTHEME,
        "legendKey": MAPBIOMAS_LEGEND,
        "year": str(year),
        "pixelValue": [str(value) for value in range(0, 92)],
        "bounds": json.dumps(
            [[[minx, miny], [minx, maxy], [maxx, maxy], [maxx, miny],
              [minx, miny]]]
        ),
        "dimensions": str(dimension),
    }
    url = (
        "https://prd.plataforma.mapbiomas.org/api/v1/brazil/maps/image.png?"
        + urllib.parse.urlencode(params, doseq=True)
    )
    payload = http_bytes(url, headers=MB_HEADERS, timeout=240)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return Image.open(io.BytesIO(payload)).convert("RGBA")


def decode_mapbiomas(image: Image.Image) -> tuple[np.ndarray, int]:
    array = np.asarray(image)
    height, width = array.shape[:2]
    hexes = np.array(
        ["#%02X%02X%02X" % tuple(pixel[:3])
         for pixel in array.reshape(-1, 4)]
    ).reshape(height, width)
    groups = np.full((height, width), "nodata", dtype=object)
    for color, group in MAPBIOMAS_COLORS.items():
        groups[(hexes == color) & (array[:, :, 3] > 0)] = group
    unknown = int(
        ((groups == "nodata") & (array[:, :, 3] > 0)).sum()
    )
    return groups, unknown


def mapbiomas_stats(
    reaches: Sequence[Mapping[str, Any]],
    bbox: Sequence[float],
    cache_dir: Path,
    *,
    to_local: Transformer,
    to_wgs: Transformer,
    offline: bool,
) -> dict[str, Any]:
    path = cache_dir / "mapbiomas_stats.json"
    if path.exists() and offline:
        return read_json(path)
    images = {
        year: mapbiomas_image(year, bbox, cache_dir)
        for year in MAPBIOMAS_YEARS
    }
    groups = {}
    unknown_total = 0
    for year, image in images.items():
        decoded, unknown = decode_mapbiomas(image)
        groups[year] = decoded
        unknown_total += unknown
    sizes = {year: image.size for year, image in images.items()}
    if len(set(sizes.values())) != 1:
        raise RuntimeError(f"imagens MapBiomas com tamanhos diferentes: {sizes}")
    minx, miny, maxx, maxy = bbox
    width, height = sizes[MAPBIOMAS_YEARS[-1]]
    transform = from_bounds(minx, miny, maxx, maxy, width, height)

    out: dict[str, Any] = {}
    for reach in reaches:
        reach_id = str(reach["id"])
        buffer = buffer_polygon(reach, 200.0, to_local, to_wgs)
        bounds = buffer.bounds
        col0 = max(0, int((bounds[0] - minx) / (maxx - minx) * width) - 2)
        col1 = min(width, int((bounds[2] - minx) / (maxx - minx) * width) + 3)
        row0 = max(0, int((maxy - bounds[3]) / (maxy - miny) * height) - 2)
        row1 = min(height, int((maxy - bounds[1]) / (maxy - miny) * height) + 3)
        if col0 >= col1 or row0 >= row1:
            raise RuntimeError(f"buffer {reach_id!r} fora da imagem MapBiomas")
        window = Window(col0, row0, col1 - col0, row1 - row0)
        window_transform_ = window_transform(window, transform)
        mask = rasterize(
            [(buffer, 1)],
            out_shape=(row1 - row0, col1 - col0),
            transform=window_transform_,
            fill=0,
            dtype="uint8",
            all_touched=True,
        ).astype(bool)
        counts: dict[str, dict[str, int]] = {}
        for year, group in groups.items():
            values = group[row0:row1, col0:col1][mask]
            values = values[values != "nodata"]
            counts[str(year)] = {
                key: int((values == key).sum()) for key in MB_ALL_GROUPS
            }
            counts[str(year)]["n_pixels"] = int(values.size)
        first = groups[MAPBIOMAS_YEARS[0]][row0:row1, col0:col1]
        last = groups[MAPBIOMAS_YEARS[-1]][row0:row1, col0:col1]
        valid = mask & (first != "nodata") & (last != "nodata")
        land = valid & (first != "agua") & (last != "agua")
        loss = land & (first == "floresta") & (last != "floresta")
        # Núcleo 3x3: exige maioria de pixels de perda em volta do pixel para
        # reduzir transições espúrias de borda entre classes anuais.
        neighborhood = convolve(
            loss.astype(np.uint8),
            np.ones((3, 3), dtype=np.uint8),
            mode="constant",
        )
        core = loss & (neighborhood >= 5)
        out[reach_id] = {
            "counts": counts,
            "n_land": int(land.sum()),
            "n_valid": int(valid.sum()),
            "transition_loss_pixels": int(loss.sum()),
            "transition_core_pixels": int(core.sum()),
            "transition_fraction": (
                float(core.sum() / land.sum()) if land.sum() else 0.0
            ),
        }
    result = {
        "years": list(MAPBIOMAS_YEARS),
        "collection": MAPBIOMAS_COLLECTION,
        "legend": MAPBIOMAS_LEGEND,
        "bbox": list(bbox),
        "image_size": list(sizes[MAPBIOMAS_YEARS[-1]]),
        "unknown_color_pixels": unknown_total,
        "reaches": out,
    }
    write_json(path, result)
    return result


# --- MapBiomas Alerta -----------------------------------------------------


def alert_query(bbox: Sequence[float], page: int) -> dict[str, Any]:
    query = f"""
    query {{
      alerts(
        limit: 1000,
        page: {page},
        startDate: "{ALERT_START}",
        endDate: "{ALERT_END}",
        boundingBox: {json.dumps(list(bbox))}
      ) {{
        collection {{
          alertCode
          areaHa
          detectedAt
          publishedAt
          geometryWkt
        }}
      }}
    }}
    """
    body = json.dumps({"query": query}).encode("utf-8")
    request = urllib.request.Request(
        ALERT_GRAPHQL,
        data=body,
        headers={**HTTP_HEADERS, "content-type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        payload = json.loads(response.read())
    if "errors" in payload:
        raise RuntimeError(f"MapBiomas Alerta: {payload['errors']}")
    return payload["data"]["alerts"]["collection"]


def mapbiomas_alerts(
    reaches: Sequence[Mapping[str, Any]],
    bbox: Sequence[float],
    cache_dir: Path,
    *,
    to_local: Transformer,
    to_wgs: Transformer,
    offline: bool,
) -> dict[str, Any]:
    raw_path = cache_dir / "mapbiomas_alerts_raw.json"
    stats_path = cache_dir / "alerts_by_radius.json"
    if stats_path.exists() and offline:
        return read_json(stats_path)
    raw_alerts: list[dict[str, Any]] = []
    if raw_path.exists():
        raw_alerts = read_json(raw_path)
    if not offline and not raw_alerts:
        page = 1
        while True:
            collection = alert_query(bbox, page)
            if not collection:
                break
            raw_alerts.extend(collection)
            if len(collection) < 1000:
                break
            page += 1
        write_json(raw_path, raw_alerts)

    geometries = []
    for alert in raw_alerts:
        wkt_text = alert.get("geometryWkt")
        if not wkt_text:
            continue
        try:
            geometries.append(wkt.loads(wkt_text))
        except Exception:
            continue
    tree = STRtree(geometries) if geometries else None

    by_radius: dict[str, dict[str, int]] = {
        str(radius): {} for radius in ALERT_RADII_M
    }
    alert_codes_by_reach: dict[str, list[int]] = {}
    for reach in reaches:
        reach_id = str(reach["id"])
        alert_codes_by_reach[reach_id] = []
        for radius in ALERT_RADII_M:
            buffer = buffer_polygon(reach, radius, to_local, to_wgs)
            indices = tree.query(buffer) if tree is not None else []
            hits = [
                int(raw_alerts[index]["alertCode"])
                for index in indices
                if geometries[index].intersects(buffer)
            ]
            by_radius[str(radius)][reach_id] = len(hits)
            if radius == 200:
                alert_codes_by_reach[reach_id] = sorted(set(hits))
    result = {
        "window": [ALERT_START, ALERT_END],
        "n_alerts_bbox": len(raw_alerts),
        "n_alerts_with_geometry": len(geometries),
        "by_radius": by_radius,
        "codes_by_reach_200m": alert_codes_by_reach,
        "bbox": list(bbox),
    }
    write_json(stats_path, result)
    return result


# --- Hansen/GFW -----------------------------------------------------------


def hansen_stats(
    reaches: Sequence[Mapping[str, Any]],
    cache_dir: Path,
    *,
    to_local: Transformer,
    to_wgs: Transformer,
    offline: bool,
) -> dict[str, Any]:
    path = cache_dir / "hansen_stats.json"
    if path.exists() and offline:
        return read_json(path)
    import rasterio
    from rasterio.windows import from_bounds

    loss_url = f"{GFW_HANSEN_BASE}lossyear_{HANSEN_TILE}.tif"
    tree_url = f"{GFW_HANSEN_BASE}treecover2000_{HANSEN_TILE}.tif"
    out: dict[str, Any] = {}
    with rasterio.open("/vsicurl/" + loss_url) as loss_src, rasterio.open(
        "/vsicurl/" + tree_url
    ) as tree_src:
        for reach in reaches:
            reach_id = str(reach["id"])
            buffer = buffer_polygon(reach, 200.0, to_local, to_wgs)
            window = from_bounds(*buffer.bounds, loss_src.transform)
            window = window.round_offsets().round_lengths()
            loss = loss_src.read(1, window=window)
            tree = tree_src.read(1, window=window)
            transform = loss_src.window_transform(window)
            mask = rasterize(
                [(buffer, 1)],
                out_shape=loss.shape,
                transform=transform,
                fill=0,
                dtype="uint8",
                all_touched=True,
            ).astype(bool)
            n = int(mask.sum())
            loss_values = loss[mask]
            tree_values = tree[mask]
            out[reach_id] = {
                "n_pixels": n,
                "treecover2000_mean": (
                    float(tree_values.mean()) if n else None
                ),
                "loss_2023_24": (
                    float(
                        ((loss_values == 23) | (loss_values == 24)).sum() / n
                    )
                    if n
                    else None
                ),
                "loss_2022_24": (
                    float(
                        ((loss_values >= 22) & (loss_values <= 24)).sum() / n
                    )
                    if n
                    else None
                ),
                "loss_2024": (
                    float((loss_values == 24).sum() / n) if n else None
                ),
                "loss_any": (
                    float((loss_values > 0).sum() / n) if n else None
                ),
            }
    result = {
        "product": "Hansen/GFW GFC-2024-v1.12",
        "tile": HANSEN_TILE,
        "loss_years": [2023, 2024],
        "reaches": out,
    }
    write_json(path, result)
    return result


# --- CAR/SICAR ------------------------------------------------------------


def car_pages(bbox: Sequence[float], cache_dir: Path) -> list[dict[str, Any]]:
    path = cache_dir / "car_imoveis_bbox.json"
    if path.exists():
        return read_json(path)["features"]
    features: list[dict[str, Any]] = []
    start = 0
    while True:
        params = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeName": "sicar:sicar_imoveis_rs",
            "bbox": ",".join(str(value) for value in bbox) + ",EPSG:4326",
            "outputFormat": "application/json",
            "count": "1000",
            "startIndex": str(start),
        }
        url = CAR_WFS + "?" + urllib.parse.urlencode(params)
        page = curl_json(url, timeout=240)
        page_features = page.get("features", [])
        features.extend(page_features)
        if len(page_features) < 1000:
            break
        start += 1000
        if start > 20_000:
            raise RuntimeError("CAR: paginação excessiva")
    write_json(path, {"type": "FeatureCollection", "features": features})
    return features


def car_stats(
    blocks: Sequence[Mapping[str, Any]],
    bbox: Sequence[float],
    cache_dir: Path,
    *,
    block_size_m: float,
    reference_lat: float,
    to_local: Transformer,
    offline: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    path = cache_dir / "car_blocks.json"
    if path.exists() and offline:
        doc = read_json(path)
        return doc["blocks"], doc["meta"]
    try:
        features = car_pages(bbox, cache_dir)
    except Exception as exc:  # fonte opcional: registra e segue
        return [], {
            "status": "unavailable",
            "error": str(exc)[:500],
            "n_features": 0,
        }
    geometries = []
    for feature in features:
        try:
            geometries.append(shp_transform(to_local.transform,
                                            shape(feature["geometry"])))
        except Exception:
            continue
    tree = STRtree(geometries) if geometries else None
    out: list[dict[str, Any]] = []
    for block in blocks:
        block_geom = block_polygon(
            block, block_size_m, reference_lat, to_local
        )
        indices = tree.query(block_geom) if tree is not None else []
        hits = [index for index in indices if geometries[index].intersects(block_geom)]
        intersections = [geometries[index].intersection(block_geom) for index in hits]
        intersections = [geom for geom in intersections if not geom.is_empty]
        union = None
        if intersections:
            from shapely.ops import unary_union
            union = unary_union(intersections)
        area = float(union.area) if union is not None else 0.0
        out.append(
            {
                "block_id": block["block_id"],
                "n_properties": len(hits),
                "coverage_frac": (area / block_geom.area) if block_geom.area else 0.0,
                "car_area_ha": area / 10_000,
                "block_area_ha": block_geom.area / 10_000,
            }
        )
    meta = {
        "status": "used",
        "n_features": len(geometries),
        "source": "SICAR WFS sicar:sicar_imoveis_rs",
        "k_min": CAR_K_MIN,
        "note": "agregado por bloco; sem codigo/limite de imovel",
    }
    write_json(path, {"blocks": out, "meta": meta})
    return out, meta


# --- OSM ------------------------------------------------------------------


def osm_query(bbox: Sequence[float], cache_dir: Path) -> list[dict[str, Any]]:
    path = cache_dir / "osm_landuse_raw.json"
    if path.exists():
        return read_json(path).get("elements", [])
    minx, miny, maxx, maxy = bbox
    overpass = (
        "[out:json][timeout:120];"
        f'(way["landuse"]({miny},{minx},{maxy},{maxx});'
        f'relation["landuse"]({miny},{minx},{maxy},{maxx}););'
        "out tags geom;"
    )
    body = urllib.parse.urlencode({"data": overpass}).encode("utf-8")
    request = urllib.request.Request(
        OVERPASS,
        data=body,
        headers={**HTTP_HEADERS, "content-type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(request, timeout=240) as response:
        payload = json.loads(response.read())
    write_json(path, payload)
    return payload.get("elements", [])


def osm_stats(
    reaches: Sequence[Mapping[str, Any]],
    blocks: Sequence[Mapping[str, Any]],
    bbox: Sequence[float],
    cache_dir: Path,
    *,
    block_size_m: float,
    reference_lat: float,
    to_local: Transformer,
    to_wgs: Transformer,
    offline: bool,
) -> dict[str, Any]:
    path = cache_dir / "osm_stats.json"
    if path.exists() and offline:
        return read_json(path)
    try:
        elements = osm_query(bbox, cache_dir)
    except Exception as exc:
        return {
            "status": "unavailable",
            "error": str(exc)[:500],
            "reaches": {},
            "blocks": {},
        }
    polygons = []
    tags = []
    for element in elements:
        geometry = element.get("geometry")
        if not geometry or len(geometry) < 3:
            continue
        coords = [(point["lon"], point["lat"]) for point in geometry]
        if coords[0] != coords[-1]:
            coords.append(coords[0])
        try:
            polygon = shape({"type": "Polygon", "coordinates": [coords]})
            if polygon.is_valid and polygon.area > 0:
                polygons.append(shp_transform(to_local.transform, polygon))
                tags.append(element.get("tags") or {})
        except Exception:
            continue
    tree = STRtree(polygons) if polygons else None
    out_reaches: dict[str, Any] = {}
    for reach in reaches:
        reach_id = str(reach["id"])
        local = shp_transform(
            to_local.transform, shape(reach["geometry"])
        )
        buffer = local.buffer(200.0)
        indices = tree.query(buffer) if tree is not None else []
        hits = [index for index in indices if polygons[index].intersects(buffer)]
        types = []
        for index in hits:
            landuse = tags[index].get("landuse")
            if landuse:
                types.append(str(landuse))
        nearest = None
        if polygons:
            nearest = min(
                polygons, key=lambda geom: geom.distance(buffer)
            ).distance(buffer)
        out_reaches[reach_id] = {
            "n_landuse": len(hits),
            "landuse_types": sorted(set(types)),
            "nearest_m": float(nearest) if nearest is not None else None,
        }
    out_blocks: dict[str, Any] = {}
    for block in blocks:
        block_geom = block_polygon(
            block, block_size_m, reference_lat, to_local
        )
        indices = tree.query(block_geom) if tree is not None else []
        hits = [index for index in indices if polygons[index].intersects(block_geom)]
        types = Counter(
            str(tags[index].get("landuse"))
            for index in hits
            if tags[index].get("landuse")
        )
        out_blocks[block["block_id"]] = {
            "n_landuse": len(hits),
            "landuse_types": dict(types.most_common(8)),
        }
    result = {
        "status": "used",
        "license": "ODbL 1.0; © OpenStreetMap contributors",
        "timestamp": next(
            (element.get("timestamp") for element in elements
             if element.get("timestamp")),
            None,
        ),
        "n_elements": len(elements),
        "n_polygons": len(polygons),
        "reaches": out_reaches,
        "blocks": out_blocks,
    }
    write_json(path, result)
    return result


# --- montagem do artefato -------------------------------------------------


def source_metadata(
    *,
    mapbiomas: Mapping[str, Any],
    alerts: Mapping[str, Any],
    hansen: Mapping[str, Any],
    car_meta: Mapping[str, Any],
    osm: Mapping[str, Any],
    n_reaches: int,
    analysis_date: str,
) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = [
        {
            "name": "mapbiomas",
            "product": (
                f"MapBiomas Collection {MAPBIOMAS_COLLECTION} (30 m, "
                "1985-2025), Coverage 30m"
            ),
            "status": "used",
            "n": n_reaches,
            "access": "MapBiomas Platform API /brazil/maps/image.png",
            "accessed": analysis_date,
            "license": "CC BY 4.0",
            "citation": (
                "Projeto MapBiomas – Coleção 11 do Mapeamento Anual de "
                "Cobertura e Uso da Terra do Brasil, acessado em "
                f"{analysis_date}."
            ),
            "limitations": [
                "Mapa anual de 30 m; ano 2025 é o mais recente e não coincide "
                "com as janelas 2023/2026 da v4.",
                "Classes generalizadas; pastagem, silvicultura e vegetação "
                "secundária podem se confundir.",
                "Transição 2023->2025 foi derivada de dois mapas anuais e "
                "pode ter ruído de borda; o núcleo 3x3 reduz, não elimina.",
            ],
        },
        {
            "name": "mapbiomas_alerta",
            "product": "MapBiomas Alerta (alertas publicados)",
            "status": "used",
            "n": n_reaches,
            "access": "GraphQL público /client/v2/graphql",
            "accessed": analysis_date,
            "license": "Creative Commons (versão a confirmar; derivados só agregados)",
            "window": [ALERT_START, ALERT_END],
            "n_alerts_bbox": alerts.get("n_alerts_bbox"),
            "limitations": [
                "Alerta é positivo enviesado a eventos visíveis; não mede "
                "recall nem verdade completa.",
                "Polígonos pequenos: no buffer de 200 m poucos alertas "
                "intersectam; a precisão é sensível ao raio.",
                "Alertas de desmatamento não são específicos de APP ripária.",
            ],
        },
        {
            "name": "hansen_gfw",
            "product": "Hansen/GFW Global Forest Change GFC-2024-v1.12",
            "status": "used",
            "n": n_reaches,
            "access": "GCS público earthenginepartners-hansen",
            "accessed": analysis_date,
            "license": "CC BY 4.0",
            "tile": HANSEN_TILE,
            "limitations": [
                "Perda anual de dossel definida pelo produto; não é "
                "degradação nem ganho.",
                "30 m e limiar de tree cover próprio; comparação com "
                "MapBiomas não é maçã-com-maçã.",
                "2024 é o último ano fechado; 2026 não entra.",
            ],
        },
        {
            "name": "sos_mata_atlantica",
            "product": "Atlas/SAD SOS Mata Atlântica",
            "status": "refused",
            "n": 0,
            "access": "não acessado",
            "accessed": analysis_date,
            "license": "sem licença aberta explícita; autorização necessária",
            "limitations": [
                "Não usada: a política do spec #15/inventário exige "
                "autorização formal antes de usar ou publicar derivados.",
                "Nenhuma camada, geometria ou métrica SOS foi baixada ou "
                "publicada; Hansen/GFW e MapBiomas cobrem a referência.",
            ],
        },
        {
            "name": "glad_radd",
            "product": "GLAD Alerts / RADD via Global Forest Watch",
            "status": "unavailable",
            "n": 0,
            "access": "GFW Data API exige chave; footprint regional não confirmado",
            "accessed": analysis_date,
            "license": "CC BY 4.0 (quando acessível)",
            "limitations": [
                "Não usados: a API do GFW respondeu 403 por falta de chave.",
                "GLAD/RADD podem não cobrir a Mata Atlântica gaúcha; "
                "registrar a ausência em vez de reportar zero.",
            ],
        },
        {
            "name": "car_sicar",
            "product": "CAR/SICAR RS (imóveis rurais, agregado por bloco)",
            "status": "used_aggregated" if car_meta.get("status") == "used" else "unavailable",
            "n": n_reaches if car_meta.get("status") == "used" else 0,
            "access": "WFS público sicar:sicar_imoveis_rs",
            "accessed": analysis_date,
            "license": "dado público com restrições de privacidade (LGPD)",
            "k_min": CAR_K_MIN,
            "n_properties_bbox": car_meta.get("n_features"),
            "limitations": [
                "Autodeclarado, incompleto e desatualizado; não é validação "
                "fundiária.",
                "A camada pública usada é de imóveis, não de APP declarada; "
                "a sobreposição é proxy de presença fundiária, não APP legal.",
                f"Publicado só por bloco de 5 km com k>={CAR_K_MIN}; "
                "sem código, titular ou geometria de imóvel.",
            ],
        },
        {
            "name": "osm_landuse",
            "product": "OpenStreetMap landuse (contexto)",
            "status": "context_only" if osm.get("status") == "used" else "unavailable",
            "n": n_reaches if osm.get("status") == "used" else 0,
            "access": "Overpass API",
            "accessed": analysis_date,
            "license": "ODbL 1.0; © OpenStreetMap contributors",
            "n_elements": osm.get("n_elements"),
            "limitations": [
                "OSM não é verdade ecológica nem APP legal; completude rural "
                "é esparsa e variável.",
                "landuse é usado só como contexto de acesso/uso, nunca como "
                "referência de acurácia.",
            ],
        },
    ]
    return sources


def limitations(analysis_date: str) -> list[str]:
    return [
        "Sem verdade de campo, o resultado é validade convergente, não "
        "acurácia; a frase permitida é 'concorda com X em Y'.",
        "A v4 foi congelada; nenhum score, banda, geometria ou dado v1-v4 foi "
        "recalculado ou editado.",
        "MapBiomas é anual (2025) e a v4 usa janelas 2023/2026; a defasagem "
        "temporal é uma limitação do confronto.",
        "Alertas são positivos enviesados; a precisão de Urgente/Alta é "
        "sensível ao raio do buffer (200/500/1000/2000 m).",
        "Hansen/GFW mede perda de dossel com definição própria; não é "
        "degradação nem ganho e não substitui MapBiomas.",
        "SOS Mata Atlântica não foi usada por falta de autorização; "
        "GLAD/RADD não foram acessíveis sem chave do GFW.",
        "CAR é autodeclarado e a camada pública usada é de imóveis, não de "
        "APP; a agregação por bloco com k>=5 evita reidentificação, mas "
        "limita a resolução.",
        "OSM é contexto; completude e posição variam e não são verdade "
        "ecológica.",
        "Blocos de 5 km são a unidade de reamostragem; a sensibilidade a "
        "2,5/10 km é publicada, e blocos com tamanhos diferentes pesam "
        "igualmente no bootstrap.",
        "A grade equiretangular é aproximada e usa reference_lat=-30.0; não "
        "é limite administrativo nem projeção cartográfica de precisão.",
    ]


def build_osm_context(
    osm: Mapping[str, Any], reaches: Sequence[Mapping[str, Any]]
) -> dict[str, Mapping[str, Any]]:
    if osm.get("status") != "used":
        return {}
    return osm.get("reaches", {})


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Convergência da v4 (ticket #17)"
    )
    parser.add_argument(
        "--reaches",
        default=str(REPO_ROOT / "backend/data/basins/taquari/v4/reaches.geojson"),
    )
    parser.add_argument(
        "--out",
        default=str(REPO_ROOT / "v2_validation/convergencia_v4.json"),
    )
    parser.add_argument(
        "--report",
        default=str(REPO_ROOT / "docs/v5/06-convergencia-v4.md"),
    )
    parser.add_argument(
        "--figure",
        default=str(REPO_ROOT / "v2_validation/evidencias/convergencia_v4.png"),
    )
    parser.add_argument(
        "--cache-dir", default="/tmp/orbee-jobs/convergence"
    )
    parser.add_argument("--analysis-date", default="2026-11-29")
    parser.add_argument("--draws", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--block-size", type=float, default=5000.0)
    parser.add_argument("--reference-lat", type=float, default=-30.0)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--no-figure", action="store_true")
    parser.add_argument("--no-report", action="store_true")
    args = parser.parse_args(argv)

    cache_dir = Path(args.cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    reaches = load_reaches(Path(args.reaches))
    manifest = read_json(
        Path(args.reaches).parent / "manifest.json"
    )
    summary = read_json(Path(args.reaches).parent / "summary.json")
    bbox = manifest["search_bbox"]
    # Margem de 0,01 grau (~1,1 km) para os buffers de 200 m.
    mapbiomas_bbox = [
        float(bbox[0]) - 0.01,
        float(bbox[1]) - 0.01,
        float(bbox[2]) + 0.01,
        float(bbox[3]) + 0.01,
    ]
    to_local = Transformer.from_crs(
        "EPSG:4326", "EPSG:32722", always_xy=True
    )
    to_wgs = Transformer.from_crs(
        "EPSG:32722", "EPSG:4326", always_xy=True
    )

    print("1/6 MapBiomas...")
    mapbiomas = mapbiomas_stats(
        reaches,
        mapbiomas_bbox,
        cache_dir,
        to_local=to_local,
        to_wgs=to_wgs,
        offline=args.offline,
    )
    print("2/6 MapBiomas Alerta...")
    alerts = mapbiomas_alerts(
        reaches,
        bbox,
        cache_dir,
        to_local=to_local,
        to_wgs=to_wgs,
        offline=args.offline,
    )
    print("3/6 Hansen/GFW...")
    hansen = hansen_stats(
        reaches,
        cache_dir,
        to_local=to_local,
        to_wgs=to_wgs,
        offline=args.offline,
    )
    blocks = spatial_blocks(
        reaches,
        float(args.block_size),
        reference_lat=args.reference_lat,
    )
    print("4/6 CAR/SICAR (agregado)...")
    car_blocks, car_meta = car_stats(
        blocks,
        bbox,
        cache_dir,
        block_size_m=float(args.block_size),
        reference_lat=float(args.reference_lat),
        to_local=to_local,
        offline=args.offline,
    )
    print("5/6 OSM (contexto)...")
    osm = osm_stats(
        reaches,
        blocks,
        bbox,
        cache_dir,
        block_size_m=float(args.block_size),
        reference_lat=float(args.reference_lat),
        to_local=to_local,
        to_wgs=to_wgs,
        offline=args.offline,
    )

    counts = {
        reach_id: {
            key: value
            for key, value in item["counts"][str(MAPBIOMAS_YEARS[-1])].items()
            if key in MB_ALL_GROUPS
        }
        for reach_id, item in mapbiomas["reaches"].items()
    }
    transitions = {
        reach_id: item["transition_fraction"]
        for reach_id, item in mapbiomas["reaches"].items()
    }
    hansen_rows = hansen["reaches"]
    osm_context = build_osm_context(osm, reaches)

    v4_files = [
        "manifest.json",
        "methods.json",
        "reaches.geojson",
        "summary.json",
        "crosscheck.json",
        "validation.json",
        "sr_summary.json",
        "field.json",
    ]
    v4_dir = Path(args.reaches).parent
    v4_meta = {
        "methods_version": manifest.get("methods_version"),
        "n_reaches": len(reaches),
        "band_counts": summary.get("bands", {}),
        "buffer_m": manifest.get("buffer_m"),
        "windows": manifest.get("windows"),
        "files_sha256": {
            name: sha256(v4_dir / name)
            for name in v4_files
            if (v4_dir / name).exists()
        },
    }
    sources = source_metadata(
        mapbiomas=mapbiomas,
        alerts=alerts,
        hansen=hansen,
        car_meta=car_meta,
        osm=osm,
        n_reaches=len(reaches),
        analysis_date=args.analysis_date,
    )
    artifact = build_artifact(
        reaches,
        mapbiomas_counts=counts,
        mapbiomas_transition=transitions,
        alerts_by_radius={
            int(radius): values
            for radius, values in alerts["by_radius"].items()
        },
        hansen=hansen_rows,
        car_blocks=car_blocks,
        osm_context=osm_context,
        osm_blocks=osm.get("blocks", {}),
        sources=sources,
        v4_meta=v4_meta,
        analysis_date=args.analysis_date,
        limitations=limitations(args.analysis_date),
        design={
            "mapbiomas_collection": MAPBIOMAS_COLLECTION,
            "mapbiomas_years": list(MAPBIOMAS_YEARS),
            "mapbiomas_legend": MAPBIOMAS_LEGEND,
            "alert_window": [ALERT_START, ALERT_END],
            "alert_radii_m": list(ALERT_RADII_M),
            "thresholds": {
                "mapbiomas_agro_intenso": AGRO_INTENSO_THRESHOLD,
                "mapbiomas_transicao": TRANSITION_THRESHOLD,
                "hansen_perda": HANSEN_LOSS_THRESHOLD,
            },
            "car_k_min": CAR_K_MIN,
            "osm_status": osm.get("status"),
            "sos_status": "refused",
            "glad_radd_status": "unavailable",
            "car_status": car_meta.get("status"),
        },
        draws=args.draws,
        seed=args.seed,
        block_size_m=float(args.block_size),
        reference_lat=args.reference_lat,
        block_sizes=BLOCK_SIZES_M,
    )

    out_path = Path(args.out)
    write_json(out_path, artifact)
    print(
        f"artefato: {out_path} ({len(artifact['references'])} referências, "
        f"{len(artifact['per_block'])} blocos)"
    )

    if not args.no_report:
        from convergence_v4_report import build_report  # local job module

        report = build_report(
            artifact,
            reaches=reaches,
            alerts=alerts,
            osm=osm,
            mapbiomas=mapbiomas,
            car_meta=car_meta,
            branch=os.environ.get("GIT_BRANCH", ""),
            commit=os.environ.get("GIT_COMMIT", ""),
        )
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding="utf-8")
        print(f"relatório: {report_path}")

    if not args.no_figure:
        from convergence_v4_figure import make_figure  # local job module

        make_figure(
            artifact,
            reaches=reaches,
            alerts=alerts,
            osm=osm,
            mapbiomas=mapbiomas,
            car=car_blocks,
            cache_dir=cache_dir,
            out_path=Path(args.figure),
            mapbiomas_bbox=mapbiomas_bbox,
        )
        print(f"figura: {args.figure}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
