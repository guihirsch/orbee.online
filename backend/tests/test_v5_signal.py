"""Ticket #22 — funções puras do sinal v5 (S1/S2, gap-fill, série e ablação)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.v5_signal import (  # noqa: E402
    assert_signal_coverage_consistent,
    gap_fill_series,
    json_safe,
    merge_optical,
    ndvi_stats,
    optical_stats,
    sar_stats,
    signal_ablation_summary,
    signal_coverage,
    signal_features,
    signal_metadata,
)


def test_gap_fill_preenche_so_lacuna_interna_curta():
    values = [0.5, None, 0.7, None, None, None, 0.2, None]
    out = gap_fill_series(values, max_gap_years=2)
    assert out["source"] == [
        "observed", "interpolated", "observed", "missing", "missing",
        "missing", "observed", "missing",
    ]
    assert out["filled"][1] == pytest.approx(0.6)
    assert out["n_observed"] == 3
    assert out["n_filled"] == 1
    assert out["n_missing"] == 4
    # Entrada não é mutada.
    assert values[1] is None


def test_gap_fill_nao_preenche_borda_e_respeita_limite():
    out = gap_fill_series([None, 0.4, None, 0.8, None], max_gap_years=1)
    assert out["filled"][0] is None
    assert out["filled"][2] == pytest.approx(0.6)
    assert out["filled"][4] is None
    assert out["source"] == [
        "missing", "observed", "interpolated", "observed", "missing"]


def test_gap_fill_serie_vazia_ou_curta():
    out = gap_fill_series([None, None])
    assert out["n_observed"] == 0
    assert out["n_filled"] == 0
    assert all(v is None for v in out["filled"])


def test_merge_optical_prioriza_s2_e_preenche_com_landsat():
    shape = (2, 3)
    s2 = {
        "blue": np.full(shape, 0.05),
        "red": np.full(shape, 0.10),
        "nir": np.full(shape, 0.40),
        "swir1": np.full(shape, 0.20),
    }
    ls = {
        "blue": np.full(shape, 0.03),
        "red": np.full(shape, 0.12),
        "nir": np.full(shape, 0.45),
        "swir1": np.full(shape, 0.22),
    }
    s2_valid = np.ones(shape, dtype=bool)
    s2_valid[0, 0] = False
    s2_valid[1, 2] = False
    ls_valid = np.ones(shape, dtype=bool)
    ls_valid[1, 1] = False
    mask = np.ones(shape, dtype=bool)
    out = merge_optical(s2, s2_valid, ls, ls_valid, mask=mask)
    assert out["bands"]["red"][1, 2] == pytest.approx(0.12)
    assert out["bands"]["red"][0, 0] == pytest.approx(0.12)
    assert out["bands"]["red"][1, 1] == pytest.approx(0.10)
    assert math.isnan(out["bands"]["red"][0, 1]) is False
    assert out["counts"]["n_s2"] == 4
    assert out["counts"]["n_landsat"] == 2  # (0,0) e (1,2)
    assert out["counts"]["n_missing"] == 0
    assert out["source"][0, 0] == 2
    assert out["source"][0, 1] == 1
    assert out["source"][1, 1] == 1
    # Nenhum preenchimento por zero: pixel sem nenhuma fonte fica NaN.
    assert not np.isnan(out["bands"]["red"][1, 1])


def test_optical_stats_confere_a_mao_e_propaga_lacuna():
    ndvi = np.array([[0.1, 0.3], [0.6, np.nan]])
    ndmi = np.array([[-0.1, 0.2], [0.4, np.nan]])
    evi = np.array([[0.2, 0.4], [0.7, np.nan]])
    savi = np.array([[0.1, 0.3], [0.5, np.nan]])
    valid = np.array([[True, True], [True, False]])
    mask = np.ones((2, 2), dtype=bool)
    stats = optical_stats(ndvi, ndmi, evi, savi, valid, mask)
    assert stats["n_pixels_buffer"] == 4
    assert stats["n_pixels_validos"] == 3
    assert stats["ndvi_mean"] == pytest.approx((0.1 + 0.3 + 0.6) / 3)
    assert stats["frac_validos"] == pytest.approx(0.75)
    assert stats["frac_critico"] == pytest.approx(1 / 3)
    assert stats["ndmi_mean"] == pytest.approx((-0.1 + 0.2 + 0.4) / 3)
    assert stats["frac_ndmi_negative"] == pytest.approx(1 / 3)
    assert stats["evi_mean"] == pytest.approx((0.2 + 0.4 + 0.7) / 3)
    assert stats["savi_mean"] == pytest.approx((0.1 + 0.3 + 0.5) / 3)
    assert math.isnan(stats["ndvi_mean"] if stats["n_pixels_validos"] == 0 else 0.0) is False


def test_optical_stats_sem_pixel_valido_nao_inventa_zero():
    ndvi = np.array([[np.nan, 0.2]])
    valid = np.array([[False, False]])
    mask = np.ones((1, 2), dtype=bool)
    stats = optical_stats(ndvi, ndvi, ndvi, ndvi, valid, mask)
    assert math.isnan(stats["ndvi_mean"])
    assert stats["n_pixels_validos"] == 0
    assert stats["frac_validos"] == 0.0
    assert stats["frac_critico"] == 0.0


def test_ndvi_stats_ponte_v4():
    ndvi = np.array([[0.1, 0.3], [0.6, np.nan]])
    valid = np.array([[True, True], [True, False]])
    mask = np.ones((2, 2), dtype=bool)
    stats = ndvi_stats(ndvi, valid, mask)
    assert stats["n_pixels_buffer"] == 4
    assert stats["n_pixels_validos"] == 3
    assert stats["ndvi_mean"] == pytest.approx(1 / 3)
    assert stats["frac_validos"] == pytest.approx(0.75)
    assert stats["frac_critico"] == pytest.approx(1 / 3)
    assert stats["frac_moderado"] == pytest.approx(1 / 3)


def test_sar_stats_rvi_ratio_e_db():
    vv = np.array([[0.2, 0.4], [0.5, np.nan]])
    vh = np.array([[0.1, 0.2], [np.nan, 0.1]])
    valid = np.array([[True, True], [True, True]])
    mask = np.ones((2, 2), dtype=bool)
    stats = sar_stats(vv, vh, valid, mask)
    # RVI = 4*VH/(VV+VH) -> 1.333 nos dois pares; VH/VV -> 0.5
    assert stats["sar_rvi_mean"] == pytest.approx(4 / 3)
    assert stats["sar_ratio_mean"] == pytest.approx(0.5)
    assert stats["n_pixels_validos_sar"] == 2
    assert stats["frac_validos_sar"] == pytest.approx(0.5)
    assert stats["sar_vv_db_mean"] == pytest.approx(
        (10 * math.log10(0.2) + 10 * math.log10(0.4)) / 2)
    assert stats["sar_vv_db_mean"] < 0
    assert stats["sar_rvi_mean"] <= 2


def test_signal_features_serie_tendencia_quebra_e_gap_fill():
    years = list(range(2019, 2027))
    ndvi = [0.50, None, 0.40, 0.36, 0.30, 0.44, 0.47, 0.49]
    ndmi = [0.20, None, 0.15, 0.10, 0.05, 0.18, 0.21, 0.22]
    evi = [0.45, None, 0.35, 0.30, 0.25, 0.40, 0.42, 0.44]
    savi = [0.35, None, 0.28, 0.24, 0.20, 0.31, 0.33, 0.34]
    sar = [0.30, 0.28, 0.27, 0.25, 0.24, 0.29, 0.30, 0.31]
    n_opt = [3, 0, 3, 3, 3, 3, 3, 3]
    n_s1 = [2, 2, 2, 2, 2, 2, 2, 2]
    feature = signal_features(
        years=years, ndvi=ndvi, ndmi=ndmi, evi=evi, savi=savi,
        sar_rvi=sar, n_optical=n_opt, n_s1=n_s1,
    )
    assert feature["series"]["years"] == years
    assert feature["series"]["ndvi"][1] is None
    assert feature["series"]["ndvi_filled"][1] == pytest.approx(0.45)
    assert feature["series"]["source"][1] == "interpolated"
    assert feature["gap_fill"]["n_observed"] == 7
    assert feature["gap_fill"]["n_filled"] == 1
    assert feature["trend"]["ndvi"]["sufficient"] is True
    assert feature["trend"]["ndvi"]["slope"] != 0
    assert feature["break"]["ndvi"] is not None
    assert feature["status"] == "ok"
    assert feature["sar"]["n_years"] == 8
    assert feature["sar"]["rvi_mean"] == pytest.approx(np.mean(sar))


def test_signal_features_serie_curta_nao_inventa_tendencia():
    feature = signal_features(
        years=[2025, 2026], ndvi=[0.5, 0.4],
        ndmi=[0.2, 0.1], evi=[0.4, 0.3],
        savi=[0.3, 0.2], sar_rvi=[None, None],
        n_optical=[3, 3], n_s1=[0, 0],
    )
    assert feature["trend"]["ndvi"]["sufficient"] is False
    assert feature["trend"]["ndvi"]["slope"] is None
    assert feature["break"]["ndvi"] is None
    assert feature["status"] == "insufficient"
    assert feature["sar"]["status"] == "no_s1"


def test_ablacao_score_rank_e_confianca():
    pairs = []
    for i in range(20):
        base = 0.2 + i * 0.03
        pairs.append({
            "id": f"reach_{i:02d}",
            "v5_geometria_score": round(base, 4),
            "v5_sinal_score": round(min(1.0, base + 0.02), 4),
            "v5_geometria_components": {
                "severity": 0.2, "no_regen": 0.3, "connectivity": 0.4,
                "risk": 0.1, "cost": 0.5},
            "v5_sinal_components": {
                "severity": 0.22, "no_regen": 0.31, "connectivity": 0.4,
                "risk": 0.11, "cost": 0.5},
            "v5_geometria_band": "Baixa" if i < 10 else "Média",
            "v5_sinal_band": "Baixa" if i < 10 else "Média",
            "v5_geometria_confidence": "low" if i < 5 else "high",
            "v5_sinal_confidence": "medium" if i < 5 else "high",
        })
    out = signal_ablation_summary(pairs, top_k=5)
    assert out["n_pairs"] == 20
    assert out["score"]["mean_delta"] == pytest.approx(0.02)
    assert out["rank"]["spearman"] > 0.99
    assert out["top_k_overlap"] == 5
    assert out["confidence"]["n_low_geometria"] == 5
    assert out["confidence"]["n_low_sinal"] == 0
    assert out["confidence"]["migration"]["low->medium"] == 5
    assert out["components_delta"]["severity"] == pytest.approx(0.02)


def test_ablacao_sem_pares_falha_alto():
    with pytest.raises(ValueError):
        signal_ablation_summary([])


def test_coverage_e_consistencia():
    reaches = [
        {"signal_v5": {"gap_fill": {"n_observed": 7, "n_filled": 1},
                       "series": {"n_optical": [3, 0, 3, 3, 3, 3, 3, 3],
                                  "n_s1": [2] * 8},
                       "status": "ok"}},
        {"signal_v5": {"gap_fill": {"n_observed": 6, "n_filled": 2},
                       "series": {"n_optical": [3, 3, 0, 0, 3, 3, 3, 3],
                                  "n_s1": [0] * 8},
                       "status": "ok"}},
    ]
    cov = signal_coverage(reaches, years=list(range(2019, 2027)),
                          windows=("baseline", "pos", "regen"))
    assert cov["n_reaches"] == 2
    assert cov["series"]["n_years"] == 8
    assert cov["series"]["n_observed"] == 13
    assert cov["series"]["n_filled"] == 3
    assert cov["sar"]["n_series_windows"] == 8
    assert cov["summary"]["frac_reaches_with_s1"] == pytest.approx(0.5)
    assert_signal_coverage_consistent(cov)
    bad = {**cov, "summary": {**cov["summary"], "frac_valid_mean": 1.5}}
    with pytest.raises(ValueError):
        assert_signal_coverage_consistent(bad)


def test_signal_metadata_declara_fontes_janelas_e_limites():
    meta = signal_metadata()
    assert meta["optical"]["indices"] == ["ndvi", "ndmi", "evi", "savi"]
    assert meta["sar"]["collection"] == "sentinel-1-rtc"
    assert set(meta["sar"]["polarizations"]) == {"VV", "VH"}
    assert meta["series"]["years"] == list(range(2019, 2027))
    assert meta["gap_fill"]["max_interpolated_years"] >= 1
    assert "sentinel-2" in meta["gap_fill"]["order"]
    assert "landsat-c2-l2" in meta["gap_fill"]["order"]
    assert meta["score"]["formula"] == "v4_weights_unchanged"
    assert (meta["score"]["ndvi_calibration"]
            == "v4_compatible_uncorrected_s2_plus_landsat")


def test_json_safe_converte_nan_e_numpy():
    out = json_safe({
        "a": float("nan"), "b": np.float64(1.5), "c": np.int64(3),
        "d": [float("inf"), None, "x"], "e": {"f": np.bool_(True)},
    })
    assert out == {"a": None, "b": 1.5, "c": 3, "d": [None, None, "x"],
                   "e": {"f": True}}
