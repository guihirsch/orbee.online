#!/usr/bin/env python3
"""Congela a lista dos 10 trechos do teste 2 m (ANTES de qualquer máscara).

Regra pré-registrada (spec do teste, item 1):

- Obrigatórios (comparáveis ao PoC): R06 Arroio Boa Vista, R07 Arroio
  Coqueiro, R08 Arroio Castelhano, R09 Arroio da Seca, R10 Arroio Estrela
  (geometrias de ``reaches_input.gpkg`` do PoC, sem alteração).
- Mais 5, determinística: segmentos da classe BCRS25
  ``Trecho_Drenagem_Ordem`` com ordem Strahler 1 ou 2, comprimento
  >= 1 km, dentro da pegada PAN ``CBERS_4A_WPM_20260719_207_150_L4`` e
  sem sobrepor os 5 pequenos do PoC (sem interseção com o buffer de
  100 m das linhas R06-R10). Preferência para regime
  ``Permanente ou Temporário`` na Base Hídrica da SEMA (mesma consulta
  do item de regime: amostragem a cada 10 m, segmento homônimo mais
  próximo, trecho misto -> ``desconhecido``); ordenação final por
  ``regime`` (Permanente/Temporário primeiro) e depois por **id
  estável crescente** (fid do shapefile ``Trecho_Drenagem_Ordem`` +
  nome do arquivo; nunca o nome do curso).

Substituição só por falha documentada de cobertura de imagem (cena não
cobre ou nuvem densa), pegando o próximo da ordenação. Nuvem densa =
fração > 50% de estações (a cada 25 m) sobre pixel CMASK 255 (nuvem na
cena MUX CBERS_4A_MUX_20260719_207_150_L4, mesma data; 127 = limpo,
0 = fora da cena — conferido contra a banda MUX B6). Os obrigatórios
R06-R10 nunca são substituídos; neles a fração é só registrada.
Este script é executado uma vez, antes das máscaras; a lista congelada vira
``lista_congelada.csv``/``.json`` e ``reaches_teste2m_input.gpkg``,
que o ``build_teste2m.py`` lê sem re-selecionar.

Entradas externas (não versionadas):
  - BCRS25 ``Trecho_Drenagem_Ordem.{shp,shx,dbf,prj}`` extraída de
    ``Secao_1_Hidrografia.zip`` (ver ``fetch_bcrs.py`` do PoC);
  - Base Hídrica SEMA ``Trecho_drenagem_IN_SEMA_06_2026`` (FeatureServer
    público; só a tabela derivada entra no repo, sem afirmar CC).

Uso:
  python select_reaches.py [--bcrs-ordem /caminho/Trecho_Drenagem_Ordem.shp]
      [--regime-cache-dir /tmp/opencode/teste2m/regime_tiles]
"""

from __future__ import annotations

import argparse
import json
import math
import ssl
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import pyogrio
from shapely.geometry import Polygon, box
from shapely.strtree import STRtree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
POC_DIR = ROOT / "v2_validation/poc-geometria-bcrs25"

PAN_SCENE = "CBERS_4A_WPM_20260719_207_150_L4"
PAN_DATE = "2026-07-19"
PAN_URL = (
    "https://data.inpe.br/bdc/data/CB4A-WPM-L4-DN/2026_07/"
    "CBERS_4A_WPM_RAW_2026_07_19.13_02_04_ETC2/207_150_0/4_BC_UTM_WGS84/"
    "CBERS_4A_WPM_20260719_207_150_L4_BAND0.tif"
)
# Pegada lida do cabeçalho do COG PAN (EPSG:32722) em 2026-12-08.
PAN_BOUNDS_32722 = (365628.0, 6695102.0, 479848.0, 6812404.0)
# Polígono efetivo da cena no STAC do BDC (item CBERS_4A_WPM_20260719_207_150_L4,
# geometria em EPSG:4326); o retângulo do raster inclui cantos sem dados.
PAN_FOOTPRINT_4326 = [
    [-51.424853291526716, -29.87393292049502],
    [-52.38845893223705, -29.685975897539624],
    [-52.37353106577831, -29.627802021539246],
    [-52.2627103790583, -29.199709274358028],
    [-52.21951256092375, -29.032538724786644],
    [-52.17098420805065, -28.844816509809064],
    [-51.21628704527523, -29.031402117026122],
    [-51.21637071082736, -29.032124053647028],
    [-51.22209018107835, -29.055654198520244],
    [-51.3201348082823, -29.45388016915528],
    [-51.41794790467138, -29.84695312491523],
    [-51.42451856966857, -29.87313982757351],
    [-51.42468700037716, -29.87378906114311],
    [-51.424853291526716, -29.87393292049502],
]

SERVICE_URL = (
    "https://geoportal.sema.rs.gov.br/server/rest/services/DRHS/"
    "Trecho_drenagem_IN_SEMA_06_2026/FeatureServer/0"
)
PERMANENT = "Permanente ou Temporário"
UNKNOWN = "Desconhecido"
SAMPLE_STEP_M = 10.0
TILE_DEG = 0.05  # mosaico de consulta à Base Hídrica (cache local)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _fetch_tile(minx: float, miny: float, maxx: float, maxy: float,
                cache_dir: Path) -> gpd.GeoDataFrame:
    """Consulta (com cache em disco) um ladrilho da Base Hídrica."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = f"tile_{minx:.3f}_{miny:.3f}_{maxx:.3f}_{maxy:.3f}.geojson".replace("-", "m")
    cache = cache_dir / key
    if not cache.exists():
        params = {
            "geometry": f"{minx},{miny},{maxx},{maxy}",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4674",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "objectid,nome,regime",
            "returnGeometry": "true",
            "outSR": "4674",
            "f": "geojson",
        }
        url = f"{SERVICE_URL}/query?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"User-Agent": "orbee-teste2m/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                payload = resp.read()
        except Exception:  # servidor omite intermediário TLS (ver compute_regime.py)
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=180, context=ctx) as resp:
                payload = resp.read()
        cache.write_bytes(payload)
        print(f"tile regime {key}: {len(payload)} bytes", flush=True)
    g = gpd.read_file(cache)
    if g.crs is None:
        g = g.set_crs(4674)
    g["nome"] = g["nome"].fillna("").astype(str).str.strip()
    return g.to_crs(31982)


class RegimeMatcher:
    """Mesma lógica de compute_regime.py, generalizada para qualquer nome.

    Amostragem a cada 10 m; para cada ponto, o segmento homônimo
    (mesmo ``nome``) mais próximo; se qualquer ponto cair em
    ``Desconhecido``, o trecho inteiro fica ``desconhecido``.
    Sem segmento homônimo no ladrilho, usa o segmento mais próximo
    (qualquer nome) e marca a correspondência como fraca.
    """

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self.tiles: dict[tuple, gpd.GeoDataFrame] = {}
        self.trees: dict[tuple, tuple] = {}
        self._pools: dict[tuple, tuple] = {}

    def _tile_for(self, geom_4674) -> tuple:
        minx, miny, maxx, maxy = geom_4674.bounds
        tx = math.floor(minx / TILE_DEG) * TILE_DEG
        ty = math.floor(miny / TILE_DEG) * TILE_DEG
        return (round(tx, 6), round(ty, 6))

    def _load(self, tile: tuple) -> gpd.GeoDataFrame:
        if tile not in self.tiles:
            tx, ty = tile
            g = _fetch_tile(tx - 0.002, ty - 0.002,
                            tx + TILE_DEG + 0.002, ty + TILE_DEG + 0.002,
                            self.cache_dir)
            self.tiles[tile] = g.reset_index(drop=True)
            idx_by_name: dict[str, list[int]] = defaultdict(list)
            for i, n in enumerate(g["nome"].values):
                if n:
                    idx_by_name[n].append(i)
            self.trees[tile] = (g, idx_by_name)
        return self.tiles[tile]

    def _pool(self, tile, nome):
        key = (tile, nome if nome else "__all__")
        if key not in self._pools:
            base = self._load(tile)
            _, idx_by_name = self.trees[tile]
            same = idx_by_name.get(nome, []) if nome else []
            homonimo = len(same) > 0
            pool_idx = same if homonimo else list(range(len(base)))
            pool = base.iloc[pool_idx].reset_index(drop=True)
            self._pools[key] = (pool, STRtree(pool.geometry.values), homonimo)
        return self._pools[key]

    def match(self, geom_31982, nome: str) -> dict:
        geom_4674 = gpd.GeoSeries([geom_31982], crs=31982).to_crs(4674).iloc[0]
        tile = self._tile_for(geom_4674)
        nome = (nome or "").strip()
        pool, tree, homonimo = self._pool(tile, nome)
        length = float(geom_31982.length)
        n = max(2, int(math.ceil(length / SAMPLE_STEP_M)))
        counts: Counter = Counter()
        distances = []
        for i in range(n + 1):
            point = geom_31982.interpolate(i / n, normalized=True)
            j = int(tree.nearest(point))
            row = pool.iloc[j]
            counts[str(row["regime"])] += 1
            distances.append(float(point.distance(row.geometry)))
        total = sum(counts.values())
        share_perm = counts.get(PERMANENT, 0) / total
        share_unk = counts.get(UNKNOWN, 0) / total
        mean_d = float(sum(distances) / len(distances))
        max_d = float(max(distances))
        if share_unk > 0:
            status, confidence = "desconhecido", "baixa"
            note = (f"misto: {share_perm:.1%} Permanente ou Temporário e "
                    f"{share_unk:.1%} Desconhecido; mantido desconhecido/pendente")
        else:
            status = "permanente_ou_temporario"
            if share_perm >= 0.95 and mean_d <= 20 and max_d <= 50:
                confidence = "alta"
            elif share_perm >= 0.80 and mean_d <= 50 and max_d <= 100:
                confidence = "media"
            else:
                confidence = "baixa"
            note = f"todos os {total} pontos no segmento Permanente ou Temporário"
        if not homonimo:
            confidence = "baixa"
            note += "; sem segmento homônimo, correspondência por proximidade"
        return {
            "regime_status": status,
            "regime_source": "base_hidrica_sema",
            "regime_confidence": confidence,
            "regime_share_permanente": round(share_perm, 3),
            "regime_share_desconhecido": round(share_unk, 3),
            "match_mean_distance_m": round(mean_d, 1),
            "match_max_distance_m": round(max_d, 1),
            "regime_note": note,
            "match_homonimo": homonimo,
        }


def load_cmask(path: Path):
    if not path.exists():
        return None
    import rasterio
    with rasterio.open(path) as ds:
        return ds.read(1), ds.transform


def cmask_cloud_frac(line_31982, cmask) -> float | None:
    """Fração de estações (25 m) sobre CMASK 255; None se sem CMASK."""
    if cmask is None:
        return None
    arr, tr = cmask
    line = gpd.GeoSeries([line_31982], crs=31982).to_crs(32722).iloc[0]
    cloud = clean = 0
    for d in range(0, int(line.length) + 1, 25):
        p = line.interpolate(min(d, line.length))
        col = int((p.x - tr.c) / tr.a)
        row = int((p.y - tr.f) / tr.e)
        if 0 <= row < arr.shape[0] and 0 <= col < arr.shape[1]:
            v = int(arr[row, col])
            if v == 255:
                cloud += 1
            elif v == 127:
                clean += 1
    denom = cloud + clean
    return round(cloud / denom, 3) if denom else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cmask", type=Path,
                    default=Path("/tmp/opencode/teste2m/"
                                 "CBERS_4A_MUX_20260719_207_150_L4_CMASK.tif"))
    ap.add_argument("--bcrs-ordem", type=Path,
                    default=Path("/home/ghirsch/.cache/orbee-poc-bcrs25/raw/"
                                 "Secao_1_Hidrografia/Trecho_Drenagem_Ordem.shp"))
    ap.add_argument("--regime-cache-dir", type=Path,
                    default=Path("/tmp/opencode/teste2m/regime_tiles"))
    ap.add_argument("--out-gpkg", type=Path, default=HERE / "reaches_teste2m_input.gpkg")
    ap.add_argument("--out-csv", type=Path, default=HERE / "lista_congelada.csv")
    ap.add_argument("--out-json", type=Path, default=HERE / "lista_congelada.json")
    args = ap.parse_args()

    matcher = RegimeMatcher(args.regime_cache_dir)
    cmask = load_cmask(args.cmask)
    accessed_at = utc_now()

    # ---------- obrigatórios (PoC) ----------
    poc = gpd.read_file(POC_DIR / "reaches_input.gpkg").to_crs(31982)
    smalls = poc[poc["tipo"] == "pequeno"].sort_values("id").reset_index(drop=True)
    assert list(smalls["id"]) == ["R06", "R07", "R08", "R09", "R10"], list(smalls["id"])

    # ---------- candidatos adicionais (Trecho_Drenagem_Ordem) ----------
    footprint = gpd.GeoSeries(
        [Polygon(PAN_FOOTPRINT_4326)], crs=4326).to_crs(31982).iloc[0]
    fp_bbox_4674 = gpd.GeoSeries(
        [box(*PAN_BOUNDS_32722)], crs=32722).to_crs(4674).total_bounds
    raw = pyogrio.read_dataframe(
        str(args.bcrs_ordem), bbox=tuple(fp_bbox_4674),
        columns=["nome", "ordem"], read_geometry=True, fid_as_index=True)
    raw = raw.reset_index().rename(columns={"index": "fid"})
    ordens = raw["ordem"].astype("Int64")
    cand = raw[ordens.isin([1, 2])].copy()
    n_bbox = len(raw)
    n_ordem = len(cand)
    cand = cand.to_crs(31982)
    cand["length_m"] = cand.geometry.length
    cand = cand[cand["length_m"] >= 1000.0].copy()
    n_len = len(cand)
    cand = cand[cand.geometry.within(footprint)].copy()
    n_foot = len(cand)
    poc_buffer = [ln.buffer(100.0) for ln in smalls.geometry]
    keep = [not any(g.intersects(b) for b in poc_buffer) for g in cand.geometry]
    cand = cand[keep].copy()
    n_nonoverlap = len(cand)
    cand = cand.sort_values("fid").reset_index(drop=True)
    cand["nome"] = cand["nome"].fillna("").astype(str).str.strip()

    # Varredura em id estável crescente: primeiros Permanente/Temporário;
    # se não houver 5, completa com Desconhecido na mesma ordem.
    # (Equivalente à ordenação final especificada, com parada antecipada.)
    selected_perm: list[int] = []
    selected_unk: list[int] = []
    regime_by_idx: dict[int, dict] = {}
    cloud_by_idx: dict[int, float | None] = {}
    substituicoes: list[dict] = []
    scanned = 0
    for idx, row in cand.iterrows():
        scanned += 1
        if scanned % 200 == 0:
            print(f"scan {scanned}/{len(cand)} perm={len(selected_perm)} "
                  f"unk={len(selected_unk)} subs_nuvem={len(substituicoes)}",
                  flush=True)
        frac = cmask_cloud_frac(row.geometry, cmask)
        cloud_by_idx[idx] = frac
        if frac is not None and frac > 0.5:
            substituicoes.append({
                "fid": int(row["fid"]), "nome": row["nome"],
                "cmask_cloud_frac": frac,
                "motivo": "nuvem densa (CMASK 255 em >50% das estações); "
                          "substituído pelo próximo da ordenação"})
            continue
        m = matcher.match(row.geometry, row["nome"])
        regime_by_idx[idx] = m
        if m["regime_status"] == "permanente_ou_temporario":
            selected_perm.append(idx)
            if len(selected_perm) == 5:
                break
        elif len(selected_unk) < 5:
            selected_unk.append(idx)
    chosen = (selected_perm + selected_unk)[:5]
    if len(chosen) < 5:  # pragma: no cover - depende dos dados
        raise SystemExit(
            f"só {len(chosen)} candidatas após todos os filtros e o regime; "
            "reportar como bloqueio, não inventar trecho")

    # ---------- ordem Strahler dos obrigatórios (maioria ponderada) ----------
    ordem_all = raw[raw["ordem"].notna()].copy().to_crs(31982)
    ordem_all["length_m"] = ordem_all.geometry.length

    def majority_ordem(line) -> tuple[str, float]:
        hit = ordem_all[ordem_all.geometry.intersects(line.buffer(5.0))]
        if hit.empty:
            return "", 0.0
        lens = hit.geometry.intersection(line).length
        w: Counter = Counter()
        for o, l in zip(hit["ordem"].astype(int).values, lens.values):
            w[int(o)] += float(l)
        total = sum(w.values())
        best, bl = w.most_common(1)[0]
        return str(best), round(bl / total, 3) if total else 0.0

    rows, geoms = [], []
    for _, r in smalls.iterrows():
        m = matcher.match(r.geometry, r["nome"])
        ordem, share = majority_ordem(r.geometry)
        rows.append(dict(
            reach_id=r["id"], origem="poc_obrigatorio", ordem_fid="",
            nome=r["nome"], ordem_strahler=ordem, ordem_share=share,
            cmask_cloud_frac=cmask_cloud_frac(r.geometry, cmask),
            length_m=round(float(r.geometry.length), 1), **m,
            substituicao=""))
        geoms.append(r.geometry)
    for k, idx in enumerate(chosen):
        row = cand.loc[idx]
        m = regime_by_idx[idx]
        rows.append(dict(
            reach_id=f"R{11 + k:02d}", origem="adicional_deterministico",
            ordem_fid=int(row["fid"]), nome=row["nome"],
            ordem_strahler=str(int(row["ordem"])), ordem_share=1.0,
            cmask_cloud_frac=cloud_by_idx.get(idx),
            length_m=round(float(row["length_m"]), 1), **m,
            substituicao=""))
        geoms.append(row.geometry)

    import pandas as pd
    df = pd.DataFrame(rows)
    df.to_csv(args.out_csv, index=False, encoding="utf-8")
    gpd.GeoDataFrame(df, geometry=geoms, crs=31982).to_file(
        args.out_gpkg, driver="GPKG", layer="reaches_teste2m")

    doc = {
        "schema": "teste2m_lista_congelada/v1",
        "generated_at": accessed_at,
        "status": "CONGELADA antes de qualquer máscara PAN",
        "rule": (
            "Obrigatórios R06-R10 do PoC; mais 5 candidatos BCRS25 "
            "Trecho_Drenagem_Ordem ordem 1-2, comprimento >= 1000 m, "
            "dentro da pegada PAN 207_150, sem interseção com o buffer "
            "de 100 m das linhas R06-R10; preferência Permanente ou "
            "Temporário (Base Hídrica, amostragem 10 m, homônimo mais "
            "próximo, misto -> desconhecido); ordenação final por "
            "regime e id estável crescente (fid do shapefile Ordem). "
            "Substituição só por falha documentada de cobertura de "
            "imagem, próximo da ordenação (ver campo substituicao)."
        ),
        "pan": {"scene": PAN_SCENE, "date": PAN_DATE, "url": PAN_URL,
                "bounds_epsg32722": list(PAN_BOUNDS_32722),
                "footprint_source": "polígono efetivo do item STAC "
                "CBERS_4A_WPM_20260719_207_150_L4 (BDC STAC, EPSG:4326); "
                "segmentos fora desse polígono não têm dado PAN"},
        "regime_query": {"service": SERVICE_URL, "field": "regime",
                         "values": [PERMANENT, UNKNOWN],
                         "accessed_at": accessed_at,
                         "license": "sem licenseInfo; uso não comercial com crédito, sem redistribuir camada bruta; licenciamento pendente (não afirmar CC)"},
        "candidate_filter_counts": {
            "ordem_shp_na_bbox_pegada": int(n_bbox),
            "ordem_1_ou_2": int(n_ordem),
            "comprimento_ge_1000m": int(n_len),
            "dentro_da_pegada_pan": int(n_foot),
            "sem_sobrepor_R06_R10_buffer100m": int(n_nonoverlap),
            "varridos_na_ordenacao": int(scanned),
            "n_permanente_ou_temporario_varridos": int(len(selected_perm)) if scanned < len(cand) else None,
        },
        "scan_complete": bool(scanned >= len(cand)),
        "cmask": {"path_arg": str(args.cmask), "loaded": cmask is not None,
                  "values": "0=fora da cena, 127=limpo, 255=nuvem "
                            "(conferido contra MUX B6 da mesma cena)",
                  "cloud_threshold_frac": 0.5},
        "substituicoes": substituicoes,
        "reaches": rows,
    }
    args.out_json.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    print("ok lista congelada:", [r["reach_id"] for r in rows])
    print("ok candidatos:", n_nonoverlap, "varridos:", scanned)
    for r in rows:
        print(f"  {r['reach_id']} {r['origem']} fid={r['ordem_fid']} "
              f"ordem={r['ordem_strahler']} nome={r['nome']!r} "
              f"regime={r['regime_status']} len={r['length_m']:.0f}m")


if __name__ == "__main__":
    main()
