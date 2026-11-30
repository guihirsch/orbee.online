"""Incerteza e congelamento da v5 (ticket #25, Fase 4).

Camada pura sobre os trechos já publicados da v5-portfolio. O escore pontual
não é recalculado: o Monte Carlo só responde "quão estável é o ranking?" e
publica intervalos/cenários ao lado do valor congelado.

Método
------
- **Pesos**: 1000 sorteios Dirichlet em torno dos pesos aprovados
  (concentração 50, seed fixa), como no gate V12.
- **Insumos**: deslocamento normal semeado por trecho, com sigma derivado do
  intervalo bootstrap de 90% já publicado (``score_ci``): ``sigma =
  largura/2 / 1,645``. O mesmo deslocamento entra nos componentes de insumo
  (severity, no_regen, connectivity e risk), preservando o escore médio.
- **Geometria**: cenários declarados de buffer/HAND (base, buffer fixo de
  200 m, HAND 2 m e HAND 10 m). A área restaurável muda pelo fator do cenário;
  a severidade acompanha com elasticidade 0,5 e o componente ``cost`` é
  recalculado com a referência congelada.
- **Combinado**: os três eixos juntos, um cenário de geometria por sorteio.

O relatório publica, por trecho, intervalo de escore (p5–p95), intervalo de
rank, probabilidade de permanecer no top-20 (``rank_stability``) e a marca
``rank_unstable`` quando a permanência fica abaixo do limiar. O top-20 é uma
medida de robustez, não de acurácia: sem campo, a v5 alega validade
convergente + robustez + reprodutibilidade.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from app.services.sensitivity import (
    _pair_signs,
    _tau_from_signs,
    weight_draws,
)

VERSION = "v5"
METHODS_VERSION = "v5-2026-11"
SOURCE_VERSION = "v5-portfolio"
METHOD = "scenario_monte_carlo"
UNCERTAINTY_METHOD = METHOD

DRAWS = 1000
SEED = 42
WEIGHT_CONCENTRATION = 50.0
TOP_N = 20
STABILITY_THRESHOLD = 0.90
ROBUST_OVERLAP = 0.90
ROBUST_TAU = 0.90
MODERATE_OVERLAP = 0.75
MODERATE_TAU = 0.75

COMPONENT_ORDER: Tuple[str, ...] = (
    "severity", "no_regen", "connectivity", "risk", "cost")
WEIGHTS: Dict[str, float] = {
    "severity": 0.35, "no_regen": 0.25, "connectivity": 0.20,
    "risk": 0.15, "cost": 0.05,
}
INPUT_COMPONENTS: Tuple[str, ...] = (
    "severity", "no_regen", "connectivity", "risk")

INPUT_CI_LEVEL = 0.90
INPUT_CI_Z = 1.6448536269514722
INPUT_SIGMA_MIN = 0.0015
INPUT_SIGMA_MAX = 0.15
INPUT_CLIP_Z = 2.0
GEOMETRY_SEVERITY_ELASTICITY = 0.5
BUFFER_FALLBACK_M = 200.0
HAND_REFERENCE_M = 5.0
GEOMETRY_SCENARIOS: Tuple[str, ...] = (
    "geometry_base", "buffer_200", "hand_2m", "hand_10m")
DEFAULT_HAND_SENSITIVITY = {"2m": 0.25327846704645246,
                            "5m": 0.3105322201385114,
                            "10m": 0.3818486089353667}
GEOMETRY_DESCRIPTIONS = {
    "geometry_base": "geometria publicada (buffer variável/HAND 5 m)",
    "buffer_200": "buffer fixo de 200 m (fallback do Código Florestal)",
    "hand_2m": "HAND 2 m (limiar mais restritivo)",
    "hand_10m": "HAND 10 m (limiar mais permissivo)",
}

FREEZE_RULES: Tuple[str, ...] = (
    "v5 é congelada como candidata; a v4 continua latest até o campo.",
    "Nenhum peso, corte, componente, geometria, insumo ou dado da v5 é "
    "ajustado depois do congelamento.",
    "Correção ou ajuste metodológico exige v6 em pasta nova, com diff "
    "explícito e nova validação.",
    "Os hashes do freeze.json são a evidência; qualquer divergência é uma "
    "nova versão, não uma edição da v5.",
    "O campo valida a v5 congelada; não se ajusta o alvo depois.",
)
FREEZE_CHANGE_POLICY = (
    "v5 congelada: qualquer mudança de pesos, cortes, componentes, geometria, "
    "sinal, custo, portfólio ou validação exige v6; a v5 não é editada."
)
FREEZE_PROMOTION = (
    "candidata congelada; v4 latest. A promoção depende do campo e de "
    "decisão explícita, nunca de reajuste do alvo."
)
FREEZE_REPORT = "docs/v5/09-congelamento-v5.md"

LIMITATIONS: Tuple[str, ...] = (
    "sem campo: intervalo e rank stability medem robustez do ranking, não "
    "acurácia",
    "os cenários de geometria usam a sensibilidade publicada (buffer "
    "200 m e HAND 2/5/10 m); não são um novo processamento de raster",
    "a incerteza de insumos usa o bootstrap já publicado (score_ci) como "
    "proxy; não repara erro de modelo, mistura de pixel ou viés de alerta",
    "o Monte Carlo não otimiza o portfólio em cada sorteio; mede a "
    "estabilidade do top-20 por escore",
    "a v5 continua um piloto de 78 trechos; não extrapolar para a bacia "
    "inteira",
    "OSM e DEM continuam aproximações de acesso/declive, sem levantamento "
    "de campo",
)


def _clamp(value: Any, lo: float = 0.0, hi: float = 1.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return lo
    if not math.isfinite(out):
        return lo
    return max(lo, min(hi, out))


def _num(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _properties(reach: Mapping[str, Any]) -> Mapping[str, Any]:
    props = reach.get("properties")
    return props if isinstance(props, Mapping) else reach


def _component(reach: Mapping[str, Any], name: str) -> float:
    return _clamp(((reach.get("components") or {}).get(name)), 0.0, 1.0)


def _buffer_and_width(reach: Mapping[str, Any]) -> Tuple[Optional[float],
                                                         Optional[float]]:
    geo = reach.get("geometry_v5") or {}
    buffer_m = reach.get("buffer_m", geo.get("buffer_m"))
    width_m = reach.get("width_m", geo.get("width_m"))
    try:
        buffer_m = float(buffer_m) if buffer_m is not None else None
    except (TypeError, ValueError):
        buffer_m = None
    try:
        width_m = float(width_m) if width_m is not None else None
    except (TypeError, ValueError):
        width_m = None
    return buffer_m, width_m


def _hand_ratios(manifest: Optional[Mapping[str, Any]]) -> Dict[str, float]:
    geo = (manifest or {}).get("geometry") or {}
    hand = geo.get("hand") or {}
    by = (hand.get("sensitivity") or {}).get("by_threshold") or {}
    values = {}
    for key, default in DEFAULT_HAND_SENSITIVITY.items():
        values[key] = _num(by.get(key), default)
    base = values.get("5m") or DEFAULT_HAND_SENSITIVITY["5m"]
    return {key: (value / base if base > 0 else 1.0)
            for key, value in values.items()}


def scenario_adjustments(
    reaches: Sequence[Mapping[str, Any]],
    manifest: Optional[Mapping[str, Any]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Fatores declarados de área/severidade/custo por cenário de geometria.

    O buffer publicado é a base. O cenário ``buffer_200`` força o fallback de
    200 m só nos trechos com largura medida; sem largura, o buffer já é o
    fallback e o fator fica 1. HAND 2/10 m usam a sensibilidade publicada no
    manifest (razão em relação ao limiar de 5 m). A severidade acompanha a
    área com elasticidade 0,5; não é um novo processamento de raster.
    """
    ratios = _hand_ratios(manifest)
    out: Dict[str, List[Dict[str, Any]]] = {
        name: [] for name in GEOMETRY_SCENARIOS}
    for reach in reaches:
        buffer_m, width_m = _buffer_and_width(reach)
        if width_m is not None and buffer_m and buffer_m > 0:
            buffer_factor = _clamp(
                BUFFER_FALLBACK_M / buffer_m, 0.25, 2.0)
        else:
            buffer_factor = 1.0
        area_factors = {
            "geometry_base": 1.0,
            "buffer_200": buffer_factor,
            "hand_2m": ratios["2m"],
            "hand_10m": ratios["10m"],
        }
        cost = reach.get("cost_v5") or {}
        base_units = cost.get("cost_units")
        reference = cost.get("reference_units")
        base_component = _component(reach, "cost")
        severity = _component(reach, "severity")
        for name in GEOMETRY_SCENARIOS:
            area_factor = float(area_factors[name])
            severity_factor = _clamp(
                1.0 + (area_factor - 1.0) * GEOMETRY_SEVERITY_ELASTICITY,
                0.5, 1.5)
            if base_units is not None and _num(reference) > 0:
                units = _num(base_units) * area_factor * severity_factor
                component = _clamp(1.0 - units / _num(reference))
            else:
                component = base_component
            out[name].append({
                "area_factor": round(area_factor, 6),
                "severity_factor": round(severity_factor, 6),
                "cost_units_factor": round(
                    area_factor * severity_factor, 6),
                "cost_component": round(component, 6),
                "severity_before": round(severity, 6),
            })
    return out


def _input_sigma(reach: Mapping[str, Any]) -> float:
    ci = reach.get("score_ci")
    try:
        lo, hi = float(ci[0]), float(ci[1])
        half = abs(hi - lo) / 2.0
    except (TypeError, ValueError, IndexError):
        half = 0.02
    sigma = half / INPUT_CI_Z
    return max(INPUT_SIGMA_MIN, min(INPUT_SIGMA_MAX, sigma))


def _rank_order(scores: np.ndarray, ids_int: np.ndarray) -> np.ndarray:
    """Ordem decrescente com desempate estável pelo id."""
    return np.lexsort((ids_int, -scores))


def _robust_verdict(overlap: float, tau: float) -> str:
    if overlap >= ROBUST_OVERLAP and tau >= ROBUST_TAU:
        return "robust"
    if overlap >= MODERATE_OVERLAP and tau >= MODERATE_TAU:
        return "moderate"
    return "fragile"


def _percentile(values: np.ndarray, q: float) -> float:
    return round(float(np.percentile(values, q)), 4)


def _summarize(
    name: str,
    scores: np.ndarray,
    *,
    reaches: Sequence[Mapping[str, Any]],
    ids_int: np.ndarray,
    baseline_rank: np.ndarray,
    baseline_top: set,
    base_sign: np.ndarray,
    effective_top_n: int,
    draws: int,
    top_n: int,
    stability_threshold: float,
) -> Dict[str, Any]:
    n = len(reaches)
    ranks = np.empty((draws, n), dtype=np.int64)
    top_counts = np.zeros(n, dtype=np.int64)
    overlap_sum = 0.0
    tau_sum = 0.0
    for d in range(draws):
        order = _rank_order(scores[d], ids_int)
        ranks[d, order] = np.arange(1, n + 1)
        top = set(int(i) for i in order[:effective_top_n])
        top_counts[list(top)] += 1
        overlap_sum += len(baseline_top & top) / max(effective_top_n, 1)
        tau_sum += _tau_from_signs(base_sign, _pair_signs(scores[d]))
    stability = top_counts / max(draws, 1)
    overlap_mean = overlap_sum / max(draws, 1)
    tau_mean = tau_sum / max(draws, 1)

    entries: List[Dict[str, Any]] = []
    unstable: List[Dict[str, Any]] = []
    for i in np.argsort(baseline_rank):
        values = scores[:, int(i)]
        rank_values = ranks[:, int(i)]
        lo = _percentile(values, 5)
        mid = _percentile(values, 50)
        hi = _percentile(values, 95)
        rank_lo = int(round(float(np.percentile(rank_values, 5))))
        rank_hi = int(round(float(np.percentile(rank_values, 95))))
        rank_lo = max(1, min(n, rank_lo))
        rank_hi = max(rank_lo, min(n, rank_hi))
        item = {
            "id": str(_properties(reaches[int(i)]).get("id")),
            "baseline_rank": int(baseline_rank[int(i)]),
            "score_interval": [lo, hi],
            "score_p50": mid,
            "score_mean": round(float(np.mean(values)), 4),
            "score_sd": round(float(np.std(values, ddof=1)), 4),
            "rank_interval": [rank_lo, rank_hi],
            "rank_stability": round(float(stability[int(i)]), 4),
            "top20_probability": round(float(stability[int(i)]), 4),
            "rank_unstable": bool(
                baseline_rank[int(i)] <= effective_top_n
                and stability[int(i)] < stability_threshold),
        }
        entries.append(item)
        if item["rank_unstable"]:
            unstable.append({
                "id": item["id"],
                "baseline_rank": item["baseline_rank"],
                "rank_stability": item["rank_stability"],
                "rank_unstable": True,
            })
    return {
        "name": name,
        "n_reaches": n,
        "draws": draws,
        "top_n": top_n,
        "effective_top_n": effective_top_n,
        "stability_threshold": stability_threshold,
        "top20_overlap_mean": round(overlap_mean, 4),
        "kendall_tau_mean": round(tau_mean, 4),
        "top20_robust": _robust_verdict(overlap_mean, tau_mean),
        "n_rank_unstable": len(unstable),
        "rank_unstable": unstable,
        "reaches": entries,
    }


def build_uncertainty(
    reaches: Sequence[Mapping[str, Any]],
    manifest: Optional[Mapping[str, Any]] = None,
    *,
    draws: int = DRAWS,
    seed: int = SEED,
    top_n: int = TOP_N,
    stability_threshold: float = STABILITY_THRESHOLD,
) -> Dict[str, Any]:
    """Monte Carlo semeado de pesos, insumos e geometria sobre a v5."""
    reach_list = [dict(_properties(r)) for r in reaches]
    if not reach_list:
        raise ValueError("incerteza sem trechos")
    ids = [str(r.get("id") or "") for r in reach_list]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError("ids ausentes/duplicados na incerteza")
    draws = int(draws)
    top_n = max(1, int(top_n))
    if draws <= 0:
        raise ValueError("draws deve ser > 0")
    n = len(reach_list)
    effective_top_n = min(top_n, n)
    ids_int = np.arange(n, dtype=np.int64)
    comps = np.asarray([
        [_component(r, key) for key in COMPONENT_ORDER]
        for r in reach_list
    ], dtype=np.float64)
    published = np.asarray(
        [_num(r.get("score")) for r in reach_list], dtype=np.float64)
    base_order = _rank_order(published, ids_int)
    baseline_rank = np.empty(n, dtype=np.int64)
    baseline_rank[base_order] = np.arange(1, n + 1)
    baseline_top = set(int(i) for i in base_order[:effective_top_n])
    base_sign = _pair_signs(published)

    weights = np.asarray([WEIGHTS[key] for key in COMPONENT_ORDER])
    weight_matrix = weight_draws(
        WEIGHTS, draws=draws, concentration=WEIGHT_CONCENTRATION, seed=seed)

    # Insumos: um deslocamento normal por trecho, compartilhado pelos
    # componentes de insumo. sigma = semi-largura do CI 90% / 1,645.
    rng_input = np.random.default_rng(int(seed) + 1009)
    z = np.clip(rng_input.standard_normal((draws, n)),
                -INPUT_CLIP_Z, INPUT_CLIP_Z)
    sigma = np.asarray([_input_sigma(r) for r in reach_list])
    input_weight_sum = float(weights[[COMPONENT_ORDER.index(k)
                                      for k in INPUT_COMPONENTS]].sum())
    input_delta = np.zeros((draws, n, len(COMPONENT_ORDER)))
    shift = (z * sigma[None, :] / max(input_weight_sum, 1e-9))
    for key in INPUT_COMPONENTS:
        input_delta[:, :, COMPONENT_ORDER.index(key)] = shift

    # Geometria: cenário por sorteio; deltas de severidade e cost.
    adjustments = scenario_adjustments(reach_list, manifest)
    scenario_names = list(GEOMETRY_SCENARIOS)
    geom_deltas = np.zeros((len(scenario_names), n, len(COMPONENT_ORDER)))
    for s, name in enumerate(scenario_names):
        rows = adjustments[name]
        for i, row in enumerate(rows):
            geom_deltas[s, i, 0] = (
                row["severity_before"] * row["severity_factor"]
                - row["severity_before"])
            geom_deltas[s, i, 4] = (
                row["cost_component"] - comps[i, 4])
    rng_geom = np.random.default_rng(int(seed) + 2027)
    geom_choice = rng_geom.integers(0, len(scenario_names), size=draws)
    geom_delta = geom_deltas[geom_choice]

    base = comps[None, :, :]
    weights_scores = np.einsum("dk,nk->dn", weight_matrix, comps)
    inputs_adj = np.clip(base + input_delta, 0.0, 1.0)
    inputs_scores = np.einsum("k,dnk->dn", weights, inputs_adj)
    geom_adj = np.clip(base + geom_delta, 0.0, 1.0)
    geom_scores = np.einsum("k,dnk->dn", weights, geom_adj)
    combined_adj = np.clip(base + input_delta + geom_delta, 0.0, 1.0)
    combined_scores = np.einsum("dk,dnk->dn", weight_matrix, combined_adj)

    common = dict(
        reaches=reach_list, ids_int=ids_int, baseline_rank=baseline_rank,
        baseline_top=baseline_top, base_sign=base_sign,
        effective_top_n=effective_top_n, draws=draws, top_n=top_n,
        stability_threshold=float(stability_threshold),
    )
    summaries = {
        "weights": _summarize("weights", weights_scores, **common),
        "inputs": _summarize("inputs", inputs_scores, **common),
        "geometry": _summarize("geometry", geom_scores, **common),
        "combined": _summarize("combined", combined_scores, **common),
    }
    combined = summaries["combined"]
    by_scenario = {
        name: {entry["id"]: entry for entry in summaries[name]["reaches"]}
        for name in ("weights", "inputs", "geometry")
    }
    for entry in combined["reaches"]:
        entry["scenarios"] = {
            name: {
                "score_interval": by_scenario[name][entry["id"]][
                    "score_interval"],
                "rank_interval": by_scenario[name][entry["id"]][
                    "rank_interval"],
                "rank_stability": by_scenario[name][entry["id"]][
                    "rank_stability"],
                "rank_unstable": by_scenario[name][entry["id"]][
                    "rank_unstable"],
            }
            for name in ("weights", "inputs", "geometry")
        }

    hand_meta = ((manifest or {}).get("geometry") or {}).get("hand") or {}
    by_threshold = (hand_meta.get("sensitivity") or {}).get(
        "by_threshold") or DEFAULT_HAND_SENSITIVITY
    return {
        "method": METHOD,
        "version": VERSION,
        "source_version": SOURCE_VERSION,
        "seed": int(seed),
        "draws": draws,
        "weight_concentration": WEIGHT_CONCENTRATION,
        "top_n": top_n,
        "effective_top_n": effective_top_n,
        "stability_threshold": float(stability_threshold),
        "robust_thresholds": {
            "top20_overlap_mean": ROBUST_OVERLAP,
            "kendall_tau_mean": ROBUST_TAU,
            "moderate_overlap_mean": MODERATE_OVERLAP,
            "moderate_kendall_tau_mean": MODERATE_TAU,
        },
        "input_model": {
            "method": "bootstrap_ci_normal",
            "ci_level": INPUT_CI_LEVEL,
            "z": INPUT_CI_Z,
            "sigma_rule": (
                "sigma = (score_ci_p95 - score_ci_p5) / 2 / 1.645; "
                f"piso {INPUT_SIGMA_MIN}, teto {INPUT_SIGMA_MAX}"),
            "clip_z": INPUT_CLIP_Z,
            "components": list(INPUT_COMPONENTS),
            "seed": int(seed) + 1009,
        },
        "geometry": {
            "method": "published_geometry_sensitivity",
            "buffer_fallback_m": BUFFER_FALLBACK_M,
            "hand_reference_m": HAND_REFERENCE_M,
            "hand_sensitivity": {
                key: round(_num(value), 6)
                for key, value in by_threshold.items()},
            "severity_elasticity": GEOMETRY_SEVERITY_ELASTICITY,
            "scenarios": [
                {"name": name, "description": GEOMETRY_DESCRIPTIONS[name]}
                for name in scenario_names
            ],
            "rule": (
                "área pelo fator do cenário; severidade = 1 + 0,5·(fator-1), "
                "limitada a [0,5; 1,5]; cost recalculado com a referência "
                "congelada"),
            "seed": int(seed) + 2027,
        },
        "intervals": {
            "level": 0.90,
            "score": "p5_p95",
            "rank": "p5_p95",
            "quantile_method": "linear",
        },
        "scenarios": summaries,
        "combined": combined,
        "limitations": list(LIMITATIONS),
    }


def annotate_uncertainty(
    reaches: Sequence[Dict[str, Any]], report: Mapping[str, Any]
) -> None:
    """Anexa ``uncertainty_v5`` por trecho sem tocar no escore publicado."""
    combined = (report.get("combined") or {}).get("reaches") or []
    by_id = {str(entry["id"]): entry for entry in combined}
    for reach in reaches:
        rid = str(_properties(reach).get("id"))
        entry = by_id.get(rid)
        if entry is None:
            raise ValueError(f"trecho {rid!r} sem entrada de incerteza")
        scenarios = {
            name: {
                "score_interval": block["score_interval"],
                "rank_interval": block["rank_interval"],
                "rank_stability": block["rank_stability"],
                "rank_unstable": block["rank_unstable"],
            }
            for name, block in (entry.get("scenarios") or {}).items()
        }
        target = reach if isinstance(reach, dict) else {}
        target["uncertainty_v5"] = {
            "method": METHOD,
            "draws": report["draws"],
            "seed": report["seed"],
            "score_interval": entry["score_interval"],
            "score_p50": entry["score_p50"],
            "score_sd": entry["score_sd"],
            "rank_interval": entry["rank_interval"],
            "rank_stability": entry["rank_stability"],
            "rank_unstable": entry["rank_unstable"],
            "top20_probability": entry["top20_probability"],
            "baseline_rank": entry["baseline_rank"],
            "scenarios": scenarios,
            "note": (
                "Monte Carlo de pesos + insumos + geometria; mede robustez "
                "do ranking, não é acurácia. O escore pontual é o da "
                "v5-portfolio congelado e não foi ajustado."),
        }


def assert_uncertainty_consistent(
    report: Mapping[str, Any], reaches: Sequence[Mapping[str, Any]]
) -> None:
    """Falha alto se o relatório de incerteza for impossível/incompleto."""
    if report.get("method") != METHOD:
        raise ValueError(f"método de incerteza inválido: {report.get('method')!r}")
    draws = int(report.get("draws") or 0)
    if draws <= 0:
        raise ValueError("draws de incerteza <= 0")
    combined = report.get("combined") or {}
    entries = combined.get("reaches") or []
    expected = [str(_properties(r).get("id")) for r in reaches]
    got = [str(e.get("id")) for e in entries]
    if len(expected) != len(got) or set(expected) != set(got):
        raise ValueError("trechos do relatório de incerteza não reconciliam")
    ranks = [int(e.get("baseline_rank") or 0) for e in entries]
    if sorted(ranks) != list(range(1, len(expected) + 1)):
        raise ValueError(f"baseline_rank inválido: {sorted(ranks)[:10]}")
    unstable = 0
    for entry in entries:
        stability = float(entry.get("rank_stability"))
        prob = float(entry.get("top20_probability"))
        if not 0.0 <= stability <= 1.0 or not 0.0 <= prob <= 1.0:
            raise ValueError(
                f"{entry.get('id')}: rank_stability fora de [0,1]")
        if abs(stability - prob) > 1e-9:
            raise ValueError(
                f"{entry.get('id')}: top20_probability != rank_stability")
        score_ci = entry.get("score_interval") or []
        if (len(score_ci) != 2
                or not 0.0 <= float(score_ci[0]) <= float(score_ci[1]) <= 1.0):
            raise ValueError(f"{entry.get('id')}: score_interval inválido")
        if not float(score_ci[0]) <= float(entry.get("score_p50")) <= float(
                score_ci[1]):
            raise ValueError(f"{entry.get('id')}: score_p50 fora do intervalo")
        rank_ci = entry.get("rank_interval") or []
        if (len(rank_ci) != 2 or int(rank_ci[0]) < 1
                or int(rank_ci[0]) > int(rank_ci[1])
                or int(rank_ci[1]) > len(expected)):
            raise ValueError(f"{entry.get('id')}: rank_interval inválido")
        if bool(entry.get("rank_unstable")):
            unstable += 1
            if int(entry.get("baseline_rank")) > int(
                    combined.get("effective_top_n") or 0):
                raise ValueError(
                    f"{entry.get('id')}: instável fora do top-20 publicado")
            if stability >= float(combined.get("stability_threshold")):
                raise ValueError(
                    f"{entry.get('id')}: instável acima do limiar")
        if set(entry.get("scenarios") or {}) != {
                "weights", "inputs", "geometry"}:
            raise ValueError(f"{entry.get('id')}: cenários incompletos")
    if unstable != int(combined.get("n_rank_unstable") or 0):
        raise ValueError("n_rank_unstable não reconcilia")
    if set(report.get("scenarios") or {}) != {
            "weights", "inputs", "geometry", "combined"}:
        raise ValueError("cenários do relatório incompletos")
    for name, summary in report["scenarios"].items():
        overlap = float(summary.get("top20_overlap_mean"))
        tau = float(summary.get("kendall_tau_mean"))
        if not 0.0 <= overlap <= 1.0 or not -1.0 <= tau <= 1.0:
            raise ValueError(f"cenário {name}: overlap/tau fora do intervalo")
        if summary.get("top20_robust") not in (
                "robust", "moderate", "fragile"):
            raise ValueError(f"cenário {name}: veredito inválido")


def uncertainty_metadata(report: Mapping[str, Any]) -> Dict[str, Any]:
    """Bloco compacto para methods.json/manifest.json (sem os 78 trechos)."""
    combined = report.get("combined") or {}
    return {
        "method": report.get("method"),
        "version": report.get("version"),
        "source_version": report.get("source_version"),
        "seed": report.get("seed"),
        "draws": report.get("draws"),
        "top_n": report.get("top_n"),
        "effective_top_n": report.get("effective_top_n"),
        "stability_threshold": report.get("stability_threshold"),
        "robust_thresholds": report.get("robust_thresholds"),
        "input_model": report.get("input_model"),
        "geometry": report.get("geometry"),
        "intervals": report.get("intervals"),
        "scenarios": {
            name: {
                "top20_overlap_mean": summary.get("top20_overlap_mean"),
                "kendall_tau_mean": summary.get("kendall_tau_mean"),
                "top20_robust": summary.get("top20_robust"),
                "n_rank_unstable": summary.get("n_rank_unstable"),
                "rank_unstable_ids": [
                    item["id"] for item in summary.get("rank_unstable") or []],
            }
            for name, summary in (report.get("scenarios") or {}).items()
        },
        "combined": {
            "top20_overlap_mean": combined.get("top20_overlap_mean"),
            "kendall_tau_mean": combined.get("kendall_tau_mean"),
            "top20_robust": combined.get("top20_robust"),
            "n_rank_unstable": combined.get("n_rank_unstable"),
            "rank_unstable": combined.get("rank_unstable"),
        },
        "limitations": list(report.get("limitations") or []),
    }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def freeze_artifact_names() -> Tuple[str, ...]:
    return (
        "reaches.geojson", "summary.json", "methods.json", "manifest.json",
        "coverage.json", "ablation.json", "portfolio_ablation.json",
        "portfolio.json", "field.json", "uncertainty.json",
    )


def freeze_metadata(
    *,
    basin: str,
    version: str,
    source_version: str,
    methods_version: str,
    seed: int,
    draws: int,
    weights: Mapping[str, float],
    band_cutoffs: Mapping[str, float],
    artifact_hashes: Mapping[str, str],
    frozen_at: str,
    synthetic: bool,
    source_hashes: Optional[Mapping[str, str]] = None,
    git_commit: Optional[str] = None,
) -> Dict[str, Any]:
    """Documento de congelamento com hashes, regras e política de mudança."""
    if not artifact_hashes:
        raise ValueError("freeze sem hashes de artefatos")
    return {
        "basin": basin,
        "version": version,
        "source_version": source_version,
        "methods_version": methods_version,
        "method": "sha256_artifact_freeze",
        "frozen": True,
        "candidate": True,
        "latest": "v4",
        "promotion": FREEZE_PROMOTION,
        "frozen_at": frozen_at,
        "synthetic": bool(synthetic),
        "seed": int(seed),
        "draws": int(draws),
        "weights": {key: float(value) for key, value in weights.items()},
        "band_cutoffs": {key: float(value)
                         for key, value in band_cutoffs.items()},
        "artifacts": dict(sorted(artifact_hashes.items())),
        "source_artifacts": dict(sorted((source_hashes or {}).items())),
        "rules": list(FREEZE_RULES),
        "change_policy": FREEZE_CHANGE_POLICY,
        "report": FREEZE_REPORT,
        "generated_by": "backend/jobs/build_v5_freeze.py",
        "git_commit": git_commit,
        "note": (
            "v5 congelada como candidata; v4 latest. O campo decide a "
            "promoção; nenhum ajuste de pesos, cortes ou alvo depois."),
    }


def verify_freeze_hashes(
    directory: Path, freeze_doc: Mapping[str, Any]
) -> List[str]:
    """Lista arquivos ausentes/divergentes; lista vazia = congelamento íntegro."""
    errors: List[str] = []
    for name, expected in sorted((freeze_doc.get("artifacts") or {}).items()):
        path = directory / name
        if not path.is_file():
            errors.append(str(name))
            continue
        if sha256_file(path) != str(expected):
            errors.append(str(name))
    return errors


def json_safe(value: Any) -> Any:
    from app.services.v5_signal import json_safe as _json_safe

    return _json_safe(value)
