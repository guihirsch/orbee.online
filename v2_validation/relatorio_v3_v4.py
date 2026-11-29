#!/usr/bin/env python3
"""Gera a evidência machine-readable do relatório v3→v4 (ticket #11).

Artefato versionado: v2_validation/evidencias/taquari_v3_v4_impacto.json.
O relatório narrativo (v2_validation/relatorio_v3_v4.md) cita estes números.
Uso (da raiz do repo):

    /tmp/orbee-jobs/bin/python v2_validation/relatorio_v3_v4.py

Lê os GeoJSONs v3/v4, o methods.json, o validation.json e o crosscheck.json
publicados; não faz rede.
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

V3 = REPO / "backend" / "data" / "basins" / "taquari" / "v3"
V4 = REPO / "backend" / "data" / "basins" / "taquari" / "v4"
OUT = REPO / "v2_validation" / "evidencias" / "taquari_v3_v4_impacto.json"


def load(path: Path):
    return json.loads(path.read_text())


def mean(values):
    return round(statistics.mean(values), 4)


def quantiles(values):
    ordered = sorted(values)
    n = len(ordered)

    def at(p):
        if n == 1:
            return ordered[0]
        idx = (n - 1) * p
        lo = int(idx)
        hi = min(lo + 1, n - 1)
        return ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo)

    return {
        "min": round(ordered[0], 4),
        "p10": round(at(0.10), 4),
        "p25": round(at(0.25), 4),
        "median": round(at(0.50), 4),
        "p75": round(at(0.75), 4),
        "p90": round(at(0.90), 4),
        "max": round(ordered[-1], 4),
    }


def ranks(props, ids):
    order = sorted(ids, key=lambda i: (-props[i]["score"], i))
    return {rid: pos + 1 for pos, rid in enumerate(order)}


def confidence_label(n_cenas_min, valid_fraction, width, valid_cut=0.6):
    if n_cenas_min < 3 or valid_fraction < valid_cut or width > 0.10:
        return "low"
    if valid_fraction < 0.75 or width > 0.08:
        return "medium"
    return "high"


def verdict(n_fail, n_warn):
    return "FAIL" if n_fail else ("PASS_WITH_WARNS" if n_warn else "PASS")


def main() -> None:
    from app.services.bands import band_for_score

    v3_doc = load(V3 / "reaches.geojson")
    v4_doc = load(V4 / "reaches.geojson")
    v3 = {f["properties"]["id"]: f["properties"] for f in v3_doc["features"]}
    v4 = {f["properties"]["id"]: f["properties"] for f in v4_doc["features"]}
    ids = sorted(v3)
    assert set(ids) == set(v4), "ids v3/v4 divergem"

    methods_v3 = load(V3 / "methods.json")
    methods = load(V4 / "methods.json")
    manifest = load(V4 / "manifest.json")
    summary_v3 = load(V3 / "summary.json")
    summary = load(V4 / "summary.json")
    validation = load(V4 / "validation.json")
    crosscheck = load(V4 / "crosscheck.json")
    cutoffs = methods["band_cutoffs"]

    r3, r4 = ranks(v3, ids), ranks(v4, ids)
    top3 = {rid for rid in ids if r3[rid] <= 20}
    top4 = {rid for rid in ids if r4[rid] <= 20}

    # Spearman sem depender de scipy no runtime do relatório.
    d2 = sum((r3[rid] - r4[rid]) ** 2 for rid in ids)
    n = len(ids)
    spearman = round(1 - 6 * d2 / (n * (n * n - 1)), 4)

    deltas = [round(v4[i]["score"] - v3[i]["score"], 4) for i in ids]
    scores3 = [v3[i]["score"] for i in ids]
    scores4 = [v4[i]["score"] for i in ids]

    migration = Counter((v3[i]["band"], v4[i]["band"]) for i in ids)
    confidence_counts = Counter(v4[i]["confidence"] for i in ids)

    vf = [v4[i]["valid_fraction"] for i in ids]
    widths = [v4[i]["score_ci"][1] - v4[i]["score_ci"][0] for i in ids]
    n_cenas = [v4[i]["n_cenas_min"] for i in ids]
    triggers = {
        "n_cenas_min_lt_3": sum(x < 3 for x in n_cenas),
        "valid_fraction_lt_0.60": sum(x < 0.60 for x in vf),
        "ci_width_gt_0.10": sum(x > 0.10 for x in widths),
    }
    combos = Counter()
    for i in ids:
        hit = []
        if v4[i]["n_cenas_min"] < 3:
            hit.append("n_cenas_min")
        if v4[i]["valid_fraction"] < 0.60:
            hit.append("valid_fraction")
        if v4[i]["score_ci"][1] - v4[i]["score_ci"][0] > 0.10:
            hit.append("ci_width")
        combos["+".join(hit) or "nenhum"] += 1

    alt_cutoffs = {}
    for cut in (0.60, 0.55, 0.50, 0.45, 0.40):
        alt_cutoffs[f"{cut:.2f}"] = dict(
            Counter(
                confidence_label(
                    v4[i]["n_cenas_min"], v4[i]["valid_fraction"],
                    v4[i]["score_ci"][1] - v4[i]["score_ci"][0], cut,
                )
                for i in ids
            )
        )

    # Efeito de pegada/janela (mesma estação): v3 2025 no quadrado vs v4
    # 2025/2026 no buffer.
    footprint = {}
    for key in ("ndvi_mean", "frac_critico", "frac_moderado", "frac_validos"):
        footprint[key] = {
            "v3_regen_2025_quadrado": mean(
                [v3[i]["stats_regen"].get(key, 0) for i in ids]),
            "v4_regen_2025_buffer": mean(
                [v4[i]["stats_regen_2025"].get(key, 0) for i in ids]),
            "v4_regen_2026_buffer": mean(
                [v4[i]["stats_regen"].get(key, 0) for i in ids]),
        }

    # Contrafactual da baseline: mesmas stats v4, referência pré (legado).
    from app.services.reaches_service import score_reach

    legacy = [
        score_reach(
            v4[i]["stats_pre"], v4[i]["stats_pos"], v4[i]["stats_regen"],
            reach_area_ha=v4[i]["area_ha"],
        )
        for i in ids
    ]
    baseline_effect = {
        "score_mean_pre_ref": mean([r["score"] for r in legacy]),
        "score_mean_baseline_ref": mean([v4[i]["score"] for i in ids]),
        "score_delta_mean": round(
            mean([v4[i]["score"] for i in ids])
            - mean([r["score"] for r in legacy]), 4),
        "no_regen_mean_pre_ref": mean(
            [r["components"]["no_regen"] for r in legacy]),
        "no_regen_mean_baseline_ref": mean(
            [v4[i]["components"]["no_regen"] for i in ids]),
        "risk_mean_pre_ref": mean(
            [r["components"]["risk"] for r in legacy]),
        "risk_mean_baseline_ref": mean(
            [v4[i]["components"]["risk"] for i in ids]),
    }

    component_means = {}
    for comp in ("severity", "no_regen", "connectivity", "risk", "cost"):
        component_means[comp] = {
            "v3": mean([v3[i]["components"][comp] for i in ids]),
            "v4": mean([v4[i]["components"][comp] for i in ids]),
            "delta": round(
                mean([v4[i]["components"][comp] for i in ids])
                - mean([v3[i]["components"][comp] for i in ids]), 4),
        }

    sensitivity = validation.get("sensitivity") or {}
    stability = {r["id"]: r for r in sensitivity.get("reaches", [])}

    top20 = []
    for rid in sorted(ids, key=lambda i: r4[i])[:20]:
        p = v4[rid]
        top20.append({
            "rank_v4": r4[rid],
            "rank_v3": r3[rid],
            "rank_delta": r3[rid] - r4[rid],
            "id": rid,
            "score_v4": p["score"],
            "score_v3": v3[rid]["score"],
            "score_delta": round(p["score"] - v3[rid]["score"], 4),
            "band_v4": p["band"],
            "band_v3": v3[rid]["band"],
            "band_reason": p.get("band_reason"),
            "confidence": p["confidence"],
            "score_ci": p["score_ci"],
            "n_cenas_min": p["n_cenas_min"],
            "valid_fraction": p["valid_fraction"],
            "rank_stability": stability.get(rid, {}).get("rank_stability"),
            "rank_unstable": stability.get(rid, {}).get("rank_unstable"),
        })

    gates = {}
    for gate in validation["gates"]:
        subset = [c for c in validation["checks"] if c["gate"] == gate]
        gates[gate] = {
            "n_checks": len(subset),
            "n_fail": sum(1 for c in subset if c["status"] == "FAIL"),
            "n_warn": sum(1 for c in subset if c["status"] == "WARN"),
            "n_pass": sum(1 for c in subset if c["status"] == "PASS"),
            "verdict": verdict(
                sum(1 for c in subset if c["status"] == "FAIL"),
                sum(1 for c in subset if c["status"] == "WARN"),
            ),
        }

    v7 = crosscheck
    v7_reaches = v7.get("reaches", [])
    v7_counts = Counter(r.get("status") for r in v7_reaches)
    v7_stats = {
        "window": v7.get("window"),
        "window_source": v7.get("window_source"),
        "mask_method": v7.get("mask_method"),
        "n_reaches": len(v7_reaches),
        "n_pass": v7_counts.get("PASS", 0),
        "n_warn": v7_counts.get("WARN", 0),
        "n_fail": v7_counts.get("FAIL", 0),
        "rank_corr_spearman": v7.get("rank_corr_spearman"),
        "bias_median_delta": v7.get("bias_median_delta"),
        "n_scenes_window": (v7.get("availability") or {}).get(
            "n_scenes_window"),
        "scene_ids": (v7.get("availability") or {}).get("scene_ids", []),
        "cbers_scene_count_distribution": dict(
            Counter(r.get("cbers_n_cenas") for r in v7_reaches
                    if isinstance(r.get("cbers_n_cenas"), int))),
        "delta_ndvi_mean_range": [
            min(r["delta_ndvi_mean"] for r in v7_reaches
                if isinstance(r.get("delta_ndvi_mean"), (int, float))),
            max(r["delta_ndvi_mean"] for r in v7_reaches
                if isinstance(r.get("delta_ndvi_mean"), (int, float))),
        ],
        "delta_frac_critico_range": [
            min(r["delta_frac_critico"] for r in v7_reaches
                if isinstance(r.get("delta_frac_critico"), (int, float))),
            max(r["delta_frac_critico"] for r in v7_reaches
                if isinstance(r.get("delta_frac_critico"), (int, float))),
        ],
    }

    point_bands = Counter(band_for_score(v4[i]["score"], cutoffs) for i in ids)
    reaches = []
    for rid in ids:
        p = v4[rid]
        reaches.append({
            "id": rid,
            "score_v3": v3[rid]["score"],
            "score_v4": p["score"],
            "score_delta": round(p["score"] - v3[rid]["score"], 4),
            "rank_v3": r3[rid],
            "rank_v4": r4[rid],
            "rank_delta": r3[rid] - r4[rid],
            "band_v3": v3[rid]["band"],
            "band_v4": p["band"],
            "band_reason": p.get("band_reason"),
            "confidence": p["confidence"],
            "score_ci": p["score_ci"],
            "n_cenas_min": p["n_cenas_min"],
            "valid_fraction": p["valid_fraction"],
            "rank_stability": stability.get(rid, {}).get("rank_stability"),
            "rank_unstable": stability.get(rid, {}).get("rank_unstable", False),
            "top20_v4": rid in top4,
        })

    doc = {
        "basin": "taquari",
        "from_version": "v3",
        "to_version": "v4",
        "source": {
            "v3_built_at": load(V3 / "manifest.json").get("built_at"),
            "v4_built_at": manifest.get("built_at"),
            "validation_validated_at": validation.get("validated_at"),
            "methods_version": methods.get("methods_version"),
        },
        "summary": {
            "n_reaches": n,
            "score": {
                "v3": {
                    "mean": mean(scores3),
                    "min": min(scores3),
                    "max": max(scores3),
                },
                "v4": {
                    "mean": mean(scores4),
                    "min": min(scores4),
                    "max": max(scores4),
                },
                "delta_mean": mean(deltas),
                "delta_median": round(statistics.median(deltas), 4),
                "delta_min": min(deltas),
                "delta_max": max(deltas),
                "n_up": sum(d > 0 for d in deltas),
                "n_down": sum(d < 0 for d in deltas),
                "n_abs_gt_0.10": sum(abs(d) > 0.10 for d in deltas),
            },
            "rank": {
                "spearman_v3_v4": spearman,
                "top20_overlap": len(top3 & top4),
                "top20_entered": sorted(top4 - top3),
                "top20_left": sorted(top3 - top4),
            },
            "bands": {
                "v3": dict(sorted(Counter(v3[i]["band"] for i in ids).items())),
                "v4_point": dict(sorted(point_bands.items())),
                "v4_final": dict(sorted(
                    Counter(v4[i]["band"] for i in ids).items())),
                "v3_summary": summary_v3.get("bands"),
                "v4_summary": summary.get("band_counts"),
                "method_v3": methods_v3.get("band_method", "absolute"),
                "method_v4": methods.get("band_method"),
                "cutoffs_v4": cutoffs,
                "cutoffs_absolute": methods.get("band_cutoffs_absolute"),
                "n_downgraded_ci": sum(
                    1 for i in ids if v4[i].get("band_reason")),
                "migration_v3_to_v4": {
                    f"{a}->{b}": count
                    for (a, b), count in sorted(migration.items())
                },
            },
            "components_mean": component_means,
            "baseline_counterfactual": baseline_effect,
            "footprint_window_effect": footprint,
            "confidence": {
                "counts": dict(confidence_counts),
                "rule": methods.get("confidence"),
                "triggers": triggers,
                "trigger_combinations": dict(sorted(combos.items())),
                "valid_fraction": quantiles(vf),
                "ci_width": quantiles(widths),
                "n_cenas_min": dict(sorted(Counter(n_cenas).items())),
                "alternative_valid_fraction_cutoffs": alt_cutoffs,
                "top20_confidence": dict(Counter(
                    v4[i]["confidence"] for i in top4)),
            },
            "v7": v7_stats,
            "validation": {
                "verdict": validation.get("verdict"),
                "verdicts": validation.get("verdicts"),
                "n_checks": validation.get("n_checks"),
                "n_fail": validation.get("n_fail"),
                "n_warn": validation.get("n_warn"),
                "gates": gates,
            },
            "sensitivity": {
                "top20_overlap_mean": sensitivity.get("top20_overlap_mean"),
                "kendall_tau_mean": sensitivity.get("kendall_tau_mean"),
                "top20_robust": sensitivity.get("top20_robust"),
                "n_rank_unstable": sensitivity.get("n_rank_unstable"),
                "rank_unstable": sensitivity.get("rank_unstable"),
                "rank_stability_threshold": sensitivity.get(
                    "rank_stability_threshold"),
            },
        },
        "top20": top20,
        "reaches": reaches,
    }

    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    print(f"escrito: {OUT}")
    print(f"score {doc['summary']['score']}")
    print(f"rank {doc['summary']['rank']['spearman_v3_v4']} "
          f"top20 overlap {doc['summary']['rank']['top20_overlap']}")
    print("top20:")
    for row in top20:
        print(
            f"| {row['rank_v4']} | `{row['id']}` | {row['score_v4']:.4f} "
            f"| {row['band_v4']} | {row['confidence']} "
            f"| {row['score_ci'][0]:.3f}–{row['score_ci'][1]:.3f} "
            f"| {row['score_v3']:.4f} | {row['rank_v3']} "
            f"| {row['band_v3']} | {row['score_delta']:+.4f} "
            f"| {row['rank_delta']:+d} "
            f"| {row['rank_stability']:.3f} |"
        )
    print("gates:")
    for gate, data in gates.items():
        print(f"| {gate} | {data['n_checks']} | {data['n_pass']} "
              f"| {data['n_warn']} | {data['n_fail']} | {data['verdict']} |")


if __name__ == "__main__":
    main()
