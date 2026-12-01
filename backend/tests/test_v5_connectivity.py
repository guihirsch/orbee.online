"""Ticket #23 — conectividade de paisagem da v5.

Testa as funções puras sobre máscaras sintéticas: fragmentos, vão do grafo,
frações em 1/5 km, distância ao fragmento, normalização do componente e
ablação. Também cobre o override do componente em ``score_reach``/``score_all``
sem tocar no comportamento v1–v5-sinal.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.reaches_service import score_all, score_reach  # noqa: E402
from app.services.v5_connectivity import (  # noqa: E402
    NORMALIZATION_REFERENCES,
    NORMALIZATION_WEIGHTS,
    assert_connectivity_coverage_consistent,
    connectivity_ablation_summary,
    connectivity_coverage,
    connectivity_metadata,
    connectivity_score,
    forest_fragments,
    fragment_edges,
    landscape_metrics,
)


def _grid() -> np.ndarray:
    forest = np.zeros((20, 20), dtype=bool)
    forest[:, 0:10] = True
    forest[14:16, 14:16] = True
    return forest


def _reach_mask() -> np.ndarray:
    mask = np.zeros((20, 20), dtype=bool)
    mask[10, 10] = True
    return mask


def test_fragmentos_minimos_e_conectividade_8():
    forest = np.zeros((6, 6), dtype=bool)
    forest[1:3, 1:3] = True
    forest[4:6, 4:6] = True  # encosta na diagonal no (3,3)? não: gap de 1
    fragments = forest_fragments(forest, pixel_area_m2=100.0,
                                 min_fragment_ha=0.01)
    assert fragments["n_fragments"] == 2
    # 0,05 ha = 5 pixels: as duas manchas de 4 px saem.
    filtered = forest_fragments(forest, pixel_area_m2=100.0,
                                min_fragment_ha=0.05)
    assert filtered["n_fragments"] == 0
    # 8-conectividade: encostar na diagonal funde as manchas.
    forest[3, 3] = True
    diagonal = forest_fragments(forest, pixel_area_m2=100.0,
                                min_fragment_ha=0.01)
    assert diagonal["n_fragments"] == 1
    with pytest.raises(ValueError):
        forest_fragments(forest, pixel_area_m2=0)
    with pytest.raises(ValueError):
        forest_fragments(forest, pixel_area_m2=100.0, min_fragment_ha=0)


def test_aresta_do_grafo_estima_vao_entre_manchas():
    forest = np.zeros((8, 12), dtype=bool)
    forest[1:3, 1:3] = True
    forest[1:3, 8:10] = True
    fragments = forest_fragments(forest, pixel_area_m2=100.0,
                                 min_fragment_ha=0.01)
    edges = fragment_edges(forest, pixel_size_m=10.0, fragments=fragments,
                           max_gap_m=100.0)
    assert len(edges) == 1
    assert 40 <= edges[0]["gap_m"] <= 80
    assert fragment_edges(forest, pixel_size_m=10.0, fragments=fragments,
                          max_gap_m=20.0) == []


def test_metricas_de_paisagem_conferem_a_mao():
    forest = _grid()
    fragments = forest_fragments(forest, pixel_area_m2=100.0 * 100.0,
                                 min_fragment_ha=1.0)
    edges = fragment_edges(forest, pixel_size_m=100.0, fragments=fragments,
                           max_gap_m=1000.0)
    metrics = landscape_metrics(
        forest, _reach_mask(), pixel_size_m=100.0, fragments=fragments,
        edges=edges, edge_distance_m=1000.0,
    )
    # 1 km é um círculo de 315 pixels (152 de floresta); 5 km cobre os 400
    # pixels do grid (204 de floresta).
    assert metrics["forest_fraction_1km"] == pytest.approx(0.4825)
    assert metrics["forest_fraction_5km"] == pytest.approx(0.51)
    assert metrics["distance_to_fragment_m"] == pytest.approx(100.0)
    assert metrics["distance_status"] == "within_search_radius"
    assert metrics["n_fragments_1km"] == 2
    assert metrics["n_fragments_5km"] == 2
    assert metrics["n_edges_5km"] == 1
    assert metrics["n_components_5km"] == 1
    assert metrics["largest_component_share"] == pytest.approx(1.0)
    assert metrics["mean_degree_5km"] == pytest.approx(1.0)
    assert metrics["nearest_fragment"]["area_ha"] == pytest.approx(200.0)
    assert metrics["largest_fragment"]["area_ha"] == pytest.approx(200.0)
    assert metrics["n_pixels_reach"] == 1


def test_metricas_sem_floresta_nao_inventam_fragmento():
    forest = np.zeros((10, 10), dtype=bool)
    reach = np.zeros((10, 10), dtype=bool)
    reach[5, 5] = True
    metrics = landscape_metrics(forest, reach, pixel_size_m=100.0)
    assert metrics["forest_fraction_1km"] == 0.0
    assert metrics["forest_fraction_5km"] == 0.0
    assert metrics["distance_to_fragment_m"] is None
    assert metrics["distance_status"] == "beyond_search_radius"
    assert metrics["n_fragments_1km"] == 0
    assert metrics["n_fragments_5km"] == 0
    assert metrics["n_components_5km"] == 0
    assert metrics["largest_component_share"] == 0.0
    score = connectivity_score(metrics)
    assert score["normalized"]["distance"] == 0.0
    assert score["component"] == 1.0
    with pytest.raises(ValueError):
        landscape_metrics(forest, np.zeros_like(reach), pixel_size_m=100.0)


def test_normalizacao_do_componente_e_declarada():
    metrics = {
        "forest_fraction_1km": 0.25,
        "forest_fraction_5km": 0.30,
        "distance_to_fragment_m": 250.0,
        "largest_component_share": 1.0,
    }
    score = connectivity_score(metrics)
    assert score["normalized"] == {
        "forest_1km": 0.5, "forest_5km": 0.5, "distance": 0.5,
        "graph": 1.0,
    }
    # 0,40*0,5 + 0,30*0,5 + 0,20*0,5 + 0,10*1 = 0,55 → componente 0,45.
    assert score["landscape_connectivity"] == pytest.approx(0.55)
    assert score["component"] == pytest.approx(0.45)
    assert abs(sum(score["weights"].values()) - 1.0) < 1e-9
    assert score["references"] == NORMALIZATION_REFERENCES
    assert score["weights"] == NORMALIZATION_WEIGHTS
    # Saturação: floresta acima da referência não passa de 1; distância
    # acima da referência zera o termo de distância.
    saturated = connectivity_score({
        "forest_fraction_1km": 1.0, "forest_fraction_5km": 1.0,
        "distance_to_fragment_m": 5000.0, "largest_component_share": 2.0,
    })
    assert saturated["normalized"]["forest_1km"] == 1.0
    assert saturated["normalized"]["forest_5km"] == 1.0
    assert saturated["normalized"]["distance"] == 0.0
    assert saturated["normalized"]["graph"] == 1.0
    # Sem distância: pior caso, como se estivesse fora do raio.
    no_distance = connectivity_score({
        "forest_fraction_1km": 0.5, "forest_fraction_5km": 0.6,
        "distance_to_fragment_m": None, "largest_component_share": 1.0,
    })
    assert no_distance["normalized"]["distance"] == 0.0


def test_ablacao_mede_escore_rank_top20_e_componente():
    pairs = []
    for i in range(25):
        ref = round(0.10 + i * 0.03, 4)
        pairs.append({
            "id": f"reach_{i:02d}",
            "v5_sinal_score": ref,
            "v5_conectividade_score": round(ref + 0.10, 4),
            "v5_sinal_band": "Média",
            "v5_conectividade_band": "Média",
            "v5_sinal_confidence": "high",
            "v5_conectividade_confidence": "high",
            "v5_sinal_connectivity": round(0.5 + i * 0.005, 4),
            "v5_conectividade_connectivity": round(0.6 + i * 0.005, 4),
            "v5_sinal_components": {"severity": 0.2, "no_regen": 0.3,
                                    "connectivity": 0.5, "risk": 0.1,
                                    "cost": 0.4},
            "v5_conectividade_components": {"severity": 0.2, "no_regen": 0.3,
                                            "connectivity": 0.6, "risk": 0.1,
                                            "cost": 0.4},
        })
    ab = connectivity_ablation_summary(pairs, top_k=20)
    assert ab["method"] == "paired_v5_sinal_v5_connectivity"
    assert ab["n_pairs"] == 25
    assert ab["score"]["mean_delta"] == pytest.approx(0.10)
    assert ab["connectivity"]["mean_delta"] == pytest.approx(0.10)
    assert ab["connectivity"]["spearman"] == pytest.approx(1.0)
    assert ab["rank"]["spearman"] == pytest.approx(1.0)
    assert ab["top_k"] == 20
    assert ab["top_k_overlap"] == 20
    assert ab["components_delta"]["connectivity"] == pytest.approx(0.10)
    assert sum(ab["confidence"]["migration"].values()) == 25
    with pytest.raises(ValueError):
        connectivity_ablation_summary([])


def test_score_override_substitui_so_o_componente():
    pre = {"ndvi_mean": 0.60, "frac_critico": 0.00}
    baseline = {"ndvi_mean": 0.55, "frac_critico": 0.01, "n_cenas": 3,
                "n_pixels_buffer": 1000}
    pos = {"ndvi_mean": 0.40, "frac_critico": 0.10}
    regen = {"ndvi_mean": 0.50, "frac_critico": 0.08, "frac_validos": 0.95,
             "n_cenas": 4, "n_pixels_buffer": 1000}
    base = score_reach(pre, pos, regen, stats_baseline=baseline,
                       neighbor_regen_mean=0.5)
    overridden = score_reach(pre, pos, regen, stats_baseline=baseline,
                             connectivity_component=0.9)
    assert base["components"]["connectivity"] == pytest.approx(0.5)
    assert overridden["components"]["connectivity"] == pytest.approx(0.9)
    assert overridden["score"] == pytest.approx(
        round(base["score"] + 0.20 * (0.9 - 0.5), 4))
    # Os outros componentes não mudam.
    for key in ("severity", "no_regen", "risk", "cost"):
        assert overridden["components"][key] == base["components"][key]

    reach = {
        "id": "reach_x", "river_key": "rio", "order": 0,
        "stats_baseline": dict(baseline), "stats_pre": dict(pre),
        "stats_pos": dict(pos), "stats_regen": dict(regen),
        "area_ha": 5.0, "connectivity_component": 0.9,
    }
    scored = score_all([reach])[0]
    assert scored["components"]["connectivity"] == pytest.approx(0.9)
    assert scored["score"] == pytest.approx(overridden["score"])


def test_coverage_reconcilia_e_rejeita_fracao_impossivel():
    reaches = []
    for i, (f1, f5, distance) in enumerate((
            (0.2, 0.3, 100.0), (0.6, 0.7, None))):
        reaches.append({
            "id": f"reach_{i}",
            "connectivity_v5": {
                "forest_fraction_1km": f1,
                "forest_fraction_5km": f5,
                "distance_to_fragment_m": distance,
                "n_fragments_1km": 3 + i,
                "n_fragments_5km": 10 + i,
                "n_edges_5km": 5 + i,
                "n_components_5km": 2 + i,
                "mean_degree_5km": 1.0 + i,
                "largest_component_share": 0.8,
                "component": 0.4,
            },
        })
    coverage = connectivity_coverage(
        reaches, image_size=(100, 100), pixel_size_m=(30.0, 30.0),
        unknown_color_pixels=5, unknown_color_fraction=0.01,
    )
    summary = coverage["summary"]
    assert summary["n_reaches"] == 2
    assert summary["n_reaches_with_fragment_5km"] == 1
    assert summary["frac_reaches_with_fragment_5km"] == 0.5
    assert summary["forest_1km_mean"] == pytest.approx(0.4)
    assert summary["n_fragments_5km_total"] == 21
    assert coverage["source"]["image_size"] == [100, 100]
    assert_connectivity_coverage_consistent(coverage)
    bad = {**coverage, "summary": {**summary,
                                   "frac_reaches_with_fragment_5km": 1.5}}
    with pytest.raises(ValueError):
        assert_connectivity_coverage_consistent(bad)
    bad_source = {**coverage, "source": {**coverage["source"],
                                        "pixel_size_m": [0.0, 30.0]}}
    with pytest.raises(ValueError):
        assert_connectivity_coverage_consistent(bad_source)


def test_metadata_declara_pesos_e_nao_muda_o_escore_v4():
    meta = connectivity_metadata(
        image_size=(2000, 1800), pixel_size_m=(36.0, 41.0),
        collection=11, year=2025,
    )
    assert meta["method"] == "mapbiomas_landscape_patch_graph"
    assert meta["radii_m"] == [1000, 5000]
    assert meta["fragments"]["min_fragment_ha"] == 1.0
    assert meta["graph"]["edge_max_gap_m"] == 500.0
    assert abs(sum(meta["normalization"]["weights"].values()) - 1.0) < 1e-9
    assert meta["score"]["formula"] == "v4_weights_connectivity_replaced"
    assert meta["score"]["weights"]["connectivity"] == 0.20
    assert abs(sum(meta["score"]["weights"].values()) - 1.0) < 1e-9
    assert meta["source"]["license"] == "CC BY 4.0"
    assert meta["score"]["ci"] == "v5_sinal_ci_shifted_by_connectivity_delta"
