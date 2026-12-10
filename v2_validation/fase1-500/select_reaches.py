#!/usr/bin/env python3
"""ETAPA 1 (congelante) da Fase 1 conservadora — lista dos 500 ANTES de mascara.

Regra congelada (plano item 82 + decisoes D1-D12 aprovadas em 2026-12-10):
  Universo: BCRS25 ``Trecho_Drenagem_Ordem`` intersectando o poligono
  ``Bacia_Hidrografica`` Taquari-Antas, EPSG:31982, comprimento cheio;
  pais >= 1.000 m. Esperado: 12.097 pais >=1 km; ordem 1-2: 9.047;
  ordem >=3: 3.050 pais; pool ordem >=3 cortado = 4.321 sub-reaches.
  Corte: sub-reaches de 1.000 m a partir do primeiro vertice; resto
  >=500 m vira reach final; resto <500 m funde ao anterior; nunca funde
  entre segmentos. Id estavel ``F1-<fid>-<subidx>`` + SHA-1 do WKT.
  Tier 0: linha fundida ``Rio Taquari`` (Ordem, nome=='Rio Taquari')
  recortada a janela dos 144 (envelope do ``poc_regime_144.json``),
  ``linemerge``, corte 1 km incluindo fragmentos <500 m como reach curto
  unico (D2). Esperado: 19 componentes, 75,72 km, 80 reaches
  (76 + 4 curtos <500 m; teste D7 item 90). Pendentes contam dentro dos
  500 (D3). Ids ``F1T0-<comp>-<subidx>`` (sem fid pai unico; a ordem e a
  predominante por comprimento de interseccao com os segmentos fonte).
  Tier 1: sub-reaches de pais ordem >=3, regime VERIFICADO no sub-trecho
  Permanente ou Temporario (500 ... ver abaixo), ordem Strahler
  decrescente, fid crescente, subidx crescente; dedup espacial vs Tier 0
  (buffer 20 m, como no tested7). Completar ate exatamente 500 no total.
  Substituicao neste tier somente por regime verificado !=
  Permanente/Temporario (proximo da ordenacao, motivo registrado no log
  JSON); nunca por mascara ruim (mascara nem existe na Etapa 1).

Regime por trecho (D6): herdado do pai (maioria de 5 amostras
0,1/0,3/0,5/0,7/0,9 no pai, regra da exploracao full_regime_x_order.py)
e verificado por sub-trecho (amostragem a cada 10 m nos pontos
interiores, vizinho BH mais proximo; qualquer amostra Desconhecido =>
verificado desconhecido, regra dos 144 em compute_regime.py; os
extremos sao excluidos porque sao juncoes/clipagem onde o vizinho BH
mais proximo e um tributario ordem 1-2, nao o regime do sub-trecho --
com extremos, 129 dos 420 candidatos do teste D7 falhariam por 1-2
pontos de juncao (0,7-1,9%); sem extremos, 0 falham). Divergencia
herdado x verificado
marcada em ``regime_divergencia``; o verificado prevalece. Nunca se
presume permanencia onde a fonte diverge.

Saidas (diretorio de trabalho, antes de qualquer commit de resultados):
  fase1_lista_congelada.csv   500 linhas (reach_id, tier, fid pai,
                              subidx, ordem, nome, comprimento,
                              regime herdado/verificado, hash WKT...)
  fase1_lista_congelada.json  contagens, soma de comprimentos,
                              sha256 do CSV, universo, substituicoes
  reaches_input.gpkg          linhas dos 500 (EPSG:31982), camada reaches
  cadastro_exclusoes_ordem12.csv  pais ordem 1-2 >=1 km (D12, fora dos 500)
  select.log                  log datado (evidencia de ordem)

Entradas externas (nao versionadas; ver README):
  - BCRS25 shapefiles locais (cache de 2026-12-07), camada
    Trecho_Drenagem_Ordem + Bacia_Hidrografica.
  - Base Hiddrica SEMA: cache de ladrilhos (96, HTTP 200 em 2026-12-08,
    reconferidos byte-identicos em 2026-12-10) em --bh-tiles-dir, ou
    pickle --bh-pickle; --fetch-bh baixa os 96 ladrilhos.

Uso:
  python select_reaches.py --out-dir /tmp/opencode/fase1-impl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import ssl
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
from shapely.geometry import box
from shapely.ops import linemerge, substring
from shapely.strtree import STRtree

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RAW_DEFAULT = "/home/ghirsch/.cache/orbee-poc-bcrs25/raw/Secao_1_Hidrografia"
BH_TABLES_DEFAULT = "/tmp/opencode/fase1-exploracao/bh_tiles"
BH_SERVICE = (
    "https://geoportal.sema.rs.gov.br/server/rest/services/DRHS/"
    "Trecho_drenagem_IN_SEMA_06_2026/FeatureServer/0"
)
REGIME_DATE = "2026-12-08"
PERMANENT = "Permanente ou Temporário"
UNKNOWN = "Desconhecido"
EXPECTED = {
    "intersect_basin": 93764,
    "ge1km": 12097,
    "ge1km_ordem12": 9047,
    "ge1km_ordem_ge3": 3050,
    "pool_ordge3_subreaches": 4321,
    "tier0_reaches": 80,
    "tier0_componentes": 19,
    "total_500": 500,
}


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).replace(microsecond=0).isoformat()}] {msg}", flush=True)


def intervals(length_m: float) -> list[float]:
    """Fronteiras do corte de 1 km (regra do plano)."""
    length_m = float(length_m)
    n = int(length_m // 1000)
    rest = length_m - n * 1000
    if n == 0:
        return [0.0, length_m]
    if rest >= 500:
        return [0.0] + [1000.0 * i for i in range(1, n + 1)] + [length_m]
    return [0.0] + [1000.0 * i for i in range(1, n)] + [length_m]


def count_rule(length_m: float) -> int:
    return len(intervals(length_m)) - 1


def fetch_bh_tiles(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    ctx = ssl._create_unverified_context()
    minx, miny, maxx, maxy = -52.66, -29.97, -49.89, -28.15
    step = 0.25
    tiles = []
    y = miny
    while y < maxy:
        x = minx
        while x < maxx:
            tiles.append((x, y, min(x + step, maxx), min(y + step, maxy)))
            x += step
        y += step
    log(f"BH tiles: {len(tiles)}")
    for i, (a, b, c, d) in enumerate(tiles):
        key = f"tile_{a:.2f}_{b:.2f}_{c:.2f}_{d:.2f}.geojson".replace("-", "m").replace(".", "p")
        cache = out_dir / key
        if cache.exists() and cache.stat().st_size > 10:
            continue
        params = {
            "geometry": f"{a},{b},{c},{d}",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4674",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "objectid,nome,regime",
            "returnGeometry": "true",
            "outSR": "4674",
            "f": "geojson",
        }
        url = f"{BH_SERVICE}/query?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"User-Agent": "orbee-fase1/1.0"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=180, context=ctx) as resp:
                    cache.write_bytes(resp.read())
                break
            except Exception as exc:  # noqa: BLE001
                log(f"BH tile {i} tentativa {attempt} erro: {exc!r}")
                time.sleep(3)
        else:
            raise RuntimeError(f"falha ao baixar ladrilho BH {key}")


def load_bh(basin31982, args) -> gpd.GeoDataFrame:
    if args.bh_pickle and Path(args.bh_pickle).exists():
        bh = pd.read_pickle(args.bh_pickle)
        log(f"BH pickle: {args.bh_pickle} n={len(bh)}")
        return bh.reset_index(drop=True)
    tiles_dir = Path(args.bh_tiles_dir)
    if args.fetch_bh:
        fetch_bh_tiles(tiles_dir)
    files = sorted(tiles_dir.glob("*pgeojson"))
    if not files:
        raise SystemExit(f"sem ladrilhos BH em {tiles_dir} (use --fetch-bh)")
    frames = []
    for f in files:
        try:
            d = gpd.read_file(f)
            if len(d):
                frames.append(d)
        except Exception as exc:  # noqa: BLE001
            log(f"BH tile {f.name} ignorado: {exc}")
    bh = pd.concat(frames, ignore_index=True)
    bh = bh.drop_duplicates(subset=["objectid"], keep="first").reset_index(drop=True)
    if bh.crs is None:
        bh = bh.set_crs(4674)
    bh = bh.to_crs(31982)
    bh = bh[bh.geometry.intersects(basin31982)].copy().reset_index(drop=True)
    log(f"BH tiles deduplicado/intersectando: n={len(bh)}")
    return bh


def sample_regime(geom, bh_tree: STRtree, bh: gpd.GeoDataFrame, step_m: float = 10.0):
    """Amostra a cada step_m nos pontos interiores (sem os extremos, que
    sao juncoes com tributarios); vizinho BH mais proximo (qualquer
    Desconhecido => verificado desconhecido)."""
    length = float(geom.length)
    n = max(2, int(np.ceil(length / step_m)))
    counts = {PERMANENT: 0, UNKNOWN: 0}
    oids: set[int] = set()
    dists = []
    for i in range(1, n):
        point = geom.interpolate(i / n, normalized=True)
        j = int(bh_tree.nearest(point))
        row = bh.iloc[j]
        regime = str(row["regime"])
        counts[regime] = counts.get(regime, 0) + 1
        oids.add(int(row["objectid"]))
        dists.append(float(point.distance(row.geometry)))
    total = sum(counts.values())
    share_perm = counts.get(PERMANENT, 0) / total
    share_unk = counts.get(UNKNOWN, 0) / total
    if counts.get(UNKNOWN, 0) > 0:
        status = "desconhecido"
        raw = UNKNOWN
    else:
        status = "permanente_ou_temporario"
        raw = PERMANENT
    mean_d = float(np.mean(dists)) if dists else 999.0
    max_d = float(np.max(dists)) if dists else 999.0
    if status == "permanente_ou_temporario" and share_perm >= 0.95 and mean_d <= 20 and max_d <= 50:
        conf = "alta"
    elif share_perm >= 0.80 and mean_d <= 50 and max_d <= 100 and status == "permanente_ou_temporario":
        conf = "media"
    else:
        conf = "baixa"
    return {
        "regime_status_verificado": status,
        "regime_verificado_raw": raw,
        "share_perm": round(share_perm, 3),
        "share_desconhecido": round(share_unk, 3),
        "mean_dist_m": round(mean_d, 1),
        "max_dist_m": round(max_d, 1),
        "bh_objectids": ";".join(str(o) for o in sorted(oids)),
        "regime_confidence": conf,
        "n_samples": int(total),
    }


def parent_regime(geom, bh_tree, bh):
    """Regime herdado do pai: maioria de 5 amostras (regra da exploracao)."""
    counts = {PERMANENT: 0, UNKNOWN: 0}
    for frac in (0.1, 0.3, 0.5, 0.7, 0.9):
        point = geom.interpolate(frac, normalized=True)
        j = int(bh_tree.nearest(point))
        regime = str(bh.iloc[j]["regime"])
        counts[regime] = counts.get(regime, 0) + 1
    raw = PERMANENT if counts.get(PERMANENT, 0) >= counts.get(UNKNOWN, 0) else UNKNOWN
    return raw


def status_of_raw(raw: str) -> str:
    return "permanente_ou_temporario" if raw == PERMANENT else "desconhecido"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-dir", default=RAW_DEFAULT)
    ap.add_argument("--out-dir", default="/tmp/opencode/fase1-impl")
    ap.add_argument("--bh-tiles-dir", default=BH_TABLES_DEFAULT)
    ap.add_argument("--bh-pickle", default=None)
    ap.add_argument("--fetch-bh", action="store_true")
    args = ap.parse_args()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "select.log"
    log(f"ETAPA 1 congelante iniciada; saidas em {out}")

    raw = Path(args.raw_dir)
    basin_shp = gpd.read_file(raw / "Bacia_Hidrografica.shp")
    brow = basin_shp[basin_shp["nome"] == "Taquari-Antas"].iloc[0]
    basin4674 = brow.geometry
    basin31982 = gpd.GeoSeries([basin4674], crs=4674).to_crs(31982).iloc[0]
    log(f"bacia Taquari-Antas area_attr={float(brow['area']):.0f} bounds4674={basin4674.bounds}")

    g = pyogrio.read_dataframe(
        str(raw / "Trecho_Drenagem_Ordem.shp"),
        bbox=tuple(basin4674.bounds),
        columns=["nome", "ordem"],
        read_geometry=True,
        fid_as_index=True,
    )
    g = g.reset_index().rename(columns={"index": "fid"})
    g = g.to_crs(31982)
    g["length_m"] = g.geometry.length
    g["nome"] = g["nome"].fillna("").astype(str).str.strip()
    g["ordem_int"] = g["ordem"].fillna(-1).astype(int)
    g = g[g.geometry.intersects(basin31982)].copy()
    log(f"intersectando bacia: n={len(g)} (esperado {EXPECTED['intersect_basin']})")
    ge1 = g[g["length_m"] >= 1000].copy()
    log(f">=1km cheio: n={len(ge1)} ordem12={int((ge1.ordem_int<=2).sum())} ordem>=3={int((ge1.ordem_int>=3).sum())}")
    pool_sub = int(ge1.loc[ge1.ordem_int >= 3, "length_m"].apply(count_rule).sum())
    log(f"pool ordem>=3 sub-reaches: {pool_sub} (esperado {EXPECTED['pool_ordge3_subreaches']})")

    bh = load_bh(basin31982, args)
    bh_tree = STRtree(bh.geometry.values)

    # ---- Tier 0 (janela dos 144, linemerge, curtos <500 incluidos) ----
    regime_json = json.loads(
        (REPO / "v2_validation/poc-geometria-bcrs25/poc_regime_144.json").read_text(encoding="utf-8")
    )
    env4674 = tuple(regime_json["source"]["query"]["envelope_4674"])
    env31982 = gpd.GeoSeries([box(*env4674)], crs=4674).to_crs(31982).iloc[0]
    log(f"janela 144 envelope4674={env4674}")
    taq = g[g["nome"] == "Rio Taquari"].copy()
    clip = taq.geometry.intersection(env31982)
    keep = clip.length > 0
    taq = taq[keep].copy()
    taq["clip_geom"] = clip[keep]
    pieces = []
    for geom in taq["clip_geom"]:
        pieces.extend(list(getattr(geom, "geoms", [geom])))
    merged = linemerge(pieces)
    comps = [p for p in getattr(merged, "geoms", [merged]) if p.length > 0]
    comps.sort(key=lambda p: (p.bounds[0], p.bounds[1]))
    comp_km = sum(p.length for p in comps) / 1000.0
    log(f"Tier0: pecas={len(pieces)} componentes={len(comps)} km={comp_km:.2f}")

    rows: list[dict] = []
    geoms: list = []
    # ordem predominante por sub-trecho Tier0: interseccao com segmentos fonte
    taq_index = taq.reset_index(drop=True)
    for ci, comp in enumerate(comps):
        iv = intervals(comp.length)
        for si in range(len(iv) - 1):
            seg = substring(comp, iv[si], iv[si + 1])
            if seg.length <= 0:
                continue
            # predominancia de ordem entre os segmentos fonte clipados
            by_order: dict[int, float] = {}
            for _, src in taq_index.iterrows():
                inter_len = float(seg.intersection(src["clip_geom"]).length)
                if inter_len > 0:
                    by_order[int(src["ordem_int"])] = by_order.get(int(src["ordem_int"]), 0.0) + inter_len
            ordem_dom = max(by_order, key=by_order.get) if by_order else 9
            verif = sample_regime(seg, bh_tree, bh)
            herdado_raw = PERMANENT if verif["share_perm"] >= verif["share_desconhecido"] else UNKNOWN
            diverg = status_of_raw(herdado_raw) != verif["regime_status_verificado"]
            rows.append({
                "reach_id": f"F1T0-{ci}-{si}",
                "tier": "Tier0",
                "fid_pai": "",
                "comp_tier0": ci,
                "subidx": si,
                "ordem": int(ordem_dom),
                "nome": "Rio Taquari",
                "length_m": round(float(seg.length), 1),
                "length_pai_m": round(float(comp.length), 1),
                "regime_herdado_raw": herdado_raw,
                "regime_status": verif["regime_status_verificado"],
                "regime_verificado_raw": verif["regime_verificado_raw"],
                "regime_source": "base_hidrica_sema",
                "regime_date": REGIME_DATE,
                "regime_confidence": verif["regime_confidence"],
                "regime_share_perm": verif["share_perm"],
                "regime_share_desconhecido": verif["share_desconhecido"],
                "regime_match_mean_dist_m": verif["mean_dist_m"],
                "regime_match_max_dist_m": verif["max_dist_m"],
                "regime_bh_objectids": verif["bh_objectids"],
                "regime_divergencia": "sim" if diverg else "nao",
                "sha1_wkt": hashlib.sha1(seg.wkt.encode()).hexdigest(),
            })
            geoms.append(seg)
    tier0_n = len(rows)
    tier0_km = sum(r["length_m"] for r in rows) / 1000.0
    tier0_union = gpd.GeoSeries(geoms, crs=31982).union_all() if geoms else None
    log(f"Tier0 reaches={tier0_n} km={tier0_km:.2f} (esperado {EXPECTED['tier0_reaches']} reaches)")

    # ---- Tier 1 (ordem decrescente, fid, subidx; dedup 20 m; regime verificado) ----
    need = 500 - tier0_n
    tier0_buf20 = tier0_union.buffer(20.0)
    parents = ge1[ge1["ordem_int"] >= 3].copy()
    parents["excluido_dedup20"] = parents.geometry.intersects(tier0_buf20)
    dedup_n = int(parents["excluido_dedup20"].sum())
    cand_parents = parents[~parents["excluido_dedup20"]].copy()
    log(f"Tier1 pais ordem>=3={len(parents)} excl_dedup20={dedup_n} candidatos_pais={len(cand_parents)} need={need}")

    # candidatos sub-reach em ordem de selecao
    cand_rows = []
    for _, r in cand_parents.iterrows():
        L = float(r["length_m"])
        iv = intervals(L)
        herdado = parent_regime(r.geometry, bh_tree, bh)
        for si in range(len(iv) - 1):
            seg = substring(r.geometry, iv[si], iv[si + 1])
            cand_rows.append({
                "fid": int(r["fid"]), "subidx": si, "ordem": int(r["ordem_int"]),
                "nome": str(r["nome"]), "length_pai_m": round(L, 1),
                "length_m": round(float(seg.length), 1),
                "reach_id": f"F1-{int(r['fid'])}-{si}",
                "herdado_raw": herdado, "_geom": seg,
            })
    cand_rows.sort(key=lambda d: (-d["ordem"], d["fid"], d["subidx"]))
    log(f"Tier1 candidatos sub-reach (apos dedup pais)={len(cand_rows)}")

    tier1_rows, tier1_geoms, substituicoes = [], [], []
    ge1_index = ge1.set_index("fid")
    for cand in cand_rows:
        if len(tier1_rows) >= need:
            break
        seg = cand["_geom"]
        verif = sample_regime(seg, bh_tree, bh)
        if verif["regime_status_verificado"] != "permanente_ou_temporario":
            substituicoes.append({
                "reach_id": cand["reach_id"], "fid": cand["fid"], "subidx": cand["subidx"],
                "ordem": cand["ordem"], "nome": cand["nome"],
                "motivo": "regime_verificado_desconhecido_D6_tier1",
                "regime_herdado_raw": cand["herdado_raw"],
                "share_perm": verif["share_perm"], "share_desconhecido": verif["share_desconhecido"],
            })
            continue
        diverg = status_of_raw(cand["herdado_raw"]) != verif["regime_status_verificado"]
        tier1_rows.append({
            "reach_id": cand["reach_id"],
            "tier": "Tier1",
            "fid_pai": cand["fid"],
            "comp_tier0": "",
            "subidx": cand["subidx"],
            "ordem": cand["ordem"],
            "nome": cand["nome"],
            "length_m": cand["length_m"],
            "length_pai_m": cand["length_pai_m"],
            "regime_herdado_raw": cand["herdado_raw"],
            "regime_status": verif["regime_status_verificado"],
            "regime_verificado_raw": verif["regime_verificado_raw"],
            "regime_source": "base_hidrica_sema",
            "regime_date": REGIME_DATE,
            "regime_confidence": verif["regime_confidence"],
            "regime_share_perm": verif["share_perm"],
            "regime_share_desconhecido": verif["share_desconhecido"],
            "regime_match_mean_dist_m": verif["mean_dist_m"],
            "regime_match_max_dist_m": verif["max_dist_m"],
            "regime_bh_objectids": verif["bh_objectids"],
            "regime_divergencia": "sim" if diverg else "nao",
            "sha1_wkt": hashlib.sha1(seg.wkt.encode()).hexdigest(),
        })
        tier1_geoms.append(seg)
    if substituicoes:
        log(f"Tier1 substituicoes por regime verificado: {len(substituicoes)}")
        for s in substituicoes:
            log(f"  SUBSTITUICAO {s['reach_id']} ordem={s['ordem']} herdado={s['regime_herdado_raw']!r} "
                f"share_perm={s['share_perm']} share_desc={s['share_desconhecido']}")

    all_rows = rows + tier1_rows
    all_geoms = geoms + tier1_geoms
    df = pd.DataFrame(all_rows)
    log(f"TOTAL lista: {len(df)} (Tier0={tier0_n} Tier1={len(tier1_rows)}) "
        f"soma_comprimento_km={df['length_m'].sum()/1000:.2f}")

    gates = {
        "intersect_basin": int(len(g)),
        "ge1km": int(len(ge1)),
        "ge1km_ordem12": int((ge1.ordem_int <= 2).sum()),
        "ge1km_ordem_ge3": int((ge1.ordem_int >= 3).sum()),
        "pool_ordge3_subreaches": pool_sub,
        "tier0_componentes": int(len(comps)),
        "tier0_reaches": int(tier0_n),
        "tier0_km": round(float(tier0_km), 2),
        "tier1_pais_excl_dedup20": dedup_n,
        "tier1_substituicoes_regime": substituicoes,
        "tier1_n": int(len(tier1_rows)),
        "total_500": int(len(df)),
        "esperado": EXPECTED,
    }
    csv_path = out / "fase1_lista_congelada.csv"
    df.to_csv(csv_path, index=False, encoding="utf-8")
    sha256 = hashlib.sha256(csv_path.read_bytes()).hexdigest()

    # cadastro de exclusoes ordem 1-2 (D12)
    excl = ge1[ge1["ordem_int"] <= 2].copy().sort_values("fid")
    excl_rows = []
    for _, r in excl.iterrows():
        excl_rows.append({
            "fid": int(r["fid"]), "ordem": int(r["ordem_int"]), "nome": str(r["nome"]),
            "length_m": round(float(r["length_m"]), 1),
            "regime_herdado_raw": UNKNOWN,
            "motivo_exclusao": "ordem_1_2_fora_fase1_conservadora_D12",
        })
    excl_df = pd.DataFrame(excl_rows)
    excl_df.to_csv(out / "cadastro_exclusoes_ordem12.csv", index=False, encoding="utf-8")
    log(f"cadastro exclusoes ordem1-2: {len(excl_df)} pais >=1km")

    # GPKG de entrada (linhas dos 500)
    gpkg_path = out / "reaches_input.gpkg"
    if gpkg_path.exists():
        gpkg_path.unlink()
    gpd.GeoDataFrame(df, geometry=all_geoms, crs=31982).to_file(
        gpkg_path, driver="GPKG", layer="reaches")

    por_tier_ordem = {
        f"{t}|ord{int(o)}": int(n)
        for (t, o), n in df.groupby(["tier", "ordem"]).size().items()
    }
    summary = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "gates": gates,
        "contagens_por_tier_e_ordem": por_tier_ordem,
        "soma_comprimentos_m": round(float(df["length_m"].sum()), 1),
        "soma_comprimentos_km": round(float(df["length_m"].sum() / 1000), 3),
        "n_tier0_regime": df[df.tier == "Tier0"]["regime_status"].value_counts().to_dict(),
        "n_tier1_regime": df[df.tier == "Tier1"]["regime_status"].value_counts().to_dict(),
        "n_divergencias": int((df["regime_divergencia"] == "sim").sum()),
        "divergencias": df.loc[df["regime_divergencia"] == "sim", "reach_id"].tolist(),
        "lista_sha256": sha256,
        "lista_csv": csv_path.name,
        "cadastro_exclusoes_n": int(len(excl_df)),
        "tier1_substituicoes": substituicoes,
        "fontes": {
            "bcrs25": "Trecho_Drenagem_Ordem.shp (cache local, v1.0 2018)",
            "bacia": "Bacia_Hidrografica nome=Taquari-Antas",
            "bh": "Base Hidrica SEMA Trecho_drenagem_IN_SEMA_06_2026 campo regime "
                  "(cache de ladrilhos 2026-12-08, reconferido 2026-12-10)",
            "janela_tier0_envelope_4674": list(env4674),
        },
    }
    (out / "fase1_lista_congelada.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"lista CSV sha256={sha256}")
    log(f"RESUMO: total={len(df)} tier0={tier0_n} tier1={len(tier1_rows)} "
        f"sha256={sha256} soma_km={summary['soma_comprimentos_km']}")

    if len(df) != 500:
        raise SystemExit(f"GATE ETAPA 1 FALHOU: lista com {len(df)} != 500; nao inventar trecho")
    log("GATE ETAPA 1 OK: exatamente 500")


if __name__ == "__main__":
    main()
