#!/usr/bin/env python3
"""Fase 1 conservadora (500 trechos) — pipeline de largura/classe adaptado do PoC.

Metodo (adaptado de ``v2_validation/poc-geometria-bcrs25/build_poc.py``):
  1. entrada = lista congelada da Etapa 1 (``select_reaches.py``): mesmos
     ids/hash, nenhuma mascara antes do congelamento;
  2. cena: melhor cena seca por tile S2 (D8) — busca Sentinel-2 L2A no
     Planetary Computer na estacao seca 2026-06-01/2026-08-31, menor
     ``eo:cloud_cover`` por tile MGRS (``s2:mgrs_tile``); atribuicao do
     trecho ao tile pela maior sobreposicao da linha com a pegada (uniao
     das cenas do tile). Trechos com <95% da linha na pegada do tile
     atribuido ("de borda") usam o caminho do PoC: composicao mediana das
     cenas de 2026-08-01/02 que intersectam a janela do trecho;
  3. mascara de agua por trecho (janela local do tile): MNDWI>0 ou
     NDWI>0,05, SCL em {4,5,6,7}, fechamento/abertura 1 px, componentes
     >=0,1 ha que intersectam o corredor; poligono recortado ao corredor
     de recorte; largura = 2 x distancia medial (mediana/p10/p90/media/
     min/max/n), excluindo 60 m nas extremidades (como no PoC);
  4. classe conservadora (D10 + filtro de regime anterior a classe),
     ordem de gates decidida no gate da Etapa 2 (coordenador, item 92):
     sem agua/sem perfis; regime != Permanente/Temporario; Tier 0 ordem
     1-2; mediana < 50 m; suporte (cobertura < 0,5 ou n < 30); por ultimo
     a tabela legal. Detalhe:
     - regime verificado != Permanente ou Temporario => sem classe legal
       (``app_devida=pendente``), buffer 25 m apenas exploratorio;
     - Tier 0 com ordem predominante 1-2 => sem classe legal medida,
       apenas potencial exploratorio (buffer 25 m exploratorio);
     - largura mediana < 50 m => sem classe legal (nunca 30/50 m),
       buffer 25 m exploratorio; gargalo nao e assinalado abaixo de ~50 m
       (nenhum campo de gargalo e emitido);
     - suporte insuficiente (cobertura < 0,5 ou n_perfis < 30, limiares
       ``parcial``/``baixo_suporte`` do PoC) => sem classe legal, largura
       apenas diagnostica, buffer 25 m exploratorio, ``app_devida=
       pendente`` por medicao (regime inalterado), confianca baixa;
     - passando nos gates, mediana >= 50 m => classe legal da tabela do
       art. 4o, I ([50,200)->100 m, [200,600)->200 m, >=600->500 m) com
       buffer igual a classe e status ``fora_do_escopo_100m`` quando a
       classe != 100 m (spec v6 §5: recalcula/declaracao, nao forca 100;
       divergencia consciente vs codigo do PoC, que mantinha buffer fixo
       de 100 m mesmo declarando classe 200/500 — ramo nunca exercitado
       nos 5 principais; a alternativa so-100 e contada apenas como
       sensibilidade no JSON/relatorio, nunca como classe atribuida);
     - sem poligono/sem perfis => largura nula, sem classe (nunca inventar);
     - flags declarados: ``cauda_longa`` (p90 > 3x mediana, PoC),
       ``area_divergente_mediana`` (area/comprimento > 2,5x a mediana) e
       ``espelho_possivel`` (area/comprimento >= 600 m — agua larga de
       foz/lago na mascara); confianca ``alta`` e vedada nesses dois
       ultimos casos (criterio no codigo e no relatorio).
  5. saida CSV por trecho nas convencoes do PoC + campos de regime/
     confianca/incerteza; JSON com metodo, cenas por tile e sumario.

O buffer poligonal (``buffer_left/right``) do PoC NAO e gerado neste lote:
a entrega da Fase 1 e tabular (largura/classe/buffer nominal por trecho);
o canal e usado internamente para a largura. GPKG opcional (--make-gpkg)
para conferencia local em ``/tmp`` (nao versionado por padrao).

Uso:
  # amostra de conferencia (Etapa 2)
  python build_fase1.py --frozen-dir /tmp/opencode/fase1-impl \
      --only-ids F1T0-6-10,F1-669556-0 --out-prefix amostra
  # lote completo (Etapa 3)
  python build_fase1.py --frozen-dir /tmp/opencode/fase1-impl
"""

from __future__ import annotations

import argparse
import json
import math
import warnings
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio.features
from rasterio.features import rasterize
from scipy.ndimage import binary_fill_holes
from shapely.geometry import Point, shape
from shapely.ops import unary_union
from skimage.measure import label, regionprops
from skimage.morphology import closing, disk, opening

warnings.filterwarnings("ignore", category=FutureWarning)

HERE = Path(__file__).resolve().parent
S2_COLLECTION = "sentinel-2-l2a"
S2_ASSETS = ("B03", "B08", "B11", "SCL")
S2_SCL_VALID = (4, 5, 6, 7)
THR_MNDWI = 0.0
THR_NDWI = 0.05
MIN_WATER_HA = 0.10
EXPLORATORY_BUFFER_M = 25.0
APP_TABLE = ((10.0, 30.0), (50.0, 50.0), (200.0, 100.0), (600.0, 200.0), (math.inf, 500.0))
DRY_WINDOW = "2026-06-01/2026-08-31"
FALLBACK_WINDOW = "2026-08-01/2026-08-02"
BASIN_BBOX4326 = [-52.64, -29.95, -49.92, -28.17]


def app_class(width_m: float) -> int:
    for upper, strip in APP_TABLE:
        if width_m < upper:
            return int(strip)
    return 500


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).replace(microsecond=0).isoformat()}] {msg}", flush=True)


def grid_transform(xs, ys):
    from rasterio.transform import from_origin

    px = abs(float(xs[1] - xs[0]))
    py = abs(float(ys[1] - ys[0]))
    return from_origin(float(min(xs) - px / 2), float(max(ys) + py / 2), px, py)


def water_mask(b3, b8, b11, scl, corridor, min_px):
    valid = np.isin(np.rint(np.nan_to_num(scl, nan=0)).astype(int), S2_SCL_VALID) & np.isfinite(b3)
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
    from skimage.morphology import medial_axis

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
        "n": int(len(w)), "median": float(np.median(w)), "mean": float(np.mean(w)),
        "p10": float(np.percentile(w, 10)), "p90": float(np.percentile(w, 90)),
        "min": float(np.min(w)), "max": float(np.max(w)), "std": float(np.std(w)),
    }


def reach_coverage(line, poly) -> float:
    if poly is None or poly.is_empty:
        return 0.0
    return float(line.intersection(poly.buffer(50.0)).length / line.length)


def slice_stack(stack, minx, miny, maxx, maxy):
    return stack.sel(x=slice(minx, maxx), y=slice(maxy, miny))


def bands_from_stack(arr):
    out = {}
    for band in S2_ASSETS:
        da = arr.sel(band=band)
        if "time" in da.dims:
            da = da.isel(time=0)
        out[band] = da.astype("float64").values
    return out


def fetch_s2_median(bbox4326, date=FALLBACK_WINDOW):
    """Caminho do PoC: mediana das cenas da janela que intersectam a janela."""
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
        items, assets=list(S2_ASSETS), epsg=31982, resolution=10,
        bounds_latlon=bbox4326, chunksize=1024,
    )
    scl = stack.sel(band="SCL")
    valid = scl.isin(list(S2_SCL_VALID))
    arr = stack.where(valid).median(dim="time", keep_attrs=True).compute()
    return arr, items


def process_window(bands, xs, ys, line, is_main):
    """Retorna dict de geometria/largura para uma janela ja carregada."""
    transform = grid_transform(xs, ys)
    pixel_m = abs(float(transform.a))
    corridor_dist = 100.0 if is_main else 60.0
    clip_dist = 350.0 if is_main else 150.0
    corridor = rasterize(
        [(line.buffer(corridor_dist), 1)], out_shape=bands["B03"].shape,
        transform=transform, fill=0, dtype="uint8", all_touched=True,
    ).astype(bool)
    scl = bands["SCL"]
    valid_scl = np.isin(np.rint(np.nan_to_num(scl, nan=0)).astype(int), S2_SCL_VALID)
    scl_invalid_corr = float(1.0 - valid_scl[corridor].mean()) if corridor.any() else 1.0
    min_px = max(3, int(MIN_WATER_HA * 10000 / (pixel_m ** 2)))
    mask = water_mask(bands["B03"], bands["B08"], bands["B11"], scl, corridor, min_px)
    poly = mask_to_poly(mask, transform)
    if poly is not None and not poly.is_empty:
        poly = poly.intersection(line.buffer(clip_dist))
    if poly is None or poly.is_empty:
        poly = None
    if poly is None:
        return {
            "ws": None, "poly": None, "coverage": 0.0, "area_over_len": 0.0,
            "status_geom": "sem_agua", "scl_invalid_corr": scl_invalid_corr,
        }
    mask2 = rasterize(
        [(poly, 1)], out_shape=bands["B03"].shape, transform=transform,
        fill=0, dtype="uint8",
    ).astype(bool)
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
    if scl_invalid_corr > 0.5:
        stability.append("nuvem_corredor")
    if ws is not None and area_over_len > 2.5 * ws["median"]:
        stability.append("area_divergente_mediana")
    if ws is not None and area_over_len >= 600.0:
        stability.append("espelho_possivel")
    status = "+".join(stability) if stability else "estavel"
    if ws is None:
        status += "+sem_perfis"
    return {
        "ws": ws, "poly": poly, "coverage": coverage,
        "area_over_len": area_over_len, "status_geom": status,
        "scl_invalid_corr": scl_invalid_corr,
    }


def decide_class(row, geom_res):
    """Classe conservadora (D10) + filtro de regime anterior a classe."""
    ws = geom_res["ws"]
    poly = geom_res["poly"]
    regime_perm = row["regime_status"] == "permanente_ou_temporario"
    tier0_ord12 = row["tier"] == "Tier0" and int(row["ordem"]) <= 2
    if poly is None:
        return None, "sem_classe_sem_agua", EXPLORATORY_BUFFER_M, "sem_agua", "pendente", "sem_agua"
    if ws is None:
        return None, "sem_classe_sem_perfis", EXPLORATORY_BUFFER_M, "exploratorio_25m_nao_legal", "pendente", geom_res["status_geom"]
    if not regime_perm:
        return None, "sem_classe_regime_desconhecido_potencial", EXPLORATORY_BUFFER_M, "exploratorio_25m_nao_legal", "pendente", geom_res["status_geom"]
    if tier0_ord12:
        return None, "sem_classe_tier0_ordem12_potencial_exploratorio", EXPLORATORY_BUFFER_M, "exploratorio_25m_nao_legal", "pendente", geom_res["status_geom"]
    if ws["median"] < 50.0:
        return None, "sem_classe_largura_menor_50_conservador_D10", EXPLORATORY_BUFFER_M, "exploratorio_25m_nao_legal", "pendente", geom_res["status_geom"]
    if geom_res["coverage"] < 0.5 or ws["n"] < 30:
        return None, "sem_classe_suporte_insuficiente_cobertura_n", EXPLORATORY_BUFFER_M, "exploratorio_25m_nao_legal", "pendente", geom_res["status_geom"]
    legal = app_class(ws["median"])
    status = geom_res["status_geom"]
    if legal != 100:
        status = status + "+fora_do_escopo_100m"
    return legal, f"classe_{legal}m_legal_largura_medida", float(legal), f"classe_{legal}m_legal", "sim", status


def area_diverge(geom_res) -> bool:
    """area/comprimento diverge fortemente da mediana (criterio declarado):
    ratio > 2,5x a mediana ou media >= 600 m (espelho possivel)."""
    ws = geom_res["ws"]
    if ws is None:
        return False
    return geom_res["area_over_len"] > 2.5 * ws["median"] or geom_res["area_over_len"] >= 600.0


def largura_confianca(geom_res):
    ws = geom_res["ws"]
    if ws is None or geom_res["poly"] is None:
        return "baixa"
    if geom_res["coverage"] < 0.5 or ws["n"] < 30:
        return "baixa"
    if area_diverge(geom_res):
        return "media"  # alta vedada quando area diverge da mediana
    if geom_res["coverage"] >= 0.8 and ws["n"] >= 50 and geom_res["scl_invalid_corr"] <= 0.2:
        return "alta"
    return "media"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--frozen-dir", default="/tmp/opencode/fase1-impl")
    ap.add_argument("--out-dir", default=None, help="default: frozen-dir")
    ap.add_argument("--only-ids", default=None, help="lista separada por virgulas (amostra)")
    ap.add_argument("--dry-window", default=DRY_WINDOW)
    ap.add_argument("--make-gpkg", action="store_true", help="grava GPKG local (canal) alem do CSV")
    ap.add_argument("--out-prefix", default="fase1")
    args = ap.parse_args()

    frozen_dir = Path(args.frozen_dir)
    out_dir = Path(args.out_dir) if args.out_dir else frozen_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    frozen = pd.read_csv(frozen_dir / "fase1_lista_congelada.csv")
    reaches = gpd.read_file(frozen_dir / "reaches_input.gpkg", layer="reaches")
    reaches = reaches.set_index("reach_id")
    if args.only_ids:
        ids = [s.strip() for s in args.only_ids.split(",") if s.strip()]
        frozen = frozen[frozen["reach_id"].isin(ids)].copy()
        missing = [i for i in ids if i not in frozen["reach_id"].values]
        if missing:
            raise SystemExit(f"ids fora da lista congelada: {missing}")
    log(f"processando {len(frozen)} trechos (congelados={len(reaches)})")

    # ---- busca STAC: melhor cena seca por tile + pegadas por tile ----
    import planetary_computer as pc
    import pystac_client
    import stackstac

    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1")
    search = cat.search(collections=[S2_COLLECTION], bbox=BASIN_BBOX4326, datetime=args.dry_window)
    items = [pc.sign(i) for i in search.items()]
    by_tile: dict[str, list] = {}
    for it in items:
        tile = it.properties.get("s2:mgrs_tile")
        if tile:
            by_tile.setdefault(tile, []).append(it)
    best_scene: dict[str, dict] = {}
    footprints31982: dict[str, object] = {}
    for tile, its in sorted(by_tile.items()):
        its_sorted = sorted(
            its,
            key=lambda i: (i.properties.get("eo:cloud_cover", 100.0),
                           i.datetime.isoformat() if i.datetime else "", i.id),
        )
        best = its_sorted[0]
        best_scene[tile] = {
            "scene_id": best.id,
            "date": best.datetime.date().isoformat() if best.datetime else None,
            "cloud_cover_pct": float(best.properties.get("eo:cloud_cover", float("nan"))),
            "item": best,
        }
        polys4326 = [shape(i.geometry) for i in its if i.geometry]
        foot4326 = unary_union(polys4326)
        footprints31982[tile] = gpd.GeoSeries([foot4326], crs=4326).to_crs(31982).iloc[0]
        log(f"tile {tile}: n_cenas_janela={len(its)} melhor={best.id} "
            f"data={best_scene[tile]['date']} nuvem={best_scene[tile]['cloud_cover_pct']:.2f}%")

    # ---- atribuicao de tile por trecho (maior sobreposicao da linha) ----
    def assign_tile(line):
        best_tile, best_frac = None, -1.0
        for tile, fp in footprints31982.items():
            frac = float(line.intersection(fp).length / line.length) if line.length else 0.0
            if frac > best_frac:
                best_tile, best_frac = tile, frac
        return best_tile, best_frac

    tile_of: dict[str, tuple[str, float]] = {}
    for rid in frozen["reach_id"]:
        tile_of[rid] = assign_tile(reaches.loc[rid].geometry)
    counts = Counter(t for t, _ in tile_of.values())
    log(f"atribuicao por tile (centroide/linha): {dict(counts)}")
    # borda = linha nao coberta pela cena escolhida do tile atribuido
    best_fp31982 = {}
    for tile, s in best_scene.items():
        best_fp31982[tile] = gpd.GeoSeries(
            [shape(s["item"].geometry)], crs=4326).to_crs(31982).iloc[0]
    fallback_ids = []
    for rid, (tile, _frac) in tile_of.items():
        line = reaches.loc[rid].geometry
        cov_best = float(line.intersection(best_fp31982[tile]).length / line.length)
        if cov_best < 0.95:
            fallback_ids.append(rid)
    log(f"trechos de borda (<95% na pegada do tile): {fallback_ids}")

    # ---- stacks por tile (lazy; compute por janela de trecho) ----
    stacks: dict[str, object] = {}
    def get_stack(tile):
        if tile in stacks:
            return stacks[tile]
        sub = frozen[[tile_of[r][0] == tile for r in frozen["reach_id"]]]
        lines = [reaches.loc[r].geometry.buffer(800.0) for r in sub["reach_id"]]
        u = unary_union(lines)
        minx, miny, maxx, maxy = u.bounds
        bbox4326 = gpd.GeoSeries([u], crs=31982).to_crs(4326).total_bounds
        log(f"tile {tile}: stack bounds4326={np.round(bbox4326,4).tolist()} "
            f"trechos={len(sub)} cena={best_scene[tile]['scene_id']}")
        stacks[tile] = stackstac.stack(
            [best_scene[tile]["item"]], assets=list(S2_ASSETS), epsg=31982,
            resolution=10, bounds_latlon=tuple(bbox4326), chunksize=1024,
        )
        return stacks[tile]

    rows = []
    channel_rows = []
    for _, row in frozen.iterrows():
        rid = row["reach_id"]
        line = reaches.loc[rid].geometry
        tile, frac = tile_of[rid]
        is_main = not (row["tier"] == "Tier0" and int(row["ordem"]) <= 2)
        margin = 700.0 if is_main else 400.0
        minx, miny, maxx, maxy = line.buffer(margin).bounds
        used_fallback = rid in fallback_ids
        if used_fallback:
            bbox4326 = gpd.GeoSeries([line.buffer(margin)], crs=31982).to_crs(4326).total_bounds
            arr, fb_items = fetch_s2_median(tuple(bbox4326), FALLBACK_WINDOW)
            xs = arr.x.values
            ys = arr.y.values
            bands = bands_from_stack(arr)
            scene_id = ";".join(i.id for i in fb_items)
            scene_date = FALLBACK_WINDOW.split("/")[0]
            cloud_pct = float(np.nanmean([i.properties.get("eo:cloud_cover", np.nan) for i in fb_items]))
            geom_res = process_window(bands, xs, ys, line, is_main)
        else:
            stack = get_stack(tile)
            arr = slice_stack(stack, minx, miny, maxx, maxy).compute()
            xs = arr.x.values
            ys = arr.y.values
            bands = bands_from_stack(arr)
            scene_id = best_scene[tile]["scene_id"]
            scene_date = best_scene[tile]["date"]
            cloud_pct = best_scene[tile]["cloud_cover_pct"]
            geom_res = process_window(bands, xs, ys, line, is_main)
        ws = geom_res["ws"]
        class_m, class_rule, buffer_m, buffer_tipo, app_devida, status_geom = decide_class(row, geom_res)
        conf_larg = largura_confianca(geom_res)
        poly = geom_res["poly"]
        rows.append({
            "reach_id": rid,
            "tier": row["tier"],
            "fid_pai": row.get("fid_pai", ""),
            "subidx": int(row["subidx"]),
            "ordem": int(row["ordem"]),
            "nome": row["nome"],
            "length_m": float(row["length_m"]),
            "regime_status": row["regime_status"],
            "regime_source": row["regime_source"],
            "regime_date": row["regime_date"],
            "regime_confidence": row["regime_confidence"],
            "regime_herdado_raw": row["regime_herdado_raw"],
            "regime_verificado_raw": row["regime_verificado_raw"],
            "regime_divergencia": row["regime_divergencia"],
            "regime_share_perm": row["regime_share_perm"],
            "regime_share_desconhecido": row["regime_share_desconhecido"],
            "largura_mediana_m": round(ws["median"], 1) if ws else None,
            "largura_media_m": round(ws["mean"], 1) if ws else None,
            "largura_p10_m": round(ws["p10"], 1) if ws else None,
            "largura_p90_m": round(ws["p90"], 1) if ws else None,
            "largura_min_m": round(ws["min"], 1) if ws else None,
            "largura_max_m": round(ws["max"], 1) if ws else None,
            "n_perfis": ws["n"] if ws else 0,
            "area_canal_ha": round(poly.area / 10000.0, 2) if poly is not None else 0.0,
            "area_sobre_comprimento_m": round(geom_res["area_over_len"], 1),
            "cobertura_poligono": round(geom_res["coverage"], 3),
            "classe_app_m": class_m,
            "classe_regra": class_rule,
            "margem_classe_m": (
                round(min(abs(ws["median"] - b) for b in (50.0, 200.0, 600.0)), 1)
                if ws is not None else None
            ),
            "classe_estavel_1px": (
                bool(class_m == app_class(ws["median"] - 10.0) == app_class(ws["median"] + 10.0))
                if class_m is not None and ws is not None else None
            ),
            "buffer_m": buffer_m,
            "buffer_tipo": buffer_tipo,
            "app_devida": app_devida,
            "status_geom": status_geom,
            "largura_confianca": conf_larg,
            "incerteza": (
                f"S2 10m SCL invalida no corredor={geom_res['scl_invalid_corr']:.2f}; "
                f"cobertura={geom_res['coverage']:.2f}; n_perfis={ws['n'] if ws else 0}; "
                "BCRS25 PEC C ~20m na linha (largura vem da mascara)"
            ),
            "fonte_largura": "Sentinel-2 L2A 10m, mascara MNDWI/NDWI (build_fase1.py, adaptacao build_poc.py)",
            "data_largura": scene_date,
            "s2_scene": scene_id,
            "s2_tile_mgrs": "fallback_poc_mediana_2026-08-01" if used_fallback else tile,
            "s2_cloud_cover_pct": round(float(cloud_pct), 3) if cloud_pct == cloud_pct else None,
            "scl_invalida_frac_corredor": round(float(geom_res["scl_invalid_corr"]), 3),
            "sha1_wkt": row["sha1_wkt"],
        })
        channel_rows.append({"reach_id": rid, "geometry": poly})
        w_txt = f"{ws['median']:6.1f}" if ws else "  n/a "
        c_txt = f"{class_m:3d}" if class_m is not None else "  —"
        log(f"{rid} {str(row['nome'])[:20]:20s} ord{int(row['ordem'])} w={w_txt} class={c_txt} "
            f"cov={geom_res['coverage']:.2f} n={ws['n'] if ws else 0} {status_geom} tile={tile}")

    df = pd.DataFrame(rows)
    out_csv = out_dir / f"{args.out_prefix}_fase1.csv"
    df.to_csv(out_csv, index=False, encoding="utf-8")

    if args.make_gpkg:
        gpkg = out_dir / f"{args.out_prefix}_fase1.gpkg"
        if gpkg.exists():
            gpkg.unlink()
        gpd.GeoDataFrame(channel_rows, crs=31982).dropna(subset=["geometry"]).to_file(
            gpkg, driver="GPKG", layer="channel")
        log(f"GPKG local: {gpkg}")

    summary = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "n": int(len(df)),
        "dry_window": args.dry_window,
        "fallback_window": FALLBACK_WINDOW,
        "tiles": {t: {k: v for k, v in s.items() if k != "item"} for t, s in best_scene.items()},
        "tile_counts": dict(counts),
        "fallback_ids": fallback_ids,
        "classes": df["classe_app_m"].value_counts(dropna=False).to_dict(),
        "classe_regras": df["classe_regra"].value_counts().to_dict(),
        "status_geom": df["status_geom"].value_counts().to_dict(),
        "n_sem_largura": int(df["largura_mediana_m"].isna().sum()),
        "sensibilidade_so100": {
            "nota": "alternativa so-100 contada apenas como sensibilidade; classe atribuida segue a tabela legal",
            "n_mediana_ge200": int((df["largura_mediana_m"] >= 200).sum()),
            "n_mediana_ge600": int((df["largura_mediana_m"] >= 600).sum()),
            "ids_ge200": df.loc[df["largura_mediana_m"] >= 200, "reach_id"].tolist(),
            "ids_ge600": df.loc[df["largura_mediana_m"] >= 600, "reach_id"].tolist(),
        },
        "sem_classe_por_motivo": {
            "desconhecido": int(((df["classe_app_m"].isna()) & (df["regime_status"] == "desconhecido")).sum()),
            "suporte_insuficiente": int((df["classe_regra"] == "sem_classe_suporte_insuficiente_cobertura_n").sum()),
            "sem_agua_ou_sem_perfis": int(df["classe_regra"].isin(["sem_classe_sem_agua", "sem_classe_sem_perfis"]).sum()),
            "largura_menor_50": int((df["classe_regra"] == "sem_classe_largura_menor_50_conservador_D10").sum()),
        },
        "method": {
            "mask": "MNDWI>0 ou NDWI>0,05; SCL {4,5,6,7}; closing/opening 1px; componentes >=0,1ha no corredor",
            "width": "2 x distancia medial no poligono rasterizado 10m; mediana; exclui 60m nas extremidades",
            "class_rule": "conservador D10: sem classe se regime != Permanente/Temporario, Tier0 ordem1-2, ou mediana<50m; senao tabela art.4 I",
        },
    }
    # JSON-safe classes keys
    summary["classes"] = {("null" if pd.isna(k) else str(k)): int(v) for k, v in summary["classes"].items()}
    out_json = out_dir / f"{args.out_prefix}_fase1.json"
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    log(f"OK {len(df)} trechos -> {out_csv} (classes={summary['classes']})")


if __name__ == "__main__":
    main()
