"""Sensibilidade dos pesos por Monte Carlo Dirichlet (ticket #9).

O escore da v4 é uma soma ponderada de cinco componentes publicados por trecho
(`severity`, `no_regen`, `connectivity`, `risk`, `cost`). Os pesos aprovados
ficam em `app.core.priority_weights.WEIGHTS`; aqui respondemos à pergunta
"quanto o ranking depende dessa escolha?".

Método (publicado no `methods.json`/`validation.json`):

- 1000 sorteios de uma Dirichlet com média nos pesos aprovados:
  ``alpha_i = concentration * w_i`` (concentração total 50, ou seja, os pesos
  variam alguns pontos percentuais em torno do valor aprovado);
- para cada sorteio, o escore de cada trecho é recalculado a partir dos
  componentes já publicados (sem STAC, sem re-rodar o build de satélite);
- ``top20_overlap`` é a fração dos 20 primeiros do ranking publicado que
  permanecem no top-20 do cenário;
- ``kendall_tau`` é o tau-b de Kendall entre o ranking completo publicado e o
  do cenário (empates descontados no denominador);
- ``rank_stability`` por trecho é a fração dos sorteios em que o trecho
  permanece no top-20. Um trecho do top-20 publicado com estabilidade abaixo
  de ``rank_stability_threshold`` (0,90) é sinalizado como instável;
- o top-20 é ``robust`` se a média de overlap e a de tau forem ambas >= 0,90,
  ``moderate`` se ambas >= 0,75, e ``fragile`` caso contrário.

A seed é a seed do build (mesma usada no bootstrap da confiança), então a
mesma seed reproduz exatamente o mesmo relatório.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from app.core.priority_weights import WEIGHTS

SENSITIVITY_METHOD = "dirichlet_weights"
DIRICHLET_DRAWS = 1000
DIRICHLET_CONCENTRATION = 50.0
DIRICHLET_SEED = 42
TOP_N = 20
RANK_STABILITY_THRESHOLD = 0.90
ROBUST_OVERLAP = 0.90
ROBUST_TAU = 0.90
MODERATE_OVERLAP = 0.75
MODERATE_TAU = 0.75

COMPONENT_ORDER = tuple(WEIGHTS)
RANK_STABILITY_DEFINITION = (
    "fração dos sorteios em que o trecho permanece no top-20"
)


def _base_weights(base_weights: Optional[Mapping[str, float]] = None) -> np.ndarray:
    source = base_weights if base_weights is not None else WEIGHTS
    try:
        values = np.asarray([float(source[k]) for k in COMPONENT_ORDER],
                            dtype=np.float64)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            f"pesos devem ter as chaves {COMPONENT_ORDER}: {source!r}"
        ) from exc
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError(f"pesos inválidos: {source!r}")
    total = float(values.sum())
    if abs(total - 1.0) > 1e-9:
        raise ValueError(f"pesos devem somar 1 (soma={total})")
    return values


def weight_draws(
    base_weights: Optional[Mapping[str, float]] = None,
    *,
    draws: int = DIRICHLET_DRAWS,
    concentration: float = DIRICHLET_CONCENTRATION,
    seed: int = DIRICHLET_SEED,
) -> np.ndarray:
    """Sorteios Dirichlet em torno dos pesos aprovados (média = pesos).

    Retorna uma matriz ``(draws, n_componentes)``; cada linha soma 1.
    """
    weights = _base_weights(base_weights)
    draws = int(draws)
    concentration = float(concentration)
    if draws <= 0:
        raise ValueError("draws deve ser > 0")
    if not math.isfinite(concentration) or concentration <= 0:
        raise ValueError("concentration deve ser > 0")
    alpha = concentration * weights
    if (alpha <= 0).any():
        raise ValueError("todos os pesos precisam ser > 0 para a Dirichlet")
    rng = np.random.default_rng(int(seed))
    return rng.dirichlet(alpha, size=draws)


def _pair_signs(scores: Sequence[float]) -> np.ndarray:
    values = np.asarray(scores, dtype=np.float64).ravel()
    n = values.size
    iu = np.triu_indices(n, 1)
    return np.sign(values[:, None] - values[None, :])[iu]


def _tau_from_signs(base_sign: np.ndarray, other_sign: np.ndarray) -> float:
    prod = base_sign * other_sign
    concordant = int(np.count_nonzero(prod > 0))
    discordant = int(np.count_nonzero(prod < 0))
    tie_base = int(np.count_nonzero((base_sign == 0) & (other_sign != 0)))
    tie_other = int(np.count_nonzero((base_sign != 0) & (other_sign == 0)))
    denom = math.sqrt(
        (concordant + discordant + tie_base)
        * (concordant + discordant + tie_other)
    )
    if denom == 0:
        # Todos os pares empatados nos dois rankings (ou n < 2): sem inversão.
        return 1.0
    return (concordant - discordant) / denom


def kendall_tau(
    base_scores: Sequence[float], other_scores: Sequence[float]
) -> float:
    """Tau-b de Kendall entre dois rankings de escores (empates descontados)."""
    base = np.asarray(base_scores, dtype=np.float64).ravel()
    other = np.asarray(other_scores, dtype=np.float64).ravel()
    if base.size != other.size:
        raise ValueError("rankings de tamanhos diferentes")
    if base.size < 2:
        return 1.0
    return _tau_from_signs(_pair_signs(base), _pair_signs(other))


def _score_matrix(reaches: Sequence[Mapping[str, Any]]) -> tuple[List[str], np.ndarray]:
    ids: List[str] = []
    rows: List[List[float]] = []
    for reach in reaches:
        reach_id = str(reach.get("id") or "")
        components = reach.get("components")
        if not isinstance(components, Mapping):
            raise ValueError(f"trecho {reach_id!r} sem components")
        row = []
        for key in COMPONENT_ORDER:
            try:
                value = float(components[key])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    f"trecho {reach_id!r} sem componente {key!r}"
                ) from exc
            if not math.isfinite(value):
                raise ValueError(
                    f"trecho {reach_id!r}: componente {key!r} não finito"
                )
            row.append(value)
        ids.append(reach_id)
        rows.append(row)
    if not rows:
        raise ValueError("sem trechos para a sensibilidade")
    return ids, np.asarray(rows, dtype=np.float64)


def _rank_order(scores: np.ndarray, ids: np.ndarray) -> np.ndarray:
    """Ordem decrescente de escore, com desempate estável pelo id."""
    return np.lexsort((ids, -scores))


def _robust_verdict(overlap: float, tau: float) -> str:
    if overlap >= ROBUST_OVERLAP and tau >= ROBUST_TAU:
        return "robust"
    if overlap >= MODERATE_OVERLAP and tau >= MODERATE_TAU:
        return "moderate"
    return "fragile"


def sensitivity_report(
    reaches: Sequence[Mapping[str, Any]],
    *,
    base_weights: Optional[Mapping[str, float]] = None,
    draws: int = DIRICHLET_DRAWS,
    concentration: float = DIRICHLET_CONCENTRATION,
    seed: int = DIRICHLET_SEED,
    top_n: int = TOP_N,
    stability_threshold: float = RANK_STABILITY_THRESHOLD,
) -> Dict[str, Any]:
    """Relatório de sensibilidade a partir dos componentes publicados.

    Não lê STAC, não recalcula estatísticas: usa os componentes que já estão
    no `reaches.geojson`. A mesma seed reproduz o mesmo relatório.
    """
    weights = _base_weights(base_weights)
    ids_list, components = _score_matrix(reaches)
    ids = np.asarray(ids_list, dtype=object)
    n = len(ids_list)
    draws = int(draws)
    top_n = max(1, int(top_n))
    # Com menos trechos que o top-20, o "top-20" é a lista inteira.
    effective_top_n = min(top_n, n)
    concentration = float(concentration)
    seed = int(seed)
    stability_threshold = float(stability_threshold)

    baseline_scores = components @ weights
    baseline_order = _rank_order(baseline_scores, ids)
    baseline_rank = np.empty(n, dtype=int)
    baseline_rank[baseline_order] = np.arange(1, n + 1)
    baseline_top = set(int(i) for i in baseline_order[:effective_top_n])
    base_sign = _pair_signs(baseline_scores)

    weights_draws = weight_draws(
        base_weights, draws=draws, concentration=concentration, seed=seed
    )
    overlap_sum = 0.0
    tau_sum = 0.0
    top_counts = np.zeros(n, dtype=int)
    for draw in weights_draws:
        scores = components @ draw
        order = _rank_order(scores, ids)
        top_counts[order[:effective_top_n]] += 1
        overlap_sum += (
            len(baseline_top & set(int(i) for i in order[:effective_top_n]))
            / effective_top_n
        )
        tau_sum += _tau_from_signs(base_sign, _pair_signs(scores))

    overlap_mean = overlap_sum / draws
    tau_mean = tau_sum / draws
    stability = top_counts / draws

    entries: List[Dict[str, Any]] = []
    unstable: List[Dict[str, Any]] = []
    for i in np.argsort(baseline_rank):
        item = {
            "id": ids_list[int(i)],
            "baseline_rank": int(baseline_rank[i]),
            "rank_stability": round(float(stability[i]), 4),
            "rank_unstable": bool(
                baseline_rank[i] <= effective_top_n
                and stability[i] < stability_threshold
            ),
        }
        entries.append(item)
        if item["rank_unstable"]:
            unstable.append(item)

    return {
        "method": SENSITIVITY_METHOD,
        "draws": draws,
        "concentration": concentration,
        "seed": seed,
        "top_n": top_n,
        "effective_top_n": effective_top_n,
        "n_reaches": n,
        "weights": {key: round(float(weights[i]), 6)
                    for i, key in enumerate(COMPONENT_ORDER)},
        "component_order": list(COMPONENT_ORDER),
        "rank_stability_definition": RANK_STABILITY_DEFINITION,
        "rank_stability_threshold": stability_threshold,
        "robust_thresholds": {
            "top20_overlap_mean": ROBUST_OVERLAP,
            "kendall_tau_mean": ROBUST_TAU,
            "moderate_overlap_mean": MODERATE_OVERLAP,
            "moderate_kendall_tau_mean": MODERATE_TAU,
        },
        "top20_overlap_mean": round(float(overlap_mean), 4),
        "kendall_tau_mean": round(float(tau_mean), 4),
        "top20_robust": _robust_verdict(overlap_mean, tau_mean),
        "n_rank_unstable": len(unstable),
        "rank_unstable": unstable,
        "reaches": entries,
    }


def annotate_rank_stability(
    reaches: Sequence[Dict[str, Any]], report: Mapping[str, Any]
) -> None:
    """Anexa `rank_stability`/`rank_unstable`/`baseline_rank` por trecho.

    Usado pelo build e pelo `refresh_sensitivity.py` para que o V12 possa
    reconciliar o relatório completo (`validation.json`) com o GeoJSON
    publicado, não só com o resumo do `methods.json`.
    """
    by_id = {str(item["id"]): item for item in report.get("reaches", [])}
    for reach in reaches:
        item = by_id.get(str(reach.get("id")))
        if item is None:
            continue
        reach["rank_stability"] = item["rank_stability"]
        reach["rank_unstable"] = item["rank_unstable"]
        reach["baseline_rank"] = item["baseline_rank"]


def sensitivity_summary(report: Mapping[str, Any]) -> Dict[str, Any]:
    """Resumo publicado no `methods.json` (o relatório completo vai no validation)."""
    return {
        "top20_overlap_mean": report["top20_overlap_mean"],
        "kendall_tau_mean": report["kendall_tau_mean"],
        "top20_robust": report["top20_robust"],
        "n_rank_unstable": report["n_rank_unstable"],
        "rank_unstable_ids": [r["id"] for r in report["rank_unstable"]],
    }


def sensitivity_metadata(report: Mapping[str, Any]) -> Dict[str, Any]:
    """Bloco `sensitivity` do `methods.json`: método, regra e resumo."""
    return {
        "method": report["method"],
        "draws": report["draws"],
        "concentration": report["concentration"],
        "seed": report["seed"],
        "top_n": report["top_n"],
        "weights": dict(report["weights"]),
        "component_order": list(report["component_order"]),
        "rank_stability_definition": report["rank_stability_definition"],
        "rank_stability_threshold": report["rank_stability_threshold"],
        "robust_thresholds": dict(report["robust_thresholds"]),
        "summary": sensitivity_summary(report),
    }
