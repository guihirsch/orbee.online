#!/usr/bin/env python3
"""Build da v5-portfolio (ticket #24, Fase 4).

Integra acesso/custo e portfólio à v5-conectividade:

- acesso por trecho: distância à via OSM mais próxima (track, unclassified,
  service, residential) e declive do trecho/caminho (DEM ~30 m);
- custo relativo transparente (unidades de esforço, sem moeda): área
  restaurável × fator de acesso × fator de declive;
- substituição do componente ``cost`` da heurística ``1 - área/25`` pelo custo
  transparente, com os demais componentes e pesos preservados;
- portfólio top-20 sob o orçamento do top-20 individual por escore;
- comparação portfólio × top-20 individual, ablação pareada e gate V17.

A v4 continua ``latest``; v1–v3, v5-geometria, v5-sinal e v5-conectividade não
são reescritas. Sem rede, use ``--synthetic N``. O build real lê o
``field.json`` produzido por ``build_field.py`` (OSM + DEM) no diretório de
saída ou em ``--field``.

Uso real (depois de gerar o field.json do piloto):

    /tmp/atesto-v5-venv/bin/python backend/jobs/build_field.py \
      --basin taquari --version v5-portfolio
    /tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_portfolio.py \
      --basin taquari --publish

Uso sintético (contrato, sem rede/geo):

    python backend/jobs/build_v5_portfolio.py --synthetic 24 --seed 7 \
      --out /tmp/v5portfolio/taquari/v5-portfolio
"""

from __future__ import annotations

import argparse
import datetime as dt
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

import build_v5_connectivity as conn  # noqa: E402
from app.services.v5_portfolio import (  # noqa: E402
    ACCESS_SEARCH_M,
    ADJACENCY_BONUS,
    MAX_ITEMS,
    METHOD,
    METHODS_VERSION,
    PORTFOLIO_METHOD,
    SOURCE_VERSION,
    VERSION,
    assert_portfolio_coverage_consistent,
    build_access_cost_rows,
    json_safe,
    optimize_portfolio,
    portfolio_ablation_summary,
    portfolio_coverage,
    portfolio_metadata,
)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Build v5-portfolio (ticket #24)")
    p.add_argument("--basin", default="taquari")
    p.add_argument("--out", default=None)
    p.add_argument("--source-version", default=SOURCE_VERSION)
    p.add_argument("--field", default=None,
                   help="field.json com OSM/DEM (default: <out>/field.json)")
    p.add_argument("--synthetic", type=int, default=0, metavar="N")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--hand-threshold", type=float, default=5.0,
                   help="herdado do build sintético da v5-geometria")
    p.add_argument("--radii", nargs="+", type=int, default=[1000, 5000],
                   help="herdado do synthetic da v5-conectividade")
    p.add_argument("--min-fragment-ha", type=float, default=1.0)
    p.add_argument("--edge-distance-m", type=float, default=500.0)
    p.add_argument("--mapbiomas-year", type=int, default=2025)
    p.add_argument("--bbox-margin-km", type=float, default=6.0,
                   help="herdado do synthetic da v5-conectividade")
    p.add_argument("--max-items", type=int, default=MAX_ITEMS)
    p.add_argument("--adjacency-bonus", type=float, default=ADJACENCY_BONUS)
    p.add_argument("--access-max-m", type=float, default=ACCESS_SEARCH_M)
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


def _base_reach(feature: dict) -> dict:
    p = feature.get("properties") or {}
    reach = dict(p)
    reach["id"] = p["id"]
    reach["river_key"] = p.get("river") or "?"
    reach["geometry"] = feature["geometry"]
    return reach


def _field_path(args, out: Path) -> Path:
    if args.field:
        return Path(args.field)
    return out / "field.json"


def _load_field(args, out: Path) -> dict:
    path = _field_path(args, out)
    if not path.is_file():
        raise SystemExit(
            f"field.json ausente: {path}. Gere o acesso/declive antes do "
            "portfólio com:\n"
            f"  python backend/jobs/build_field.py --basin {args.basin} "
            f"--version {VERSION}"
        )
    return json.loads(path.read_text())


def _apply_cost(reaches, field_doc, args):
    """Calcula acesso/custo, substitui o componente e desloca o CI."""
    rows = build_access_cost_rows(
        reaches, field_doc, access_search_m=args.access_max_m)
    by_id = {r["id"]: r for r in rows}
    for reach in reaches:
        row = by_id[reach["id"]]
        old_cost = (reach.get("components") or {}).get("cost")
        reach["access_v5"] = row["access"]
        reach["cost_v5"] = row["cost"]
        reach["cost_component"] = row["cost"]["component"]
        if old_cost is not None:
            delta = 0.05 * (
                float(row["cost"]["component"]) - float(old_cost))
            ci = reach.get("score_ci")
            if isinstance(ci, (list, tuple)) and len(ci) >= 2:
                reach["score_ci"] = [
                    round(_clamp01(float(ci[0]) + delta), 4),
                    round(_clamp01(float(ci[1]) + delta), 4),
                ]
    return rows


def _synthetic_field(reaches, args) -> dict:
    rng = random.Random(int(args.seed) + 24)
    distances = [60, 180, 420, 900, 1800, 3200, 6500]
    reach_slopes = [1.0, 3.5, 5.0, 9.0, 14.0, 22.0]
    access_slopes = [0.5, 2.0, 4.0, 7.0]
    highways = ["track", "unclassified", "service", "residential"]
    out = {}
    for i, reach in enumerate(reaches):
        base = distances[i % len(distances)] + rng.randint(-15, 15)
        distance = max(0.0, float(base))
        highway = highways[i % len(highways)]
        centroid = list(reach.get("centroid") or [0.0, 0.0])
        point = [round(centroid[0] + 0.001, 6),
                 round(centroid[1] + 0.001, 6)]
        slope_pct = round(reach_slopes[i % len(reach_slopes)], 2)
        access_pct = round(access_slopes[i % len(access_slopes)], 2)
        out[reach["id"]] = {
            "coords": {
                "centroid": centroid,
                "start": centroid,
                "middle": centroid,
                "end": centroid,
            },
            "access": {
                "distance_m": round(distance, 1),
                "centroid_distance_m": round(distance + 25.0, 1),
                "min_distance_m": round(distance, 1),
                "highway": highway,
                "highway_label": highway,
                "name": None,
                "osm_id": 1000 + i,
                "point": point,
                "snap": centroid,
                "walk_geometry": [centroid, point],
                "slope": {
                    "status": "ok",
                    "median_pct": access_pct,
                    "mean_pct": access_pct,
                    "max_pct": round(access_pct * 1.5, 2),
                    "class": (
                        "plano" if access_pct < 3
                        else "suave" if access_pct < 8 else "ingreme"),
                    "length_m": round(distance, 1),
                    "elevation_start_m": 10.0,
                    "elevation_end_m": 10.0 + access_pct,
                    "source": "dem_30m",
                },
            },
            "slope": {
                "status": "ok",
                "median_pct": slope_pct,
                "mean_pct": slope_pct,
                "max_pct": round(slope_pct * 1.4, 2),
                "class": (
                    "plano" if slope_pct < 3
                    else "suave" if slope_pct < 8 else "ingreme"),
                "n_samples": 20,
                "step_m": 25.0,
                "source": "dem_30m",
            },
            "place": None,
            "municipality": None,
            "protected_areas": [],
        }
    return {
        "schema_version": 1,
        "kind": "orbee-field-mode",
        "basin": args.basin,
        "version": VERSION,
        "methods_version": METHODS_VERSION,
        "sources": {
            "osm": {
                "url": "https://www.openstreetmap.org",
                "license": "ODbL 1.0",
                "attribution": "© OpenStreetMap contributors (ODbL 1.0)",
                "classes": ["track", "unclassified", "service", "residential"],
            },
            "dem": {
                "name": "sintético (contrato)",
                "url": "synthetic",
                "license": "CC-BY 4.0",
                "attribution": "DEM sintético (contrato)",
                "zoom": 13,
                "status": "synthetic",
            },
        },
        "methods": {
            "access": {"max_search_m": args.access_max_m},
            "slope": {"source": "DEM ~30 m sintético"},
        },
        "counts": {
            "reaches": len(out),
            "with_access": len(out),
            "with_place": 0,
            "with_protected_area": 0,
            "with_slope": len(out),
        },
        "reaches": out,
    }


def _portfolio_text() -> str:
    return (
        "Custo/acesso e portfólio (v5-portfolio, ticket #24).\n"
        "- Acesso: via OSM mais próxima (track/unclassified/service/"
        "residential) e declive do trecho e do caminho (DEM ~30 m).\n"
        "- Custo: unidades relativas de esforço, sem moeda e sem tabela "
        "real; restore_ha × fator de acesso × fator de declive. O "
        "componente cost = 1 - min(1, custo/referência), maior = mais "
        "barato; a referência é o p90 da própria versão (heurística).\n"
        "- O componente cost substitui a heurística 1 - área/25; os demais "
        "componentes, pesos e bandas são os da v5-conectividade.\n"
        "- Portfólio top-20 sob o orçamento do top-20 individual: "
        "benefício = área restaurável + área ponderada por conectividade e "
        "proximidade de fragmento; bônus de 10% para trechos adjacentes no "
        "mesmo rio. Otimização gulosa + busca local, não ótimo global.\n"
        "- Sem tabela de custo real, não há orçamento executável; sem campo, "
        "portfólio e custo são hipóteses de planejamento, não acurácia."
    )


def _score_and_publish(reaches, *, args, source_fc, source_methods,
                       source_manifest, source_summary, source_coverage,
                       source_ablation, field_doc, built_at=None):
    from app.services.bands import (
        ABSOLUTE_CUTOFFS, BAND_METHOD, BAND_METHOD_ABSOLUTE, BAND_ORDER,
        BAND_SHARES, assign_bands, band_metadata,
    )
    from app.services.reaches_service import score_all, to_geojson
    from app.services.sensitivity import (
        annotate_rank_stability, sensitivity_metadata, sensitivity_report,
    )

    rows = _apply_cost(reaches, field_doc, args)
    scored = score_all(reaches, bootstrap_seed=args.seed)
    # O CI herdado é deslocado pelo delta determinístico do custo; o
    # arredondamento a 4 casas pode deixar o escore pontual 1e-4 fora do
    # intervalo. Inclui o ponto no CI sem mexer na largura de forma
    # material (o rótulo de confiança já foi calculado com a largura
    # publicada).
    for reach in scored:
        ci = reach.get("score_ci")
        score = reach.get("score")
        if (isinstance(ci, (list, tuple)) and len(ci) >= 2
                and isinstance(score, (int, float))):
            lo = min(float(ci[0]), float(score))
            hi = max(float(ci[1]), float(score))
            reach["score_ci"] = [round(lo, 4), round(hi, 4)]
    cutoffs = assign_bands(scored)
    sensitivity = sensitivity_report(scored, seed=args.seed)
    annotate_rank_stability(scored, sensitivity)

    scored_by_id = {r["id"]: r for r in scored}
    for row in rows:
        target = scored_by_id[row["id"]]
        row["score"] = round(float(target.get("score") or 0.0), 4)
        row["band"] = target.get("band")
        row["confidence"] = target.get("confidence")

    result = optimize_portfolio(
        rows,
        budget_units=None,
        max_items=args.max_items,
        adjacency_bonus=args.adjacency_bonus,
    )
    selected = {item["id"]: item for item in result["selected"]}
    selected_value = float(result["portfolio"].get("value") or 0.0)
    rows_by_id = {row["id"]: row for row in rows}
    for row in rows:
        item = selected.get(row["id"])
        row["portfolio_v5"] = {
            "method": PORTFOLIO_METHOD,
            "selected": bool(item),
            "rank": None if item is None else int(item["rank"]),
            "budget_units": result["budget"]["units"],
            "cost_units": row["cost"]["cost_units"],
            "benefit_ha": row["benefit_ha"],
            "connectivity_benefit_ha": row["connectivity_benefit_ha"],
            "value_share": (
                round(float(row["benefit_ha"]) / selected_value, 6)
                if item and selected_value > 0 else None
            ),
            "note": (
                "portfólio heurístico sob o orçamento do top-20 individual; "
                "não é ótimo global"
            ),
        }

    fc = to_geojson(scored)
    for feature in fc["features"]:
        p = feature["properties"]
        target = scored_by_id.get(p.get("id"))
        row = rows_by_id.get(p.get("id"))
        if target is None or row is None:
            continue
        p["connectivity_v5"] = target.get("connectivity_v5")
        p["connectivity_component"] = target.get("connectivity_component")
        p["geometry_v5"] = target.get("geometry_v5")
        p["geometry_source"] = target.get("geometry_source")
        p["width_m"] = target.get("width_m")
        p["buffer_m"] = target.get("buffer_m")
        p["buffer_area_ha"] = target.get("buffer_area_ha")
        p["legal_app"] = target.get("legal_app")
        p["ana"] = target.get("ana")
        p["signal_v5"] = target.get("signal_v5")
        p["signal_observations"] = target.get("signal_observations")
        p["access_v5"] = row["access"]
        p["cost_v5"] = row["cost"]
        p["cost_component"] = row["cost"]["component"]
        p["portfolio_v5"] = row["portfolio_v5"]
        p["portfolio_selected"] = bool(row["portfolio_v5"]["selected"])

    source_by_id = {
        f["properties"].get("id"): f["properties"]
        for f in (source_fc.get("features") or [])
    }
    pairs = []
    for reach in scored:
        ref = source_by_id.get(reach["id"])
        if not ref:
            continue
        pairs.append({
            "id": reach["id"],
            "v5_conectividade_score": ref.get("score"),
            "v5_portfolio_score": reach["score"],
            "v5_conectividade_band": ref.get("band"),
            "v5_portfolio_band": reach["band"],
            "v5_conectividade_confidence": ref.get("confidence"),
            "v5_portfolio_confidence": reach.get("confidence"),
            "v5_conectividade_components": ref.get("components"),
            "v5_portfolio_components": reach.get("components"),
        })
    ablation = portfolio_ablation_summary(
        pairs, top_k=min(20, len(pairs)))

    portfolio_cov = portfolio_coverage(
        rows, result, field_doc=field_doc,
        source_version=args.source_version,
    )
    assert_portfolio_coverage_consistent(portfolio_cov)
    coverage = dict(source_coverage or {})
    coverage["portfolio"] = portfolio_cov
    coverage["limitations"] = list(coverage.get("limitations") or []) + [
        item for item in portfolio_cov.get("limitations") or []
        if item not in (coverage.get("limitations") or [])
    ]
    if args.synthetic:
        coverage["synthetic"] = True
        portfolio_cov["sources"]["dem"]["status"] = "synthetic"
        portfolio_cov["sources"]["osm"]["queried_at"] = None

    bands = {label: 0 for label in BAND_ORDER}
    for reach in scored:
        bands[reach["band"]] = bands.get(reach["band"], 0) + 1
    confidence_counts = {"low": 0, "medium": 0, "high": 0}
    for reach in scored:
        if reach.get("confidence") in confidence_counts:
            confidence_counts[reach["confidence"]] += 1

    portfolio_summary = result["portfolio"]
    individual_summary = result["individual_top20"]
    summary = {
        "basin": args.basin,
        "version": VERSION,
        "n_reaches": len(scored),
        "bands": bands,
        "band_counts": bands,
        "band_method": BAND_METHOD,
        "confidence_counts": confidence_counts,
        "score_mean": round(
            sum(float(r["score"]) for r in scored) / max(len(scored), 1), 4),
        "frac_critical_reaches": round(
            sum(1 for r in scored if r["band"] in ("Urgente", "Alta"))
            / max(len(scored), 1), 4),
        "portfolio": {
            "n_selected": portfolio_summary["n"],
            "budget_units": result["budget"]["units"],
            "cost_units": portfolio_summary["cost_units"],
            "restore_ha": portfolio_summary["restore_ha"],
            "value": portfolio_summary["value"],
            "benefit_per_cost": portfolio_summary["benefit_per_cost"],
            "n_adjacent_pairs": portfolio_summary["n_adjacent_pairs"],
            "n_with_fragment_500m": portfolio_summary["n_with_fragment_500m"],
            "individual_top20": {
                "n": individual_summary["n"],
                "cost_units": individual_summary["cost_units"],
                "restore_ha": individual_summary["restore_ha"],
                "value": individual_summary["value"],
                "benefit_per_cost": individual_summary["benefit_per_cost"],
                "n_adjacent_pairs": individual_summary["n_adjacent_pairs"],
                "n_with_fragment_500m": individual_summary[
                    "n_with_fragment_500m"],
            },
            "gain": result["gain"],
            "n_with_access": portfolio_cov["summary"]["n_with_access"],
            "n_with_slope": portfolio_cov["summary"]["n_with_slope"],
            "access_distance_m_median": portfolio_cov["summary"][
                "access_distance_m_median"],
        },
        "ablation": {
            "method": ablation["method"],
            "n_pairs": ablation["n_pairs"],
            "mean_delta": ablation["score"]["mean_delta"],
            "spearman": ablation["rank"]["spearman"],
            "top_k_overlap": ablation["top_k_overlap"],
            "cost_component_mean_delta": ablation["components_delta"].get(
                "cost"),
        },
        "connectivity": (source_summary or {}).get("connectivity"),
        "connectivity_ablation": (source_summary or {}).get("ablation"),
        "coverage": {
            "basin_area_km2": (source_coverage or {}).get("summary", {}).get(
                "basin_area_km2"),
            "pilot_fraction_of_basin": (source_coverage or {}).get(
                "summary", {}).get("pilot_fraction_of_basin"),
            "scored_fraction": (source_coverage or {}).get(
                "summary", {}).get("scored_fraction"),
        },
    }
    if args.synthetic:
        summary["synthetic"] = True

    meta = portfolio_metadata(
        reference_units=rows[0]["cost"]["reference_units"],
        access_search_m=args.access_max_m,
        max_items=args.max_items,
        adjacency_bonus=args.adjacency_bonus,
        source_version=args.source_version,
    )
    if args.synthetic:
        meta["cost"]["currency"] = None
        meta["cost"]["real_table"] = False
        meta["sources"]["dem"]["status"] = "synthetic"

    methods = {
        **source_methods,
        "methods_version": METHODS_VERSION,
        "weights": {"severity": 0.35, "no_regen": 0.25,
                    "connectivity": 0.2, "risk": 0.15, "cost": 0.05},
        "text": (source_methods.get("text") or "") + "\n\n"
                + _portfolio_text(),
        "band_method": BAND_METHOD,
        "band_shares": dict(BAND_SHARES),
        "band_cutoffs": cutoffs,
        "band_method_absolute": BAND_METHOD_ABSOLUTE,
        "band_cutoffs_absolute": dict(ABSOLUTE_CUTOFFS),
        "bands": band_metadata(cutoffs),
        "sensitivity": sensitivity_metadata(sensitivity),
        "portfolio": meta,
        "portfolio_coverage": portfolio_cov["summary"],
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
        "portfolio": meta,
        "portfolio_coverage": portfolio_cov["summary"],
        "ablation": source_ablation,
        "connectivity_ablation": source_ablation,
        "portfolio_ablation": ablation,
        "files": ["reaches.geojson", "summary.json", "methods.json",
                  "manifest.json", "coverage.json", "ablation.json",
                  "portfolio.json", "portfolio_ablation.json"],
    }
    portfolio_doc = {
        "basin": args.basin,
        "version": VERSION,
        "source_version": args.source_version,
        "built_at": manifest["built_at"],
        "synthetic": bool(args.synthetic),
        "portfolio_method": PORTFOLIO_METHOD,
        "reference_units": meta["cost"]["reference_units"],
        "cost": meta["cost"],
        "sources": portfolio_cov["sources"],
        **result,
        "method": METHOD,
        "limitations": portfolio_cov["limitations"],
    }
    return {
        "fc": fc,
        "summary": summary,
        "methods": methods,
        "manifest": manifest,
        "coverage": coverage,
        "ablation": source_ablation,
        "portfolio_ablation": ablation,
        "portfolio": portfolio_doc,
        "scored": scored,
        "rows": rows,
    }


def run_synthetic(args):
    source_reaches, base_coverage, forest, fragments, edges, image_info, \
        source_fc = conn.run_synthetic(args)
    built_at = "2026-11-30T00:00:00+00:00"
    conn_result = conn._score_and_publish(
        source_reaches,
        args=args,
        source_fc=source_fc,
        source_coverage=base_coverage,
        image_info=image_info,
        built_at=built_at,
    )
    field_doc = _synthetic_field(conn_result["scored"], args)
    return {
        "reaches": conn_result["scored"],
        "source_fc": conn_result["fc"],
        "source_methods": conn_result["methods"],
        "source_manifest": conn_result["manifest"],
        "source_summary": conn_result["summary"],
        "source_coverage": conn_result["coverage"],
        "source_ablation": conn_result["ablation"],
        "field_doc": field_doc,
        "built_at": built_at,
    }


def run_real(args, out: Path):
    source_dir = (REPO_ROOT / "backend" / "data" / "basins" / args.basin
                  / args.source_version)
    if not (source_dir / "reaches.geojson").is_file():
        raise SystemExit(f"fonte ausente: {source_dir / 'reaches.geojson'}")
    source_fc = _load(source_dir, "reaches.geojson")
    source_methods = (
        _load(source_dir, "methods.json")
        if (source_dir / "methods.json").is_file() else {})
    source_manifest = (
        _load(source_dir, "manifest.json")
        if (source_dir / "manifest.json").is_file() else {})
    source_summary = (
        _load(source_dir, "summary.json")
        if (source_dir / "summary.json").is_file() else {})
    source_coverage = (
        _load(source_dir, "coverage.json")
        if (source_dir / "coverage.json").is_file() else {})
    source_ablation = (
        _load(source_dir, "ablation.json")
        if (source_dir / "ablation.json").is_file() else {})
    field_doc = _load_field(args, out)
    reaches = [_base_reach(f) for f in source_fc.get("features", [])]
    if not reaches:
        raise SystemExit("nenhum trecho na v5-conectividade")
    return {
        "reaches": reaches,
        "source_fc": source_fc,
        "source_methods": source_methods,
        "source_manifest": source_manifest,
        "source_summary": source_summary,
        "source_coverage": source_coverage,
        "source_ablation": source_ablation,
        "field_doc": field_doc,
        "built_at": None,
    }


def _publish(args, out: Path):
    pub_dir = Path(args.publish_dir) if args.publish_dir else (
        REPO_ROOT / "frontend" / "public" / "data" / "basins" / args.basin
        / VERSION
    )
    pub_dir.mkdir(parents=True, exist_ok=True)
    names = ("reaches.geojson", "summary.json", "methods.json",
             "manifest.json", "coverage.json", "ablation.json",
             "portfolio_ablation.json", "portfolio.json", "field.json",
             "validation.json")
    for name in names:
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
        source = run_synthetic(args)
    else:
        source = run_real(args, out)

    result = _score_and_publish(
        source["reaches"],
        args=args,
        source_fc=source["source_fc"],
        source_methods=source["source_methods"],
        source_manifest=source["source_manifest"],
        source_summary=source["source_summary"],
        source_coverage=source["source_coverage"],
        source_ablation=source["source_ablation"],
        field_doc=source["field_doc"],
        built_at=source["built_at"],
    )
    tmp = Path(tempfile.mkdtemp(prefix="build_v5_portfolio_"))
    try:
        (tmp / "reaches.geojson").write_text(
            json.dumps(json_safe(result["fc"]), ensure_ascii=False) + "\n")
        for name, key in (
                ("summary.json", "summary"),
                ("methods.json", "methods"),
                ("manifest.json", "manifest"),
                ("coverage.json", "coverage"),
                ("ablation.json", "ablation"),
                ("portfolio_ablation.json", "portfolio_ablation"),
                ("portfolio.json", "portfolio")):
            _write_json(tmp / name, result[key])
        if source["field_doc"]:
            _write_json(tmp / "field.json", source["field_doc"])
        if out.exists():
            shutil.rmtree(out)
        shutil.move(str(tmp), str(out))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"OK: {result['summary']['n_reaches']} trechos, portfólio "
        f"{result['summary']['portfolio']['n_selected']} → {out}", args.quiet)
    if args.publish:
        _publish(args, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
