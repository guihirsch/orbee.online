#!/usr/bin/env python3
"""Build da v5-sinal (ticket #22, Fase 3).

Integra o prefactor ``signal.py`` (#21) e a máscara restaurável da
v5-geometria (#20) ao build publicado:

- Sentinel-2 L2A: NDVI, NDMI, EVI e SAVI (B02/B04/B08/B11, SCL 4/5);
- Sentinel-1 RTC: VV/VH em potência linear, RVI, razão e dB;
- série anual 2019–2026 na estação seca (jun–ago);
- gap-fill transparente S2 → Landsat C2 L2 → interpolação linear curta;
- tendência Theil–Sen/OLS, quebra de degrau descritiva e cobertura;
- ablação pareada v5-geometria × v5-sinal (escore, rank e confiança);
- gate V15 em ``validate_basin.py``.

A v4 e a v5-geometria não são tocadas: a v4 continua ``latest`` e a
v5-sinal é uma preview. Sem rede/geo, use ``--synthetic N``.

Uso real (insumos do #20 em cache):

    /tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_signal.py \
      --basin taquari --workers 3 --publish

Uso sintético:

    python backend/jobs/build_v5_signal.py --synthetic 12 --out /tmp/v5sinal
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import random
import shutil
import sys
import tempfile
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)

REPO_ROOT = Path(__file__).resolve().parents[2]
JOBS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(JOBS_DIR))

import build_v5_geometry as geo  # noqa: E402

VERSION = "v5-sinal"
METHODS_VERSION = "v5-sinal-2026-11"
SOURCE_VERSION = "v5-geometria"
DEFAULT_CACHE = Path("/tmp/orbee-jobs/signal")
DEFAULT_PILOT_BBOX = geo.DEFAULT_PILOT_BBOX
S2_FALLBACK_CLOUD_MAX = 60
WINDOWS = {
    "baseline": (2023, "06-01", "08-31"),
    "pre": (2024, "01-01", "03-31"),
    "pos": (2024, "06-01", "08-31"),
    "regen_2025": (2025, "06-01", "08-31"),
    "regen": (2026, "06-01", "08-31"),
}
SERIES_YEARS = tuple(range(2019, 2027))
SCORE_WINDOWS = ("baseline", "pos", "regen")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Build v5-sinal (ticket #22)")
    p.add_argument("--basin", default="taquari")
    p.add_argument("--out", default=None)
    p.add_argument("--source-version", default=SOURCE_VERSION)
    p.add_argument("--synthetic", type=int, default=0, metavar="N")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--reaches", default=None,
                   help="lista de ids separada por vírgula (debug)")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--no-s2", action="store_true")
    p.add_argument("--no-s1", action="store_true")
    p.add_argument("--no-landsat", action="store_true")
    p.add_argument("--top-n-s2", type=int, default=5)
    p.add_argument("--top-n-s1", type=int, default=3)
    p.add_argument("--top-n-landsat", type=int, default=3)
    p.add_argument("--cloud-max-s2", type=int, default=20)
    p.add_argument("--cloud-max-landsat", type=int, default=40)
    p.add_argument("--landsat-below", type=float, default=0.98,
                   help="busca Landsat quando a fração S2 válida no bbox "
                        "fica abaixo deste valor (default 0.98)")
    p.add_argument("--cache", default=str(DEFAULT_CACHE))
    p.add_argument("--hand-threshold", type=float, default=geo.DEFAULT_HAND_M)
    p.add_argument("--pilot-bbox", nargs=4, type=float, default=list(DEFAULT_PILOT_BBOX),
                   metavar=("MINX", "MINY", "MAXX", "MAXY"))
    p.add_argument("--ana-gpkg",
                   default=str(geo.DEFAULT_CACHE / "ana" / "ana_bho250_pilot.gpkg"))
    p.add_argument("--ana-basin-gpkg",
                   default=str(geo.DEFAULT_CACHE / "ana" / "ana_bho250_basin.gpkg"))
    p.add_argument("--basin-geojson",
                   default=str(geo.DEFAULT_CACHE / "basin" / "taquari_antas.geojson"))
    p.add_argument("--osm-water", default="/tmp/orbee-jobs/geometry/osm/water.json")
    p.add_argument("--osm-built", default="/tmp/orbee-jobs/geometry/osm/built.json")
    p.add_argument("--dem-dir", default=str(geo.DEFAULT_CACHE / "dem"))
    p.add_argument("--publish", action="store_true")
    p.add_argument("--publish-dir", default=None)
    p.add_argument("--quiet", action="store_true")
    return p.parse_args(argv)


def log(msg: str, quiet: bool = False) -> None:
    if not quiet:
        print(msg, flush=True)


def _write_json(path: Path, obj) -> None:
    from app.services.v5_signal import json_safe

    path.write_text(
        json.dumps(json_safe(obj), indent=2, ensure_ascii=False,
                   allow_nan=False) + "\n"
    )


def _load(path: Path, name: str):
    return json.loads((path / name).read_text())


def _window_dates(year: int, start: str, end: str):
    return f"{year}-{start}", f"{year}-{end}"


# ---------------------------------------------------------------------------
# Aquisição STAC


def _search_s2(bbox, start, end, args, *, cloud_max=None):
    from app.services.s2_service import S2Error, S2NoScenes, search_scenes

    try:
        return search_scenes(
            bbox, start, end,
            args.cloud_max_s2 if cloud_max is None else cloud_max,
            args.top_n_s2)
    except S2NoScenes:
        return []
    except S2Error:
        raise


def _search_landsat(bbox, start, end, args):
    import planetary_computer as pc
    from pystac_client import Client

    from app.core.config import settings

    try:
        catalog = Client.open(settings.PC_STAC_URL)
        search = catalog.search(
            collections=["landsat-c2-l2"],
            bbox=list(bbox),
            datetime=f"{start}/{end}",
            query={
                "eo:cloud_cover": {"lt": args.cloud_max_landsat},
                "platform": {"in": ["landsat-8", "landsat-9"]},
            },
        )
        items = sorted(
            search.items(), key=lambda i: i.properties.get("eo:cloud_cover", 100)
        )[: args.top_n_landsat]
        return [pc.sign(i) for i in items]
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Landsat STAC falhou: {exc}") from exc


def _search_s1(bbox, start, end, args):
    import planetary_computer as pc
    from pystac_client import Client

    from app.core.config import settings

    try:
        catalog = Client.open(settings.PC_STAC_URL)
        search = catalog.search(
            collections=["sentinel-1-rtc"],
            bbox=list(bbox),
            datetime=f"{start}/{end}",
        )
        items = sorted(search.items(), key=lambda i: i.datetime or 0)[
            : args.top_n_s1]
        return [pc.sign(i) for i in items]
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Sentinel-1 STAC falhou: {exc}") from exc


def _stack(items, assets, epsg, bbox):
    import stackstac

    return stackstac.stack(
        items, assets=assets, epsg=epsg, resolution=10,
        bounds_latlon=bbox, chunksize=512,
    )


def _s2_processing_baseline(item) -> float:
    props = item.get("properties") if isinstance(item, dict) else getattr(
        item, "properties", {})
    try:
        return float(str((props or {}).get("s2:processing_baseline")))
    except (TypeError, ValueError):
        return 0.0


def _compose_s2(items, epsg, bbox):
    import numpy as np

    if not items:
        return None
    stack = _stack(items, ["B02", "B04", "B08", "B11", "SCL"], epsg, bbox)
    ref = stack.isel(time=0, band=0)
    arr = stack.compute().values.astype("float64")
    scl = arr[:, 4]
    valid = (scl == 4) | (scl == 5)
    # Sentinel-2 L2A processing baseline >= 04.00 (25/01/2022) adiciona
    # +1000 DN de offset radiométrico. O STAC do Planetary Computer não
    # publica raster:bands para S2 e não aplica a correção; sem descontar o
    # offset, a série 2019–2026 quebra artificialmente em 2022. SCL não leva
    # offset.
    baselines = [_s2_processing_baseline(item) for item in items]
    offsets = np.asarray(
        [1000.0 if baseline >= 4.0 else 0.0 for baseline in baselines],
        dtype="float64",
    )
    refl = (arr[:, :4] - offsets[:, None, None, None]) / 10000.0
    raw = arr[:, :4] / 10000.0

    def _median_bands(values):
        with np.errstate(invalid="ignore"):
            out = {
                "blue": np.nanmedian(np.where(valid, values[:, 0], np.nan), axis=0),
                "red": np.nanmedian(np.where(valid, values[:, 1], np.nan), axis=0),
                "nir": np.nanmedian(np.where(valid, values[:, 2], np.nan), axis=0),
                "swir1": np.nanmedian(np.where(valid, values[:, 3], np.nan), axis=0),
            }
        ok = np.ones(valid.shape[1:], dtype=bool)
        for band in out.values():
            ok &= np.isfinite(band)
        return out, ok

    bands, valid_2d = _median_bands(refl)
    bands_v4, valid_v4_2d = _median_bands(raw)
    return {
        "bands": bands,
        "bands_v4": bands_v4,
        "valid": valid_2d,
        "valid_v4": valid_v4_2d,
        "valid_3d": valid,
        "valid_v4_3d": valid,
        "n_scenes": len(items),
        "n_baseline_offset": int(np.sum(offsets > 0)),
        "baselines": baselines,
        "ref": ref,
    }


def _compose_landsat(items, epsg, bbox):
    import numpy as np

    if not items:
        return None
    stack = _stack(
        items, ["blue", "red", "nir08", "swir16", "qa_pixel"], epsg, bbox)
    ref = stack.isel(time=0, band=0)
    arr = stack.compute().values.astype("float64")
    qa = arr[:, 4].astype("uint16")
    bad = np.zeros(qa.shape, dtype=bool)
    # fill, dilated cloud, cirrus, cloud, cloud shadow, snow
    for bit in (0, 1, 2, 3, 4, 5):
        bad |= ((qa >> bit) & 1).astype(bool)
    # DN 0 é nodata; stackstac já aplicou escala/offset do Landsat.
    with np.errstate(invalid="ignore"):
        valid = ~bad & np.isfinite(arr[:, :4]).all(axis=1)
    refl = arr[:, :4]
    with np.errstate(invalid="ignore"):
        bands = {
            "blue": np.nanmedian(np.where(valid, refl[:, 0], np.nan), axis=0),
            "red": np.nanmedian(np.where(valid, refl[:, 1], np.nan), axis=0),
            "nir": np.nanmedian(np.where(valid, refl[:, 2], np.nan), axis=0),
            "swir1": np.nanmedian(np.where(valid, refl[:, 3], np.nan), axis=0),
        }
    valid_2d = np.ones(valid.shape[1:], dtype=bool)
    for band in bands.values():
        valid_2d &= np.isfinite(band)
    return {
        "bands": bands,
        "valid": valid_2d,
        "valid_3d": valid,
        "n_scenes": len(items),
        "ref": ref,
    }


def _compose_s1(items, epsg, bbox):
    import numpy as np

    if not items:
        return None
    stack = _stack(items, ["vv", "vh"], epsg, bbox)
    ref = stack.isel(time=0, band=0)
    arr = stack.compute().values.astype("float64")
    vv = arr[:, 0]
    vh = arr[:, 1]
    valid = (np.isfinite(vv) & np.isfinite(vh) & (vv > 0) & (vh >= 0))
    with np.errstate(invalid="ignore"):
        vv_med = np.nanmedian(np.where(valid, vv, np.nan), axis=0)
        vh_med = np.nanmedian(np.where(valid, vh, np.nan), axis=0)
    valid_2d = np.isfinite(vv_med) & np.isfinite(vh_med)
    return {
        "vv": vv_med,
        "vh": vh_med,
        "valid": valid_2d,
        "valid_3d": valid,
        "n_scenes": len(items),
        "ref": ref,
    }


# ---------------------------------------------------------------------------
# Worker por trecho × janela


def _mask_for_window(ref, job, osm):
    from app.services.v5_geometry import compose_restorable_mask

    variable, _v4, transform, shape = geo._buffer_masks(
        ref, job["geometry"], job.get("width_m"), job["epsg"])
    hand = geo._hand_mask_on_grid(
        Path(job["hand_path"]), ref, job["epsg"], job["hand_threshold"])
    water_polys = osm.within(job["bbox"], "water_polys")
    water_lines = osm.within(job["bbox"], "water_lines")
    roads = osm.within(job["bbox"], "roads")
    urban = osm.within(job["bbox"], "urban")
    infra = osm.within(job["bbox"], "infra")
    width = job.get("width_m") or 0.0
    exclusions = {
        "water": (
            geo._rasterize_geoms(water_polys, shape, transform, job["epsg"])
            | geo._rasterize_geoms(
                water_lines, shape, transform, job["epsg"],
                buffer_m=max(3.0, width / 2.0), all_touched=True)
        ),
        "urban": geo._rasterize_geoms(
            urban, shape, transform, job["epsg"]),
        "road": geo._rasterize_geoms(
            roads, shape, transform, job["epsg"], buffer_m=3.0,
            all_touched=True),
        "infrastructure": geo._rasterize_geoms(
            infra, shape, transform, job["epsg"], buffer_m=3.0,
            all_touched=True),
    }
    return compose_restorable_mask(
        variable, hand_mask=hand, exclusions=exclusions)


def _scenes_with_valid(valid_3d, mask):
    import numpy as np

    if valid_3d is None:
        return 0
    return int(np.sum((valid_3d & mask[None, :, :]).any(axis=(1, 2))))


def _declare_no_valid(stats: dict) -> dict:
    keys = (
        "ndvi_mean", "ndvi_min", "ndvi_max", "ndmi_mean", "ndmi_min",
        "ndmi_max", "evi_mean", "evi_min", "evi_max", "savi_mean",
        "savi_min", "savi_max", "sar_rvi_mean", "sar_rvi_min",
        "sar_rvi_max", "sar_ratio_mean", "sar_vv_db_mean", "sar_vh_db_mean",
    )
    if int(stats.get("n_pixels_validos") or 0) == 0:
        for key in keys:
            stats[key] = None
        stats["valid_status"] = "no_valid_pixels"
    else:
        stats["valid_status"] = "ok"
    return stats


def _reach_window_worker(job: dict) -> dict:
    """Uma janela de um trecho: S2 + Landsat + S1, máscara e estatísticas."""
    from app.services.signal import evi as evi_index
    from app.services.signal import ndvi as ndvi_index
    from app.services.signal import ndmi as ndmi_index
    from app.services.signal import savi as savi_index
    from app.services.v5_signal import (
        merge_optical, ndvi_stats, optical_stats, sar_stats,
    )

    cache_path = Path(job["cache_path"])
    if cache_path.is_file() and not job["refresh"]:
        return json.loads(cache_path.read_text())

    import numpy as np

    s2 = None if job["no_s2"] else _compose_s2(
        _search_s2(job["bbox"], job["start"], job["end"], job["args"]),
        job["epsg"], job["bbox"])
    # Janela apertada (<3 cenas S2): tenta um segundo passe com nuvem mais
    # permissiva; o SCL por cena ainda decide quais pixels entram.
    if (not job["no_s2"]
            and int((s2 or {}).get("n_scenes") or 0) < 3):
        try:
            fallback = _search_s2(
                job["bbox"], job["start"], job["end"], job["args"],
                cloud_max=S2_FALLBACK_CLOUD_MAX)
            candidate = _compose_s2(fallback, job["epsg"], job["bbox"])
            if (candidate is not None
                    and int(candidate.get("n_scenes") or 0)
                    > int((s2 or {}).get("n_scenes") or 0)):
                s2 = candidate
        except Exception:  # noqa: BLE001
            pass
    ls = None
    if not job["no_landsat"]:
        s2_frac = (float(np.mean(s2["valid"])) if s2 is not None else 0.0)
        # Também busca Landsat quando o S2 tem menos de 3 cenas: a contagem
        # de cenas entra na confiança e a meta é não saturar low por <3 cenas.
        if (s2 is None or s2_frac < job["landsat_below"]
                or int(s2.get("n_scenes") or 0) < 3):
            ls = _compose_landsat(
                _search_landsat(job["bbox"], job["start"], job["end"],
                                job["args"]),
                job["epsg"], job["bbox"])
    s1 = None if job["no_s1"] else _compose_s1(
        _search_s1(job["bbox"], job["start"], job["end"], job["args"]),
        job["epsg"], job["bbox"])

    ref = None
    for comp in (s2, ls, s1):
        if comp is not None:
            ref = comp["ref"]
            break
    if ref is None:
        raise RuntimeError(
            f"{job['reach_id']}/{job['window']}: sem grade S2/Landsat/S1")

    composed = _mask_for_window(ref, job, job["osm"])
    mask = composed["mask"]
    shape = mask.shape

    if s2 is not None:
        # A grade do stack S2 tem o mesmo shape da máscara (mesmo bbox/epsg).
        s2_bands = {k: v for k, v in s2["bands"].items()}
        s2_bands_v4 = {k: v for k, v in s2["bands_v4"].items()}
        s2_valid = s2["valid"]
        s2_valid_v4 = s2["valid_v4"]
        s2_valid_3d = s2["valid_3d"]
        s2_valid_v4_3d = s2["valid_v4_3d"]
        if s2_bands["red"].shape != shape:
            raise RuntimeError(
                f"{job['reach_id']}/{job['window']}: grade S2 {s2_bands['red'].shape} "
                f"!= máscara {shape}")
    else:
        s2_bands = {name: np.full(shape, np.nan) for name in
                    ("blue", "red", "nir", "swir1")}
        s2_bands_v4 = {name: np.full(shape, np.nan) for name in
                       ("blue", "red", "nir", "swir1")}
        s2_valid = np.zeros(shape, dtype=bool)
        s2_valid_v4 = np.zeros(shape, dtype=bool)
        s2_valid_3d = None
        s2_valid_v4_3d = None

    if ls is not None:
        if ls["bands"]["red"].shape != shape:
            raise RuntimeError(
                f"{job['reach_id']}/{job['window']}: grade Landsat "
                f"{ls['bands']['red'].shape} != máscara {shape}")
        ls_bands = ls["bands"]
        ls_valid = ls["valid"]
        ls_valid_3d = ls["valid_3d"]
    else:
        ls_bands = {name: np.full(shape, np.nan) for name in
                    ("blue", "red", "nir", "swir1")}
        ls_valid = np.zeros(shape, dtype=bool)
        ls_valid_3d = None

    merged = merge_optical(s2_bands, s2_valid, ls_bands, ls_valid, mask=mask)
    bands = merged["bands"]
    ndvi = ndvi_index(bands["nir"], bands["red"])
    ndmi = ndmi_index(bands["nir"], bands["swir1"])
    evi = evi_index(bands["nir"], bands["red"], bands["blue"])
    savi = savi_index(bands["nir"], bands["red"])
    valid_opt = np.isfinite(ndvi) & np.isfinite(ndmi) & np.isfinite(evi) & np.isfinite(savi)
    stats = optical_stats(ndvi, ndmi, evi, savi, valid_opt, mask)

    # Ponte v4: NDVI sem o offset de baseline 04.00, com gap-fill Landsat.
    # É o que alimenta a fórmula/limiares do escore v4; as camadas de sinal
    # acima usam a reflectância corrigida. O Landsat entra em reflectância
    # de superfície nativa (sem o offset artificial de +0,1); ele só cobre
    # pixels onde o S2 não tem observação.
    merged_v4 = merge_optical(
        s2_bands_v4, s2_valid_v4, ls_bands, ls_valid, mask=mask)
    ndvi_v4 = ndvi_index(merged_v4["bands"]["nir"], merged_v4["bands"]["red"])
    stats_v4 = ndvi_stats(ndvi_v4, np.isfinite(ndvi_v4), mask)
    stats["ndvi_corrected_mean"] = stats.get("ndvi_mean")
    stats["ndvi_corrected_min"] = stats.get("ndvi_min")
    stats["ndvi_corrected_max"] = stats.get("ndvi_max")
    stats["frac_critico_corrected"] = stats.get("frac_critico")
    stats["frac_moderado_corrected"] = stats.get("frac_moderado")
    stats["frac_validos_corrected"] = stats.get("frac_validos")
    stats["n_pixels_validos_corrected"] = stats.get("n_pixels_validos")

    if s1 is not None:
        if s1["vv"].shape != shape:
            raise RuntimeError(
                f"{job['reach_id']}/{job['window']}: grade S1 "
                f"{s1['vv'].shape} != máscara {shape}")
        stats.update(sar_stats(s1["vv"], s1["vh"], s1["valid"], mask))
        n_s1 = _scenes_with_valid(s1["valid_3d"], mask)
    else:
        stats.update(sar_stats(
            np.full(shape, np.nan), np.full(shape, np.nan),
            np.zeros(shape, dtype=bool), mask))
        n_s1 = 0

    n_s2 = _scenes_with_valid(s2_valid_3d, mask)
    n_landsat = _scenes_with_valid(ls_valid_3d, mask)
    stats.update({
        "n_cenas": int(n_s2 + n_landsat),
        "n_s2": int(n_s2),
        "n_landsat": int(n_landsat),
        "n_s1": int(n_s1),
        "n_s2_baseline_offset": int(
            (s2 or {}).get("n_baseline_offset") or 0),
        "frac_landsat_fill": merged["counts"]["frac_landsat"],
        "frac_s2": merged["counts"]["frac_s2"],
        "frac_unfilled": merged["counts"]["frac_missing"],
        "source_counts": merged["counts"],
        "mask_method": "variable_riparian_buffer_hand_masked",
        "bbox": list(job["bbox"]),
        "epsg": int(job["epsg"]),
        # Contrato v4/v5: `n_pixels_buffer` é a máscara usada nas estatísticas
        # (restaurável). O buffer bruto fica em `n_pixels_buffer_full`.
        "n_pixels_buffer_full": composed["n_pixels_buffer"],
        "n_pixels_restorable": composed["n_pixels_restorable"],
        "n_pixels_excluded": composed["n_pixels_excluded"],
        "n_pixels_hand": composed["n_pixels_hand"],
        "frac_restorable": composed["frac_restorable"],
        "mask_counts": composed["counts"],
    })
    stats = _declare_no_valid(stats)
    stats_v4.update({
        key: stats.get(key) for key in (
            "n_cenas", "n_s2", "n_landsat", "n_s1", "n_s2_baseline_offset",
            "frac_landsat_fill", "frac_s2", "frac_unfilled",
            "mask_method", "bbox", "epsg", "n_pixels_buffer",
            "n_pixels_buffer_full", "n_pixels_restorable",
            "n_pixels_excluded", "n_pixels_hand",
            "frac_restorable", "mask_counts",
        )
    })
    stats_v4["valid_status"] = (
        "ok" if int(stats_v4.get("n_pixels_validos") or 0) else
        "no_valid_pixels")

    samples = []
    samples_v4 = []
    if job["kind"] == "dry" or job["window"] == "pre":
        ok = mask & valid_opt & np.isfinite(ndvi)
        samples = np.asarray(ndvi[ok], dtype="float64").tolist()
        ok_v4 = mask & np.isfinite(ndvi_v4)
        samples_v4 = np.asarray(ndvi_v4[ok_v4], dtype="float64").tolist()

    series = {
        "ndvi": stats.get("ndvi_mean") if stats.get("n_pixels_validos") else None,
        "ndmi": stats.get("ndmi_mean") if stats.get("n_pixels_validos_ndmi") else None,
        "evi": stats.get("evi_mean") if stats.get("n_pixels_validos_evi") else None,
        "savi": stats.get("savi_mean") if stats.get("n_pixels_validos_savi") else None,
        "sar_rvi": (stats.get("sar_rvi_mean")
                    if stats.get("n_pixels_validos_sar") else None),
        "n_optical": int(n_s2 + n_landsat),
        "n_s1": int(n_s1),
    }
    out = {
        "reach_id": job["reach_id"],
        "window": job["window"],
        "kind": job["kind"],
        "year": int(job["year"]),
        "stats": stats,
        "stats_v4": stats_v4,
        "samples": samples,
        "samples_v4": samples_v4,
        "series": series,
        "mask": {
            "n_pixels_buffer": composed["n_pixels_buffer"],
            "n_pixels_restorable": composed["n_pixels_restorable"],
            "n_pixels_excluded": composed["n_pixels_excluded"],
            "n_pixels_hand": composed["n_pixels_hand"],
            "frac_restorable": composed["frac_restorable"],
            "counts": composed["counts"],
            "sources": composed["sources"],
            "hand_applied": composed["hand_applied"],
        },
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    from app.services.v5_signal import json_safe

    cache_path.write_text(
        json.dumps(json_safe(out), ensure_ascii=False, allow_nan=False))
    return out


# ---------------------------------------------------------------------------
# Montagem do artefato


def _signal_text() -> str:
    return (
        "Sinal v5 (#22): Sentinel-2 L2A (B02/B04/B08/B11, SCL 4/5) para "
        "NDVI, NDMI, EVI e SAVI. O escore usa NDVI na calibração v4 "
        "(S2 sem offset de baseline + gap-fill Landsat) para preservar a "
        "fórmula/limiares v4; as camadas de sinal e a série usam "
        "reflectância corrigida (baseline >= 04.00 subtrai +1000 DN antes "
        "de /10000; sem isso a série quebra em 2022). A recalibração do "
        "índice fica para a Fase 4. Sentinel-1 RTC VV/VH em potência linear "
        "para RVI, razão e dB. A série anual 2019–2026 usa a estação seca "
        "(jun–ago). Lacunas: S2 → Landsat C2 L2 30 m reamostrado para 10 m "
        "→ interpolação linear só em lacuna interna curta (máx. 2 anos); "
        "interpolação não conta como cena. Tendência: Theil–Sen + OLS/r²; "
        "quebra de degrau descritiva, sem p-valor. NDMI/EVI/SAVI/SAR são "
        "camadas interpretáveis e diagnóstico; os pesos do escore v4 não "
        "mudam. A ablação v5-geometria × v5-sinal mede sensibilidade do "
        "escore, rank e confiança às observações de sinal — não acurácia. "
        "Sem campo, a alegação máxima é validade convergente, robustez e "
        "reprodutibilidade."
    )


def _signal_windows(reach_stats: dict) -> dict:
    out = {}
    for window, stats in reach_stats.items():
        n_s2 = int(stats.get("n_s2") or 0)
        n_ls = int(stats.get("n_landsat") or 0)
        out[window] = {
            "n_s2": n_s2,
            "n_landsat": n_ls,
            "n_s1": int(stats.get("n_s1") or 0),
            "n_cenas": int(stats.get("n_cenas") or 0),
            "n_pixels_buffer": int(stats.get("n_pixels_buffer") or 0),
            "n_pixels_buffer_full": int(
                stats.get("n_pixels_buffer_full") or 0),
            "n_pixels_restorable": int(
                stats.get("n_pixels_restorable") or 0),
            "n_pixels_validos": int(stats.get("n_pixels_validos") or 0),
            "valid_fraction": float(stats.get("frac_validos") or 0.0),
            "frac_landsat_fill": float(stats.get("frac_landsat_fill") or 0.0),
        }
    return out


def _load_source(basin: str, source_version: str):
    src = REPO_ROOT / "backend" / "data" / "basins" / basin / source_version
    if not (src / "reaches.geojson").is_file():
        raise SystemExit(f"v5-geometria ausente: {src}")
    fc = _load(src, "reaches.geojson")
    return src, fc


def _base_reach(feature: dict) -> dict:
    p = feature["properties"]
    return {
        "id": p["id"],
        "river_key": p.get("river") or "?",
        "order": p.get("order", 0),
        "length_m": p.get("length_m"),
        "geometry": feature["geometry"],
        "centroid": list(feature["geometry"]["coordinates"][0])
        if feature["geometry"]["type"] == "LineString" else None,
        "geometry_source": p.get("geometry_source"),
        "width_m": p.get("width_m"),
        "buffer_m": p.get("buffer_m"),
        "buffer_area_ha": p.get("buffer_area_ha"),
        "area_ha": p.get("area_ha"),
        "search_bbox": p.get("search_bbox"),
        "geometry_v5": p.get("geometry_v5"),
        "legal_app": p.get("legal_app"),
        "ana": p.get("ana"),
        "mask_method": p.get("mask_method"),
    }


def _job_for(reach: dict, window: str, year: int, start: str, end: str,
             args, cache_dir: Path, hand_path: Path, osm) -> dict:
    rid = reach["id"]
    return {
        "reach_id": rid,
        "window": window,
        "kind": "pre" if window == "pre" else "dry",
        "year": int(year),
        "start": start,
        "end": end,
        "geometry": reach["geometry"],
        "width_m": reach.get("width_m"),
        "buffer_m": reach.get("buffer_m") or geo.FALLBACK_BUFFER_M,
        "bbox": tuple(reach["search_bbox"]),
        "epsg": geo._utm_epsg(
            (reach["search_bbox"][0] + reach["search_bbox"][2]) / 2,
            (reach["search_bbox"][1] + reach["search_bbox"][3]) / 2,
        ),
        "hand_path": str(hand_path),
        "hand_threshold": args.hand_threshold,
        "no_s2": args.no_s2,
        "no_s1": args.no_s1,
        "no_landsat": args.no_landsat,
        "landsat_below": args.landsat_below,
        "osm": osm,
        "args": args,
        "cache_path": str(cache_dir / f"{rid}_{window}_{year}.json"),
        "refresh": args.refresh,
    }


def _assemble(reaches, results, args):
    from app.services.v5_signal import signal_features

    scored_reaches = []
    dropped = []
    for r in reaches:
        dry = {}
        for year in SERIES_YEARS:
            res = results.get((r["id"], "dry", year))
            if res is not None:
                dry[year] = res
        pre = results.get((r["id"], "pre", 2024))
        if pre is None:
            dropped.append(r["id"])
            continue
        by_window = {
            "baseline": dry.get(2023),
            "pre": pre,
            "pos": dry.get(2024),
            "regen_2025": dry.get(2025),
            "regen": dry.get(2026),
        }
        if any(by_window[w] is None for w in WINDOWS) or any(
                int(by_window[w]["stats"].get("n_cenas") or 0) == 0
                for w in SCORE_WINDOWS):
            dropped.append(r["id"])
            continue
        signal_stats = {w: by_window[w]["stats"] for w in WINDOWS}
        # O escore publicado usa a ponte v4 (NDVI sem offset de baseline
        # 04.00, com gap-fill Landsat); as camadas de sinal (NDMI/EVI/SAVI/
        # SAR/série) usam a reflectância corrigida.
        score_stats = {}
        for w in WINDOWS:
            base = dict(signal_stats[w])
            v4 = by_window[w].get("stats_v4") or {}
            for key in ("ndvi_mean", "ndvi_min", "ndvi_max", "frac_critico",
                        "frac_moderado", "frac_validos", "n_pixels_validos",
                        "valid_status"):
                if key in v4:
                    base[key] = v4[key]
            score_stats[w] = base
        stats = score_stats
        series = {}
        for year in SERIES_YEARS:
            res = dry.get(year)
            if res is None:
                series[year] = {
                    "ndvi": None, "ndmi": None, "evi": None, "savi": None,
                    "sar_rvi": None, "n_optical": 0, "n_s1": 0,
                }
            else:
                series[year] = res["series"]
        signal = signal_features(
            years=list(SERIES_YEARS),
            ndvi=[series[y]["ndvi"] for y in SERIES_YEARS],
            ndmi=[series[y]["ndmi"] for y in SERIES_YEARS],
            evi=[series[y]["evi"] for y in SERIES_YEARS],
            savi=[series[y]["savi"] for y in SERIES_YEARS],
            sar_rvi=[series[y]["sar_rvi"] for y in SERIES_YEARS],
            n_optical=[series[y]["n_optical"] for y in SERIES_YEARS],
            n_s1=[series[y]["n_s1"] for y in SERIES_YEARS],
        )
        signal["windows"] = _signal_windows(signal_stats)
        signal["series_observations"] = {
            str(y): series[y] for y in SERIES_YEARS}
        signal["calibration"] = {
            "score_ndvi": "v4_compatible_uncorrected_s2_plus_landsat",
            "signal_ndvi": "processing_baseline_offset_corrected",
            "offset_dn": 1000.0,
            "baseline_threshold": 4.0,
            "note": "o escore usa NDVI na calibração v4; NDMI/EVI/SAVI, "
                    "série e SAR usam reflectância corrigida. A recalibração "
                    "do índice fica para a Fase 4.",
        }
        regen_mask = by_window["regen"]["mask"]
        signal["mask"] = regen_mask
        # A v5-sinal publica a máscara que realmente usou. Em geral os
        # contadores coincidem com a v5-geometria; se o snapshot OSM mudou,
        # a versão preview fica internamente consistente (V2/V8/V14) sem
        # reescrever o artefato da v5-geometria.
        gv = dict(r.get("geometry_v5") or {})
        gv.update({
            "n_pixels_buffer": regen_mask["n_pixels_buffer"],
            "n_pixels_excluded": regen_mask["n_pixels_excluded"],
            "n_pixels_restorable": regen_mask["n_pixels_restorable"],
            "n_pixels_hand": regen_mask["n_pixels_hand"],
            "frac_restorable": regen_mask["frac_restorable"],
            "mask_counts": regen_mask["counts"],
            "n_pixels_validos": int(
                stats["regen"].get("n_pixels_validos") or 0),
        })
        r["geometry_v5"] = gv
        r["area_ha"] = round(
            float(r.get("buffer_area_ha") or 0.0)
            * float(regen_mask["frac_restorable"]), 3)
        r["stats_baseline"] = stats["baseline"]
        r["stats_pre"] = stats["pre"]
        r["stats_pos"] = stats["pos"]
        r["stats_regen_2025"] = stats["regen_2025"]
        r["stats_regen"] = stats["regen"]
        r["_bootstrap"] = {
            w: (by_window[w].get("samples_v4")
                or by_window[w].get("samples") or [])
            for w in SCORE_WINDOWS
        }
        r["signal_v5"] = signal
        r["signal_observations"] = signal["gap_fill"]
        scored_reaches.append(r)
    return scored_reaches, dropped


def _score_and_publish(reaches, *, args, source_fc, source_coverage,
                       built_at=None):
    from app.services.bands import (
        ABSOLUTE_CUTOFFS, BAND_METHOD, BAND_METHOD_ABSOLUTE, BAND_ORDER,
        BAND_SHARES, assign_bands, band_metadata,
    )
    from app.services.confidence import confidence_rule
    from app.services.reaches_service import score_all, to_geojson
    from app.services.sensitivity import (
        annotate_rank_stability, sensitivity_metadata, sensitivity_report,
    )
    from app.services.v5_signal import (
        SERIES_MONTHS, SERIES_YEARS, SERIES_WINDOW, assert_signal_coverage_consistent,
        json_safe, signal_ablation_summary, signal_coverage, signal_metadata,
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
    if args.synthetic:
        # Contrato sintético: baseline v5-geometria correlacionada com o
        # escore, com um pequeno delta e 4 trechos low→high para exercitar a
        # ablação de confiança. Não é resultado real.
        source_by_id = {
            r["id"]: {
                "score": round(max(0.0, r["score"] - 0.02), 4),
                "band": r["band"],
                "confidence": "low" if i < 4 else "high",
                "components": r["components"],
            }
            for i, r in enumerate(scored)
        }
    pairs = []
    for r in scored:
        ref = source_by_id.get(r["id"])
        if not ref:
            continue
        pairs.append({
            "id": r["id"],
            "v5_geometria_score": ref.get("score"),
            "v5_sinal_score": r["score"],
            "v5_geometria_band": ref.get("band"),
            "v5_sinal_band": r["band"],
            "v5_geometria_confidence": ref.get("confidence"),
            "v5_sinal_confidence": r.get("confidence"),
            "v5_geometria_components": ref.get("components"),
            "v5_sinal_components": r.get("components"),
        })
    ablation = signal_ablation_summary(pairs, top_k=min(20, len(pairs)))

    coverage = dict(source_coverage or {})
    sig_cov = signal_coverage(
        scored, years=list(SERIES_YEARS), windows=list(WINDOWS))
    coverage["signal"] = sig_cov
    coverage["limitations"] = list(coverage.get("limitations") or []) + [
        item for item in sig_cov.get("limitations") or []
        if item not in (coverage.get("limitations") or [])
    ]
    assert_signal_coverage_consistent(sig_cov)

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

    corrected_delta = []
    for r in scored:
        regen = r.get("stats_regen") or {}
        raw = regen.get("ndvi_mean")
        corr = regen.get("ndvi_corrected_mean")
        try:
            if raw is not None and corr is not None:
                corrected_delta.append(float(corr) - float(raw))
        except (TypeError, ValueError):
            continue

    signal_summary = {
        **sig_cov["summary"],
        "n_low_geometria": source_low,
        "n_low_sinal": confidence_counts["low"],
        "n_low_reduced": max(0, source_low - confidence_counts["low"]),
        "n_low_increased": max(0, confidence_counts["low"] - source_low),
        "corrected_ndvi_delta_mean": (
            round(sum(corrected_delta) / len(corrected_delta), 4)
            if corrected_delta else None),
    }
    sig_cov["summary"]["corrected_ndvi_delta_mean"] = signal_summary[
        "corrected_ndvi_delta_mean"]
    summary = {
        "basin": args.basin,
        "version": VERSION,
        "n_reaches": len(scored),
        "bands": bands,
        "band_counts": bands,
        "band_method": BAND_METHOD,
        "confidence_counts": confidence_counts,
        "score_mean": round(sum(r["score"] for r in scored) / max(len(scored), 1), 4),
        "frac_critical_reaches": round(
            sum(1 for r in scored if r["band"] in ("Urgente", "Alta"))
            / max(len(scored), 1), 4),
        "signal": signal_summary,
        "ablation": {
            "n_pairs": ablation["n_pairs"],
            "mean_delta": ablation["score"]["mean_delta"],
            "spearman": ablation["rank"]["spearman"],
            "top_k_overlap": ablation["top_k_overlap"],
            "n_low_reduced": ablation["confidence"]["n_low_reduced"],
        },
        "coverage": {
            "basin_area_km2": (source_coverage or {}).get("summary", {}).get(
                "basin_area_km2"),
            "pilot_fraction_of_basin": (source_coverage or {}).get(
                "summary", {}).get("pilot_fraction_of_basin"),
            "scored_fraction": (source_coverage or {}).get("summary", {}).get(
                "scored_fraction"),
            "frac_valid_mean": sig_cov["summary"]["frac_valid_mean"],
            "frac_landsat_fill_mean": sig_cov["summary"]["frac_landsat_fill_mean"],
        },
    }

    source_methods = {}
    source_manifest = {}
    src_dir = (REPO_ROOT / "backend" / "data" / "basins" / args.basin
               / args.source_version)
    if (src_dir / "methods.json").is_file():
        source_methods = _load(src_dir, "methods.json")
    if (src_dir / "manifest.json").is_file():
        source_manifest = _load(src_dir, "manifest.json")

    methods = {
        **source_methods,
        "methods_version": METHODS_VERSION,
        "weights": {"severity": 0.35, "no_regen": 0.25,
                    "connectivity": 0.2, "risk": 0.15, "cost": 0.05},
        "text": (source_methods.get("text") or "") + "\n\n" + _signal_text(),
        "baseline_window": [f"{WINDOWS['baseline'][0]}-06-01",
                            f"{WINDOWS['baseline'][0]}-08-31"],
        "windows": {w: [f"{y}-{s}", f"{y}-{e}"]
                    for w, (y, s, e) in WINDOWS.items()},
        "series": {
            "years": list(SERIES_YEARS),
            "months": list(SERIES_MONTHS),
            "window": {"start": SERIES_WINDOW[0], "end": SERIES_WINDOW[1]},
        },
        "confidence": {
            **confidence_rule(),
            "n_cenas_semantics": "cenas ópticas S2 + Landsat com ao menos "
                                 "um pixel válido na máscara restaurável",
        },
        "band_method": BAND_METHOD,
        "band_shares": dict(BAND_SHARES),
        "band_cutoffs": cutoffs,
        "band_method_absolute": BAND_METHOD_ABSOLUTE,
        "band_cutoffs_absolute": dict(ABSOLUTE_CUTOFFS),
        "bands": band_metadata(cutoffs),
        "sensitivity": sensitivity_metadata(sensitivity),
        "signal": signal_metadata(
            top_n_s2=args.top_n_s2, top_n_landsat=args.top_n_landsat,
            top_n_s1=args.top_n_s1, cloud_max_s2=args.cloud_max_s2,
            cloud_max_landsat=args.cloud_max_landsat),
        "coverage": coverage.get("summary") or {},
        "ablation": ablation,
    }
    manifest = {
        **source_manifest,
        "basin": args.basin,
        "version": VERSION,
        "preview": True,
        "built_at": built_at or dt.datetime.now(dt.timezone.utc).isoformat(),
        "methods_version": METHODS_VERSION,
        "region": source_manifest.get(
            "region", "Bacia do Taquari-Antas (ANA DMI 10943228)"),
        "mask_method": "variable_riparian_buffer_hand_masked",
        "stats_relative_to": "restorable_buffer_pixels",
        "baseline_window": [f"{WINDOWS['baseline'][0]}-06-01",
                            f"{WINDOWS['baseline'][0]}-08-31"],
        "windows": methods["windows"],
        "series": methods["series"],
        "confidence": {**confidence_rule(), "seed": args.seed,
                       "n_cenas_semantics":
                           "cenas ópticas S2 + Landsat com pixel válido"},
        "band_method": BAND_METHOD,
        "band_cutoffs": cutoffs,
        "n_reaches": len(scored),
        "synthetic": False,
        "search_bbox": geo._union_bbox(fc["features"]),
        "geometry": source_manifest.get("geometry") or methods.get("geometry"),
        "signal": signal_metadata(
            top_n_s2=args.top_n_s2, top_n_landsat=args.top_n_landsat,
            top_n_s1=args.top_n_s1, cloud_max_s2=args.cloud_max_s2,
            cloud_max_landsat=args.cloud_max_landsat),
        "coverage": coverage.get("summary") or {},
        "signal_coverage": sig_cov["summary"],
        "ablation": ablation,
        "files": ["reaches.geojson", "summary.json", "methods.json",
                  "manifest.json", "coverage.json", "ablation.json",
                  "signal_series.json"],
    }
    series_doc = {
        "basin": args.basin,
        "version": VERSION,
        "years": list(SERIES_YEARS),
        "window": methods["series"]["window"],
        "reaches": [
            {"id": r["id"],
             "series": (r.get("signal_v5") or {}).get("series"),
             "gap_fill": (r.get("signal_v5") or {}).get("gap_fill"),
             "trend": (r.get("signal_v5") or {}).get("trend"),
             "break": (r.get("signal_v5") or {}).get("break")}
            for r in scored
        ],
    }
    return {
        "fc": fc, "summary": summary, "methods": methods,
        "manifest": manifest, "coverage": coverage, "ablation": ablation,
        "series": series_doc, "scored": scored,
    }


# ---------------------------------------------------------------------------
# Sintético


def _synthetic_indices(stats: dict, i: int, w: str, rng: random.Random) -> dict:
    base = float(stats.get("ndvi_mean") or 0.4)
    stats["ndmi_mean"] = round(base - 0.1 + rng.uniform(-0.03, 0.03), 4)
    stats["ndmi_min"] = round(stats["ndmi_mean"] - 0.2, 4)
    stats["ndmi_max"] = round(stats["ndmi_mean"] + 0.2, 4)
    stats["frac_ndmi_negative"] = 0.05 if base > 0.3 else 0.2
    stats["evi_mean"] = round(base * 1.05, 4)
    stats["evi_min"] = round(stats["evi_mean"] - 0.2, 4)
    stats["evi_max"] = round(stats["evi_mean"] + 0.2, 4)
    stats["savi_mean"] = round(base * 0.8, 4)
    stats["savi_min"] = round(stats["savi_mean"] - 0.2, 4)
    stats["savi_max"] = round(stats["savi_mean"] + 0.2, 4)
    stats["ndvi_corrected_mean"] = round(base + 0.05, 4)
    stats["ndvi_corrected_min"] = round(base - 0.15, 4)
    stats["ndvi_corrected_max"] = round(base + 0.25, 4)
    stats["frac_critico_corrected"] = max(0.0, stats.get("frac_critico", 0.0) - 0.05)
    stats["frac_moderado_corrected"] = stats.get("frac_moderado", 0.0)
    stats["frac_validos_corrected"] = stats.get("frac_validos", 0.0)
    stats["n_pixels_validos_corrected"] = stats.get("n_pixels_validos", 0)
    stats["n_s2"] = 3
    stats["n_landsat"] = 1
    stats["n_cenas"] = 4
    stats["n_s1"] = 2
    stats["frac_landsat_fill"] = 0.1
    stats["frac_s2"] = 0.88
    stats["frac_unfilled"] = 0.02
    stats["sar_rvi_mean"] = round(0.3 + rng.uniform(-0.02, 0.02), 4)
    stats["sar_rvi_min"] = round(stats["sar_rvi_mean"] - 0.1, 4)
    stats["sar_rvi_max"] = round(stats["sar_rvi_mean"] + 0.1, 4)
    stats["sar_ratio_mean"] = 0.2
    stats["sar_vv_db_mean"] = -12.0
    stats["sar_vh_db_mean"] = -18.0
    stats["n_pixels_validos_sar"] = max(1, int(stats.get("n_pixels_validos") or 1))
    stats["frac_validos_sar"] = stats.get("frac_validos") or 0.0
    stats["valid_status"] = "ok"
    return stats


def run_synthetic(args):
    from app.services.v5_signal import signal_features

    base_reaches, base_coverage = geo.run_synthetic(args, epsg=32722)
    rng = random.Random(args.seed)
    reaches = []
    for i, base in enumerate(base_reaches):
        r = dict(base)
        for w in WINDOWS:
            r[f"stats_{w}"] = _synthetic_indices(
                dict(r[f"stats_{w}"]), i, w, rng)
        stats_windows = {w: r[f"stats_{w}"] for w in WINDOWS}
        series = []
        for j, year in enumerate(SERIES_YEARS):
            phase = (year - 2024) * 0.01
            ndvi = round(0.45 + phase + (0.02 if i % 3 else -0.02), 3)
            if i == 0 and year == 2020:
                ndvi = None
            series.append({
                "ndvi": ndvi,
                "ndmi": None if ndvi is None else round(ndvi - 0.12, 3),
                "evi": None if ndvi is None else round(ndvi * 1.05, 3),
                "savi": None if ndvi is None else round(ndvi * 0.8, 3),
                "sar_rvi": round(0.3 + 0.01 * (year - 2019), 3) if year != 2021 else None,
                "n_optical": 0 if ndvi is None else 3,
                "n_s1": 0 if year == 2021 else 2,
            })
        sig = signal_features(
            years=list(SERIES_YEARS),
            ndvi=[s["ndvi"] for s in series],
            ndmi=[s["ndmi"] for s in series],
            evi=[s["evi"] for s in series],
            savi=[s["savi"] for s in series],
            sar_rvi=[s["sar_rvi"] for s in series],
            n_optical=[s["n_optical"] for s in series],
            n_s1=[s["n_s1"] for s in series],
        )
        sig["windows"] = _signal_windows(stats_windows)
        sig["series_observations"] = {str(y): series[k]
                                      for k, y in enumerate(SERIES_YEARS)}
        sig["calibration"] = {
            "score_ndvi": "v4_compatible_uncorrected_s2_plus_landsat",
            "signal_ndvi": "processing_baseline_offset_corrected",
            "offset_dn": 1000.0,
            "baseline_threshold": 4.0,
            "note": "sintético: escore na calibração v4; camadas corrigidas",
        }
        sig["mask"] = r["geometry_v5"]
        r["signal_v5"] = sig
        r["signal_observations"] = sig["gap_fill"]
        reaches.append(r)
    return reaches, base_coverage


# ---------------------------------------------------------------------------
# Main


def _publish(args, out: Path):
    pub_dir = Path(args.publish_dir) if args.publish_dir else (
        REPO_ROOT / "frontend" / "public" / "data" / "basins" / args.basin
        / VERSION
    )
    pub_dir.mkdir(parents=True, exist_ok=True)
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json",
                 "signal_series.json"):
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
                previews = [p for p in versions if p.startswith("v5-")]
                b["previews"] = previews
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
    from app.services.v5_signal import json_safe

    args = parse_args(argv)
    out = Path(args.out) if args.out else (
        REPO_ROOT / "backend" / "data" / "basins" / args.basin / VERSION)

    if args.synthetic:
        reaches, base_coverage = run_synthetic(args)
        source_fc = {"features": []}
        source_coverage = base_coverage
        # Baseline v5-geometria sintética: um delta controlado para o contrato.
        source_fc["features"] = [
            {
                "type": "Feature",
                "geometry": r["geometry"],
                "properties": {
                    "id": r["id"],
                    "score": round(max(0.0, (r.get("stats_regen") or {}).get(
                        "ndvi_mean", 0.4) - 0.05), 4),
                    "band": "Média",
                    "confidence": "low" if i < 4 else "high",
                    "components": {
                        "severity": 0.2, "no_regen": 0.3,
                        "connectivity": 0.4, "risk": 0.1, "cost": 0.5},
                },
            }
            for i, r in enumerate(reaches)
        ]
        result = _score_and_publish(
            reaches, args=args, source_fc=source_fc,
            source_coverage=source_coverage,
            built_at="2026-11-30T00:00:00+00:00")
        result["manifest"]["synthetic"] = True
        result["summary"]["synthetic"] = True
        result["coverage"]["signal"]["method"] = (
            "optical_multi_index_s1_annual_synthetic")
    else:
        source_dir, source_fc = _load_source(args.basin, args.source_version)
        source_coverage = (_load(source_dir, "coverage.json")
                           if (source_dir / "coverage.json").is_file() else {})
        bbox = tuple(args.pilot_bbox)
        log(f"piloto {bbox}", args.quiet)
        ana_pilot = geo._read_ana(Path(args.ana_gpkg))
        osm = geo.OsmData(
            geo._load_osm_json(Path(args.osm_water)),
            geo._load_osm_json(Path(args.osm_built)))
        log(f"OSM: {osm.stats()}", args.quiet)
        hand_path, hand_meta = geo._build_hand_raster(
            bbox, Path(args.dem_dir), ana_pilot, osm,
            geo._utm_epsg((bbox[0] + bbox[2]) / 2,
                          (bbox[1] + bbox[3]) / 2),
            args.hand_threshold)
        log(f"HAND: {hand_meta['shape']}", args.quiet)
        reaches = [_base_reach(f) for f in source_fc.get("features", [])]
        if args.reaches:
            keep = {x.strip() for x in args.reaches.split(",") if x.strip()}
            reaches = [r for r in reaches if r["id"] in keep]
        if args.limit:
            reaches = reaches[: args.limit]
        log(f"trechos: {len(reaches)}", args.quiet)
        cache_dir = Path(args.cache)
        jobs = []
        for r in reaches:
            for year in SERIES_YEARS:
                start, end = _window_dates(year, "06-01", "08-31")
                jobs.append(_job_for(
                    r, "dry", year, start, end, args, cache_dir,
                    hand_path, osm))
            start, end = _window_dates(2024, "01-01", "03-31")
            jobs.append(_job_for(
                r, "pre", 2024, start, end, args, cache_dir,
                hand_path, osm))
        results = {}
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {pool.submit(_reach_window_worker, job): job
                       for job in jobs}
            done = 0
            for fut in as_completed(futures):
                job = futures[fut]
                try:
                    results[(job["reach_id"], job["window"], job["year"])] = (
                        fut.result())
                except Exception as exc:  # noqa: BLE001
                    log(f"  falhou {job['reach_id']}/{job['window']}/"
                        f"{job['year']}: {exc}", args.quiet)
                done += 1
                if done % 10 == 0 or done == len(jobs):
                    elapsed = time.time() - t0
                    eta = elapsed / done * (len(jobs) - done)
                    log(f"  sinal {done}/{len(jobs)} "
                        f"({elapsed / 60:.1f} min, ETA {eta / 60:.1f} min)",
                        args.quiet)
        reaches, dropped = _assemble(reaches, results, args)
        log(f"trechos pontuados: {len(reaches)}; descartados: {len(dropped)}",
            args.quiet)
        if not reaches:
            raise RuntimeError("nenhum trecho com sinal; use --synthetic")
        result = _score_and_publish(
            reaches, args=args, source_fc=source_fc,
            source_coverage=source_coverage)
        result["manifest"]["dropped_reaches"] = dropped
        result["coverage"]["signal"]["dropped_reaches"] = dropped
        result["summary"]["signal"]["n_dropped"] = len(dropped)

    tmp = Path(tempfile.mkdtemp(prefix="build_v5_signal_"))
    try:
        (tmp / "reaches.geojson").write_text(
            json.dumps(json_safe(result["fc"]), ensure_ascii=False) + "\n")
        for name, key in (
                ("summary.json", "summary"),
                ("methods.json", "methods"),
                ("manifest.json", "manifest"),
                ("coverage.json", "coverage"),
                ("ablation.json", "ablation"),
                ("signal_series.json", "series")):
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
