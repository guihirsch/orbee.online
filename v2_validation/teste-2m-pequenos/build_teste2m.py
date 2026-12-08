#!/usr/bin/env python3
"""Teste 2 m do CBERS-4A nos cursos pequenos (10 trechos) — execução.

Protocolo congelado (antes das máscaras; ver lista_congelada.json e o
relatório docs/v6/teste-2m-pequenos.md):

- Entrada: ``reaches_teste2m_input.gpkg`` (lista congelada) + janelas PAN
  locais ``<reach_id>.npy/.json`` em ``--pan-dir`` (baixadas da cena
  CBERS_4A_WPM_20260719_207_150_L4, CC BY 4.0 INPE/BDC; raster grande
  não versionado — ``--pan-url`` baixa a janela que faltar).
- Máscara (mesmo procedimento nos 10, reaproveitando ``build_poc.py``):
  Otsu sobre os pixels PAN dentro do corredor de 150 m da linha
  (``linha.buffer(150)``); água = DN < Otsu; fechamento disco-2 e
  abertura disco-1 (como em ``otsu_pan_water``); mantidos os
  componentes que intersectam o corredor de seleção de 60 m dos
  pequenos no PoC; buracos preenchidos; recorte a 150 m. Sem ajuste
  manual de limiar por trecho.
- Cobertura: estações a cada 10 m ao longo da linha; estação coberta
  se o ponto cai no polígono da máscara expandido em 20 m (erro
  admissível PEC-C da linha BCRS25); a fração sem tolerância também é
  registrada. Estações sob nuvem/sombra densa (CMASK da cena MUX da
  mesma data, ver ``--cmask``) saem do denominador e são contadas à
  parte.
- Largura: perfis perpendiculares a cada 25 m (±150 m); largura =
  comprimento do segmento de água mais próximo da estação (inválido
  se o segmento mais próximo estiver a > 40 m). Mediana/p10/p90.
- Erro de margem: transectos a 25%, 50% e 75% do comprimento,
  ``manual_margins.csv`` lido no PAN **sem a máscara por cima**
  (``--render-margin-crops`` gera os recortes cegos); erro absoluto
  entre a margem lida e a borda da máscara ao longo do mesmo perfil,
  por lado. Mediana e p90.
- Critério pré-registrado: trecho passa se cobertura >= 80%, erro
  mediano de margem < 10 m e p90 < 15 m; o teste passa se >= 8/10.

Saídas (nesta pasta): ``teste_2m_pequenos.csv``,
``teste_2m_pequenos_transectos.csv``, ``teste_2m_pequenos.gpkg``,
``teste_2m_pequenos.json``, ``figura_teste_2m_pequenos.png``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
import warnings
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio.features
from rasterio.features import rasterize
from rasterio.transform import Affine
from scipy.ndimage import binary_fill_holes
from shapely.geometry import LineString, Point, shape
from shapely.ops import unary_union
from skimage.filters import threshold_otsu
from skimage.measure import label
from skimage.morphology import closing, disk, opening

warnings.filterwarnings("ignore", category=FutureWarning)

HERE = Path(__file__).resolve().parent

PAN_SCENE = "CBERS_4A_WPM_20260719_207_150_L4"
PAN_DATE = "2026-07-19"
PAN_URL = (
    "https://data.inpe.br/bdc/data/CB4A-WPM-L4-DN/2026_07/"
    "CBERS_4A_WPM_RAW_2026_07_19.13_02_04_ETC2/207_150_0/4_BC_UTM_WGS84/"
    "CBERS_4A_WPM_20260719_207_150_L4_BAND0.tif"
)
MUX_CMASK_SCENE = "CBERS_4A_MUX_20260719_207_150_L4"
# Valores CMASK tratados como nuvem: apenas 255 nesta cena. Conferido
# empiricamente contra a banda MUX B6 da mesma cena (grids idênticos):
# CMASK 0 = fora da cena (B6 nodata), 127 = limpo (B6 mediana 898,
# SR~0,09), 255 = nuvem (B6 mediana 3164, SR~0,32; 53% dos pixels
# > 3000). Não há classe de sombra separada nos valores da cena.
# O conjunto efetivamente usado é gravado no JSON de saída.
CMASK_EXCLUDED_VALUES = {255}
CMASK_NODATA_VALUE = 0

CORRIDOR_M = 150.0
SELECT_CORRIDOR_M = 60.0
COVER_TOLERANCE_M = 20.0
COVER_STEP_M = 10.0
PROFILE_STEP_M = 25.0
PROFILE_HALF_M = 150.0
PROFILE_MAX_DIST_M = 40.0
PAN_PAD_M = 500.0

APP_TABLE = ((10.0, 30), (50.0, 50), (200.0, 100), (600.0, 200), (math.inf, 500))


def app_class(width_m):
    if width_m is None or not np.isfinite(width_m) or width_m <= 0:
        return None
    for upper, strip in APP_TABLE:
        if width_m < upper:
            return strip
    return 500


def clean_json(obj):
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {k: clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean_json(v) for v in obj]
    return obj


# --------------------------------------------------------------- PAN local
def fetch_pan_window(line_32722, pan_dir: Path, reach_id: str, pan_url: str | None):
    npy = pan_dir / f"{reach_id}.npy"
    meta_path = pan_dir / f"{reach_id}.json"
    if npy.exists() and meta_path.exists():
        arr = np.load(npy)
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return arr.astype(float), Affine(*meta["transform"])
    if not pan_url:
        raise FileNotFoundError(
            f"janela PAN ausente para {reach_id} em {pan_dir} "
            "(passe --pan-url para baixar da cena)")
    import rasterio
    from rasterio.windows import Window, from_bounds

    pan_dir.mkdir(parents=True, exist_ok=True)
    minx, miny, maxx, maxy = line_32722.bounds
    last_exc = None
    for attempt in range(3):
        try:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                              GDAL_HTTP_MULTIPLEX="NO", GDAL_HTTP_VERSION="1.1",
                              VSI_CACHE="TRUE", GDAL_HTTP_MAX_RETRY="3"):
                with rasterio.open(pan_url) as ds:
                    win = from_bounds(minx - PAN_PAD_M, miny - PAN_PAD_M,
                                      maxx + PAN_PAD_M, maxy + PAN_PAD_M,
                                      ds.transform)
                    win = Window(int(win.col_off), int(win.row_off),
                                 int(round(win.width)), int(round(win.height)))
                    arr = ds.read(1, window=win)
                    tr = ds.window_transform(win)
            break
        except Exception as exc:  # 429 do servidor: espera e tenta de novo
            last_exc = exc
            time.sleep(60 * (attempt + 1))
    else:
        raise RuntimeError(f"falha ao baixar janela PAN de {reach_id}: {last_exc}")
    np.save(npy, arr)
    meta = {"id": reach_id, "transform": [tr.a, tr.b, tr.c, tr.d, tr.e, tr.f],
            "shape": list(arr.shape), "crs": "EPSG:32722",
            "scene": PAN_SCENE, "date": PAN_DATE, "url": pan_url}
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    return arr.astype(float), tr


# --------------------------------------------------------------- máscara
def pan_water_mask(pan, transform, line):
    corridor = rasterize([(line.buffer(CORRIDOR_M), 1)], out_shape=pan.shape,
                          transform=transform, fill=0, dtype="uint8").astype(bool)
    # DN=0 é nodata declarado no COG PAN: fora da imagem não é água.
    valid = corridor & (pan > 0)
    if valid.sum() < 100:
        return None, float("nan"), 0
    thr = float(threshold_otsu(pan[valid]))
    water = (pan < thr) & valid
    water = closing(water, disk(2))
    water = opening(water, disk(1))
    select = rasterize([(line.buffer(SELECT_CORRIDOR_M), 1)],
                       out_shape=pan.shape, transform=transform, fill=0,
                       dtype="uint8").astype(bool)
    lab = label(water, connectivity=2)
    keep = np.zeros_like(water)
    hits = np.unique(lab[select & water])
    for lb in hits:
        if lb:
            keep[lab == lb] = True
    keep = binary_fill_holes(keep)
    shapes = list(rasterio.features.shapes(keep.astype("uint8"), mask=keep,
                                           transform=transform))
    polys = [shape(s) for s, v in shapes if v == 1]
    poly = unary_union(polys) if polys else None
    if poly is not None and not poly.is_empty:
        poly = poly.intersection(line.buffer(CORRIDOR_M))
        if poly.is_empty:
            poly = None
    return poly, thr, int(keep.sum())


def mask_to_poly_safe(poly):
    return poly if (poly is not None and not poly.is_empty) else None


# --------------------------------------------------------------- perfis
def station_frame(line: LineString, dist_m: float):
    """Ponto, tangente e normal (left) em dist ao longo da linha."""
    d = min(max(dist_m, 0.0), line.length)
    p = line.interpolate(d)
    a = line.interpolate(max(0.0, d - 5.0))
    b = line.interpolate(min(line.length, d + 5.0))
    tx, ty = b.x - a.x, b.y - a.y
    n = math.hypot(tx, ty)
    nx, ny = (-ty / n, tx / n) if n else (0.0, 0.0)
    return p, (nx, ny)


def profile_water_segments(p, normal, poly, half_m=PROFILE_HALF_M):
    """Segmentos de água ao longo do perfil normal, como (início, fim)
    em metros ao longo da normal (negativo = right)."""
    if poly is None or poly.is_empty:
        return []
    nx, ny = normal
    seg = LineString([(p.x - nx * half_m, p.y - ny * half_m),
                      (p.x + nx * half_m, p.y + ny * half_m)])
    inter = seg.intersection(poly)
    parts = []
    if inter.is_empty:
        return parts
    geoms = list(inter.geoms) if inter.geom_type == "MultiLineString" else [inter]
    for g in geoms:
        if g.geom_type != "LineString" or g.length <= 0:
            continue
        (x0, y0), (x1, y1) = g.coords[0], g.coords[-1]
        v0 = (x0 - p.x) * nx + (y0 - p.y) * ny
        v1 = (x1 - p.x) * nx + (y1 - p.y) * ny
        parts.append((float(min(v0, v1)), float(max(v0, v1))))
    return sorted(parts)


def nearest_segment_width(segments):
    """Largura do segmento de água mais próximo da estação (0)."""
    if not segments:
        return None, None
    best = min(segments, key=lambda s: 0.0 if s[0] <= 0 <= s[1] else min(abs(s[0]), abs(s[1])))
    dist = 0.0 if best[0] <= 0 <= best[1] else min(abs(best[0]), abs(best[1]))
    return float(best[1] - best[0]), float(dist)


def mask_margin_distance(segments, side):
    """Distância da estação à borda da máscara no lado dado, ou None."""
    if side == "left":
        cand = [s[1] for s in segments if s[1] > 0 and s[0] <= 0] or \
               [s[0] for s in segments if s[0] > 0]
        return float(min(cand)) if cand else None
    cand = [s[0] for s in segments if s[0] < 0 and s[1] >= 0] or \
           [s[1] for s in segments if s[1] < 0]
    return float(-max(cand)) if cand else None


# --------------------------------------------------------------- CMASK
class CloudMask:
    def __init__(self, path: Path | None):
        self.enabled = path is not None and Path(path).exists()
        self.arr = None
        self.transform = None
        self.values_seen: Counter = Counter()
        if self.enabled:
            import rasterio
            with rasterio.open(path) as ds:
                self.arr = ds.read(1)
                self.transform = ds.transform
                self.crs = str(ds.crs)
            vals, counts = np.unique(self.arr, return_counts=True)
            self.values_seen = Counter({int(v): int(c) for v, c in zip(vals, counts)})

    def fraction_excluded(self, p: Point, normal, half_m=75.0, step_m=16.0):
        """Fração de nuvem (255) ao longo do perfil; amostras fora da
        cena CMASK (0) saem do denominador (status desconhecido, não
        excluído por nuvem — a conferência visual do PAN cobre o caso)."""
        if not self.enabled:
            return 0.0
        nx, ny = normal
        vals = []
        for d in np.arange(-half_m, half_m + 1e-6, step_m):
            x, y = p.x + nx * d, p.y + ny * d
            col = int((x - self.transform.c) / self.transform.a)
            row = int((y - self.transform.f) / self.transform.e)
            if 0 <= row < self.arr.shape[0] and 0 <= col < self.arr.shape[1]:
                v = int(self.arr[row, col])
                if v != CMASK_NODATA_VALUE:
                    vals.append(v)
        if not vals:
            return 0.0
        bad = sum(1 for v in vals if v in CMASK_EXCLUDED_VALUES)
        return bad / len(vals)

    def is_excluded(self, p, normal):
        return self.enabled and self.fraction_excluded(p, normal) >= 0.5


# --------------------------------------------------------------- recortes cegos
def render_margin_crops(pan_dir: Path, reaches, out_dir: Path, pan_url):
    out_dir.mkdir(parents=True, exist_ok=True)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    for _, r in reaches.iterrows():
        line = r.geometry.to_crs(32722) if hasattr(r.geometry, "to_crs") else r.geometry
        pan, tr = fetch_pan_window(line, pan_dir, r["reach_id"], pan_url)
        lo, hi = np.percentile(pan, [1, 99])
        extent = [tr.c, tr.c + tr.a * pan.shape[1], tr.f + tr.e * pan.shape[0], tr.f]
        for frac in (0.25, 0.50, 0.75):
            d = frac * line.length
            p, (nx, ny) = station_frame(line, d)
            fig, ax = plt.subplots(figsize=(8, 8))
            ax.imshow(np.clip((pan - lo) / max(hi - lo, 1e-9), 0, 1),
                      cmap="gray", extent=extent, origin="upper")
            seg = LineString([(p.x - nx * 100, p.y - ny * 100),
                              (p.x + nx * 100, p.y + ny * 100)])
            ax.plot(*seg.xy, color="cyan", lw=1.4)
            ax.plot(*line.xy, color="yellow", lw=1.2)
            ax.plot(p.x, p.y, "ro", ms=7)
            for dist in (-100, -80, -60, -40, -20, 20, 40, 60, 80, 100):
                qx, qy = p.x + nx * dist, p.y + ny * dist
                ax.plot(qx, qy, ".", color="cyan", ms=7)
                ax.annotate(f"{dist:+d}", (qx, qy), fontsize=10,
                            color="cyan", fontweight="bold",
                            xytext=(3, 3), textcoords="offset points")
            ax.set_xlim(p.x - 110, p.x + 110)
            ax.set_ylim(p.y - 110, p.y + 110)
            ax.set_aspect("equal")
            ax.set_title(f"{r['reach_id']} frac={frac:.2f} (sem máscara) "
                         f"vermelho=linha, ciano=transecto (m ao longo da normal;\n"
                         f"negativo = lado right ao longo da linha, positivo = left)",
                         fontsize=10)
            fig.tight_layout()
            fig.savefig(out_dir / f"{r['reach_id']}_{int(frac * 100):02d}.png", dpi=140)
            plt.close(fig)
            print(f"crop {r['reach_id']} {frac:.2f}", flush=True)


# --------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reaches", type=Path, default=HERE / "reaches_teste2m_input.gpkg")
    ap.add_argument("--frozen", type=Path, default=HERE / "lista_congelada.csv")
    ap.add_argument("--pan-dir", type=Path,
                    default=Path("/tmp/opencode/teste2m/pan_windows"))
    ap.add_argument("--pan-url", default=PAN_URL, help="baixar janela que faltar")
    ap.add_argument("--cmask", type=Path,
                    default=Path("/tmp/opencode/teste2m/CBERS_4A_MUX_20260719_207_150_L4_CMASK.tif"))
    ap.add_argument("--manual-margins", type=Path, default=HERE / "manual_margins.csv")
    ap.add_argument("--render-margin-crops", action="store_true",
                    help="só gera os recortes cegos dos transectos de margem")
    ap.add_argument("--crops-dir", type=Path,
                    default=Path("/tmp/opencode/teste2m/margin_crops"))
    args = ap.parse_args()

    reaches = gpd.read_file(args.reaches).to_crs(31982).sort_values("reach_id")
    reaches32722 = reaches.to_crs(32722)

    if args.render_margin_crops:
        render_margin_crops(args.pan_dir, reaches32722, args.crops_dir, args.pan_url)
        return

    frozen = pd.read_csv(args.frozen).set_index("reach_id")
    manual = None
    if args.manual_margins.exists():
        manual = pd.read_csv(args.manual_margins).set_index(
            ["reach_id", "fracao", "lado"])
    cloud = CloudMask(args.cmask if args.cmask.exists() else None)

    reach_rows, transect_rows = [], []
    channel_rows, margin_point_rows, margin_profile_rows = [], [], []
    fig_panels = {}

    for (_, r), (_, r22) in zip(reaches.iterrows(), reaches32722.iterrows()):
        rid = r["reach_id"]
        line = r22.geometry
        pan, tr = fetch_pan_window(line, args.pan_dir, rid, args.pan_url)
        poly, thr, npix = pan_water_mask(pan, tr, line)
        poly_tol = poly.buffer(COVER_TOLERANCE_M) if poly is not None else None

        # --- cobertura (amostras a cada 10 m; exclusão nuvem/sombra)
        n_cov = n_cov_ok = n_cov_raw = n_excl = 0
        for d in np.arange(0.0, line.length + 1e-6, COVER_STEP_M):
            p, normal = station_frame(line, float(d))
            if cloud.is_excluded(p, normal):
                n_excl += 1
                continue
            n_cov += 1
            if poly is not None and poly_tol.contains(p):
                n_cov_ok += 1
            if poly is not None and poly.contains(p):
                n_cov_raw += 1
        cobertura = 100.0 * n_cov_ok / n_cov if n_cov else 0.0
        cobertura_raw = 100.0 * n_cov_raw / n_cov if n_cov else 0.0

        # --- largura por perfis perpendiculares a cada 25 m
        widths = []
        for d in np.arange(0.0, line.length + 1e-6, PROFILE_STEP_M):
            p, normal = station_frame(line, float(d))
            excluded = cloud.is_excluded(p, normal)
            segments = profile_water_segments(p, normal, poly)
            width, dist_near = nearest_segment_width(segments)
            valid = (not excluded and width is not None
                     and dist_near <= PROFILE_MAX_DIST_M)
            if valid:
                widths.append(width)
            transect_rows.append({
                "reach_id": rid, "tipo": "largura",
                "dist_m": round(float(d), 1),
                "fracao": round(float(d) / line.length, 4) if line.length else None,
                "lado": "", "largura_m": round(width, 2) if (valid and width) else None,
                "d_manual_m": None, "d_mascara_m": None, "erro_abs_m": None,
                "excluido_nuvem_sombra": bool(excluded),
                "valido": bool(valid),
                "x_epsg32722": round(float(p.x), 1), "y_epsg32722": round(float(p.y), 1),
                "motivo": ("nuvem/sombra (CMASK)" if excluded else
                           ("" if valid else "sem água a <=40 m da linha")),
            })
        widths = np.array(widths, dtype=float)

        # --- erro de margem (leitura manual cega vs borda da máscara)
        margin_errors = []
        manual_points = []
        for frac in (0.25, 0.50, 0.75):
            d = frac * line.length
            p, normal = station_frame(line, d)
            segments = profile_water_segments(p, normal, poly)
            nx, ny = normal
            excl = cloud.is_excluded(p, normal)
            for side in ("left", "right"):
                key = (rid, round(frac, 2), side)
                dman = None
                if manual is not None and key in manual.index:
                    val = manual.loc[key, "d_manual_m"]
                    if isinstance(val, pd.Series):
                        val = val.iloc[0]
                    dman = float(val) if pd.notna(val) else None
                dmask = mask_margin_distance(segments, side)
                err = (abs(dman - dmask)
                       if (dman is not None and dmask is not None) else None)
                if err is not None and not excl:
                    margin_errors.append(err)
                seg = LineString([(p.x - nx * 120, p.y - ny * 120),
                                  (p.x + nx * 120, p.y + ny * 120)])
                if dman is not None:
                    sgn = 1.0 if side == "left" else -1.0
                    mp = Point(p.x + sgn * nx * dman, p.y + sgn * ny * dman)
                    manual_points.append(mp)
                else:
                    mp = None
                transect_rows.append({
                    "reach_id": rid, "tipo": "margem", "dist_m": round(float(d), 1),
                    "fracao": round(frac, 2), "lado": side,
                    "largura_m": None,
                    "d_manual_m": round(dman, 2) if dman is not None else None,
                    "d_mascara_m": round(dmask, 2) if dmask is not None else None,
                    "erro_abs_m": round(err, 2) if err is not None else None,
                    "excluido_nuvem_sombra": bool(excl),
                    "valido": bool(err is not None and not excl),
                    "x_epsg32722": round(float(p.x), 1), "y_epsg32722": round(float(p.y), 1),
                    "motivo": ("nuvem/sombra (CMASK)" if excl else (
                        "" if err is not None else "sem leitura manual ou sem borda da máscara")),
                })
                margin_point_rows.append({
                    "reach_id": rid, "fracao": frac, "lado": side,
                    "d_manual_m": dman, "d_mascara_m": dmask,
                    "erro_abs_m": err, "geometry": mp})
                margin_profile_rows.append({
                    "reach_id": rid, "fracao": frac, "lado": side,
                    "geometry": seg})

        if margin_errors:
            err_med = float(np.median(margin_errors))
            err_p90 = float(np.percentile(margin_errors, 90))
        else:
            err_med = err_p90 = None

        reasons = []
        if cobertura < 80.0:
            reasons.append(f"cobertura {cobertura:.1f}% < 80%")
        if err_med is None:
            reasons.append("sem erro de margem (leitura manual ausente)")
        else:
            if not err_med < 10.0:
                reasons.append(f"erro mediano {err_med:.1f} m >= 10 m")
            if not err_p90 < 15.0:
                reasons.append(f"erro p90 {err_p90:.1f} m >= 15 m")
        passou = not reasons

        fz = frozen.loc[rid]
        reach_rows.append({
            "reach_id": rid,
            "nome": r["nome"],
            "ordem_strahler": str(fz["ordem_strahler"]),
            "regime_status": fz["regime_status"],
            "regime_source": fz["regime_source"],
            "cena_pan": PAN_SCENE,
            "data_pan": PAN_DATE,
            "cobertura_pct": round(cobertura, 1),
            "largura_mediana_m": round(float(np.median(widths)), 1) if len(widths) else None,
            "largura_p10_m": round(float(np.percentile(widths, 10)), 1) if len(widths) else None,
            "largura_p90_m": round(float(np.percentile(widths, 90)), 1) if len(widths) else None,
            "n_transectos": int(len(widths)),
            "erro_margem_mediana_m": round(err_med, 1) if err_med is not None else None,
            "erro_margem_p90_m": round(err_p90, 1) if err_p90 is not None else None,
            "passou": bool(passou),
            "motivo": "; ".join(reasons) if reasons else "ok",
            # extras documentados (além dos campos mínimos da spec)
            "origem": fz["origem"],
            "comprimento_m": round(float(line.length), 1),
            "cobertura_sem_tolerancia_pct": round(cobertura_raw, 1),
            "n_amostras_cobertura": int(n_cov),
            "n_excluidos_cmask": int(n_excl),
            "limiar_otsu_dn": round(thr, 1) if np.isfinite(thr) else None,
            "classe_sugerida_pela_largura_m": app_class(
                float(np.median(widths)) if len(widths) else None),
            "regime_confidence": fz["regime_confidence"],
            "n_margem_valida": int(len(margin_errors)),
        })
        channel_rows.append({
            "reach_id": rid, "nome": r["nome"], "limiar_otsu_dn": round(thr, 1) if np.isfinite(thr) else None,
            "area_ha": round(poly.area / 10000.0, 2) if poly is not None else 0.0,
            "geometry": poly})
        fig_panels[rid] = {"pan": pan, "transform": tr, "line": line, "poly": poly,
                           "manual_points": manual_points, "row": reach_rows[-1]}
        print(f"{rid} {r['nome'][:28]:28s} cov={cobertura:5.1f}% "
              f"w_med={reach_rows[-1]['largura_mediana_m']} "
              f"err_med={err_med} err_p90={err_p90} passou={passou}", flush=True)

    df = pd.DataFrame(reach_rows)
    n_pass = int(df["passou"].sum())
    verdict_pass = n_pass >= 8
    faixa = df[(df.largura_mediana_m >= 40) & (df.largura_mediana_m <= 60)]

    df.to_csv(HERE / "teste_2m_pequenos.csv", index=False, encoding="utf-8")
    pd.DataFrame(transect_rows).to_csv(
        HERE / "teste_2m_pequenos_transectos.csv", index=False, encoding="utf-8")

    out_gpkg = HERE / "teste_2m_pequenos.gpkg"
    if out_gpkg.exists():
        out_gpkg.unlink()
    reaches_out = reaches.drop(columns=["geometry"]).copy()
    reaches_out["geometry"] = [g for g in reaches.geometry.values]
    gpd.GeoDataFrame(reaches_out, geometry="geometry", crs=31982).to_file(
        out_gpkg, driver="GPKG", layer="reaches")
    ch = pd.DataFrame(channel_rows)
    ch32722 = gpd.GeoDataFrame(ch, geometry="geometry", crs=32722).to_crs(31982)
    ch32722.to_file(out_gpkg, driver="GPKG", layer="channel")
    mp = pd.DataFrame(margin_point_rows)
    if len(mp):
        gpd.GeoDataFrame(mp, geometry="geometry", crs=32722).to_crs(31982).to_file(
            out_gpkg, driver="GPKG", layer="margin_points")
        gpd.GeoDataFrame(pd.DataFrame(margin_profile_rows),
                         geometry="geometry", crs=32722).to_crs(31982).to_file(
            out_gpkg, driver="GPKG", layer="margin_profiles")

    summary = {
        "schema": "teste_2m_pequenos/v1",
        "generated_at": None,  # preenchido abaixo sem depender do relógio do leitor
        "scene_pan": {"id": PAN_SCENE, "date": PAN_DATE, "url": PAN_URL,
                      "license": "CC BY 4.0 (INPE BDC)", "band": "BAND0 (PAN 2 m)",
                      "crs": "EPSG:32722"},
        "cmask": {"scene": MUX_CMASK_SCENE, "enabled": cloud.enabled,
                  "excluded_values": sorted(CMASK_EXCLUDED_VALUES),
                  "values_in_scene": {str(k): v for k, v in sorted(cloud.values_seen.items())}},
        "method": {
            "otsu": "Otsu por trecho sobre pixels dentro de linha.buffer(150 m); água = DN < Otsu; closing disk(2), opening disk(1) (build_poc.otsu_pan_water); componentes que intersectam linha.buffer(60 m); fill holes; recorte 150 m",
            "cobertura": f"amostras a cada {COVER_STEP_M:.0f} m; coberta se ponto no polígono.buffer({COVER_TOLERANCE_M:.0f} m); excluídas sob CMASK fora do denominador",
            "largura": f"perfis perpendiculares a cada {PROFILE_STEP_M:.0f} m; segmento de água mais próximo da estação (<= {PROFILE_MAX_DIST_M:.0f} m)",
            "erro_margem": "transectos 25/50/75%, leitura manual no PAN sem máscara (manual_margins.csv) vs borda da máscara no mesmo perfil",
            "criterio_trecho": "cobertura >= 80% E erro mediano < 10 m E erro p90 < 15 m",
            "criterio_teste": ">= 8 dos 10 trechos passam",
        },
        "n_passou": n_pass,
        "teste_passou": bool(verdict_pass),
        "faixa_40_60m": {
            "n": int(len(faixa)),
            "reach_ids": [str(x) for x in faixa.reach_id.values],
            "nota": "mediana de largura entre 40 e 60 m (inclusive): faixa onde 50 m vs 100 m muda a classe/área",
        },
        "reaches": df.to_dict(orient="records"),
    }
    from datetime import datetime, timezone
    summary["generated_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    (HERE / "teste_2m_pequenos.json").write_text(
        json.dumps(clean_json(summary), ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8")

    # ------------------------------------------------------------ figura
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    fig, axes = plt.subplots(2, 5, figsize=(21, 8.6), constrained_layout=True)
    for ax, rid in zip(axes.ravel(), [r["reach_id"] for _, r in reaches.iterrows()]):
        p = fig_panels[rid]
        pan, tr = p["pan"], p["transform"]
        lo, hi = np.percentile(pan, [1, 99])
        extent = [tr.c, tr.c + tr.a * pan.shape[1], tr.f + tr.e * pan.shape[0], tr.f]
        ax.imshow(np.clip((pan - lo) / max(hi - lo, 1e-9), 0, 1), cmap="gray",
                  extent=extent, origin="upper")
        poly = p["poly"]
        if poly is not None and not poly.is_empty:
            geoms = list(poly.geoms) if poly.geom_type.startswith("Multi") else [poly]
            for gg in geoms:
                if gg.geom_type == "Polygon" and not gg.is_empty:
                    x, y = gg.exterior.xy
                    ax.fill(x, y, color="#1f77b4", alpha=0.40, linewidth=0)
                    ax.plot(x, y, color="#1f77b4", lw=0.7)
        ax.plot(*p["line"].xy, color="yellow", lw=1.1)
        for mp in p["manual_points"]:
            if mp is not None:
                ax.plot(mp.x, mp.y, marker="*", color="red", ms=11, mec="white", mew=0.5)
        minx, miny, maxx, maxy = p["line"].bounds
        pad = 250.0
        ax.set_xlim(minx - pad, maxx + pad)
        ax.set_ylim(miny - pad, maxy + pad)
        ax.set_aspect("equal")
        ax.set_xticks([]); ax.set_yticks([])
        row = p["row"]
        w_txt = f"{row['largura_mediana_m']:.0f} m" if pd.notna(row["largura_mediana_m"]) else "—"
        if pd.notna(row["erro_margem_mediana_m"]):
            e_txt = f"{row['erro_margem_mediana_m']:.1f}/{row['erro_margem_p90_m']:.1f} m"
        else:
            e_txt = "sem leitura"
        ax.set_title(f"{rid} {row['nome'][:24]}\ncov {row['cobertura_pct']:.0f}% · "
                     f"w {w_txt} · err {e_txt} · "
                     f"{'passou' if row['passou'] else 'NÃO passou'}", fontsize=8)
    handles = [
        Patch(facecolor="#1f77b4", alpha=0.4, label="máscara PAN 2 m (Otsu)"),
        plt.Line2D([], [], color="yellow", lw=1.2, label="linha BCRS25"),
        plt.Line2D([], [], marker="*", color="red", lw=0, ms=11, label="margem lida (manual, cega)"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=False, fontsize=9)
    fig.suptitle(f"Teste 2 m CBERS-4A nos cursos pequenos — {PAN_SCENE} ({PAN_DATE})",
                 fontsize=12)
    fig.savefig(HERE / "figura_teste_2m_pequenos.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"OK n_passou={n_pass}/10 teste_passou={verdict_pass} "
          f"faixa40-60={len(faixa)}", flush=True)


if __name__ == "__main__":
    main()
