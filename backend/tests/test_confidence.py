"""Ticket #7 — confiança e intervalo do escore (bootstrap semeado).

Seams testados:
- regra pura `confidence_label` (baixa/média/alta);
- bootstrap do escore (determinístico, largo quando os pixels são heterogêneos);
- `score_all` publicando `n_cenas_min`, `valid_fraction`, `score_ci` e
  `confidence` a partir dos pixels do buffer, sem quebrar o score pontual.
"""

import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.confidence import (  # noqa: E402
    confidence_fields,
    confidence_label,
    confidence_rule,
    score_windows,
    usable_baseline_stats,
    valid_fraction_from_stats,
)
from app.services.reaches_service import score_all, score_reach  # noqa: E402


def stats(
    n_cenas: int = 3,
    mean: float = 0.5,
    crit: float = 0.10,
    valid: float = 0.90,
    n_buffer: int = 1000,
) -> dict:
    return {
        "n_cenas": n_cenas,
        "ndvi_mean": mean,
        "ndvi_min": round(mean - 0.2, 3),
        "ndvi_max": round(mean + 0.2, 3),
        "frac_critico": crit,
        "frac_moderado": 0.3,
        "frac_validos": valid,
        "n_pixels_buffer": n_buffer,
        "n_pixels_validos": round(n_buffer * valid),
    }


def windows(
    n_cenas: int = 3,
    valid: float = 0.90,
    base_crit: float = 0.05,
    pos_crit: float = 0.08,
    regen_crit: float = 0.06,
) -> dict:
    return {
        "baseline": stats(n_cenas, 0.56, base_crit, valid),
        "pre": stats(n_cenas, 0.60, 0.02, valid),
        "pos": stats(n_cenas, 0.42, pos_crit, valid),
        "regen_2025": stats(n_cenas, 0.47, 0.05, valid),
        "regen": stats(n_cenas, 0.50, regen_crit, valid),
    }


def test_regra_de_confianca_e_documentada():
    rule = confidence_rule()
    assert rule["valid_fraction_window"] == "regen"
    assert rule["low"]["n_cenas_min_lt"] == 3
    assert rule["low"]["valid_fraction_lt"] == 0.60
    assert rule["low"]["ci_width_gt"] == 0.10
    assert rule["medium"]["valid_fraction_lt"] == 0.75
    assert rule["medium"]["ci_width_gt"] == 0.08


def test_duas_cenas_derrubam_a_confianca_para_low():
    # 2 cenas na pior janela do escore: mesmo com cobertura e CI bons, low.
    assert confidence_label(2, 0.95, [0.40, 0.42]) == "low"


def test_valid_fraction_baixa_derruba_a_confianca_para_low():
    assert confidence_label(3, 0.45, [0.40, 0.42]) == "low"


def test_ci_largo_derruba_a_confianca_para_low():
    assert confidence_label(3, 0.95, [0.30, 0.45]) == "low"


def test_faixa_limitrofe_e_media():
    # Cobertura entre 60% e 75% é a faixa limítrofe.
    assert confidence_label(3, 0.65, [0.40, 0.45]) == "medium"
    # CI entre 0,08 e 0,10 também é limítrofe.
    assert confidence_label(3, 0.95, [0.40, 0.49]) == "medium"


def test_valid_fraction_usa_so_a_janela_regen_sem_fallback():
    stats_w = windows(valid=0.90)
    stats_w["pos"]["frac_validos"] = 0.20
    stats_w["pre"]["frac_validos"] = 0.10
    del stats_w["regen"]["frac_validos"]

    # A regra publicada mede a janela atual; pos/pre não são fallback.
    assert valid_fraction_from_stats(stats_w) == 0.0
    out_fields = confidence_fields(stats_w, seed=11, draws=100)
    assert out_fields["valid_fraction"] == 0.0
    assert out_fields["confidence"] == "low"


def test_predicado_de_baseline_e_o_mesmo_no_score_e_na_confianca():
    # Sem metadados de disponibilidade, a fixture legada continua válida.
    assert usable_baseline_stats({"ndvi_mean": 0.5, "frac_critico": 0.0})
    assert score_windows({"baseline": {"ndvi_mean": 0.5}}) == (
        "baseline", "pos", "regen")
    # Com metadados, cenas/pixels precisam ser > 0 nos dois consumidores.
    assert not usable_baseline_stats(
        {"n_cenas": 0, "n_pixels_buffer": 0, "ndvi_mean": 0.0})
    assert score_windows(
        {"baseline": {"n_cenas": 0, "n_pixels_buffer": 0}}
    ) == ("pre", "pos", "regen")


def test_dados_solidos_sao_alta():
    assert confidence_label(3, 0.95, [0.40, 0.42]) == "high"
    assert confidence_label(5, 0.95, [0.40, 0.42]) == "high"


def test_bootstrap_do_escore_e_reprodutivel_com_a_mesma_seed():
    stats_w = windows()
    samples = {
        "baseline": np.linspace(0.30, 0.75, 300),
        "pos": np.linspace(0.10, 0.60, 300),
        "regen": np.linspace(0.20, 0.70, 300),
    }
    kw = dict(
        neighbor_regen_mean=0.55,
        reach_area_ha=20.0,
        seed=1234,
        draws=400,
    )
    from app.services.confidence import confidence_fields

    a = confidence_fields(stats_w, samples=samples, **kw)
    b = confidence_fields(stats_w, samples=samples, **kw)
    assert a["score_ci"] == b["score_ci"]
    assert len(a["score_ci"]) == 2
    assert 0.0 <= a["score_ci"][0] <= a["score_ci"][1] <= 1.0


def test_valid_fraction_baixa_vem_das_estatisticas_do_buffer():
    from app.services.confidence import confidence_fields

    stats_w = windows(valid=0.42)
    out = confidence_fields(stats_w, seed=11, draws=200)
    assert out["valid_fraction"] == pytest.approx(0.42)
    assert out["confidence"] == "low"


def test_bootstrap_fica_largo_com_pixels_heterogeneos():
    from app.services.confidence import confidence_fields

    stats_w = windows()
    wide = {
        "baseline": np.r_[np.zeros(30), np.ones(30) * 0.9],
        "pos": np.r_[np.zeros(30), np.ones(30) * 0.9],
        "regen": np.r_[np.zeros(30), np.ones(30) * 0.9],
    }
    tight = {
        w: np.full(60, 0.5) for w in ("baseline", "pos", "regen")
    }
    kw = dict(
        neighbor_regen_mean=0.55,
        reach_area_ha=20.0,
        seed=7,
        draws=400,
    )
    out_wide = confidence_fields(stats_w, samples=wide, **kw)
    out_tight = confidence_fields(stats_w, samples=tight, **kw)

    width = lambda ci: ci[1] - ci[0]  # noqa: E731
    assert width(out_wide["score_ci"]) > width(out_tight["score_ci"])
    assert width(out_tight["score_ci"]) == pytest.approx(0.0, abs=1e-9)
    assert out_wide["confidence"] == "low"  # CI > 0,10
    assert out_tight["confidence"] == "high"


def test_score_all_publica_os_campos_de_confianca():
    stats_w = windows(n_cenas=2, valid=0.95)
    samples = {
        "baseline": np.linspace(0.40, 0.70, 200),
        "pos": np.linspace(0.20, 0.50, 200),
        "regen": np.linspace(0.30, 0.60, 200),
    }
    reach = {
        "id": "reach_test",
        "river_key": "rio_teste",
        "order": 0,
        "area_ha": 20.0,
        "stats_baseline": stats_w["baseline"],
        "stats_pre": stats_w["pre"],
        "stats_pos": stats_w["pos"],
        "stats_regen_2025": stats_w["regen_2025"],
        "stats_regen": stats_w["regen"],
        "_bootstrap": samples,
    }

    out = score_all([reach])[0]

    assert out["n_cenas_min"] == 2
    assert out["valid_fraction"] == pytest.approx(0.95)
    assert len(out["score_ci"]) == 2
    assert out["confidence"] == "low"
    assert out["score"] == score_reach(
        stats_w["pre"], stats_w["pos"], stats_w["regen"],
        neighbor_regen_mean=stats_w["regen"]["ndvi_mean"],
        reach_area_ha=20.0,
        stats_baseline=stats_w["baseline"],
    )["score"]


def test_n_cenas_min_ignora_janelas_fora_do_escore():
    stats_w = windows(n_cenas=3)
    stats_w["pre"] = stats(n_cenas=1)  # pré não entra no escore com baseline
    reach = {
        "id": "reach_test",
        "river_key": "rio_teste",
        "order": 0,
        "area_ha": 20.0,
        "stats_baseline": stats_w["baseline"],
        "stats_pre": stats_w["pre"],
        "stats_pos": stats_w["pos"],
        "stats_regen": stats_w["regen"],
    }
    out = score_all([reach])[0]
    assert out["n_cenas_min"] == 3


def test_ci_publicado_e_preservado_no_rescore():
    stats_w = windows()
    reach = {
        "id": "reach_test",
        "river_key": "rio_teste",
        "order": 0,
        "area_ha": 20.0,
        "stats_baseline": stats_w["baseline"],
        "stats_pre": stats_w["pre"],
        "stats_pos": stats_w["pos"],
        "stats_regen": stats_w["regen"],
        "score_ci": [0.30, 0.39],
        "confidence": "medium",
        "n_cenas_min": 3,
        "valid_fraction": 0.9,
    }
    out = score_all([reach])[0]
    assert out["score_ci"] == [0.30, 0.39]
    assert out["confidence"] == "medium"
