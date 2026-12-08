#!/usr/bin/env python3
"""PoC de geometria do canal e classe de APP — BCRS25 (Taquari/Antas).

Método (detalhado em docs/v6/poc-geometria-bcrs25.md):
  1. trecho = linha da BCRS25 (Trecho_Drenagem v1.0, 2018) com ~2-4 km;
  2. máscara de água no Sentinel-2 L2A 10 m (2026-08-01, estação seca):
     MNDWI = (B03-B11)/(B03+B11) > 0 ou NDWI = (B03-B08)/(B03+B08) > 0,05,
     SCL em {4,5,6,7}, fechamento/abertura 1 px, componentes conectados ao
     corredor do trecho, buracos preenchidos;
  3. polígono do canal = união dos componentes, recortada ao corredor;
  4. largura = 2 x distância medial no polígono (pixels de 10 m), mediana;
  5. classe: só 100 m nos 5 principais (largura 50-200 m); os 5 pequenos
     ficam SEM classe APP (30/50 m não são mensuráveis em 10 m);
  6. buffer: principal .buffer(100 m) legal; pequeno .buffer(25 m) apenas
     exploratório, com buffer_left/right separados pela linha de centro;
  7. validação: teste 2 m independente do dono (Taquari 2,0/20;
     Antas 2,0/35; Castelhano 107/123) + validação local do worker com
     CBERS-4A/WPM PAN 2 m (2026-07-19) em Taquari/Forqueta.

Entradas externas (não versionadas; ver README):
  - BCRS25: http://ww2.fepam.rs.gov.br/bcrs25/Secao_1_Hidrografia.zip
    (v1.0, 2018; CC BY-NC 4.0 BR no IEDE/RS + Termo de Compromisso de Uso
    SEMA-RS; crédito obrigatório; base bruta não redistribuída)
  - Sentinel-2 L2A: Microsoft Planetary Computer STAC (Copernicus)
  - CBERS-4A/WPM PAN 2 m: INPE BDC STAC, CB4A-WPM-L4-DN-1 (CC BY 4.0)

Uso:
  python build_poc.py --raw-dir /caminho/para/poc-geometria-bcrs25 \
      --pan-dir /caminho/para/work
"""

from __future__ import annotations

import argparse
import json
import math
import os
import warnings
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio.features
from rasterio.features import rasterize
from rasterio.transform import from_origin
from scipy.ndimage import binary_fill_holes
from shapely.geometry import LineString, Point, box, shape
from shapely.ops import linemerge, split, substring, unary_union
from skimage.filters import threshold_otsu
from skimage.measure import label, regionprops
from skimage.morphology import closing, disk, medial_axis, opening

warnings.filterwarnings("ignore", category=FutureWarning)

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

# ---------------------------------------------------------------- constants
S2_DATE = "2026-08-01/2026-08-02"
S2_COLLECTION = "sentinel-2-l2a"
S2_ASSETS = ("B02", "B03", "B04", "B08", "B11", "SCL")
S2_SCL_VALID = (4, 5, 6, 7)  # vegetação, solo exposto, água, não classificado
THR_MNDWI = 0.0
THR_NDWI = 0.05
MIN_WATER_HA = 0.10
EXPLORATORY_BUFFER_M = 25.0

CBERS_SCENE = "CBERS_4A_WPM_20260719_207_150_L4"
CBERS_DATE = "2026-07-19"
CBERS_PAN_URL = (
    "https://data.inpe.br/bdc/data/CB4A-WPM-L4-DN/2026_07/"
    "CBERS_4A_WPM_RAW_2026_07_19.13_02_04_ETC2/207_150_0/4_BC_UTM_WGS84/"
    "CBERS_4A_WPM_20260719_207_150_L4_BAND0.tif"
)
PAN_RES = 2.0
PAN_NEAR_M = 40.0
PAN_THRESHOLD = "otsu"

# art. 4º, I: limite superior (exclusivo) da largura -> faixa
APP_TABLE = ((10.0, 30.0), (50.0, 50.0), (200.0, 100.0), (600.0, 200.0), (math.inf, 500.0))

SOURCE = {
    "bcrs25": {
        "name": "BCRS25 — Base Cartográfica do Estado do Rio Grande do Sul 1:25.000",
        "version": "1.0 (2018)",
        "url": "http://ww2.fepam.rs.gov.br/bcrs25/Secao_1_Hidrografia.zip",
        "documentation": "http://ww2.fepam.rs.gov.br/bcrs25/Documentacao_Tecnica%20_v01_20180810.pdf",
        "layer": "Trecho_Drenagem (linha)",
        "crs": "EPSG:4674 (SIRGAS 2000)",
        "scale": "1:25.000",
        "source_imagery": "RapidEye 5 m, orto nível 3A, 2011–2014; mosaicos de 2013",
        "pec": "Classe C (erro médio admitido 20 m na escala 1:25.000)",
        "license": (
            "BCRS25: CC BY-NC 4.0 BR (IEDE/RS) para as camadas de hidrografia "
            "da SEMA + Termo de Compromisso de Uso SEMA-RS (ZIP): uso em "
            "projetos permitido, vedada comercialização sem autorização "
            "escrita; crédito obrigatório 'Fonte: SEMA-RS. BCRS25 v1.0, "
            "2018'. Base Hídrica da SEMA (campo Regime): sem licenseInfo, "
            "uso não comercial com crédito, camada bruta não redistribuída; "
            "licenciamento pendente."
        ),
        "downloaded": "2026-12-07",
    },
    "s2": {
        "name": "Sentinel-2 L2A (MSI, 10 m)",
        "catalog": "https://planetarycomputer.microsoft.com/api/stac/v1",
        "collection": S2_COLLECTION,
        "datetime": S2_DATE,
        "license": "Copernicus Sentinel Data Terms (acesso livre; crédito Copernicus)",
    },
    "cbers": {
        "name": "CBERS-4A/WPM L4-DN — pancromático 2 m",
        "catalog": "https://data.inpe.br/bdc/stac/v1",
        "collection": "CB4A-WPM-L4-DN-1",
        "scene": CBERS_SCENE,
        "date": CBERS_DATE,
        "band": "BAND0 (PAN)",
        "resolution_m": PAN_RES,
        "crs": "EPSG:32722",
        "url": CBERS_PAN_URL,
        "license": "Creative Commons Attribution 4.0 International (INPE BDC)",
        "mux_note": (
            "CBERS-4A/MUX L4-SR (8 m) foi avaliado: a cena seca que cobre os "
            "trechos (207_150, 2026-07-19) tem 48,2% de nuvem e as demais "
            "cenas secas cobrem apenas o setor leste; por isso o S2 é a máscara "
            "primária e o WPM/PAN 2 m é a validação."
        ),
    },
}

PAN_WINDOWS = {
    "R01": {"path": "pan_lajeado.npy", "cx": 407400.0, "cy": 6745100.0, "size": 1200,
             "val_point": (407958.0, 6745650.0)},
    "R04": {"path": "pan_forqueta.npy", "cx": 401800.0, "cy": 6746400.0, "size": 1000,
             "val_point": (401168.0, 6746452.0)},
}

# Teste 2 m independente do dono (não reexecutado aqui; números fornecidos).
VALIDATION_OWNER = [
    {"id": "R01", "trecho": "Taquari (canal ~200 m)", "largura_aprox_m": 200,
     "mediana_m": 2.0, "p90_m": 20.0, "resultado": "aprovado",
     "fonte": "teste 2 m independente do dono"},
    {"id": "R03", "trecho": "Antas (canal ~140 m)", "largura_aprox_m": 140,
     "mediana_m": 2.0, "p90_m": 35.0, "resultado": "aprovado",
     "fonte": "teste 2 m independente do dono"},
    {"id": "R08", "trecho": "Castelhano (canal ~36 m)", "largura_aprox_m": 36,
     "mediana_m": 107.0, "p90_m": 123.0, "resultado": "falhou",
     "fonte": "teste 2 m independente do dono"},
]


# ---------------------------------------------------------------- helpers
def app_class(width_m: float) -> int:
    """Faixa do art. 4º, I; no limite exato vale a classe maior (conservador)."""
    if width_m is None or not np.isfinite(width_m) or width_m <= 0:
        raise ValueError(f"largura inválida: {width_m!r}")
    for upper, strip in APP_TABLE:
        if width_m < upper:
            return int(strip)
    return 500


def grid_transform(arr) -> rasterio.Affine:
    xs = arr.x.values
    ys = arr.y.values
    px = abs(float(xs[1] - xs[0]))
    py = abs(float(ys[1] - ys[0]))
    return from_origin(float(xs.min() - px / 2), float(ys.max() + py / 2), px, py)


def fetch_s2(bbox4326, date=S2_DATE):
    import planetary_computer as pc
    import pystac_client
    import stackstac

    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1")
    search = cat.search(collections=[S2_COLLECTION], bbox=bbox4326, datetime=date)
    items = [pc.sign(i) for i in search.items()]
    items = sorted(items, key=lambda i: i.properties.get("eo:cloud_cover", 100))
    if not items:
        raise RuntimeError(f"sem cena S2 em {bbox4326} {date}")
    stack = stackstac.stack(
        items,
        assets=list(S2_ASSETS),
        epsg=31982,
        resolution=10,
        bounds_latlon=bbox4326,
        chunksize=1024,
    )
    scl = stack.sel(band="SCL")
    valid = scl.isin(list(S2_SCL_VALID))
    arr = stack.where(valid).median(dim="time", keep_attrs=True).compute()
    return arr, items


def water_mask(arr, corridor, min_px):
    b3 = arr.sel(band="B03").astype("float64").values
    b8 = arr.sel(band="B08").astype("float64").values
    b11 = arr.sel(band="B11").astype("float64").values
    scl = arr.sel(band="SCL").values
    valid = np.isin(np.rint(scl), S2_SCL_VALID)
    with np.errstate(invalid="ignore", divide="ignore"):
        mndwi = (b3 - b11) / (b3 + b11)
        ndwi = (b3 - b8) / (b3 + b8)
    water = valid & ((mndwi > THR_MNDWI) | (ndwi > THR_NDWI))
    water = closing(water, disk(1))
    water = opening(water, disk(1))
    lab = label(water, connectivity=2)
    keep = np.zeros_like(water)
    for rp in regionprops(lab):
        if rp.area >= min_px and corridor[rp.coords[:, 0], rp.coords[:, 1]].any():
            keep[lab == rp.label] = True
    return binary_fill_holes(keep)


def mask_to_poly(mask, transform):
    shapes = list(rasterio.features.shapes(mask.astype("uint8"), mask=mask, transform=transform))
    polys = [shape(s) for s, v in shapes if v == 1]
    return unary_union(polys) if polys else None


def width_stats(mask, transform, line, pixel_m):
    skel, dist = medial_axis(mask, return_distance=True, rng=0)
    ys, xs = np.nonzero(skel)
    if len(xs) == 0:
        return None
    mx, my = rasterio.transform.xy(transform, ys, xs)
    pts = gpd.GeoSeries(gpd.points_from_xy(mx, my), crs=31982)
    d0 = pts.distance(Point(line.coords[0])).values
    d1 = pts.distance(Point(line.coords[-1])).values
    ok = (d0 > 60) & (d1 > 60)
    w = 2.0 * dist[skel] * pixel_m
    w = w[ok]
    w = w[(w > 1.0) & (w < 1500.0)]
    if len(w) == 0:
        return None
    return {
        "n": int(len(w)),
        "median": float(np.median(w)),
        "mean": float(np.mean(w)),
        "p10": float(np.percentile(w, 10)),
        "p90": float(np.percentile(w, 90)),
        "min": float(np.min(w)),
        "max": float(np.max(w)),
        "std": float(np.std(w)),
        "widths": w,
    }


def reach_coverage(line: LineString, poly) -> float:
    if poly is None or poly.is_empty:
        return 0.0
    return float(line.intersection(poly.buffer(50.0)).length / line.length)


def centerline_from_poly(line: LineString, poly, step=25.0, half_len=1200.0):
    """Desloca a linha BCRS25 para o meio do polígono, por normais."""
    from shapely.geometry import MultiPoint

    def intersections(seg, geom):
        inter = seg.intersection(geom)
        if inter.is_empty:
            return []
        if inter.geom_type == "Point":
            return [inter]
        if inter.geom_type == "MultiPoint":
            return list(inter.geoms)
        if inter.geom_type == "GeometryCollection":
            return [g for g in inter.geoms if g.geom_type == "Point"]
        if inter.geom_type in ("LineString", "MultiLineString"):
            out = []
            for g in inter.geoms if inter.geom_type == "MultiLineString" else [inter]:
                out += [Point(g.coords[0]), Point(g.coords[-1])]
            return out
        return []

    def along(p, origin, direction):
        return (p.x - origin.x) * direction[0] + (p.y - origin.y) * direction[1]

    pts = []
    L = line.length
    for d in np.arange(0.0, L + 1e-6, step):
        p = line.interpolate(min(d, L))
        a = line.interpolate(max(0.0, d - 5.0))
        b = line.interpolate(min(L, d + 5.0))
        tx, ty = b.x - a.x, b.y - a.y
        n = math.hypot(tx, ty)
        if n == 0:
            continue
        nx, ny = -ty / n, tx / n
        seg = LineString([(p.x - nx * half_len, p.y - ny * half_len),
                          (p.x + nx * half_len, p.y + ny * half_len)])
        ips = intersections(seg, poly.boundary)
        if not ips:
            continue
        vals = [along(q, p, (nx, ny)) for q in ips]
        pos = [v for v in vals if v > 1.0]
        neg = [v for v in vals if v < -1.0]
        if not pos or not neg:
            continue
        shift = (min(pos) + max(neg)) / 2.0
        pts.append((p.x + nx * shift, p.y + ny * shift))
    if len(pts) < 3:
        return None
    return LineString(pts)


def extend_line(line: LineString, d0=700.0, d1=700.0) -> LineString:
    coords = list(line.coords)
    (x0, y0), (x1, y1) = coords[0], coords[1]
    dx, dy = x0 - x1, y0 - y1
    n = math.hypot(dx, dy)
    dx, dy = dx / n, dy / n
    (xa, ya), (xb, yb) = coords[-1], coords[-2]
    ex, ey = xa - xb, ya - yb
    n = math.hypot(ex, ey)
    ex, ey = ex / n, ey / n
    return LineString([(x0 + dx * d0, y0 + dy * d0)] + coords + [(xa + ex * d1, ya + ey * d1)])


def side_of(center: LineString, p: Point) -> str:
    d = center.project(p)
    a = center.interpolate(max(0.0, d - 5.0))
    b = center.interpolate(min(center.length, d + 5.0))
    tx, ty = b.x - a.x, b.y - a.y
    q = center.interpolate(d)
    cross = tx * (p.y - q.y) - ty * (p.x - q.x)
    return "left" if cross > 0 else "right"


def split_buffer(channel, class_m, reach_line):
    """Buffer do polígono + separação esquerda/direita pela linha de centro."""
    buf = channel.buffer(class_m, quad_segs=16)
    ring = buf.difference(channel)
    if ring.is_empty:
        return buf, None, None, "vazio"
    center = centerline_from_poly(reach_line, channel, step=20.0, half_len=class_m * 4.0)
    status = "nao_dividido"
    if center is not None and center.length > 80.0:
        ext = extend_line(center, d0=class_m * 7.0 + 200.0, d1=class_m * 7.0 + 200.0)
        parts = split(ring, ext)
        left, right = [], []
        for g in (parts.geoms if parts.geom_type.startswith("Multi") or parts.geom_type == "GeometryCollection" else [parts]):
            if g.geom_type not in ("Polygon", "MultiPolygon") or g.area < 100.0:
                continue
            rp = g.representative_point()
            (left if side_of(center, rp) == "left" else right).append(g)
        if left and right:
            return buf, unary_union(left), unary_union(right), "centerline"
        # tenta dividir pela linha BCRS25 (fallback)
    ext_line = extend_line(reach_line, d0=class_m * 3.0 + 200.0, d1=class_m * 3.0 + 200.0)
    parts = split(ring, ext_line)
    left, right = [], []
    for g in (parts.geoms if parts.geom_type.startswith("Multi") or parts.geom_type == "GeometryCollection" else [parts]):
        if g.geom_type not in ("Polygon", "MultiPolygon") or g.area < 100.0:
            continue
        rp = g.representative_point()
        (left if side_of(reach_line, rp) == "left" else right).append(g)
    if left and right:
        return buf, unary_union(left), unary_union(right, ), "reach_line"
    return buf, None, None, status


def otsu_pan_water(pan, s2_poly, transform):
    """Máscara PAN 2 m por Otsu, restrita ao entorno do polígono S2."""
    near = rasterize([(s2_poly.buffer(PAN_NEAR_M), 1)], out_shape=pan.shape,
                     transform=transform, fill=0, dtype="uint8").astype(bool)
    vals = pan[near]
    thr = threshold_otsu(vals) if vals.size > 100 else threshold_otsu(pan)
    water = (pan < thr) & near
    water = closing(water, disk(2))
    water = opening(water, disk(1))
    lab = label(water, connectivity=2)
    s2_r = rasterize([(s2_poly, 1)], out_shape=pan.shape, transform=transform,
                     fill=0, dtype="uint8").astype(bool)
    best_score, best_label = -1, 0
    for rp in regionprops(lab):
        m = np.zeros_like(water)
        m[rp.coords[:, 0], rp.coords[:, 1]] = True
        score = int((m & s2_r).sum())
        if score > best_score:
            best_score, best_label = score, rp.label
    water = lab == best_label
    poly = mask_to_poly(water, transform)
    return poly, float(thr), int(water.sum())


def margin_errors(line, poly_s2, poly_pan, pan_bounds, step=50.0, half_len=600.0):
    """Erro de margem por perfis perpendiculares à linha de centro do S2."""
    center = centerline_from_poly(line, poly_s2, step=20.0, half_len=half_len)
    if center is None or center.length < 100.0:
        return []
    rows = []
    L = center.length
    for d in np.arange(0.0, L + 1e-6, step):
        p = center.interpolate(min(d, L))
        a = center.interpolate(max(0.0, d - 5.0))
        b = center.interpolate(min(L, d + 5.0))
        tx, ty = b.x - a.x, b.y - a.y
        n = math.hypot(tx, ty)
        if n == 0:
            continue
        nx, ny = -ty / n, tx / n
        seg = LineString([(p.x - nx * half_len, p.y - ny * half_len),
                          (p.x + nx * half_len, p.y + ny * half_len)])
        if not seg.intersects(box(*pan_bounds)):
            continue

        def dists(geom):
            vals = {"left": [], "right": []}
            inter = seg.intersection(geom.boundary)
            pts = []
            if inter.is_empty:
                pass
            elif inter.geom_type == "Point":
                pts = [inter]
            elif inter.geom_type == "MultiPoint":
                pts = list(inter.geoms)
            elif inter.geom_type == "GeometryCollection":
                pts = [g for g in inter.geoms if g.geom_type == "Point"]
            elif inter.geom_type in ("LineString", "MultiLineString"):
                for g in inter.geoms if inter.geom_type == "MultiLineString" else [inter]:
                    pts += [Point(g.coords[0]), Point(g.coords[-1])]
            for q in pts:
                v = (q.x - p.x) * nx + (q.y - p.y) * ny
                if v > 1.0:
                    vals["left"].append(v)
                elif v < -1.0:
                    vals["right"].append(-v)
            return vals

        s2 = dists(poly_s2)
        pan = dists(poly_pan)
        for side in ("left", "right"):
            if s2[side] and pan[side]:
                ds2, dpan = min(s2[side]), min(pan[side])
                rows.append({
                    "dist_m": float(d),
                    "side": side,
                    "d_s2_m": float(ds2),
                    "d_pan_m": float(dpan),
                    "err_m": float(abs(ds2 - dpan)),
                    "signed_m": float(dpan - ds2),
                    "px": float(p.x), "py": float(p.y),
                    "x0": float(p.x - nx * half_len), "y0": float(p.y - ny * half_len),
                    "x1": float(p.x + nx * half_len), "y1": float(p.y + ny * half_len),
                })
    return rows


def clean_json(obj):
    """Troca NaN/Inf por null para JSON válido."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {k: clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean_json(v) for v in obj]
    return obj


def summarize_errors(rows):
    if not rows:
        return None
    e = np.array([r["err_m"] for r in rows], dtype=float)
    s = np.array([r["signed_m"] for r in rows], dtype=float)
    return {
        "n": int(len(e)),
        "mean": float(e.mean()),
        "median": float(np.median(e)),
        "p90": float(np.percentile(e, 90)),
        "max": float(e.max()),
        "rmse": float(np.sqrt((e ** 2).mean())),
        "bias": float(np.median(s)),
        "mean_d_s2": float(np.mean([r["d_s2_m"] for r in rows])),
        "mean_d_pan": float(np.mean([r["d_pan_m"] for r in rows])),
    }


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", default=os.environ.get("POC_RAW", "/home/ghirsch/.cache/orbee-poc-bcrs25"))
    ap.add_argument("--pan-dir", default=None, help="diretório com pan_*.npy (default: raw-dir/work)")
    ap.add_argument("--skip-validation", action="store_true")
    args = ap.parse_args()
    raw = Path(args.raw_dir)
    pan_dir = Path(args.pan_dir) if args.pan_dir else raw / "work"

    reaches = gpd.read_file(HERE / "reaches_input.gpkg").to_crs(31982)
    reaches = reaches.sort_values("id").reset_index(drop=True)

    channel_rows, reach_rows, buffer_rows, left_rows, right_rows = [], [], [], [], []
    fig_panels = {}
    s2_used = {}

    for _, r in reaches.iterrows():
        rid, nome, tipo = r["id"], r["nome"], r["tipo"]
        line = r.geometry
        is_main = tipo == "principal"
        margin = 700.0 if is_main else 400.0
        minx, miny, maxx, maxy = line.bounds
        bbox4326 = gpd.GeoSeries([box(minx - margin, miny - margin, maxx + margin, maxy + margin)],
                                 crs=31982).to_crs(4326).total_bounds
        arr, items = fetch_s2(tuple(bbox4326), S2_DATE)
        transform = grid_transform(arr)
        pixel_m = abs(float(transform.a))
        corridor = rasterize([(line.buffer(100.0 if is_main else 60.0), 1)],
                             out_shape=arr.shape[1:], transform=transform, fill=0,
                             dtype="uint8", all_touched=True).astype(bool)
        mask = water_mask(arr, corridor, min_px=max(3, int(MIN_WATER_HA * 10000 / (pixel_m ** 2))))
        poly = mask_to_poly(mask, transform)
        if poly is not None and not poly.is_empty:
            poly = poly.intersection(line.buffer(350.0 if is_main else 150.0))
        if poly is None or poly.is_empty:
            poly = None

        # --- classes e buffers (decisão do dono: só 100 m nos grandes;
        #     pequenos sem classe APP, buffer 25 m apenas exploratório)
        if poly is None:
            ws = None
            coverage = 0.0
            area_over_len = 0.0
            status_geom = "sem_agua"
            class_m = None
            class_rule = "sem_classe_10m"
            buffer_m = EXPLORATORY_BUFFER_M
            buffer_tipo = "sem_agua"
            buf = left = right = None
            split_status = "sem_agua"
        else:
            mask2 = rasterize([(poly, 1)], out_shape=arr.shape[1:], transform=transform,
                              fill=0, dtype="uint8").astype(bool)
            ws = width_stats(mask2, transform, line, pixel_m)
            coverage = reach_coverage(line, poly)
            area_over_len = float(poly.area / line.length)
            stability = []
            if coverage < 0.5:
                stability.append("parcial")
            if ws is not None and ws["n"] < 30:
                stability.append("baixo_suporte")
            if ws is not None and ws["p90"] > 3.0 * ws["median"]:
                stability.append("cauda_longa")
            status_geom = "+".join(stability) if stability else "estavel"
            if is_main:
                legal = app_class(ws["median"]) if ws else None
                if legal == 100:
                    class_m = 100
                    class_rule = "100m_escopo_conservador"
                else:
                    class_m = legal
                    class_rule = f"fora_do_escopo_100m_classe_{legal}"
                    status_geom += "+fora_do_escopo_100m"
                buffer_m = 100.0
                buffer_tipo = "classe_100m_legal"
            else:
                class_m = None
                class_rule = "sem_classe_10m"
                buffer_m = EXPLORATORY_BUFFER_M
                buffer_tipo = "exploratorio_25m_nao_legal"
            if ws is None:
                status_geom += "+sem_perfis"
                buf = left = right = None
                split_status = "sem_perfis"
            else:
                buf, left, right, split_status = split_buffer(poly, buffer_m, line)

        s2_ids = [i.id for i in items]
        s2_used[rid] = s2_ids
        channel_rows.append({
            "id": rid, "nome": nome, "tipo": tipo, "label": r["label"],
            "classe_app_m": class_m, "geometry": poly,
            "area_ha": round(poly.area / 10000.0, 2) if poly is not None else 0.0,
            "coverage": round(coverage, 3), "status_geom": status_geom,
        })
        reach_rows.append({
            "id": rid, "nome": nome, "tipo": tipo, "label": r["label"],
            "length_km": round(line.length / 1000.0, 2),
            "largura_mediana_m": round(ws["median"], 1) if ws else None,
            "largura_media_m": round(ws["mean"], 1) if ws else None,
            "largura_p10_m": round(ws["p10"], 1) if ws else None,
            "largura_p90_m": round(ws["p90"], 1) if ws else None,
            "largura_min_m": round(ws["min"], 1) if ws else None,
            "largura_max_m": round(ws["max"], 1) if ws else None,
            "n_perfis": ws["n"] if ws else 0,
            "area_ha": round(poly.area / 10000.0, 2) if poly is not None else 0.0,
            "area_sobre_comprimento_m": round(area_over_len, 1),
            "cobertura_poligono": round(coverage, 3),
            "classe_app_m": class_m,
            "classe_regra": class_rule,
            "buffer_m": buffer_m,
            "buffer_tipo": buffer_tipo,
            "status_geom": status_geom,
            "split_status": split_status,
            "data_s2": "2026-08-01",
            "s2_scenes": ";".join(s2_ids),
            "data_cbers": CBERS_DATE,
            "cbers_scene": CBERS_SCENE,
            "geometry": line,
        })
        buffer_rows.append({
            "id": rid, "nome": nome, "tipo": tipo,
            "classe_app_m": class_m, "buffer_m": buffer_m, "buffer_tipo": buffer_tipo,
            "side": "both", "split_status": split_status,
            "area_ha": round(buf.area / 10000.0, 2) if buf is not None else 0.0,
            "geometry": buf,
        })
        for side, g in (("left", left), ("right", right)):
            rows = left_rows if side == "left" else right_rows
            rows.append({
                "id": rid, "nome": nome, "classe_app_m": class_m,
                "buffer_m": buffer_m, "buffer_tipo": buffer_tipo,
                "side": side, "area_ha": round(g.area / 10000.0, 2) if g is not None else 0.0,
                "geometry": g,
            })

        # RGB para figura (downsample)
        b2 = arr.sel(band="B02").astype(float).values
        b3 = arr.sel(band="B03").astype(float).values
        b4 = arr.sel(band="B04").astype(float).values
        rgb = np.dstack([b4, b3, b2])
        step = max(1, int(math.ceil(max(rgb.shape[0], rgb.shape[1]) / 360)))
        rgb = rgb[::step, ::step]
        for k in range(3):
            lo, hi = np.percentile(rgb[..., k], [2, 98])
            if hi > lo:
                rgb[..., k] = np.clip((rgb[..., k] - lo) / (hi - lo), 0, 1)
            else:
                rgb[..., k] = np.clip(rgb[..., k] / 3000.0, 0, 1)
        xs = arr.x.values
        ys = arr.y.values
        fig_panels[rid] = {
            "rgb": rgb,
            "extent": (float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())),
            "line": line, "poly": poly, "buf": buf,
            "left": left, "right": right, "kind": tipo,
            "class_m": class_m, "width": ws["median"] if ws else None,
            "status": status_geom, "buffer_m": buffer_m,
        }
        w_txt = f"{ws['median']:6.1f}" if ws else "  n/a "
        c_txt = f"{class_m:3d}" if class_m is not None else "  —"
        print(f"{rid} {nome[:22]:22s} w={w_txt} m class={c_txt} "
              f"buf={buffer_m:.0f} cov={coverage:.2f} n={ws['n'] if ws else 0:4d} "
              f"{status_geom} split={split_status}", flush=True)

    # ------------------------------------------------------------ validation (worker, PAN local)
    val_points, val_profiles = [], []
    if not args.skip_validation:
        for rid, cfg in PAN_WINDOWS.items():
            p = pan_dir / cfg["path"]
            if not p.exists():
                print(f"validação {rid}: {p} ausente; pulando", flush=True)
                continue
            pan = np.load(p).astype(float)
            size = cfg["size"]
            transform = from_origin(cfg["cx"] - size, cfg["cy"] + size, PAN_RES, PAN_RES)
            row = next(x for x in reach_rows if x["id"] == rid)
            poly = next(x for x in channel_rows if x["id"] == rid)["geometry"]
            line = row["geometry"]
            poly_pan, thr, n_pan = otsu_pan_water(pan, poly, transform)
            if poly_pan is None or poly_pan.is_empty:
                print(f"validação {rid}: máscara PAN vazia", flush=True)
                continue
            vp = Point(cfg["val_point"])
            pan_bounds = (cfg["cx"] - size, cfg["cy"] - size, cfg["cx"] + size, cfg["cy"] + size)
            rows = margin_errors(line, poly, poly_pan, pan_bounds, step=50.0, half_len=600.0)
            keep = [x for x in rows if math.hypot(x["px"] - vp.x, x["py"] - vp.y) <= 150.0]
            summ = summarize_errors(keep)
            if summ is None:
                print(f"validação {rid}: sem perfis", flush=True)
                continue
            rows = keep
            for x in rows:
                x["id"] = rid
            val_profiles.extend(rows)
            val_points.append({
                "id": rid, "nome": row["nome"], "tipo": row["tipo"],
                "fonte": "PoC (worker)",
                "largura_mediana_m": row["largura_mediana_m"],
                "classe_app_m": row["classe_app_m"],
                "erro_mediana_m": round(summ["median"], 1),
                "erro_media_m": round(summ["mean"], 1),
                "erro_p90_m": round(summ["p90"], 1),
                "erro_max_m": round(summ["max"], 1),
                "erro_rmse_m": round(summ["rmse"], 1),
                "bias_m": round(summ["bias"], 1),
                "n_perfis": summ["n"],
                "aceite_15m": bool(summ["max"] < 15.0),
                "aceite_mediana_15m": bool(summ["median"] < 15.0),
                "pan_threshold": round(thr, 1),
                "pan_water_ha": round(n_pan * PAN_RES ** 2 / 10000.0, 2),
                "data_s2": "2026-08-01",
                "data_cbers": CBERS_DATE,
                "cbers_scene": CBERS_SCENE,
                "geometry": Point(cfg["val_point"]),
            })
            print(f"validação {rid}: n={summ['n']} med={summ['median']:.1f} "
                  f"max={summ['max']:.1f} aceite={summ['max'] < 15}", flush=True)

    # ------------------------------------------------------------ outputs
    out_gpkg = HERE / "poc_geometria_bcrs25.gpkg"
    if out_gpkg.exists():
        out_gpkg.unlink()
    gpd.GeoDataFrame(reach_rows, crs=31982).to_file(out_gpkg, driver="GPKG", layer="reaches")
    gpd.GeoDataFrame(channel_rows, crs=31982).to_file(out_gpkg, driver="GPKG", layer="channel")
    gpd.GeoDataFrame(buffer_rows, crs=31982).to_file(out_gpkg, driver="GPKG", layer="buffer")
    gpd.GeoDataFrame(left_rows, crs=31982).to_file(out_gpkg, driver="GPKG", layer="buffer_left")
    gpd.GeoDataFrame(right_rows, crs=31982).to_file(out_gpkg, driver="GPKG", layer="buffer_right")
    if val_points:
        gpd.GeoDataFrame(val_points, crs=31982).to_file(out_gpkg, driver="GPKG", layer="validation_points")
    if val_profiles:
        geoms = [LineString([(r["x0"], r["y0"]), (r["x1"], r["y1"])]) for r in val_profiles]
        prof = gpd.GeoDataFrame(val_profiles, geometry=geoms, crs=31982)
        prof.drop(columns=["x0", "y0", "x1", "y1"]).to_file(out_gpkg, driver="GPKG", layer="validation_profiles")

    # CSV principal (10 trechos) + validação do dono por trecho
    df = pd.DataFrame(reach_rows).drop(columns=["geometry"])
    owner = {v["id"]: v for v in VALIDATION_OWNER}
    df["validacao_2m_dono_mediana_m"] = df["id"].map(lambda i: owner.get(i, {}).get("mediana_m"))
    df["validacao_2m_dono_p90_m"] = df["id"].map(lambda i: owner.get(i, {}).get("p90_m"))
    df["validacao_2m_dono_resultado"] = df["id"].map(lambda i: owner.get(i, {}).get("resultado"))
    if val_points:
        vp = pd.DataFrame(val_points).drop(columns=["geometry"])
        df = df.merge(vp[["id", "erro_mediana_m", "erro_media_m", "erro_p90_m", "erro_max_m", "aceite_15m"]],
                      on="id", how="left")
    df.to_csv(HERE / "poc_geometria_bcrs25.csv", index=False, encoding="utf-8")
    pd.DataFrame(VALIDATION_OWNER).to_csv(
        HERE / "poc_geometria_bcrs25_validacao_dono.csv", index=False, encoding="utf-8")

    # JSON
    summary = {
        "method": {
            "s2_date": S2_DATE, "s2_collection": S2_COLLECTION,
            "s2_thresholds": {"mndwi": THR_MNDWI, "ndwi": THR_NDWI,
                              "scl_valid": list(S2_SCL_VALID)},
            "min_water_ha": MIN_WATER_HA,
            "width": "2 x distância medial no polígono, pixels de 10 m; mediana",
            "class_table": [[None if math.isinf(u) else u, s] for u, s in APP_TABLE],
            "class_scope": (
                "Só a classe de 100 m (canais 50-200 m) é usada nos 5 grandes. "
                "Os 5 pequenos ficam sem classe APP; o buffer de 25 m é "
                "exploratório e não é faixa legal (nem 30 m nem 50 m)."
            ),
            "buffer": "grandes: polígono .buffer(100 m); pequenos: .buffer(25 m) exploratório",
            "validation": "CBERS-4A/WPM PAN 2 m, Otsu, erro por perfil perpendicular (worker) + teste 2 m do dono",
            "pan_near_m": PAN_NEAR_M,
        },
        "source": SOURCE,
        "s2_scenes_used": s2_used,
        "reaches": df.to_dict(orient="records"),
        "validation": pd.DataFrame(val_points).drop(columns=["geometry"]).to_dict(orient="records") if val_points else [],
        "validation_owner": VALIDATION_OWNER,
        "fallback": {
            "decision": (
                "Grandes (5): apenas classe 100 m pela largura medida (72-189 m); "
                "robusta a erro de margem de ~20 m. Pequenos (5): sem classe APP "
                "(30/50 m não são mensuráveis em 10 m); buffer de 25 m apenas "
                "exploratório, não legal. R10 (Estrela) não teve água detectada."
            ),
            "small_class": "sem classe APP; buffer 25 m exploratório, não legal",
            "threshold_30m": "não usado em nenhum trecho",
            "threshold_50m": "não usado como classe legal; 25 m é só exploratório",
        },
        "limitations": [
            "S2 10 m não resolve de forma contínua os 5 arroios pequenos: 4 têm "
            "máscara fragmentada e 1 (Estrela) não teve água detectada; por isso "
            "os pequenos não recebem classe APP.",
            "A linha BCRS25 às vezes segue a margem, não o eixo; o buffer sai do "
            "polígono, não da linha.",
            "A validação PAN do worker é de 2026-07-19 e o S2 de 2026-08-01 "
            "(13 dias): a posição da margem inclui variação de nível.",
            "O teste 2 m do dono é independente e cobre Taquari, Antas e "
            "Castelhano; Castelhano falhou (mediana 107 m, p90 123 m).",
            "A BCRS25 v1.0 tem PEC classe C (erro médio 20 m) e foi extraída de RapidEye 5 m.",
        ],
    }
    (HERE / "poc_geometria_bcrs25.json").write_text(
        json.dumps(clean_json(summary), ensure_ascii=False, indent=2,
                   default=str, allow_nan=False), encoding="utf-8")

    # ------------------------------------------------------------ figure
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    ids = [x["id"] for x in reach_rows]
    fig, axes = plt.subplots(2, 5, figsize=(21, 8.2), constrained_layout=True)
    owner_pts = {v["id"]: v for v in VALIDATION_OWNER}
    for ax, rid in zip(axes.ravel(), ids):
        p = fig_panels[rid]
        ax.imshow(p["rgb"], extent=p["extent"], origin="upper")
        buf_color = "#2ca02c" if p["kind"] == "principal" else "#ff7f0e"
        if p["buf"] is not None:
            for gg in (p["buf"].geoms if p["buf"].geom_type.startswith("Multi") else [p["buf"]]):
                if gg.geom_type == "Polygon":
                    x, y = gg.exterior.xy
                    ax.fill(x, y, color=buf_color, alpha=0.15, linewidth=0)
                    ax.plot(x, y, color=buf_color, lw=0.6, ls="--" if p["kind"] != "principal" else "-")
        if p["poly"] is not None:
            for gg in (p["poly"].geoms if p["poly"].geom_type.startswith("Multi") else [p["poly"]]):
                if gg.geom_type == "Polygon":
                    x, y = gg.exterior.xy
                    ax.fill(x, y, color="#1f77b4", alpha=0.45, linewidth=0)
                    ax.plot(x, y, color="#1f77b4", lw=0.6)
        ax.plot(*p["line"].xy, color="yellow", lw=0.9)
        if rid in owner_pts:
            pt = p["line"].interpolate(0.5, normalized=True)
            ax.plot(pt.x, pt.y, marker="*", color="red", ms=12, mec="white", mew=0.5)
        ax.set_xlim(p["extent"][0], p["extent"][1])
        ax.set_ylim(p["extent"][2], p["extent"][3])
        ax.set_aspect("equal")
        ax.set_xticks([]); ax.set_yticks([])
        if p["width"] is None:
            title = f"{rid} sem água detectada\nsem classe APP"
        elif p["kind"] == "principal":
            title = f"{rid} {p['width']:.0f} m → 100 m\n{p['status']}"
        else:
            title = f"{rid} {p['width']:.0f} m → sem classe APP\nbuffer 25 m exploratório · {p['status']}"
        ax.set_title(title, fontsize=8)
    handles = [
        Patch(facecolor="#1f77b4", alpha=0.45, label="polígono do canal (S2)"),
        Patch(facecolor="#2ca02c", alpha=0.15, label="buffer 100 m (classe legal)"),
        Patch(facecolor="#ff7f0e", alpha=0.15, label="buffer 25 m exploratório (sem classe)"),
        plt.Line2D([], [], color="yellow", lw=1, label="linha BCRS25"),
        plt.Line2D([], [], marker="*", color="red", lw=0, ms=10, label="validação 2 m (dono)"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=5, frameon=False, fontsize=9)
    fig.suptitle(
        "PoC geometria do canal e APP — BCRS25 / Sentinel-2 2026-08-01 / CBERS-4A PAN 2026-07-19",
        fontsize=12)
    fig.savefig(HERE / "figura_poc_geometria_bcrs25.png", dpi=160, bbox_inches="tight")
    plt.close(fig)
    print("figura salva", flush=True)
    print("OK", flush=True)


if __name__ == "__main__":
    main()
