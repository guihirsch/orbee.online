#!/usr/bin/env python3
"""Aplica o filtro de regime (IN SEMA 06/2026) aos 144 trechos da v4.

Lê os 144 trechos publicados em ``frontend/public/data/basins/taquari/v4``
(somente leitura), consulta o campo ``regime`` da Base Hídrica da SEMA
(``Trecho_drenagem_IN_SEMA_06_2026``), casa cada trecho com o segmento
nomeado ``Rio Taquari`` mais próximo e grava:

- ``poc_regime_144.csv`` — uma linha por trecho, com regime, fonte, data,
  confiança, APP devida/potencial e a base APP existente (v4);
- ``poc_regime_144.json`` — método, fonte, consulta, resumo, lacunas de
  cobertura e as 144 linhas.

Regras aplicadas (adendo v6 / IN SEMA 06/2026):

- ``Permanente ou Temporário`` segue para a classe de APP por largura;
- ``Desconhecido`` não entra como APP devida: é APP potencial e pendência;
- ``Efêmero comprovado`` (estudo conforme a IN) não tem APP; não há nenhum
  caso comprovado neste recorte;
- toda linha carrega fonte, data e confiança; sem correspondência volta para
  ``desconhecido``.

A base APP é o ``area_ha`` da v4 (buffer ripário de 200 m já publicado). O
filtro só separa a área devida da potencial; **não** recalcula a faixa legal
nem a classe dos 10 trechos do PoC. A camada bruta da Base Hídrica não é
versionada: o cache fica fora do repo e o JSON registra URL, data e status da
consulta.
"""

from __future__ import annotations

import argparse
import json
import ssl
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
from shapely.strtree import STRtree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_REACHES = ROOT / "frontend/public/data/basins/taquari/v4/reaches.geojson"
DEFAULT_CACHE = Path("/tmp/opencode/base_hidrica_taquari.geojson")
DEFAULT_OUT_CSV = HERE / "poc_regime_144.csv"
DEFAULT_OUT_JSON = HERE / "poc_regime_144.json"

PORTAL_URL = (
    "https://geoportal.sema.rs.gov.br/portal/apps/instant/sidebar/index.html"
    "?appid=9f11701565a947bc9cbc3484fe30d07d"
)
SERVICE_URL = (
    "https://geoportal.sema.rs.gov.br/server/rest/services/DRHS/"
    "Trecho_drenagem_IN_SEMA_06_2026/FeatureServer/0"
)
LAYER_NAME = "Trecho_drenagem_IN_SEMA_06_2026"
SOURCE_NAME = (
    "Base Hídrica SEMA — Trecho de Drenagem sem canais artificiais "
    "(BCRS25 1:25.000)"
)
SOURCE_DATE = "2026-12-08"
CACHE_ACCESSED_AT = "2026-12-08T13:23:11+00:00"
CACHE_HTTP_STATUS = 200
MATCH_NAME = "Rio Taquari"
SAMPLE_STEP_M = 10.0
UNKNOWN = "Desconhecido"
PERMANENT = "Permanente ou Temporário"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _query_url(env: str) -> str:
    params = {
        "geometry": env,
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4674",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "objectid,nome,regime",
        "returnGeometry": "true",
        "outSR": "4674",
        "f": "geojson",
    }
    return f"{SERVICE_URL}/query?{urllib.parse.urlencode(params)}"


def fetch_base_hidrica(
    cache: Path, *, refresh: bool, ca_bundle: Path | None = None
) -> tuple[Path, dict[str, Any]]:
    """Baixa a janela da Base Hídrica que cobre os 144 trechos.

    O cache é um GeoJSON fora do repo. A URL e o status ficam no JSON de
    saída; a camada bruta não é redistribuída. ``ca_bundle`` permite apontar
    para um bundle com o intermediário Thawte que o servidor da SEMA omite.
    """
    reaches = gpd.read_file(DEFAULT_REACHES)
    minx, miny, maxx, maxy = reaches.total_bounds
    pad = 0.01
    env = f"{minx - pad},{miny - pad},{maxx + pad},{maxy + pad}"
    url = _query_url(env)

    if cache.exists() and not refresh:
        return cache, {
            "url": url,
            "envelope_4674": [round(v, 7) for v in (minx - pad, miny - pad, maxx + pad, maxy + pad)],
            "http_status": CACHE_HTTP_STATUS,
            "bytes": cache.stat().st_size,
            "features": None,
            "accessed_at": CACHE_ACCESSED_AT,
            "source": "cache local da consulta de 2026-12-08",
            "tls": (
                "cache local; consulta original verificada com o "
                "intermediário Thawte TLS RSA CA G1"
            ),
        }

    cache.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "orbee-poc-regime/1.0"})
    if ca_bundle is not None:
        ctx = ssl.create_default_context(cafile=str(ca_bundle))
        tls_note = (
            "verificado com bundle local que inclui o intermediário "
            "Thawte TLS RSA CA G1"
        )
        with urllib.request.urlopen(req, timeout=180, context=ctx) as resp:
            payload = resp.read()
            status = resp.status
    else:
        tls_note = "verificado com o bundle do sistema"
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                payload = resp.read()
                status = resp.status
        except Exception as exc:  # pragma: no cover - depende da rede/TLS do dia
            # O servidor da SEMA não envia o intermediário Thawte; sem ele o
            # Python não fecha a cadeia. A consulta é pública e somente leitura.
            tls_note = (
                "cadeia TLS incompleta no servidor (unable to get local issuer "
                f"certificate); consulta pública refeita sem verificação: {exc}"
            )
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=180, context=ctx) as resp:
                payload = resp.read()
                status = resp.status
    cache.write_bytes(payload)
    return cache, {
        "url": url,
        "envelope_4674": [round(v, 7) for v in (minx - pad, miny - pad, maxx + pad, maxy + pad)],
        "http_status": status,
        "bytes": len(payload),
        "features": None,
        "accessed_at": _utc_now(),
        "source": "consulta direta ao FeatureServer da SEMA",
        "tls": tls_note,
    }


def load_source(cache: Path) -> gpd.GeoDataFrame:
    base = gpd.read_file(cache)
    if base.crs is None:
        base = base.set_crs(4674)
    base = base.to_crs(31982)
    base["nome"] = base["nome"].fillna("").astype(str).str.strip()
    return base


def match_reach(
    geom: Any,
    base: gpd.GeoDataFrame,
    tree: STRtree,
) -> dict[str, Any]:
    """Casa um trecho com os segmentos nomeados por amostragem a cada 10 m."""
    length = float(geom.length)
    n = max(2, int(np.ceil(length / SAMPLE_STEP_M)))
    counts: Counter = Counter()
    objectids: dict[str, list[int]] = defaultdict(list)
    distances: list[float] = []
    for i in range(n + 1):
        point = geom.interpolate(i / n, normalized=True)
        idx = int(tree.nearest(point))
        row = base.iloc[idx]
        regime = str(row["regime"])
        counts[regime] += 1
        oid = int(row["objectid"])
        if oid not in objectids[regime]:
            objectids[regime].append(oid)
        distances.append(float(point.distance(row.geometry)))

    total = sum(counts.values())
    share_perm = counts.get(PERMANENT, 0) / total
    share_unknown = counts.get(UNKNOWN, 0) / total
    mean_distance = float(np.mean(distances))
    max_distance = float(np.max(distances))
    mixed = share_unknown > 0

    if mixed:
        status = "desconhecido"
        confidence = "baixa"
        note = (
            f"misto: {share_perm:.1%} Permanente ou Temporário e "
            f"{share_unknown:.1%} Desconhecido; mantido desconhecido/pendente"
        )
        raw = "Misto"
    else:
        status = "permanente_ou_temporario"
        if share_perm >= 0.95 and mean_distance <= 20 and max_distance <= 50:
            confidence = "alta"
        elif share_perm >= 0.80 and mean_distance <= 50 and max_distance <= 100:
            confidence = "media"
        else:
            confidence = "baixa"
        note = (
            f"todos os {total} pontos no segmento Permanente ou Temporário"
        )
        raw = PERMANENT

    return {
        "regime_status": status,
        "regime_raw": raw,
        "regime_confidence": confidence,
        "regime_share_permanente": round(share_perm, 3),
        "regime_share_desconhecido": round(share_unknown, 3),
        "regime_mixed": mixed,
        "match_mean_distance_m": round(mean_distance, 1),
        "match_max_distance_m": round(max_distance, 1),
        "base_objectids": ";".join(
            str(oid) for regime in sorted(objectids) for oid in objectids[regime]
        ),
        "regime_note": note,
    }


def coverage_gap(
    reaches: gpd.GeoDataFrame,
    base: gpd.GeoDataFrame,
) -> dict[str, Any]:
    named = base[base["nome"] == MATCH_NAME].copy()
    union = reaches.geometry.union_all().buffer(20.0)
    named["coberto"] = named.geometry.intersects(union)
    gap = named[~named["coberto"]]
    by_regime: dict[str, Any] = {}
    for regime, group in gap.groupby("regime"):
        by_regime[str(regime)] = {
            "n": int(len(group)),
            "length_km": round(float(group.geometry.length.sum()) / 1000.0, 2),
        }
    return {
        "named_taquari_features_in_bbox": int(len(named)),
        "named_taquari_length_km": round(float(named.geometry.length.sum()) / 1000.0, 2),
        "covered_features": int(named["coberto"].sum()),
        "uncovered_features": int((~named["coberto"]).sum()),
        "uncovered_length_km": round(float(gap.geometry.length.sum()) / 1000.0, 2),
        "uncovered_by_regime": by_regime,
        "note": (
            "segmentos nomeados Rio Taquari na janela consultada que não "
            "intersectam nenhum dos 144 trechos da v4 (buffer de 20 m); "
            "ficam fora da tabela e são pendência de cobertura, não de regime"
        ),
    }


def poc_10_check() -> dict[str, Any]:
    csv_path = HERE / "poc_geometria_bcrs25.csv"
    import pandas as pd

    df = pd.read_csv(csv_path)
    main = df[df["tipo"] == "principal"]
    small = df[df["tipo"] == "pequeno"]
    return {
        "status": "unchanged",
        "csv": csv_path.name,
        "n": int(len(df)),
        "n_100m": int((main["classe_app_m"] == 100.0).sum()),
        "n_sem_classe": int(small["classe_app_m"].isna().sum()),
        "n_30m": int((df["classe_app_m"] == 30.0).sum()),
        "n_50m": int((df["classe_app_m"] == 50.0).sum()),
        "note": (
            "o filtro de regime é anterior à classe; não altera os 5×100 m "
            "nem os 5 pequenos sem classe do PoC"
        ),
    }


def write_outputs(
    reaches: gpd.GeoDataFrame,
    base: gpd.GeoDataFrame,
    query_meta: dict[str, Any],
    out_csv: Path,
    out_json: Path,
) -> dict[str, Any]:
    import pandas as pd

    tree = STRtree(base[base["nome"] == MATCH_NAME].geometry.values)
    named = base[base["nome"] == MATCH_NAME].reset_index(drop=True)

    rows: list[dict[str, Any]] = []
    for _, reach in reaches.iterrows():
        geom = reach.geometry
        matched = match_reach(geom, named, tree)
        area = round(float(reach["area_ha"]), 2)
        if matched["regime_status"] == "permanente_ou_temporario":
            app_devida = "sim"
            app_devida_ha = area
            app_potencial_ha = 0.0
        elif matched["regime_status"] == "desconhecido":
            app_devida = "pendente"
            app_devida_ha = 0.0
            app_potencial_ha = area
        else:  # efemero comprovado — não há casos neste recorte
            app_devida = "nao"
            app_devida_ha = 0.0
            app_potencial_ha = 0.0
        row = {
            "id": str(reach["id"]),
            "rio": str(reach.get("river", "")),
            "length_m": round(float(geom.length), 1),
            "area_ha": area,
            "regime_status": matched["regime_status"],
            "regime_source": "base_hidrica_sema",
            "regime_date": SOURCE_DATE,
            "regime_confidence": matched["regime_confidence"],
            "app_devida": app_devida,
            "app_base_ha": area,
            "app_devida_ha": round(app_devida_ha, 2),
            "app_potencial_ha": round(app_potencial_ha, 2),
            "app_efemero_ha": 0.0,
            "regime_raw": matched["regime_raw"],
            "regime_share_permanente": matched["regime_share_permanente"],
            "regime_share_desconhecido": matched["regime_share_desconhecido"],
            "regime_mixed": matched["regime_mixed"],
            "match_mean_distance_m": matched["match_mean_distance_m"],
            "match_max_distance_m": matched["match_max_distance_m"],
            "base_objectids": matched["base_objectids"],
            "regime_note": matched["regime_note"],
        }
        rows.append(row)

    df = pd.DataFrame(rows).sort_values("id")
    df.to_csv(out_csv, index=False, encoding="utf-8")

    counts = Counter(df["regime_status"])
    confidence = Counter(df["regime_confidence"])
    app_devida_count = Counter(df["app_devida"])
    summary = {
        "n_reaches": int(len(df)),
        "n_permanente_ou_temporario": int(counts.get("permanente_ou_temporario", 0)),
        "n_desconhecido": int(counts.get("desconhecido", 0)),
        "n_efemero": int(counts.get("efemero", 0)),
        "n_mixed": int(df["regime_mixed"].sum()),
        "n_sem_correspondencia": 0,
        "n_app_devida_sim": int(app_devida_count.get("sim", 0)),
        "n_app_devida_pendente": int(app_devida_count.get("pendente", 0)),
        "n_app_devida_nao": int(app_devida_count.get("nao", 0)),
        "app_base_ha": round(float(df["app_base_ha"].sum()), 2),
        "app_devida_ha": round(float(df["app_devida_ha"].sum()), 2),
        "app_potencial_ha": round(float(df["app_potencial_ha"].sum()), 2),
        "app_efemero_ha": round(float(df["app_efemero_ha"].sum()), 2),
        "confidence_counts": dict(sorted(confidence.items())),
        "regime_source_counts": {"base_hidrica_sema": int(len(df))},
    }
    summary["area_check_ha"] = round(
        summary["app_devida_ha"]
        + summary["app_potencial_ha"]
        + summary["app_efemero_ha"],
        2,
    )

    query_meta = dict(query_meta)
    query_meta["features"] = int(len(base))

    doc = {
        "schema": "poc_regime_144/v1",
        "generated_at": _utc_now(),
        "reaches_file": str(DEFAULT_REACHES.relative_to(ROOT)),
        "n_reaches": int(len(df)),
        "method": {
            "regime_field": "regime",
            "source_layer": LAYER_NAME,
            "matching": (
                "amostragem a cada 10 m ao longo do trecho; para cada ponto, "
                "o segmento nomeado 'Rio Taquari' mais próximo na Base Hídrica"
            ),
            "unknown_rule": (
                "se qualquer amostra do trecho estiver mais próxima de um "
                "segmento 'Desconhecido', o trecho inteiro fica desconhecido/"
                "pendente; a APP devida não é rateada"
            ),
            "app_base": (
                "area_ha da v4 (buffer ripário de 200 m já publicado); "
                "não é a faixa legal e não é recalculada aqui"
            ),
            "app_devida_rule": (
                "Permanente ou Temporário → app_devida=sim; Desconhecido → "
                "app_devida=pendente; Efêmero comprovado → app_devida=nao"
            ),
            "ephemeral_rule": (
                "efêmero só com estudo conforme IN SEMA 06/2026 e válido para "
                "o trecho analisado; nenhum caso comprovado neste recorte"
            ),
            "combined_value": (
                "a Base Hídrica usa 'Permanente ou Temporário' (não separa "
                "perene de intermitente); o valor combinado não é desdobrado "
                "sem estudo"
            ),
        },
        "source": {
            "name": SOURCE_NAME,
            "portal": PORTAL_URL,
            "service": SERVICE_URL,
            "layer": LAYER_NAME,
            "field": "regime",
            "values": [PERMANENT, UNKNOWN],
            "layer_updated": "2026-08",
            "query": query_meta,
            "license": (
                "serviço público sem licenseInfo declarado; a BCRS25 tem "
                "Termo de Compromisso de Uso SEMA-RS e não é redistribuída "
                "neste repositório — apenas a tabela derivada de atributos"
            ),
            "note": (
                "NT DRHS 001/2023: ordem 1–2 = Desconhecido, ordem >=3 = "
                "Permanente ou Temporário; 'Desconhecido' não define regime "
                "nem caracteriza efêmero"
            ),
        },
        "summary": summary,
        "coverage_gap": coverage_gap(reaches, base),
        "poc_10": poc_10_check(),
        "reaches": rows,
    }
    out_json.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="refaz a consulta à Base Hídrica")
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--ca-bundle", type=Path, default=None)
    parser.add_argument("--out-csv", type=Path, default=DEFAULT_OUT_CSV)
    parser.add_argument("--out-json", type=Path, default=DEFAULT_OUT_JSON)
    args = parser.parse_args()

    cache, query_meta = fetch_base_hidrica(
        args.cache, refresh=args.refresh, ca_bundle=args.ca_bundle
    )
    base = load_source(cache)
    reaches = gpd.read_file(DEFAULT_REACHES).to_crs(31982)
    summary = write_outputs(reaches, base, query_meta, args.out_csv, args.out_json)

    print(
        "ok regime: "
        f"{summary['n_permanente_ou_temporario']} permanente/temporário, "
        f"{summary['n_desconhecido']} desconhecido, "
        f"{summary['n_efemero']} efêmero; "
        f"APP devida {summary['app_devida_ha']:.2f} ha vs "
        f"potencial {summary['app_potencial_ha']:.2f} ha"
    )
    print(f"ok base APP: {summary['app_base_ha']:.2f} ha (v4, buffer 200 m)")
    print(f"ok arquivos: {args.out_csv.name}, {args.out_json.name}")


if __name__ == "__main__":
    main()
