"""Ticket #20 — funções puras da geometria v5 (máscara, APP, ablação).

Todos os testes usam arrays/geometrias sintéticas em UTM 22S; sem rede, STAC
ou artefato publicado. O contrato do build fica em
``test_build_v5_contract.py``.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services import v5_geometry as g  # noqa: E402


# --- máscara restaurável ----------------------------------------------------


def test_compõe_buffer_hand_e_exclusoes_com_contagens():
    buffer = np.ones((3, 3), dtype=bool)
    hand = np.array([
        [True, True, False],
        [True, True, True],
        [False, True, True],
    ])
    water = np.zeros((3, 3), dtype=bool)
    water[0, 0] = True
    road = np.zeros((3, 3), dtype=bool)
    road[2, 2] = True

    out = g.compose_restorable_mask(
        buffer, hand_mask=hand, exclusions={"water": water, "road": road}
    )
    assert out["n_pixels_buffer"] == 9
    assert out["n_pixels_excluded"] == 2
    assert out["n_pixels_restorable"] == 5
    assert out["counts"] == {"n_pixels_water": 1, "n_pixels_road": 1}
    assert out["sources"] == ["road", "water"]
    assert out["hand_applied"] is True
    assert out["frac_restorable"] == pytest.approx(5 / 9)
    # Pixels fora do buffer não entram em nenhuma contagem.
    assert out["mask"].sum() == 5


def test_exclusao_fora_do_buffer_nao_conta():
    buffer = np.zeros((2, 2), dtype=bool)
    buffer[0, 0] = True
    water = np.ones((2, 2), dtype=bool)
    water[0, 0] = False
    out = g.compose_restorable_mask(buffer, exclusions={"water": water})
    assert out["n_pixels_buffer"] == 1
    assert out["n_pixels_excluded"] == 0
    assert out["n_pixels_restorable"] == 1
    assert out["counts"] == {"n_pixels_water": 0}


def test_buffer_vazio_nao_vira_zero_silencioso():
    out = g.compose_restorable_mask(np.zeros((2, 2), dtype=bool))
    assert out["n_pixels_buffer"] == 0
    assert out["n_pixels_restorable"] == 0
    assert out["frac_restorable"] == 0.0
    assert out["mask"].sum() == 0


def test_shapes_diferentes_e_fonte_desconhecida_falham():
    with pytest.raises(ValueError, match="shapes diferentes"):
        g.compose_restorable_mask(
            np.ones((2, 2), dtype=bool), hand_mask=np.ones((3, 3), dtype=bool)
        )
    with pytest.raises(ValueError, match="fonte de máscara desconhecida"):
        g.compose_restorable_mask(
            np.ones((2, 2), dtype=bool), exclusions={"lixo": np.zeros((2, 2))}
        )


def test_mask_stats_usa_ndvi_critico_e_moderado():
    ndvi = np.array([[0.1, 0.3], [0.6, np.nan]], dtype="float64")
    valid = np.ones((2, 2), dtype=bool)
    mask = np.ones((2, 2), dtype=bool)
    stats = g.mask_stats(ndvi, valid, mask)
    assert stats["n_pixels_buffer"] == 4
    assert stats["n_pixels_validos"] == 3
    assert stats["frac_validos"] == pytest.approx(0.75)
    assert stats["frac_critico"] == pytest.approx(1 / 3)
    assert stats["frac_moderado"] == pytest.approx(1 / 3)


def test_mask_stats_mascara_vazia_devolve_nan_e_zero():
    stats = g.mask_stats(
        np.ones((2, 2)), np.ones((2, 2), dtype=bool),
        np.zeros((2, 2), dtype=bool),
    )
    assert stats["n_pixels_buffer"] == 0
    assert math.isnan(stats["ndvi_mean"])
    assert stats["frac_validos"] == 0.0


# --- APP legal --------------------------------------------------------------


def _buffered_line(line, distance_m):
    return line.buffer(distance_m, quad_segs=16, cap_style="round",
                       join_style="round")


def test_fracao_do_buffer_na_app_legal():
    from shapely.geometry import LineString, mapping

    line = LineString([(500000, 6730000), (501000, 6730000)])
    buffer = mapping(_buffered_line(line, 200.0))
    legal = mapping(_buffered_line(line, 30.0))
    out = g.buffer_legal_fraction(
        buffer, legal, crs="EPSG:32722", source_crs="EPSG:32722"
    )
    assert 0.11 < out["frac"] < 0.13  # 30/200 com as tampas
    assert out["overlap_area_m2"] < out["buffer_area_m2"]
    assert out["legal_area_m2"] > 0


def test_app_legal_sem_buffer_falha():
    from shapely.geometry import LineString, mapping

    line = LineString([(500000, 6730000), (501000, 6730000)])
    with pytest.raises(ValueError, match="buffer vazia"):
        g.buffer_legal_fraction(
            mapping(LineString()), mapping(line.buffer(1)),
            crs="EPSG:32722", source_crs="EPSG:32722",
        )


# --- largura do leito ------------------------------------------------------


def test_largura_medida_pelo_poligono_de_agua():
    from shapely.geometry import LineString, Polygon, mapping

    # Canal retangular de 30 m de largura e 1 km de comprimento; a linha
    # central mede 1 km dentro dele.
    from pyproj import Transformer

    fwd = Transformer.from_crs("EPSG:4326", "EPSG:32722", always_xy=True)
    # Coordenadas UTM diretas (source_crs=crs) para conferir à mão.
    line = LineString([(500000, 6730000), (501000, 6730000)])
    polygon = Polygon([
        (500000, 6729985), (501000, 6729985),
        (501000, 6730015), (500000, 6730015),
    ])
    out = g.measure_channel_width(
        line,
        [polygon],
        crs="EPSG:32722",
        source_crs="EPSG:32722",
    )
    assert out["width_m"] == pytest.approx(30.0, abs=0.1)
    assert out["status"] == "measured_osm_water_polygon"
    assert out["n_polygons"] == 1
    assert fwd is not None


def test_largura_sem_poligono_cai_no_fallback():
    from shapely.geometry import LineString

    line = LineString([(500000, 6730000), (501000, 6730000)])
    out = g.measure_channel_width(
        line, [], crs="EPSG:32722", source_crs="EPSG:32722"
    )
    assert out["width_m"] is None
    assert out["status"] == "no_water_polygon"
    assert out["n_polygons"] == 0


def test_largura_implausivel_nao_vira_numero():
    from shapely.geometry import LineString, Polygon

    line = LineString([(500000, 6730000), (501000, 6730000)])
    huge = Polygon([
        (500000, 6630000), (501000, 6630000),
        (501000, 6731000), (500000, 6731000),
    ])
    out = g.measure_channel_width(
        line, [huge], crs="EPSG:32722", source_crs="EPSG:32722",
        max_width_m=100.0,
    )
    assert out["width_m"] is None
    assert out["status"] == "implausible_width"


# --- MapBiomas / HAND ------------------------------------------------------


def test_mapbiomas_mapeia_classes_nao_restauraveis():
    classes = np.array([[33, 24, 30], [31, 3, 15]], dtype="int16")
    water = g.mapbiomas_mask(classes, "water")
    urban = g.mapbiomas_mask(classes, "urban")
    assert water.tolist() == [[True, False, False], [False, False, False]]
    assert urban.tolist() == [[False, True, False], [False, False, False]]
    assert g.MAPBIOMAS_ALL_NONRESTORABLE == (24, 30, 31, 33)
    with pytest.raises(ValueError, match="categoria MapBiomas"):
        g.mapbiomas_mask(classes, "pastagem")


def test_hand_sensitivity_conta_so_finitos():
    hand = np.array([[0.0, 2.0, 5.0], [10.0, np.nan, np.inf]])
    out = g.hand_sensitivity(hand)
    assert out["n_finite"] == 4
    assert out["by_threshold"]["2m"] == pytest.approx(0.5)
    assert out["by_threshold"]["5m"] == pytest.approx(0.75)
    assert out["by_threshold"]["10m"] == pytest.approx(1.0)


# --- casamento e ablação ---------------------------------------------------


def test_casa_trechos_por_distancia_em_metros():
    ref = [
        {"id": "v4_a", "centroid": [-52.0001, -29.5]},
        {"id": "v4_b", "centroid": [-51.9, -29.4]},
    ]
    cand = [
        {"id": "v5_a", "centroid": [-52.0, -29.5]},
        {"id": "v5_b", "centroid": [-51.8995, -29.4]},
    ]
    pairs = g.match_reaches_by_distance(ref, cand, max_distance_m=100.0)
    assert [p["reference_id"] for p in pairs] == ["v4_a", "v4_b"]
    assert pairs[0]["candidate_id"] == "v5_a"
    assert pairs[1]["candidate_id"] == "v5_b"
    assert 0 < pairs[1]["distance_m"] < 100

    # Fora do raio: não inventa par.
    assert g.match_reaches_by_distance(
        ref, cand, max_distance_m=1.0
    ) == []


def test_ablacao_reporta_delta_migracao_e_top_k():
    pairs = [
        {"v4_id": "a", "v5_id": "a5", "v4_score": 0.30, "v5_score": 0.50,
         "v4_band": "Média", "v5_band": "Alta"},
        {"v4_id": "b", "v5_id": "b5", "v4_score": 0.70, "v5_score": 0.60,
         "v4_band": "Urgente", "v5_band": "Alta"},
        {"v4_id": "c", "v5_id": "c5", "v4_score": 0.20, "v5_score": 0.20,
         "v4_band": "Baixa", "v5_band": "Baixa"},
    ]
    out = g.ablation_summary(pairs, top_k=2)
    assert out["n_pairs"] == 3
    assert out["score"]["mean_delta"] == pytest.approx(0.0333, abs=1e-4)
    assert out["band_migration"] == {
        "Baixa->Baixa": 1, "Média->Alta": 1, "Urgente->Alta": 1}
    assert out["band_counts"] == {"improved": 1, "worsened": 1, "same": 1}
    assert out["top_k_overlap"] == 2
    assert -1 <= out["rank"]["spearman"] <= 1
    assert -1 <= out["rank"]["kendall_tau"] <= 1


def test_ablacao_sem_pares_falha():
    with pytest.raises(ValueError, match="sem pares"):
        g.ablation_summary([])


# --- cobertura -------------------------------------------------------------


def test_coverage_by_agrega_comprimento_por_rio():
    rows = [
        {"river": "Taquari", "length_m": 500},
        {"river": "Taquari", "length_m": 500},
        {"river": "Forqueta", "length_m": 250},
        {"length_m": 100},
    ]
    out = g.coverage_by(rows, "river")
    by = {x["name"]: x for x in out}
    assert by["Taquari"] == {"name": "Taquari", "n": 2, "length_km": 1.0}
    assert by["sem_nome"]["n"] == 1
    assert [x["name"] for x in out] == ["Taquari", "Forqueta", "sem_nome"]


def test_area_da_bacia_em_km2():
    from shapely.geometry import box

    # ~1 km × 1 km em UTM 22S; o CRS de entrada é 4326 no helper, então
    # usamos uma caixa em graus próxima do equador para conferir ordem.
    area = g.basin_area_km2(box(-52.0, -29.5, -51.99, -29.49))
    assert 0.8 < area < 1.2


def test_summarize_pilot_e_assert_coverage():
    out = g.summarize_pilot(
        basin_area_km2_value=1000.0,
        ana_length_km=500.0,
        pilot_area_km2_value=250.0,
        n_ana_trechos=80,
        n_reaches=120,
        n_reaches_scored=120,
        n_reaches_with_width=10,
        n_reaches_with_hand=120,
        n_reaches_with_osm=30,
        legal_fraction_mean=0.18,
        mask_fractions={"water": 0.05, "urban": 0.02},
    )
    assert out["pilot_fraction_of_basin"] == 0.25
    assert out["scored_fraction"] == 1.0
    assert out["legal_app_fraction_mean"] == 0.18
    g.assert_coverage_consistent(out)

    bad = dict(out)
    bad["n_reaches_scored"] = 121
    with pytest.raises(ValueError, match="fora de"):
        g.assert_coverage_consistent(bad)
    bad = dict(out)
    bad["legal_app_fraction_mean"] = 1.5
    with pytest.raises(ValueError, match="legal_app"):
        g.assert_coverage_consistent(bad)


def test_buffer_method_metadata_reconcilia_trecho_e_largura():
    reaches = [
        {"width_m": 20.0,
         "geometry_v5": {"buffer_method": "variable_width"}},
        {"width_m": None,
         "geometry_v5": {"buffer_method": "fixed_fallback"}},
        {"width_m": 35.0,
         "geometry_v5": {"buffer_method": "variable_width"}},
        {"width_m": None,
         "geometry_v5": {"buffer_method": "fixed_fallback"}},
    ]
    out = g.buffer_method_metadata(reaches)
    assert out["buffer_method"] == g.BUFFER_METHOD_MIXED
    assert out["buffer_methods"] == {
        "fixed_fallback": 2, "variable_width": 2}
    assert out["n_reaches"] == 4

    only_var = g.buffer_method_metadata([
        {"width_m": 20.0, "geometry_v5": {"buffer_method": "variable_width"}},
    ])
    assert only_var["buffer_method"] == "variable_width"
    only_fixed = g.buffer_method_metadata([
        {"width_m": None, "geometry_v5": {"buffer_method": "fixed_fallback"}},
    ])
    assert only_fixed["buffer_method"] == "fixed_fallback"


def test_buffer_method_metadata_rejeita_valor_e_mistura():
    with pytest.raises(ValueError, match="buffer_method"):
        g.buffer_method_metadata([
            {"width_m": 20.0, "geometry_v5": {"buffer_method": "bogus"}},
        ])
    with pytest.raises(ValueError, match="buffer_method"):
        g.buffer_method_metadata([
            {"width_m": None, "geometry_v5": {"buffer_method": "variable_width"}},
        ])
    with pytest.raises(ValueError, match="buffer_method"):
        g.buffer_method_metadata([
            {"width_m": 20.0, "geometry_v5": {"buffer_method": "fixed_fallback"}},
        ])


def test_summarize_pilot_rejeita_piloto_maior_que_bacia():
    with pytest.raises(ValueError, match="piloto maior"):
        g.summarize_pilot(
            basin_area_km2_value=100.0, ana_length_km=10.0,
            pilot_area_km2_value=101.0, n_ana_trechos=1,
            n_reaches=1, n_reaches_scored=1, n_reaches_with_width=0,
            n_reaches_with_hand=0, n_reaches_with_osm=0,
            legal_fraction_mean=None, mask_fractions={},
        )
