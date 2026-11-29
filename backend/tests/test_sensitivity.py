"""Ticket #9 — sensibilidade dos pesos (Dirichlet, top-20 e rank stability).

Seams testados:
- sorteio Dirichlet semeado em torno dos pesos aprovados (soma 1, média w);
- overlap do top-20 e Kendall tau entre o ranking publicado e cada cenário;
- `rank_stability` por trecho e sinalização dos trechos instáveis do top-20;
- determinismo: a mesma seed reproduz o mesmo relatório.

Os escores são sintéticos (matriz de componentes), sem STAC nem rede.
"""

import math
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.sensitivity import (  # noqa: E402
    DIRICHLET_CONCENTRATION,
    DIRICHLET_DRAWS,
    TOP_N,
    kendall_tau,
    sensitivity_report,
    weight_draws,
)
from app.core.priority_weights import WEIGHTS  # noqa: E402


def _reach(reach_id, **components):
    base = {
        "severity": 0.0,
        "no_regen": 0.0,
        "connectivity": 0.0,
        "risk": 0.0,
        "cost": 0.0,
    }
    base.update(components)
    return {"id": reach_id, "components": base}


def _synthetic_reaches(n=40):
    """Metade prioriza severidade, metade sem-regeneração.

    Com os pesos aprovados (severidade 0,35 > sem-regeneração 0,25) os ímpares
    ficam na frente; com pesos perturbados a ordem pode inverter — é o cenário
    que deve produzir trechos de rank instável.
    """
    reaches = []
    for i in range(n):
        sev = 1.0 if i % 2 == 0 else 0.0
        nor = 0.0 if i % 2 == 0 else 1.0
        reaches.append(
            _reach(
                f"reach_{i:03d}",
                severity=sev,
                no_regen=nor,
                connectivity=(n - i) / n / 2.0,
                risk=(i % 5) / 5.0,
                cost=0.5,
            )
        )
    return reaches


def test_draws_dirichlet_somam_1_e_reproduzem_com_a_seed():
    draws = weight_draws(draws=DIRICHLET_DRAWS, seed=42)

    assert draws.shape == (DIRICHLET_DRAWS, len(WEIGHTS))
    assert (draws >= 0).all()
    assert (abs(draws.sum(axis=1) - 1.0) < 1e-9).all()
    # A média das 1000 realizações fica próxima dos pesos aprovados.
    mean = draws.mean(axis=0)
    for i, weight in enumerate(WEIGHTS.values()):
        assert mean[i] == pytest.approx(weight, abs=0.02)

    assert (draws == weight_draws(draws=DIRICHLET_DRAWS, seed=42)).all()
    assert not (draws == weight_draws(draws=DIRICHLET_DRAWS, seed=43)).all()


def test_kendall_tau_detecta_inversao_e_empates():
    assert kendall_tau([0.1, 0.2, 0.3], [0.1, 0.2, 0.3]) == pytest.approx(1.0)
    assert kendall_tau([0.1, 0.2, 0.3], [0.3, 0.2, 0.1]) == pytest.approx(-1.0)
    # Uma única discordância entre três pares.
    assert kendall_tau([0.1, 0.2, 0.3], [0.1, 0.3, 0.2]) == pytest.approx(
        1.0 / 3.0
    )
    # Tau-b: empate em y é descontado no denominador.
    assert kendall_tau([1.0, 2.0, 2.0], [1.0, 2.0, 3.0]) == pytest.approx(
        2.0 / math.sqrt(6.0)
    )


def test_ranking_identico_tem_estabilidade_total():
    reaches = [
        _reach(f"reach_{i:03d}", severity=i / 30.0, cost=0.5)
        for i in range(30)
    ]

    report = sensitivity_report(reaches, seed=7)

    assert report["top20_overlap_mean"] == 1.0
    assert report["kendall_tau_mean"] == 1.0
    assert report["n_rank_unstable"] == 0
    assert report["top20_robust"] == "robust"
    for item in report["reaches"]:
        expected = 1.0 if item["baseline_rank"] <= TOP_N else 0.0
        assert item["rank_stability"] == expected
        assert item["rank_unstable"] is False


def test_report_sinaliza_trechos_instaveis_no_top20():
    reaches = _synthetic_reaches()

    report = sensitivity_report(
        reaches, draws=DIRICHLET_DRAWS, concentration=1.0, seed=42
    )

    assert report["draws"] == DIRICHLET_DRAWS
    assert report["concentration"] == 1.0
    assert report["top_n"] == TOP_N
    assert 0.0 <= report["top20_overlap_mean"] <= 1.0
    assert -1.0 <= report["kendall_tau_mean"] <= 1.0
    assert report["top20_overlap_mean"] < 1.0
    assert report["kendall_tau_mean"] < 1.0
    assert report["n_rank_unstable"] > 0

    entries = {r["id"]: r for r in report["reaches"]}
    assert len(entries) == len(reaches)
    unstable = {r["id"] for r in report["rank_unstable"]}
    expected = {
        r["id"]
        for r in report["reaches"]
        if r["baseline_rank"] <= TOP_N
        and r["rank_stability"] < report["rank_stability_threshold"]
    }
    assert unstable == expected
    for item in report["rank_unstable"]:
        assert item["baseline_rank"] <= TOP_N
        assert item["rank_stability"] < report["rank_stability_threshold"]
    for item in report["reaches"]:
        assert 0.0 <= item["rank_stability"] <= 1.0
        assert item["rank_unstable"] is (item["id"] in expected)


def test_relatorio_reproduz_com_a_mesma_seed_e_muda_com_outra():
    reaches = _synthetic_reaches()

    a = sensitivity_report(reaches, draws=500, concentration=5.0, seed=11)
    b = sensitivity_report(reaches, draws=500, concentration=5.0, seed=11)
    c = sensitivity_report(reaches, draws=500, concentration=5.0, seed=12)

    assert a == b
    assert (
        a["top20_overlap_mean"],
        a["kendall_tau_mean"],
    ) != (
        c["top20_overlap_mean"],
        c["kendall_tau_mean"],
    )


def test_report_rejeita_trecho_sem_componentes():
    with pytest.raises(ValueError, match="components"):
        sensitivity_report([{"id": "reach_x"}], seed=1)
