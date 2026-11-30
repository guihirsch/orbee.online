#!/usr/bin/env python3
"""Build da v5-conectividade (ticket #23, Fase 4).

Troca o componente ``connectivity`` da v5-sinal (vizinho-de-rio) pela
conectividade de paisagem MapBiomas:

- floresta em raios de 1 km e 5 km ao redor do trecho;
- distância ao fragmento florestal mais próximo (mancha >= 1 ha);
- grafo de manchas: arestas de vão <= 500 m, componentes, grau e maior
  componente;
- normalização declarada para o componente 0..1 (maior = mais isolado);
- ablação pareada v5-sinal × v5-conectividade (score, rank, top-20);
- gate V16 em ``validate_basin.py``.

A v4, a v5-geometria e a v5-sinal não são tocadas: a v4 continua ``latest``
e a v5-conectividade é uma preview. Sem rede, use ``--synthetic N``.

Uso real (lê a v5-sinal publicada e baixa a imagem MapBiomas):

    /tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_connectivity.py \
      --basin taquari --publish

Uso sintético (contrato, sem rede/geo):

    python backend/jobs/build_v5_connectivity.py --synthetic 12 \
      --out /tmp/v5conectividade/taquari/v5-conectividade
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import math
import random
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)

REPO_ROOT = Path(__file__).resolve().parents[2]
JOBS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(JOBS_DIR))

import build_v5_geometry as geo  # noqa: E402
from app.services.v5_connectivity import (  # noqa: E402
    EDGE_DISTANCE_M,
    MAPBIOMAS_COLLECTION,
    MAPBIOMAS_FOREST_COLORS,
    MAPBIOMAS_LEGEND,
    MAPBIOMAS_SUBTHEME,
    MAPBIOMAS_YEAR,
    METHOD,
    METHODS_VERSION,
    MIN_FRAGMENT_HA,
    RADII_M,
    SOURCE_VERSION,
    VERSION,
    assert_connectivity_coverage_consistent,
    connectivity_ablation_summary,
    connectivity_coverage,
    connectivity_metadata,
    connectivity_score,
    forest_fragments,
    fragment_edges,
    json_safe,
    landscape_metrics,
    patch_graph_summary,
)

DEFAULT_CACHE = Path("/tmp/orbee-jobs/connectivity")
MB_UA = "orbee-v5-connectivity/1.0 (ticket #23; research; +https://orbee.online)"
MB_HEADERS = {"User-Agent": MB_UA, "tenant-id": "mapbiomas"}


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Build v5-conectividade (ticket #23)")
    p.add_argument("--basin", default="taquari")
    p.add_argument("--out", default=None)
    p.add_argument("--source-version", default=SOURCE_VERSION)
    p.add_argument("--synthetic", type=int, default=0, metavar="N")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--hand-threshold", type=float, default=geo.DEFAULT_HAND_M,
                   help="herdado do build sintético da v5-geometria")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--reaches", default=None,
                   help="lista de ids separada por vírgula (debug)")
    p.add_argument("--cache", default=str(DEFAULT_CACHE))
    p.add_argument("--refresh-mapbiomas", action="store_true")
    p.add_argument("--offline", action="store_true",
                   help="não baixa; usa só o PNG em cache ou --mapbiomas-png")
    p.add_argument("--mapbiomas-png", default=None,
                   help="PNG local do MapBiomas (opcional)")
    p.add_argument("--mapbiomas-bounds", nargs=4, type=float, default=None,
                   metavar=("MINX", "MINY", "MAXX", "MAXY"),
                   help="bounds do PNG local (default: bbox dos trechos)")
    p.add_argument("--mapbiomas-year", type=int, default=MAPBIOMAS_YEAR)
    p.add_argument("--mapbiomas-dimension", type=int, default=2800,
                   help="maior dimensão pedida à API (default 2800)")
    p.add_argument("--min-fragment-ha", type=float, default=MIN_FRAGMENT_HA)
    p.add_argument("--edge-distance-m", type=float, default=EDGE_DISTANCE_M)
    p.add_argument("--radii", nargs="+", type=int, default=list(RADII_M))
    p.add_argument("--bbox-margin-km", type=float, default=6.0,
                   help="margem além dos trechos para cobrir os raios de 5 km")
    p.add_argument("--publish", action="store_true")
    p.add_argument("--publish-dir", default=None)
    p.add_argument("--quiet", action="store_true")
    return p.parse_args(argv)


def log(msg: str, quiet: bool = False) -> None:
    if not quiet:
        print(msg, flush=True)


def _write_json(path: Path, obj) -> None:
    path.write_text(
        json.dumps(json_safe(obj), indent=2, ensure_ascii=False,
                   allow_nan=False) + "\n"
    )


def _load(path: Path, name: str):
    return json.loads((path / name).read_text())


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _expand_bbox(bbox, margin_km: float):
    minx, miny, maxx, maxy = (float(v) for v in bbox)
    lat = (miny + maxy) / 2.0
    margin_lat = float(margin_km) / 111.32
    margin_lon = float(margin_km) / max(1e-6, 111.32 * math.cos(math.radians(lat)))
    return (minx - margin_lon, miny - margin_lat,
            maxx + margin_lon, maxy + margin_lat)


def _bbox_from_features(features) -> tuple:
    from shapely.geometry import shape

    geoms = [shape(f["geometry"]) for f in features if f.get("geometry")]
    if not geoms:
        raise ValueError("nenhum trecho com geometria")
    return (
        min(g.bounds[0] for g in geoms),
        min(g.bounds[1] for g in geoms),
        max(g.bounds[2] for g in geoms),
        max(g.bounds[3] for g in geoms),
    )


def _pixel_size_m(bbox, image_size) -> tuple:
    minx, miny, maxx, maxy = (float(v) for v in bbox)
    height, width = int(image_size[0]), int(image_size[1])
    lat = (miny + maxy) / 2.0
    m_lat = (111132.92 - 559.82 * math.cos(2 * math.radians(lat))
             + 1.175 * math.cos(4 * math.radians(lat)))
    m_lon = (111412.84 * math.cos(math.radians(lat))
             - 93.5 * math.cos(3 * math.radians(lat)))
    dy = (maxy - miny) / height * m_lat
    dx = (maxx - minx) / width * m_lon
    return round(dy, 4), round(dx, 4)


def _cache_path(args, bbox) -> Path:
    key = hashlib.sha1(
        json.dumps([round(float(v), 6) for v in bbox]
                   + [int(args.mapbiomas_year), MAPBIOMAS_COLLECTION]).encode()
    ).hexdigest()[:12]
    return (Path(args.cache) / f"mapbiomas_{MAPBIOMAS_COLLECTION}_"
            f"{int(args.mapbiomas_year)}_{key}.png")


def _download_mapbiomas(path: Path, bbox, year: int, dimension: int) -> None:
    import urllib.parse
    import urllib.request

    minx, miny, maxx, maxy = (float(v) for v in bbox)
    params = {
        "subthemeKey": MAPBIOMAS_SUBTHEME,
        "legendKey": MAPBIOMAS_LEGEND,
        "year": str(int(year)),
        "pixelValue": [str(v) for v in range(0, 92)],
        "bounds": json.dumps(
            [[[minx, miny], [minx, maxy], [maxx, maxy], [maxx, miny],
              [minx, miny]]]
        ),
        "dimensions": str(int(dimension)),
    }
    url = ("https://prd.plataforma.mapbiomas.org/api/v1/brazil/maps/image.png?"
           + urllib.parse.urlencode(params, doseq=True))
    request = urllib.request.Request(url, headers=MB_HEADERS)
    with urllib.request.urlopen(request, timeout=240) as response:
        payload = response.read()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def _load_mapbiomas(args, bbox):
    """Baixa/abre o PNG MapBiomas e devolve floresta + metadados."""
    from PIL import Image
    import numpy as np

    if args.mapbiomas_png:
        path = Path(args.mapbiomas_png)
        if not path.is_file():
            raise SystemExit(f"MapBiomas PNG ausente: {path}")
        source_bbox = tuple(args.mapbiomas_bounds or bbox)
    else:
        path = _cache_path(args, bbox)
        source_bbox = tuple(bbox)
        if not path.is_file() or args.refresh_mapbiomas:
            if args.offline:
                raise SystemExit(
                    f"MapBiomas offline sem cache: {path}. Rode uma vez com "
                    "rede ou passe --mapbiomas-png."
                )
            errors = []
            for dimension in (args.mapbiomas_dimension, 2500, 2000):
                if dimension <= 0:
                    continue
                try:
                    log(f"MapBiomas: baixando dimensão {dimension}…", args.quiet)
                    _download_mapbiomas(path, source_bbox, args.mapbiomas_year,
                                        dimension)
                    break
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{dimension}: {exc}")
            if not path.is_file():
                raise SystemExit(
                    "MapBiomas indisponível: " + "; ".join(errors[-2:])
                )
    image = Image.open(path).convert("RGBA")
    array = np.asarray(image)
    height, width = array.shape[:2]
    rgb = array[:, :, :3]
    alpha = array[:, :, 3]
    hexes = np.array(
        ["#%02X%02X%02X" % tuple(px) for px in rgb.reshape(-1, 3)]
    ).reshape(height, width)
    known = np.isin(hexes, list(MAPBIOMAS_FOREST_COLORS))
    forest = known & (alpha > 0)
    from app.services.v5_connectivity import MAPBIOMAS_COLORS

    all_known = np.isin(hexes, list(MAPBIOMAS_COLORS))
    valid = alpha > 0
    unknown = valid & ~all_known
    unknown_fraction = (
        round(float(unknown.sum()) / float(valid.sum()), 4)
        if valid.any() else 0.0
    )
    pixel_size = _pixel_size_m(source_bbox, (height, width))
    info = {
        "path": str(path),
        "image_size": [int(height), int(width)],
        "pixel_size_m": [float(pixel_size[0]), float(pixel_size[1])],
        "bbox": [float(v) for v in source_bbox],
        "unknown_color_pixels": int(unknown.sum()),
        "unknown_color_fraction": float(unknown_fraction),
        "forest_fraction": round(float(forest.sum() / max(valid.sum(), 1)), 4),
    }
    return forest, info


def _load_source(basin: str, source_version: str):
    src = (REPO_ROOT / "backend" / "data" / "basins" / basin
           / source_version)
    if not (src / "reaches.geojson").is_file():
        raise SystemExit(f"fonte ausente: {src / 'reaches.geojson'}")
    return src, _load(src, "reaches.geojson")


def _base_reach(feature: dict) -> dict:
    p = feature.get("properties") or {}
    reach = dict(p)
    reach["id"] = p["id"]
    reach["river_key"] = p.get("river") or "?"
    reach["geometry"] = feature["geometry"]
    reach["_source_props"] = dict(p)
    return reach


def _local_window(bbox, image_size, buffer_geom):
    minx, miny, maxx, maxy = (float(v) for v in bbox)
    height, width = int(image_size[0]), int(image_size[1])
    bx = buffer_geom.bounds
    c0 = max(0, int((bx[0] - minx) / (maxx - minx) * width) - 2)
    c1 = min(width, int((bx[2] - minx) / (maxx - minx) * width) + 3)
    r0 = max(0, int((maxy - bx[3]) / (maxy - miny) * height) - 2)
    r1 = min(height, int((maxy - bx[1]) / (maxy - miny) * height) + 3)
    if c0 >= c1 or r0 >= r1:
        raise ValueError(f"buffer fora da imagem MapBiomas: {bx}")
    west = minx + (maxx - minx) * c0 / width
    east = minx + (maxx - minx) * c1 / width
    north = maxy - (maxy - miny) * r0 / height
    south = maxy - (maxy - miny) * r1 / height
    return {
        "r0": r0, "r1": r1, "c0": c0, "c1": c1,
        "transform": (west, south, east, north),
    }


def _measure_reach(reach, *, forest, fragments, edges, bbox, image_info,
                   args):
    from pyproj import Transformer
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    from shapely.geometry import shape
    from shapely.ops import transform as shp_transform

    geom = shape(reach["geometry"])
    centroid = geom.centroid
    epsg = geo._utm_epsg(centroid.x, centroid.y)
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}",
                                  always_xy=True)
    to_wgs = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326",
                                  always_xy=True)
    geom_utm = shp_transform(to_utm.transform, geom)
    buffer_utm = geom_utm.buffer(max(args.radii))
    buffer_wgs = shp_transform(to_wgs.transform, buffer_utm)
    window = _local_window(bbox, image_info["image_size"], buffer_wgs)
    transform = from_bounds(
        window["transform"][0], window["transform"][1],
        window["transform"][2], window["transform"][3],
        window["c1"] - window["c0"], window["r1"] - window["r0"],
    )
    reach_mask = rasterize(
        [(geom, 1)], out_shape=(window["r1"] - window["r0"],
                                window["c1"] - window["c0"]),
        transform=transform, fill=0, dtype="uint8", all_touched=True,
    ).astype(bool)
    if not reach_mask.any():
        reach_mask = rasterize(
            [(geom.buffer(0.0005), 1)],
            out_shape=(window["r1"] - window["r0"],
                       window["c1"] - window["c0"]),
            transform=transform, fill=0, dtype="uint8", all_touched=True,
        ).astype(bool)
    if not reach_mask.any():
        raise ValueError(f"{reach['id']}: trecho não rasterizado na grade "
                         "MapBiomas")
    local_forest = forest[window["r0"]:window["r1"],
                          window["c0"]:window["c1"]]
    local_labels = fragments["labels"][window["r0"]:window["r1"],
                                       window["c0"]:window["c1"]]
    local_fragments = {
        "labels": local_labels,
        "sizes_px": fragments["sizes_px"],
        "keep": fragments["keep"],
        "fragment_mask": fragments["keep"][local_labels],
        "min_fragment_px": fragments["min_fragment_px"],
        "min_fragment_ha": fragments["min_fragment_ha"],
        "pixel_area_m2": fragments["pixel_area_m2"],
    }
    metrics = landscape_metrics(
        local_forest, reach_mask,
        pixel_size_m=tuple(image_info["pixel_size_m"]),
        fragments=local_fragments, edges=edges,
        radii_m=args.radii, min_fragment_ha=args.min_fragment_ha,
        edge_distance_m=args.edge_distance_m,
    )
    cv = {
        **metrics,
        **connectivity_score(metrics),
        "source": {
            "collection": MAPBIOMAS_COLLECTION,
            "year": int(args.mapbiomas_year),
            "legend": MAPBIOMAS_LEGEND,
            "image_size": list(image_info["image_size"]),
            "pixel_size_m": list(image_info["pixel_size_m"]),
        },
    }
    return cv


def _apply_connectivity(reaches, *, forest, fragments, edges, bbox,
                        image_info, args):
    out = []
    for reach in reaches:
        cv = _measure_reach(
            reach, forest=forest, fragments=fragments, edges=edges,
            bbox=bbox, image_info=image_info, args=args,
        )
        old_components = reach.get("components") or {}
        old_conn = float(old_components.get("connectivity") or 0.5)
        delta = 0.20 * (float(cv["component"]) - old_conn)
        ci = reach.get("score_ci")
        if isinstance(ci, (list, tuple)) and len(ci) >= 2:
            reach["score_ci"] = [
                round(_clamp01(float(ci[0]) + delta), 4),
                round(_clamp01(float(ci[1]) + delta), 4),
            ]
        reach["connectivity_component"] = float(cv["component"])
        reach["connectivity_v5"] = cv
        out.append(reach)
    return out


def _connectivity_text() -> str:
    return (
        "Conectividade de paisagem (v5-conectividade, ticket #23).\n"
        "- Atenção: o texto v4 acima descreve a v4; nesta preview o "
        "componente connectivity NÃO é mais o vizinho-de-rio.\n"
        "- Substitui o vizinho-de-rio no componente connectivity; os pesos "
        "v4 e os outros componentes ficam iguais.\n"
        "- Floresta MapBiomas 2025 renderizada (não é COG 30 m); a resolução "
        "efetiva é publicada no coverage.json.\n"
        "- Fragmento = mancha florestal 8-conectada >= 1 ha; grafo com "
        "arestas de vão <= 500 m; distância ao fragmento mais próximo.\n"
        "- Normalização: connectivity = 1 - (0,40*min(1,f1/0,50) + "
        "0,30*min(1,f5/0,60) + 0,20*(1-min(1,d/500)) + 0,10*grafo).\n"
        "- O CI é herdado da v5-sinal e deslocado pelo delta determinístico "
        "do componente; a conectividade não tem incerteza de pixel no "
        "bootstrap.\n"
        "- Sem campo: conectividade de paisagem é contexto e hipótese, não "
        "acurácia."
    )


def _graph_doc(*, basin, forest, fragments, edges, image_info, args):
    import numpy as np

    graph = patch_graph_summary(
        fragments, edges,
        pixel_area_m2=fragments["pixel_area_m2"],
        max_gap_m=args.edge_distance_m,
    )
    return {
        "basin": basin,
        "version": VERSION,
        "method": METHOD,
        "source": {
            "collection": MAPBIOMAS_COLLECTION,
            "year": int(args.mapbiomas_year),
            "legend": MAPBIOMAS_LEGEND,
            "license": "CC BY 4.0",
            "image_size": list(image_info["image_size"]),
            "pixel_size_m": list(image_info["pixel_size_m"]),
            "forest_fraction": round(
                float(np.asarray(forest, dtype=bool).mean()), 4),
            "unknown_color_pixels": int(image_info.get(
                "unknown_color_pixels") or 0),
        },
        "min_fragment_ha": float(args.min_fragment_ha),
        "edge_distance_m": float(args.edge_distance_m),
        **graph,
    }


def _score_and_publish(reaches, *, args, source_fc, source_coverage,
                       image_info, built_at=None):
    from app.services.bands import (
        ABSOLUTE_CUTOFFS, BAND_METHOD, BAND_METHOD_ABSOLUTE, BAND_ORDER,
        BAND_SHARES, assign_bands, band_metadata,
    )
    from app.services.confidence import confidence_rule
    from app.services.reaches_service import score_all, to_geojson
    from app.services.sensitivity import (
        annotate_rank_stability, sensitivity_metadata, sensitivity_report,
    )

    scored = score_all(reaches, bootstrap_seed=args.seed)
    cutoffs = assign_bands(scored)
    sensitivity = sensitivity_report(scored, seed=args.seed)
    annotate_rank_stability(scored, sensitivity)
    fc = to_geojson(scored)
    by_id = {r["id"]: r for r in scored}
    for feature in fc["features"]:
        p = feature["properties"]
        r = by_id.get(p.get("id"))
        if r:
            p["connectivity_v5"] = r.get("connectivity_v5")
            p["connectivity_component"] = r.get("connectivity_component")
            p["geometry_v5"] = r.get("geometry_v5")
            p["geometry_source"] = r.get("geometry_source")
            p["width_m"] = r.get("width_m")
            p["buffer_m"] = r.get("buffer_m")
            p["buffer_area_ha"] = r.get("buffer_area_ha")
            p["legal_app"] = r.get("legal_app")
            p["ana"] = r.get("ana")
            p["signal_v5"] = r.get("signal_v5")
            p["signal_observations"] = r.get("signal_observations")

    source_by_id = {
        f["properties"].get("id"): f["properties"]
        for f in (source_fc.get("features") or [])
    }
    pairs = []
    for r in scored:
        ref = source_by_id.get(r["id"])
        if not ref:
            continue
        pairs.append({
            "id": r["id"],
            "v5_sinal_score": ref.get("score"),
            "v5_conectividade_score": r["score"],
            "v5_sinal_band": ref.get("band"),
            "v5_conectividade_band": r["band"],
            "v5_sinal_confidence": ref.get("confidence"),
            "v5_conectividade_confidence": r.get("confidence"),
            "v5_sinal_connectivity": (ref.get("components") or {}).get(
                "connectivity"),
            "v5_conectividade_connectivity": (r.get("components") or {}).get(
                "connectivity"),
            "v5_sinal_components": ref.get("components"),
            "v5_conectividade_components": r.get("components"),
        })
    ablation = connectivity_ablation_summary(pairs, top_k=min(20, len(pairs)))

    coverage = dict(source_coverage or {})
    conn_cov = connectivity_coverage(
        scored, image_size=image_info["image_size"],
        pixel_size_m=image_info["pixel_size_m"],
        collection=MAPBIOMAS_COLLECTION, year=args.mapbiomas_year,
        legend=MAPBIOMAS_LEGEND, min_fragment_ha=args.min_fragment_ha,
        edge_distance_m=args.edge_distance_m, radii_m=args.radii,
        unknown_color_pixels=image_info.get("unknown_color_pixels", 0),
        unknown_color_fraction=image_info.get("unknown_color_fraction"),
        source_status=image_info.get("source_status", "ok"),
    )
    coverage["connectivity"] = conn_cov
    coverage["limitations"] = list(coverage.get("limitations") or []) + [
        item for item in conn_cov.get("limitations") or []
        if item not in (coverage.get("limitations") or [])
    ]
    if "signal" not in coverage and any(
            r.get("signal_v5") for r in scored):
        from app.services.v5_signal import signal_coverage
        from app.services.v5_signal import SERIES_YEARS

        sig_cov = signal_coverage(
            scored, years=list(SERIES_YEARS),
            windows=["baseline", "pre", "pos", "regen_2025", "regen"],
        )
        coverage["signal"] = sig_cov
        coverage["limitations"] = list(coverage.get("limitations") or []) + [
            item for item in sig_cov.get("limitations") or []
            if item not in (coverage.get("limitations") or [])
        ]
    assert_connectivity_coverage_consistent(conn_cov)

    bands = {label: 0 for label in BAND_ORDER}
    for r in scored:
        bands[r["band"]] = bands.get(r["band"], 0) + 1
    confidence_counts = {"low": 0, "medium": 0, "high": 0}
    for r in scored:
        if r.get("confidence") in confidence_counts:
            confidence_counts[r["confidence"]] += 1
    source_low = 0
    for ref in source_by_id.values():
        if ref.get("confidence") == "low":
            source_low += 1

    conn_summary = dict(conn_cov["summary"])
    conn_summary.update({
        "n_low_sinal": source_low,
        "n_low_conectividade": confidence_counts["low"],
        "n_low_reduced": max(0, source_low - confidence_counts["low"]),
        "n_low_increased": max(0, confidence_counts["low"] - source_low),
        "ablation": {
            "n_pairs": ablation["n_pairs"],
            "mean_delta": ablation["score"]["mean_delta"],
            "spearman": ablation["rank"]["spearman"],
            "top_k_overlap": ablation["top_k_overlap"],
            "connectivity_mean_delta": ablation["connectivity"]["mean_delta"],
            "connectivity_spearman": ablation["connectivity"]["spearman"],
        },
    })
    summary = {
        "basin": args.basin,
        "version": VERSION,
        "n_reaches": len(scored),
        "bands": bands,
        "band_counts": bands,
        "band_method": BAND_METHOD,
        "confidence_counts": confidence_counts,
        "score_mean": round(
            sum(r["score"] for r in scored) / max(len(scored), 1), 4),
        "frac_critical_reaches": round(
            sum(1 for r in scored if r["band"] in ("Urgente", "Alta"))
            / max(len(scored), 1), 4),
        "connectivity": conn_summary,
        "ablation": {
            "n_pairs": ablation["n_pairs"],
            "mean_delta": ablation["score"]["mean_delta"],
            "spearman": ablation["rank"]["spearman"],
            "top_k_overlap": ablation["top_k_overlap"],
            "connectivity_mean_delta": ablation["connectivity"]["mean_delta"],
            "n_low_reduced": ablation["confidence"]["n_low_reduced"],
        },
        "coverage": {
            "basin_area_km2": (source_coverage or {}).get("summary", {}).get(
                "basin_area_km2"),
            "pilot_fraction_of_basin": (source_coverage or {}).get(
                "summary", {}).get("pilot_fraction_of_basin"),
            "scored_fraction": (source_coverage or {}).get(
                "summary", {}).get("scored_fraction"),
            "forest_1km_mean": conn_cov["summary"]["forest_1km_mean"],
            "forest_5km_mean": conn_cov["summary"]["forest_5km_mean"],
        },
    }
    if args.synthetic:
        summary["synthetic"] = True

    source_methods = {}
    source_manifest = {}
    src_dir = (REPO_ROOT / "backend" / "data" / "basins" / args.basin
               / args.source_version)
    if (src_dir / "methods.json").is_file():
        source_methods = _load(src_dir, "methods.json")
    if (src_dir / "manifest.json").is_file():
        source_manifest = _load(src_dir, "manifest.json")

    meta = connectivity_metadata(
        image_size=image_info["image_size"],
        pixel_size_m=image_info["pixel_size_m"],
        collection=MAPBIOMAS_COLLECTION, year=args.mapbiomas_year,
        min_fragment_ha=args.min_fragment_ha,
        edge_distance_m=args.edge_distance_m, radii_m=args.radii,
        source_status=image_info.get("source_status", "ok"),
    )
    methods = {
        **source_methods,
        "methods_version": METHODS_VERSION,
        "weights": {"severity": 0.35, "no_regen": 0.25,
                    "connectivity": 0.2, "risk": 0.15, "cost": 0.05},
        "text": (source_methods.get("text") or "") + "\n\n"
                + _connectivity_text(),
        "band_method": BAND_METHOD,
        "band_shares": dict(BAND_SHARES),
        "band_cutoffs": cutoffs,
        "band_method_absolute": BAND_METHOD_ABSOLUTE,
        "band_cutoffs_absolute": dict(ABSOLUTE_CUTOFFS),
        "bands": band_metadata(cutoffs),
        "sensitivity": sensitivity_metadata(sensitivity),
        "connectivity": meta,
        "connectivity_coverage": conn_cov["summary"],
        "coverage": coverage.get("summary") or {},
    }
    manifest = {
        **source_manifest,
        "basin": args.basin,
        "version": VERSION,
        "preview": True,
        "source_version": args.source_version,
        "built_at": built_at or dt.datetime.now(dt.timezone.utc).isoformat(),
        "methods_version": METHODS_VERSION,
        "band_method": BAND_METHOD,
        "band_cutoffs": cutoffs,
        "band_shares": dict(BAND_SHARES),
        "band_method_absolute": BAND_METHOD_ABSOLUTE,
        "band_cutoffs_absolute": dict(ABSOLUTE_CUTOFFS),
        "n_reaches": len(scored),
        "synthetic": bool(args.synthetic),
        "connectivity": meta,
        "connectivity_coverage": conn_cov["summary"],
        "signal_ablation": source_manifest.get("ablation"),
        "ablation": ablation,
        "files": ["reaches.geojson", "summary.json", "methods.json",
                  "manifest.json", "coverage.json", "ablation.json",
                  "connectivity_graph.json"],
    }
    return {
        "fc": fc, "summary": summary, "methods": methods,
        "manifest": manifest, "coverage": coverage, "ablation": ablation,
        "scored": scored,
    }


def run_synthetic(args):
    from build_v5_signal import run_synthetic as run_synthetic_signal

    reaches, base_coverage = run_synthetic_signal(args)
    bbox = _expand_bbox(_bbox_from_features(
        [{"geometry": r["geometry"], "properties": {"id": r["id"]}}
         for r in reaches]), args.bbox_margin_km)
    pixel_size = 30.0
    height = max(80, min(500, int((bbox[3] - bbox[1]) * 111_320 / pixel_size)))
    width = max(80, min(500, int((bbox[2] - bbox[0]) * 111_320
                                 * math.cos(math.radians(
                                     (bbox[1] + bbox[3]) / 2))
                                 / pixel_size)))
    import numpy as np

    forest = np.zeros((height, width), dtype=bool)
    forest[:, : max(2, width // 5)] = True
    rng = random.Random(args.seed)
    for _ in range(9):
        half = rng.choice([2, 3, 4, 6])
        cy = rng.randint(half + 1, height - half - 2)
        cx = rng.randint(width // 4, width - half - 2)
        forest[cy - half:cy + half, cx - half:cx + half] = True
    # Corredor estreito ligando duas manchas para exercitar arestas.
    cy = height // 2
    forest[cy - 1:cy + 1, width // 3: width // 2] = True
    pixel_size_m = (
        round((bbox[3] - bbox[1]) * 111_320 / height, 4),
        round((bbox[2] - bbox[0]) * 111_320
              * math.cos(math.radians((bbox[1] + bbox[3]) / 2)) / width, 4),
    )
    image_info = {
        "image_size": [height, width],
        "pixel_size_m": list(pixel_size_m),
        "bbox": list(bbox),
        "unknown_color_pixels": 0,
        "unknown_color_fraction": 0.0,
        "forest_fraction": round(float(forest.mean()), 4),
        "source_status": "synthetic",
    }
    fragments = forest_fragments(
        forest, pixel_area_m2=pixel_size_m[0] * pixel_size_m[1],
        min_fragment_ha=args.min_fragment_ha,
    )
    edges = fragment_edges(
        forest, pixel_size_m=pixel_size_m, fragments=fragments,
        max_gap_m=args.edge_distance_m,
    )
    reaches = _apply_connectivity(
        reaches, forest=forest, fragments=fragments, edges=edges,
        bbox=bbox, image_info=image_info, args=args,
    )
    # Contrato sintético: baseline v5-sinal correlacionada com o candidato,
    # com componente connectivity 0,05 menor e delta de escore de 0,02.
    # Não é resultado real; serve para exercitar rank/top-20 do V16.
    from app.services.reaches_service import score_all

    candidate = score_all(reaches, bootstrap_seed=args.seed)
    weights = {"severity": 0.35, "no_regen": 0.25, "connectivity": 0.2,
               "risk": 0.15, "cost": 0.05}
    source_features = []
    for r in candidate:
        comp = dict(r["components"])
        comp["connectivity"] = round(max(0.0, comp["connectivity"] - 0.05), 4)
        ref_score = round(
            max(0.0, sum(weights[k] * comp[k] for k in weights) - 0.01), 4)
        source_features.append({
            "type": "Feature",
            "geometry": r.get("geometry"),
            "properties": {
                "id": r["id"], "score": ref_score, "band": r["band"],
                "confidence": r["confidence"], "components": comp,
            },
        })
    source_fc = {"type": "FeatureCollection", "features": source_features}
    return reaches, base_coverage, forest, fragments, edges, image_info, source_fc


def run_real(args):
    source_dir, source_fc = _load_source(args.basin, args.source_version)
    source_coverage = (
        _load(source_dir, "coverage.json")
        if (source_dir / "coverage.json").is_file() else {}
    )
    reaches = [_base_reach(f) for f in source_fc.get("features", [])]
    if args.reaches:
        keep = {x.strip() for x in args.reaches.split(",") if x.strip()}
        reaches = [r for r in reaches if r["id"] in keep]
    if args.limit:
        reaches = reaches[: args.limit]
    if not reaches:
        raise SystemExit("nenhum trecho para calcular conectividade")
    bbox = _expand_bbox(
        _bbox_from_features(source_fc.get("features", [])),
        args.bbox_margin_km,
    )
    log(f"MapBiomas: bbox {tuple(round(v, 4) for v in bbox)}", args.quiet)
    forest, image_info = _load_mapbiomas(args, bbox)
    image_info["source_status"] = "ok"
    log(f"MapBiomas: {image_info['image_size']} "
        f"px {image_info['pixel_size_m']} m, "
        f"floresta {image_info['forest_fraction']}", args.quiet)
    fragments = forest_fragments(
        forest,
        pixel_area_m2=image_info["pixel_size_m"][0]
        * image_info["pixel_size_m"][1],
        min_fragment_ha=args.min_fragment_ha,
    )
    edges = fragment_edges(
        forest, pixel_size_m=image_info["pixel_size_m"],
        fragments=fragments, max_gap_m=args.edge_distance_m,
    )
    log(f"grafo global: {fragments['n_fragments']} manchas, "
        f"{len(edges)} arestas <= {args.edge_distance_m:g} m", args.quiet)
    reaches = _apply_connectivity(
        reaches, forest=forest, fragments=fragments, edges=edges,
        bbox=image_info["bbox"], image_info=image_info, args=args,
    )
    return (reaches, source_coverage, forest, fragments, edges, image_info,
            source_fc)


def _publish(args, out: Path):
    pub_dir = Path(args.publish_dir) if args.publish_dir else (
        REPO_ROOT / "frontend" / "public" / "data" / "basins" / args.basin
        / VERSION
    )
    pub_dir.mkdir(parents=True, exist_ok=True)
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json",
                 "connectivity_graph.json"):
        src = out / name
        if src.is_file():
            (pub_dir / name).write_text(src.read_text())
    basins_json = (REPO_ROOT / "frontend" / "public" / "data" / "basins"
                   / "basins.json")
    if basins_json.is_file():
        doc = json.loads(basins_json.read_text())
        found = False
        for b in doc:
            if b.get("basin") == args.basin:
                versions = list(b.get("versions") or [])
                if VERSION not in versions:
                    versions.append(VERSION)
                b["versions"] = versions
                b["previews"] = [p for p in versions if p.startswith("v5-")]
                b["preview"] = VERSION
                b["latest"] = "v4"
                found = True
        if not found:
            doc.append({"basin": args.basin,
                        "versions": ["v1", "v2", "v3", "v4", VERSION],
                        "latest": "v4", "preview": VERSION,
                        "previews": [VERSION]})
        basins_json.write_text(json.dumps(doc, ensure_ascii=False) + "\n")
    log(f"publicado: {pub_dir}", args.quiet)


def main(argv=None) -> int:
    args = parse_args(argv)
    out = Path(args.out) if args.out else (
        REPO_ROOT / "backend" / "data" / "basins" / args.basin / VERSION)

    if args.synthetic:
        (reaches, source_coverage, forest, fragments, edges, image_info,
         source_fc) = run_synthetic(args)
        built_at = "2026-11-30T00:00:00+00:00"
    else:
        (reaches, source_coverage, forest, fragments, edges, image_info,
         source_fc) = run_real(args)
        built_at = None

    result = _score_and_publish(
        reaches, args=args, source_fc=source_fc,
        source_coverage=source_coverage, image_info=image_info,
        built_at=built_at,
    )
    graph_doc = _graph_doc(
        basin=args.basin, forest=forest, fragments=fragments, edges=edges,
        image_info=image_info, args=args,
    )
    result["graph_doc"] = graph_doc
    if args.synthetic:
        result["coverage"]["connectivity"]["source"]["source_status"] = (
            "synthetic")
        result["methods"]["connectivity"]["source"]["source_status"] = (
            "synthetic")
        result["manifest"]["connectivity"]["source"]["source_status"] = (
            "synthetic")

    tmp = Path(tempfile.mkdtemp(prefix="build_v5_connectivity_"))
    try:
        (tmp / "reaches.geojson").write_text(
            json.dumps(json_safe(result["fc"]), ensure_ascii=False) + "\n")
        for name, key in (
                ("summary.json", "summary"),
                ("methods.json", "methods"),
                ("manifest.json", "manifest"),
                ("coverage.json", "coverage"),
                ("ablation.json", "ablation"),
                ("connectivity_graph.json", "graph_doc")):
            _write_json(tmp / name, result[key])
        if out.exists():
            shutil.rmtree(out)
        shutil.move(str(tmp), str(out))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"OK: {result['summary']['n_reaches']} trechos → {out}", args.quiet)
    if args.publish:
        _publish(args, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
