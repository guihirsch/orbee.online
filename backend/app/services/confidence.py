"""Confiança e intervalo do escore por trecho (ticket #7).

Regra publicada no `methods.json`/`manifest.json`:

- `low` quando `n_cenas_min < 3`, `valid_fraction < 0.60` ou a largura do
  `score_ci` (p95 - p05) for maior que 0,10;
- `medium` quando nenhum gatilho de `low` dispara, mas algum indicador está
  na faixa limítrofe (`valid_fraction < 0.75` ou largura do CI > 0,08);
- `high` caso contrário.

`n_cenas_min` é o mínimo de cenas entre as janelas que entram no escore
(baseline/pos/regen; pré/pos/regen quando a baseline não é utilizável).
`valid_fraction` é a fração válida do buffer na janela atual (`regen`).

O `score_ci` `[p05, p95]` vem de um bootstrap semeado dos pixels válidos do
buffer: 1000 reamostragens com reposição, refazendo o escore em cada uma. A
semente é derivada da seed do build + id do trecho, então a mesma seed
reproduz o mesmo intervalo. Quando só as estatísticas publicadas estão
disponíveis (reexecução de artefato antigo), os pixels são reconstruídos de
forma determinística a partir de `ndvi_mean`/`frac_critico`/`ndvi_min`/`ndvi_max`
para o bootstrap continuar possível e reprodutível.
"""

from __future__ import annotations

import hashlib
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

SCORE_WINDOWS = ("baseline", "pos", "regen")
LEGACY_SCORE_WINDOWS = ("pre", "pos", "regen")

BOOTSTRAP_DRAWS = 1000
BOOTSTRAP_SEED = 42
CI_QUANTILES = (5.0, 95.0)
DEFAULT_NDVI_CRITICAL = 0.2

LOW_MIN_SCENES = 3
LOW_VALID_FRACTION = 0.60
LOW_CI_WIDTH = 0.10
MEDIUM_VALID_FRACTION = 0.75
MEDIUM_CI_WIDTH = 0.08


def confidence_rule() -> Dict[str, Any]:
    """Regra serializável para `methods.json`/`manifest.json` e a UI."""
    return {
        "method": "seeded_bootstrap",
        "draws": BOOTSTRAP_DRAWS,
        "quantiles": list(CI_QUANTILES),
        "seed_derivation": "sha256(build_seed:reach_id)",
        "score_windows": list(SCORE_WINDOWS),
        "legacy_score_windows": list(LEGACY_SCORE_WINDOWS),
        "low": {
            "n_cenas_min_lt": LOW_MIN_SCENES,
            "valid_fraction_lt": LOW_VALID_FRACTION,
            "ci_width_gt": LOW_CI_WIDTH,
        },
        "medium": {
            "valid_fraction_lt": MEDIUM_VALID_FRACTION,
            "ci_width_gt": MEDIUM_CI_WIDTH,
        },
        "high": "nenhum gatilho de low e fora da faixa limítrofe",
    }


def _num(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if out == out else default  # NaN → default


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def usable_baseline(stats_by_window: Mapping[str, Any]) -> bool:
    """Mesma regra do `score_reach`: baseline com cenas e pixels é referência."""
    baseline = stats_by_window.get("baseline") or {}
    return (_num(baseline.get("n_cenas"), 0.0) > 0
            and _num(baseline.get("n_pixels_buffer"), 0.0) > 0)


def score_windows(stats_by_window: Mapping[str, Any]) -> Tuple[str, ...]:
    return SCORE_WINDOWS if usable_baseline(stats_by_window) else LEGACY_SCORE_WINDOWS


def n_cenas_min(stats_by_window: Mapping[str, Any]) -> int:
    """Mínimo de cenas entre as janelas que entram no escore."""
    vals = []
    for window in score_windows(stats_by_window):
        stats = stats_by_window.get(window) or {}
        vals.append(int(_num(stats.get("n_cenas"), 0.0)))
    return min(vals) if vals else 0


def valid_fraction_from_stats(stats_by_window: Mapping[str, Any]) -> float:
    """Fração válida do buffer na janela atual (regen; pós como fallback)."""
    for window in ("regen", "pos", "pre"):
        stats = stats_by_window.get(window) or {}
        if "frac_validos" in stats:
            return round(_clamp(_num(stats.get("frac_validos")), 0.0, 1.0), 4)
    return 0.0


def ci_width(score_ci: Optional[Sequence[float]]) -> float:
    if not score_ci or len(score_ci) < 2:
        return float("inf")
    return max(0.0, _num(score_ci[1]) - _num(score_ci[0]))


def confidence_label(
    n_cenas_min_value: int,
    valid_fraction: float,
    score_ci: Optional[Sequence[float]],
) -> str:
    """Rótulo low/medium/high conforme a regra documentada."""
    if score_ci is None or len(score_ci) < 2:
        return "low"
    width = ci_width(score_ci)
    if (n_cenas_min_value < LOW_MIN_SCENES
            or valid_fraction < LOW_VALID_FRACTION
            or width > LOW_CI_WIDTH):
        return "low"
    if valid_fraction < MEDIUM_VALID_FRACTION or width > MEDIUM_CI_WIDTH:
        return "medium"
    return "high"


def seed_for_reach(seed: int, reach_id: str) -> int:
    """Semente estável por trecho (mesma seed do build + id)."""
    digest = hashlib.sha256(f"{seed}:{reach_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def _pseudo_pixels(n: int, mean: float, frac: float, lo: float, hi: float) -> np.ndarray:
    """Reconstrói pixels determinísticos a partir das estatísticas publicadas.

    Usado só quando o artefato não traz os pixels do buffer (reexecução). A
    distribuição preserva aproximadamente média, fração crítica e extremos;
    o bootstrap continua sendo uma reamostragem dos pixels reconstruídos.
    """
    n = max(int(n), 1)
    mean = _clamp(_num(mean, 0.5), -1.0, 1.0)
    frac = _clamp(_num(frac, 0.0), 0.0, 1.0)
    lo = _clamp(_num(lo, mean - 0.2), -1.0, 0.1999)
    hi = _clamp(_num(hi, mean + 0.2), 0.2, 1.0)

    n_crit = min(n, max(0, int(round(frac * n))))
    n_non = n - n_crit
    parts: List[np.ndarray] = []
    crit = None
    non = None
    if n_crit:
        crit = np.linspace(min(lo, 0.1999), 0.1999, n_crit)
        parts.append(crit)
    if n_non:
        non = np.linspace(max(0.2, lo), max(hi, 0.2), n_non)
        parts.append(non)

    if not parts:
        return np.full(n, mean)

    vals = np.concatenate(parts)
    if n_non:
        # Ajusta o grupo não-crítico para bater a média publicada, sem mexer
        # na fração crítica (que fica toda abaixo de 0,2).
        crit_sum = float(crit.sum()) if crit is not None else 0.0
        target = (mean * n - crit_sum) / n_non
        target = _clamp(target, 0.2, 1.0)
        non = non + (target - float(non.mean()))
        np.clip(non, 0.2, 1.0, out=non)
        vals = np.concatenate([crit, non]) if crit is not None else non
    return np.asarray(vals, dtype=np.float64)


def reconstructed_samples(
    stats_by_window: Mapping[str, Any],
    windows: Optional[Sequence[str]] = None,
) -> Dict[str, np.ndarray]:
    """Pixels determinísticos para janelas sem amostras (fallback)."""
    out: Dict[str, np.ndarray] = {}
    for window in windows or score_windows(stats_by_window):
        stats = stats_by_window.get(window) or {}
        n = int(_num(stats.get("n_pixels_validos"), 0.0))
        if n <= 0:
            continue
        out[window] = _pseudo_pixels(
            n,
            _num(stats.get("ndvi_mean"), 0.5),
            _num(stats.get("frac_critico"), 0.0),
            _num(stats.get("ndvi_min"), -0.5),
            _num(stats.get("ndvi_max"), 0.8),
        )
    return out


def bootstrap_score_ci(
    samples: Mapping[str, Any],
    stats_by_window: Mapping[str, Any],
    *,
    neighbor_regen_mean: float = 0.5,
    reach_area_ha: float = 5.0,
    seed: int = BOOTSTRAP_SEED,
    draws: int = BOOTSTRAP_DRAWS,
    ndvi_critical: float = DEFAULT_NDVI_CRITICAL,
    quantiles: Sequence[float] = CI_QUANTILES,
    score_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> List[float]:
    """Bootstrap do escore reamostrando os pixels válidos de cada janela.

    `samples[window]` são os NDVI válidos dentro do buffer. Janelas sem
    amostra usam o valor pontual das estatísticas (sem incerteza de pixel).
    Retorna `[p05, p95]` do escore, arredondado a 4 casas.
    """
    windows = score_windows(stats_by_window)
    draws = max(int(draws), 1)
    rng = np.random.default_rng(int(seed))
    if score_fn is None:
        from app.services.reaches_service import score_reach

        score_fn = score_reach

    means: Dict[str, np.ndarray] = {}
    fracs: Dict[str, np.ndarray] = {}
    for window in windows:
        stats = stats_by_window.get(window) or {}
        values = samples.get(window)
        if values is not None:
            arr = np.asarray(values, dtype=np.float64).ravel()
            arr = arr[np.isfinite(arr)]
        else:
            arr = np.empty(0)
        if arr.size:
            idx = rng.integers(0, arr.size, size=(draws, arr.size))
            resampled = arr[idx]
            means[window] = resampled.mean(axis=1)
            fracs[window] = (resampled < ndvi_critical).mean(axis=1)
        else:
            means[window] = np.full(draws, _num(stats.get("ndvi_mean")))
            fracs[window] = np.full(draws, _num(stats.get("frac_critico")))

    scores = np.empty(draws, dtype=np.float64)
    for i in range(draws):
        window_stats = {}
        for window in windows:
            stats = dict(stats_by_window.get(window) or {})
            stats["ndvi_mean"] = float(means[window][i])
            stats["frac_critico"] = float(fracs[window][i])
            window_stats[window] = stats
        pre_stats = (window_stats.get("pre")
                     or stats_by_window.get("pre") or {})
        out = score_fn(
            pre_stats,
            window_stats["pos"],
            window_stats["regen"],
            neighbor_regen_mean=neighbor_regen_mean,
            reach_area_ha=reach_area_ha,
            stats_baseline=window_stats.get("baseline"),
        )
        scores[i] = float(out["score"])

    lo, hi = np.percentile(scores, list(quantiles))
    return [round(float(lo), 4), round(float(hi), 4)]


def confidence_fields(
    stats_by_window: Mapping[str, Any],
    *,
    samples: Optional[Mapping[str, Any]] = None,
    published_ci: Optional[Sequence[float]] = None,
    neighbor_regen_mean: float = 0.5,
    reach_area_ha: float = 5.0,
    seed: int = BOOTSTRAP_SEED,
    draws: int = BOOTSTRAP_DRAWS,
    ndvi_critical: float = DEFAULT_NDVI_CRITICAL,
) -> Dict[str, Any]:
    """Campos publicados por trecho: n_cenas_min, valid_fraction, CI, confidence.

    Um `score_ci` já publicado é preservado (reprocessar o artefato não muda o
    intervalo). Sem ele, usa os pixels do build quando disponíveis; senão
    reconstrói pixels determinísticos a partir das estatísticas.
    """
    n_min = n_cenas_min(stats_by_window)
    valid_fraction = valid_fraction_from_stats(stats_by_window)

    if published_ci is not None and len(published_ci) >= 2:
        score_ci = [round(_num(published_ci[0]), 4),
                    round(_num(published_ci[1]), 4)]
        lo, hi = sorted(score_ci)
        score_ci = [lo, hi]
    else:
        windows = score_windows(stats_by_window)
        use_samples = reconstructed_samples(stats_by_window, windows)
        for window, values in (samples or {}).items():
            if window in windows and values is not None and len(values) > 0:
                use_samples[window] = values
        score_ci = bootstrap_score_ci(
            use_samples,
            stats_by_window,
            neighbor_regen_mean=neighbor_regen_mean,
            reach_area_ha=reach_area_ha,
            seed=seed,
            draws=draws,
            ndvi_critical=ndvi_critical,
        )

    return {
        "n_cenas_min": n_min,
        "valid_fraction": valid_fraction,
        "score_ci": score_ci,
        "confidence": confidence_label(n_min, valid_fraction, score_ci),
    }
