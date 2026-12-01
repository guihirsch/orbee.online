"""Ticket #24 — custo/acesso e portfólio da v5.

Testa as funções puras sobre fixtures sintéticos: fator de acesso/declive,
referência p90 e componente de custo, override do componente no escore,
otimizador sob orçamento, comparação com o top-20 individual, cobertura,
metadados e ablação pareada.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.reaches_service import score_all, score_reach  # noqa: E402
from app.services.v5_portfolio import (  # noqa: E402
    ACCESS_DISTANCE_REF_M,
    ACCESS_FACTOR_MAX,
    ADJACENCY_BONUS,
    MAX_ITEMS,
    SLOPE_FACTOR_MAX,
    assert_portfolio_coverage_consistent,
    build_access_cost_rows,
    cost_factors,
    cost_from_published,
    optimize_portfolio,
    portfolio_ablation_summary,
    portfolio_coverage,
    portfolio_metadata,
    portfolio_value,
)


def _reach(i, *, severity=0.3, area_ha=10.0, connectivity=0.5,
           distance=250.0, score=None, river="rio_taquari", order=None):
    return {
        "id": f"reach_{i:02d}",
        "river": river,
        "order": i if order is None else order,
        "score": round(0.2 + i * 0.02, 4) if score is None else score,
        "band": "Média",
        "confidence": "high",
        "area_ha": area_ha,
        "components": {
            "severity": severity,
            "no_regen": 0.4,
            "connectivity": connectivity,
            "risk": 0.2,
            "cost": 0.5,
        },
        "connectivity_v5": {
            "distance_to_fragment_m": distance,
            "nearest_fragment": {"area_ha": 12.0},
        },
    }


def _field(distance, slope, highway="track"):
    return {
        "access": {
            "distance_m": distance,
            "highway": highway,
            "highway_label": highway,
            "name": None,
            "osm_id": 1,
            "min_distance_m": distance,
            "centroid_distance_m": (
                None if distance is None else distance + 10),
            "point": [0.0, 0.0],
            "snap": [0.0, 0.0],
            "walk_geometry": [[0.0, 0.0], [0.0, 0.0]],
            "slope": {"status": "ok" if slope is not None else "unavailable",
                      "median_pct": slope, "class": None, "length_m": 10.0},
        },
        "slope": {"status": "ok" if slope is not None else "unavailable",
                  "median_pct": slope, "class": None},
    }


def _rows(n=30):
    reaches = []
    field = {"reaches": {}}
    for i in range(n):
        distance = [0.0, 350.0, 900.0, 2500.0, None][i % 5]
        reaches.append(_reach(
            i,
            severity=0.15 + (i % 7) * 0.06,
            area_ha=5.0 + (i % 9) * 2.0,
            connectivity=0.2 + (i % 5) * 0.15,
            distance=distance,
        ))
        field["reaches"][reaches[-1]["id"]] = _field(
            [50.0, 300.0, 1200.0, 4000.0, 8000.0][i % 5],
            [0.5, 3.0, 9.0, 18.0][i % 4],
            ["track", "unclassified", "service", "residential"][i % 4],
        )
    return build_access_cost_rows(reaches, field)


def test_custo_de_acesso_e_declive_e_declarado():
    low = cost_factors(_access(distance=0.0, slope=0.0), severity=0.5,
                       area_ha=10.0)
    assert low["restore_ha"] == pytest.approx(5.0)
    assert low["access"]["factor"] == 1.0
    assert low["slope"]["factor"] == 1.0
    assert low["cost_units"] == pytest.approx(5.0)

    high = cost_factors(_access(distance=5000.0, slope=30.0), severity=0.5,
                        area_ha=10.0)
    assert high["access"]["factor"] == pytest.approx(
        1.0 + ACCESS_FACTOR_MAX)
    assert high["slope"]["factor"] == pytest.approx(1.0 + SLOPE_FACTOR_MAX)
    assert high["cost_units"] == pytest.approx(
        5.0 * (1 + ACCESS_FACTOR_MAX) * (1 + SLOPE_FACTOR_MAX))

    missing = cost_factors(_access(distance=None, slope=None),
                           severity=0.5, area_ha=10.0)
    assert missing["access"]["missing"] is True
    assert missing["access"]["factor"] == pytest.approx(
        1.0 + ACCESS_FACTOR_MAX)
    assert missing["slope"]["missing"] is True
    assert missing["slope"]["factor"] == 1.0
    # Acima da referência de distância, o custo satura em 5 km.
    far = cost_factors(_access(distance=20_000.0, slope=0.0),
                       severity=0.5, area_ha=10.0)
    assert far["access"]["distance_used_m"] == ACCESS_DISTANCE_REF_M
    assert far["access"]["factor"] == pytest.approx(
        1.0 + ACCESS_FACTOR_MAX)


def test_custo_publicado_reconstroi_componente_e_referencia():
    rows = _rows(12)
    ref = rows[0]["cost"]["reference_units"]
    assert ref > 0
    for row in rows:
        published = row["cost"]
        assert published["real_table"] is False
        assert published["currency"] is None
        assert 0 <= published["component"] <= 1
        calc = cost_from_published(
            row["access"],
            severity=row["severity"],
            area_ha=row["area_ha"],
            reference_units=ref,
        )
        assert calc["cost_units"] == pytest.approx(published["cost_units"])
        assert calc["component"] == pytest.approx(published["component"])
        assert calc["restore_ha"] == pytest.approx(published["restore_ha"])
    # A referência é o p90 dos custos com área restaurável > 0.
    values = sorted(r["cost"]["cost_units"] for r in rows
                    if r["restore_ha"] > 0)
    pos = (len(values) - 1) * 0.9
    lo, hi = int(pos), int(pos) + 1
    expected = values[lo] * (1 - (pos - lo)) + values[hi] * (pos - lo)
    assert ref == pytest.approx(expected, abs=1e-5)


def test_score_override_de_custo_preserva_os_demais_componentes():
    pre = {"ndvi_mean": 0.60, "frac_critico": 0.00}
    baseline = {"ndvi_mean": 0.55, "frac_critico": 0.01, "n_cenas": 3,
                "n_pixels_validos": 1000, "frac_validos": 0.95}
    pos = {"ndvi_mean": 0.40, "frac_critico": 0.10}
    regen = {"ndvi_mean": 0.50, "frac_critico": 0.08, "frac_validos": 0.95,
             "n_cenas": 4, "n_pixels_validos": 1000}
    base = score_reach(pre, pos, regen, stats_baseline=baseline,
                       neighbor_regen_mean=0.5, reach_area_ha=10.0)
    overridden = score_reach(
        pre, pos, regen, stats_baseline=baseline,
        neighbor_regen_mean=0.5, reach_area_ha=10.0,
        cost_component=0.9,
    )
    assert overridden["components"]["cost"] == pytest.approx(0.9)
    for key in ("severity", "no_regen", "connectivity", "risk"):
        assert overridden["components"][key] == base["components"][key]
    assert overridden["score"] == pytest.approx(
        round(base["score"] + 0.05 * (0.9 - base["components"]["cost"]), 4))

    reached = score_all([{
        "id": "r1", "river_key": "rio", "order": 0,
        "stats_pre": pre, "stats_pos": pos, "stats_regen": regen,
        "stats_baseline": baseline, "area_ha": 10.0,
        "cost_component": 0.9, "connectivity_component": 0.7,
    }])[0]
    assert reached["components"]["cost"] == pytest.approx(0.9)
    assert reached["components"]["connectivity"] == pytest.approx(0.7)


def test_portfolio_top20_respeita_orcamento_e_ganha_do_individual():
    rows = _rows(30)
    result = optimize_portfolio(rows, max_items=MAX_ITEMS)
    individual = result["individual_top20"]
    portfolio = result["portfolio"]
    assert individual["n"] == MAX_ITEMS
    assert portfolio["n"] <= MAX_ITEMS
    assert portfolio["cost_units"] <= result["budget"]["units"] + 1e-6
    assert portfolio["value"] >= individual["value"] - 1e-6
    assert result["gain"]["value_abs"] == pytest.approx(
        portfolio["value"] - individual["value"])
    assert result["gain"]["top20_overlap"] == len(
        set(portfolio["ids"]) & set(individual["ids"]))
    assert len(result["selected"]) == portfolio["n"]
    ranks = sorted(item["rank"] for item in result["selected"])
    assert ranks == list(range(1, portfolio["n"] + 1))
    # Determinismo: mesma entrada, mesma seleção e mesmos valores.
    again = optimize_portfolio(rows, max_items=MAX_ITEMS)
    assert again["portfolio"]["ids"] == portfolio["ids"]
    assert again["portfolio"]["value"] == portfolio["value"]


def test_adjacencia_no_mesmo_rio_aumenta_o_valor():
    rows = _rows(6)
    by_id = {row["id"]: row for row in rows}
    rows[0]["river"] = rows[1]["river"] = "rio_x"
    rows[0]["order"], rows[1]["order"] = 0, 1
    adjacency = {"reach_00": {"reach_01"}, "reach_01": {"reach_00"}}
    both = portfolio_value(
        ["reach_00", "reach_01"], by_id, adjacency,
        adjacency_bonus=ADJACENCY_BONUS)
    alone = portfolio_value(
        ["reach_00"], by_id, adjacency, adjacency_bonus=ADJACENCY_BONUS)
    bonus = ADJACENCY_BONUS * (
        float(by_id["reach_00"]["benefit_ha"])
        + float(by_id["reach_01"]["benefit_ha"]))
    assert both == pytest.approx(alone
                                 + float(by_id["reach_01"]["benefit_ha"])
                                 + bonus)


def test_cobertura_e_metadados_do_portfolio():
    rows = _rows(30)
    result = optimize_portfolio(rows, max_items=MAX_ITEMS)
    coverage = portfolio_coverage(rows, result)
    assert_portfolio_coverage_consistent(coverage)
    summary = coverage["summary"]
    assert summary["n_reaches"] == 30
    assert summary["n_with_access"] + summary["n_without_access"] == 30
    assert summary["n_with_slope"] + summary["n_without_slope"] == 30
    assert summary["n_selected"] == result["portfolio"]["n"]
    assert summary["budget_units"] == result["budget"]["units"]
    meta = portfolio_metadata(
        reference_units=rows[0]["cost"]["reference_units"])
    assert meta["method"] == "osm_dem_access_cost_portfolio"
    assert meta["cost"]["real_table"] is False
    assert meta["cost"]["currency"] is None
    assert meta["cost"]["reference_units"] > 0
    assert meta["portfolio"]["top_n"] == 20
    assert set(meta["sources"]["osm"]["classes"]) >= {
        "track", "unclassified", "service"}
    assert meta["sources"]["osm"]["license"] == "ODbL 1.0"


def test_ablacao_do_portfolio_mede_so_o_custo():
    pairs = []
    for i in range(25):
        components = {"severity": 0.2, "no_regen": 0.3,
                      "connectivity": 0.5, "risk": 0.1, "cost": 0.4}
        candidate = dict(components)
        candidate["cost"] = 0.55
        pairs.append({
            "id": f"reach_{i:02d}",
            "v5_conectividade_score": round(0.2 + i * 0.01, 4),
            "v5_portfolio_score": round(0.2 + i * 0.01 + 0.05 * 0.15, 4),
            "v5_conectividade_band": "Média",
            "v5_portfolio_band": "Média",
            "v5_conectividade_confidence": "high",
            "v5_portfolio_confidence": "high",
            "v5_conectividade_components": components,
            "v5_portfolio_components": candidate,
        })
    ablation = portfolio_ablation_summary(pairs, top_k=20)
    assert ablation["method"] == "paired_v5_conectividade_v5_portfolio"
    assert ablation["n_pairs"] == 25
    assert ablation["components_delta"]["cost"] == pytest.approx(0.15)
    for key in ("severity", "no_regen", "connectivity", "risk"):
        assert ablation["components_delta"][key] == 0.0
    assert ablation["rank"]["spearman"] == pytest.approx(1.0)
    assert ablation["top_k_overlap"] == 20
    with pytest.raises(ValueError):
        portfolio_ablation_summary([])


def _access(*, distance, slope):
    return {
        "distance_m": distance,
        "reach_slope": {"median_pct": slope, "status": "ok"},
        "slope": {"median_pct": slope, "status": "ok"},
    }
