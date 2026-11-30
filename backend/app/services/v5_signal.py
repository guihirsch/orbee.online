"""Sinal v5 — integração de S1/S2, gap-fill, série longa e ablação (#22).

O prefactor ``signal.py`` (#21) define as fórmulas puras. Este módulo liga
essas fórmulas ao contrato publicado pela v5-sinal:

- índices ópticos interpretáveis (NDVI, NDMI, EVI, SAVI) sobre a máscara
  restaurável da v5-geometria;
- SAR Sentinel-1 RTC (VV/VH) como complemento estrutural, em potência linear;
- série anual 2019–2026 na estação seca (jun–ago);
- gap-fill transparente: S2 → Landsat C2 L2 → interpolação linear curta;
- tendência Theil–Sen/OLS e quebra de degrau descritiva;
- ablação v5-geometria × v5-sinal por escore, rank e confiança.

Nada aqui lê STAC ou raster: as funções recebem arrays já recortados na mesma
grade. O job ``backend/jobs/build_v5_signal.py`` faz a aquisição. Nenhum peso,
banda ou componente do índice v4 é alterado: o sinal muda as **observações**
(mais cenas, Landsat e série longa), não a fórmula do escore.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np

OPTICAL_INDICES = ("ndvi", "ndmi", "evi", "savi")
SERIES_YEARS = tuple(range(2019, 2027))
SERIES_MONTHS = (6, 7, 8)
SERIES_WINDOW = ("06-01", "08-31")
MAX_GAP_YEARS = 2
SCORE_WINDOWS = ("baseline", "pos", "regen")
BAND_ORDER = ("Baixa", "Média", "Alta", "Urgente")
CONFIDENCE_ORDER = ("low", "medium", "high")

NDVI_CRITICAL = 0.2
NDVI_MODERATE = 0.5
NDMI_CRITICAL = 0.0
SAR_RVI_MAX = 10.0


def _num(value: Any, default: float = float("nan")) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _as_float_array(value: Any, name: str) -> np.ndarray:
    try:
        arr = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} não é numérico: {value!r}") from exc
    return arr


def _same_shape(arrays: Mapping[str, np.ndarray]) -> Tuple[int, ...]:
    shapes = {name: arr.shape for name, arr in arrays.items()}
    if len(set(shapes.values())) > 1:
        raise ValueError(f"arrays devem ter o mesmo shape: {shapes}")
    return next(iter(shapes.values()))


def _mean_or_nan(arr: np.ndarray, ok: np.ndarray) -> float:
    if not np.any(ok):
        return float("nan")
    return float(np.mean(arr[ok]))


# ---------------------------------------------------------------------------
# Gap-fill


def gap_fill_series(
    values: Sequence[Any],
    *,
    max_gap_years: int = MAX_GAP_YEARS,
) -> Dict[str, Any]:
    """Preenche lacunas internas curtas por interpolação linear.

    Só preenche entre duas observações finitas. Borda (antes da primeira ou
    depois da última) e lacunas com mais de ``max_gap_years`` anos consecutivos
    ficam ``None``/``missing``. A série publicada mantém o valor observado; o
    preenchido é separado em ``filled`` e ``source``. Não inventa zero.
    """
    try:
        max_gap = int(max_gap_years)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"max_gap_years inválido: {max_gap_years!r}") from exc
    if max_gap < 0:
        raise ValueError(f"max_gap_years deve ser >= 0: {max_gap_years!r}")

    raw = list(values)
    arr = np.full(len(raw), np.nan, dtype=np.float64)
    observed = np.zeros(len(raw), dtype=bool)
    for i, value in enumerate(raw):
        if value is None:
            continue
        val = _num(value)
        if math.isfinite(val):
            arr[i] = val
            observed[i] = True

    filled = arr.copy()
    source = np.where(observed, "observed", "missing").astype(object)
    idx = np.flatnonzero(observed)
    for left, right in zip(idx[:-1], idx[1:]):
        gap = int(right - left - 1)
        if gap <= 0 or gap > max_gap:
            continue
        for step, pos in enumerate(range(int(left) + 1, int(right)), start=1):
            weight = step / (gap + 1)
            filled[pos] = arr[left] + (arr[right] - arr[left]) * weight
            source[pos] = "interpolated"

    out_values = [
        None if not math.isfinite(float(v)) else float(v) for v in filled
    ]
    return {
        "filled": out_values,
        "source": [str(s) for s in source],
        "n_years": len(raw),
        "n_observed": int(observed.sum()),
        "n_filled": int((source == "interpolated").sum()),
        "n_missing": int((source == "missing").sum()),
    }


# ---------------------------------------------------------------------------
# Composição S2 + Landsat


def merge_optical(
    s2_bands: Mapping[str, Any],
    s2_valid: Any,
    landsat_bands: Mapping[str, Any],
    landsat_valid: Any,
    *,
    mask: Any = None,
) -> Dict[str, Any]:
    """Prefere S2 e preenche o pixel inválido com Landsat; nunca com zero.

    Um pixel só é considerado S2 se **todas** as bandas necessárias forem
    finitas naquela cena composta; o mesmo vale para Landsat. O Landsat entra
    apenas onde o S2 não tem observação completa. ``mask`` restringe as
    contagens ao buffer restaurável.
    """
    names = sorted(s2_bands)
    if set(names) != set(landsat_bands):
        raise ValueError(
            f"bandas S2/Landsat diferentes: {sorted(s2_bands)} != "
            f"{sorted(landsat_bands)}")
    s2 = {name: _as_float_array(s2_bands[name], f"s2.{name}") for name in names}
    ls = {name: _as_float_array(landsat_bands[name], f"landsat.{name}")
          for name in names}
    valid_s2 = np.asarray(s2_valid, dtype=bool)
    valid_ls = np.asarray(landsat_valid, dtype=bool)
    shape = _same_shape({**{f"s2.{k}": v for k, v in s2.items()},
                         **{f"ls.{k}": v for k, v in ls.items()},
                         "s2_valid": valid_s2, "ls_valid": valid_ls})
    if mask is None:
        mask_arr = np.ones(shape, dtype=bool)
    else:
        mask_arr = np.asarray(mask, dtype=bool)
        if mask_arr.shape != shape:
            raise ValueError(
                f"mask com shape {mask_arr.shape} != {shape}")

    s2_ok = valid_s2.copy()
    ls_ok = valid_ls.copy()
    for name in names:
        s2_ok &= np.isfinite(s2[name])
        ls_ok &= np.isfinite(ls[name])

    source = np.zeros(shape, dtype=np.int8)
    source[s2_ok] = 1
    source[~s2_ok & ls_ok] = 2
    bands: Dict[str, np.ndarray] = {}
    for name in names:
        out = np.full(shape, np.nan, dtype=np.float64)
        out[s2_ok] = s2[name][s2_ok]
        fill = ~s2_ok & ls_ok
        out[fill] = ls[name][fill]
        bands[name] = out

    n_s2 = int(np.sum(mask_arr & (source == 1)))
    n_ls = int(np.sum(mask_arr & (source == 2)))
    n_none = int(np.sum(mask_arr & (source == 0)))
    n_mask = int(mask_arr.sum())
    return {
        "bands": bands,
        "source": source,
        "counts": {
            "n_pixels_mask": n_mask,
            "n_s2": n_s2,
            "n_landsat": n_ls,
            "n_missing": n_none,
            "frac_s2": round(n_s2 / n_mask, 4) if n_mask else 0.0,
            "frac_landsat": round(n_ls / n_mask, 4) if n_mask else 0.0,
            "frac_missing": round(n_none / n_mask, 4) if n_mask else 0.0,
        },
    }


# ---------------------------------------------------------------------------
# Estatísticas por índice


def optical_stats(
    ndvi: Any,
    ndmi: Any,
    evi: Any,
    savi: Any,
    valid: Any,
    mask: Any,
    *,
    ndvi_critical: float = NDVI_CRITICAL,
    ndvi_moderate: float = NDVI_MODERATE,
    ndmi_critical: float = NDMI_CRITICAL,
) -> Dict[str, Any]:
    """Estatísticas dos quatro índices na máscara restaurável.

    ``valid`` é a máscara de observação óptica (SCL/QA); ``mask`` é a máscara
    restaurável. NDVI define a contagem de pixels válidos do escore; os demais
    índices usam seus próprios pixels finitos. Sem observação, publica NaN
    (o job converte para ``null`` com ``valid_status``) — nunca zero.
    """
    ndvi_arr = _as_float_array(ndvi, "ndvi")
    ndmi_arr = _as_float_array(ndmi, "ndmi")
    evi_arr = _as_float_array(evi, "evi")
    savi_arr = _as_float_array(savi, "savi")
    valid_arr = np.asarray(valid, dtype=bool)
    mask_arr = np.asarray(mask, dtype=bool)
    shape = _same_shape({
        "ndvi": ndvi_arr, "ndmi": ndmi_arr, "evi": evi_arr,
        "savi": savi_arr, "valid": valid_arr, "mask": mask_arr,
    })
    del shape

    n_buffer = int(mask_arr.sum())
    ok_ndvi = mask_arr & valid_arr & np.isfinite(ndvi_arr)
    n_valid = int(ok_ndvi.sum())

    def index_block(arr: np.ndarray, ok: np.ndarray) -> Dict[str, Any]:
        n = int(ok.sum())
        if n == 0:
            return {"mean": float("nan"), "min": float("nan"),
                    "max": float("nan"), "n": 0}
        vals = arr[ok]
        return {"mean": float(vals.mean()), "min": float(vals.min()),
                "max": float(vals.max()), "n": n}

    ndvi_b = index_block(ndvi_arr, ok_ndvi)
    ok_ndmi = mask_arr & valid_arr & np.isfinite(ndmi_arr)
    ok_evi = mask_arr & valid_arr & np.isfinite(evi_arr)
    ok_savi = mask_arr & valid_arr & np.isfinite(savi_arr)
    ndmi_b = index_block(ndmi_arr, ok_ndmi)
    evi_b = index_block(evi_arr, ok_evi)
    savi_b = index_block(savi_arr, ok_savi)

    if n_valid:
        ndvi_vals = ndvi_arr[ok_ndvi]
        frac_critico = float(np.mean(ndvi_vals < float(ndvi_critical)))
        frac_moderado = float(np.mean(
            (ndvi_vals >= float(ndvi_critical))
            & (ndvi_vals < float(ndvi_moderate))))
    else:
        frac_critico = 0.0
        frac_moderado = 0.0

    if ndmi_b["n"]:
        frac_ndmi_negative = float(np.mean(ndmi_arr[ok_ndmi] < float(ndmi_critical)))
    else:
        frac_ndmi_negative = 0.0

    return {
        "n_pixels_buffer": n_buffer,
        "n_pixels_validos": n_valid,
        "frac_validos": round(n_valid / n_buffer, 4) if n_buffer else 0.0,
        "ndvi_mean": ndvi_b["mean"],
        "ndvi_min": ndvi_b["min"],
        "ndvi_max": ndvi_b["max"],
        "frac_critico": frac_critico,
        "frac_moderado": frac_moderado,
        "ndmi_mean": ndmi_b["mean"],
        "ndmi_min": ndmi_b["min"],
        "ndmi_max": ndmi_b["max"],
        "frac_ndmi_negative": frac_ndmi_negative,
        "n_pixels_validos_ndmi": ndmi_b["n"],
        "evi_mean": evi_b["mean"],
        "evi_min": evi_b["min"],
        "evi_max": evi_b["max"],
        "n_pixels_validos_evi": evi_b["n"],
        "savi_mean": savi_b["mean"],
        "savi_min": savi_b["min"],
        "savi_max": savi_b["max"],
        "n_pixels_validos_savi": savi_b["n"],
    }


def ndvi_stats(
    ndvi: Any,
    valid: Any,
    mask: Any,
    *,
    ndvi_critical: float = NDVI_CRITICAL,
    ndvi_moderate: float = NDVI_MODERATE,
) -> Dict[str, Any]:
    """Estatísticas NDVI na máscara (pontes v4 e série corrigida).

    É o subconjunto usado pelo escore v4: média/mín/máx, frações crítica e
    moderada e cobertura válida. Não inventa zero quando não há observação.
    """
    ndvi_arr = _as_float_array(ndvi, "ndvi")
    valid_arr = np.asarray(valid, dtype=bool)
    mask_arr = np.asarray(mask, dtype=bool)
    _same_shape({"ndvi": ndvi_arr, "valid": valid_arr, "mask": mask_arr})
    n_buffer = int(mask_arr.sum())
    ok = mask_arr & valid_arr & np.isfinite(ndvi_arr)
    n_valid = int(ok.sum())
    if n_valid == 0:
        return {
            "n_pixels_buffer": n_buffer,
            "n_pixels_validos": 0,
            "frac_validos": 0.0,
            "ndvi_mean": float("nan"),
            "ndvi_min": float("nan"),
            "ndvi_max": float("nan"),
            "frac_critico": 0.0,
            "frac_moderado": 0.0,
        }
    vals = ndvi_arr[ok]
    return {
        "n_pixels_buffer": n_buffer,
        "n_pixels_validos": n_valid,
        "frac_validos": round(n_valid / n_buffer, 4) if n_buffer else 0.0,
        "ndvi_mean": float(vals.mean()),
        "ndvi_min": float(vals.min()),
        "ndvi_max": float(vals.max()),
        "frac_critico": float(np.mean(vals < float(ndvi_critical))),
        "frac_moderado": float(np.mean(
            (vals >= float(ndvi_critical))
            & (vals < float(ndvi_moderate)))),
    }


def sar_stats(
    vv: Any,
    vh: Any,
    valid: Any,
    mask: Any,
) -> Dict[str, Any]:
    """RVI, razão VH/VV e dB de uma composição Sentinel-1 RTC.

    Entrada em potência linear (RTC). VV <= 0, VH < 0, NaN ou denominador
    zero não entram. RVI não é limitado a [0,1] (com VH=VV vale 2).
    """
    vv_arr = _as_float_array(vv, "vv")
    vh_arr = _as_float_array(vh, "vh")
    valid_arr = np.asarray(valid, dtype=bool)
    mask_arr = np.asarray(mask, dtype=bool)
    _same_shape({"vv": vv_arr, "vh": vh_arr,
                 "valid": valid_arr, "mask": mask_arr})
    ok = (mask_arr & valid_arr & np.isfinite(vv_arr) & np.isfinite(vh_arr)
          & (vv_arr > 0) & (vh_arr >= 0) & ((vv_arr + vh_arr) > 0))
    n_buffer = int(mask_arr.sum())
    n_valid = int(ok.sum())
    if n_valid == 0:
        return {
            "n_pixels_buffer": n_buffer,
            "n_pixels_validos_sar": 0,
            "frac_validos_sar": 0.0,
            "sar_rvi_mean": float("nan"),
            "sar_rvi_min": float("nan"),
            "sar_rvi_max": float("nan"),
            "sar_ratio_mean": float("nan"),
            "sar_vv_db_mean": float("nan"),
            "sar_vh_db_mean": float("nan"),
        }

    vv_ok = vv_arr[ok]
    vh_ok = vh_arr[ok]
    rvi = 4.0 * vh_ok / (vv_ok + vh_ok)
    ratio = vh_ok / vv_ok
    return {
        "n_pixels_buffer": n_buffer,
        "n_pixels_validos_sar": n_valid,
        "frac_validos_sar": round(n_valid / n_buffer, 4) if n_buffer else 0.0,
        "sar_rvi_mean": float(np.mean(rvi)),
        "sar_rvi_min": float(np.min(rvi)),
        "sar_rvi_max": float(np.max(rvi)),
        "sar_ratio_mean": float(np.mean(ratio)),
        "sar_vv_db_mean": float(np.mean(10.0 * np.log10(vv_ok))),
        "sar_vh_db_mean": float(np.mean(10.0 * np.log10(vh_ok))),
    }


# ---------------------------------------------------------------------------
# Série longa, tendência e quebra


def _trend_dict(
    values: Sequence[Any],
    times: Sequence[float],
    *,
    min_observations: int = 3,
) -> Dict[str, Any]:
    from app.services.signal import linear_trend, sen_slope

    sen = sen_slope(values, times, min_observations=min_observations)
    ols = linear_trend(values, times, min_observations=min_observations)
    return {
        "method": "theil_sen_slope_ols_r2",
        "slope": round(float(sen.slope), 6) if sen.sufficient else None,
        "intercept": round(float(ols.intercept), 6) if ols.sufficient else None,
        "r2": (round(float(ols.r2), 6)
               if ols.sufficient and math.isfinite(float(ols.r2)) else None),
        "n": int(ols.n),
        "n_pairs": int(sen.n_pairs),
        "sufficient": bool(sen.sufficient),
    }


def _break_dict(
    values: Sequence[Any],
    times: Sequence[float],
    *,
    min_effect: float = 0.05,
) -> Optional[Dict[str, Any]]:
    from app.services.signal import detect_step_break

    found = detect_step_break(
        values, times, min_segment=2, min_effect=min_effect)
    if found is None:
        return None
    return {
        "index": int(found.index),
        "time": round(float(found.time), 6),
        "before": round(float(found.before), 6),
        "after": round(float(found.after), 6),
        "delta": round(float(found.delta), 6),
        "n_before": int(found.n_before),
        "n_after": int(found.n_after),
        "method": "descriptive_step_median",
        "significance_test": False,
    }


def _mean_finite(values: Iterable[Any]) -> Optional[float]:
    vals = [float(v) for v in values if v is not None and _num(v) == _num(v)]
    if not vals:
        return None
    return float(np.mean(vals))


def _delta_finite(values: Iterable[Any]) -> Optional[float]:
    vals = [float(v) for v in values if v is not None and _num(v) == _num(v)]
    if len(vals) < 2:
        return None
    return float(vals[-1] - vals[0])


def signal_features(
    *,
    years: Sequence[int],
    ndvi: Sequence[Any],
    ndmi: Sequence[Any],
    evi: Sequence[Any],
    savi: Sequence[Any],
    sar_rvi: Sequence[Any],
    n_optical: Sequence[int],
    n_s1: Sequence[int],
    max_gap_years: int = MAX_GAP_YEARS,
) -> Dict[str, Any]:
    """Série anual + gap-fill + tendência/quebra + resumo SAR.

    A série observada é publicada como veio (``None`` onde não há observação).
    A série preenchida (``*_filled``) só existe para tendência/leitura e
    declara cada posição em ``source``. Tendência SAR usa apenas observações;
    não se inventa SAR onde não houve aquisição.
    """
    year_list = [int(y) for y in years]
    n = len(year_list)
    series = {
        "ndvi": list(ndvi), "ndmi": list(ndmi), "evi": list(evi),
        "savi": list(savi), "sar_rvi": list(sar_rvi),
        "n_optical": [int(v) for v in n_optical],
        "n_s1": [int(v) for v in n_s1],
    }
    for key in ("ndvi", "ndmi", "evi", "savi", "sar_rvi"):
        if len(series[key]) != n:
            raise ValueError(f"{key} tem {len(series[key])} valores para {n} anos")
    for key in ("n_optical", "n_s1"):
        if len(series[key]) != n:
            raise ValueError(f"{key} tem {len(series[key])} valores para {n} anos")

    gap = {
        key: gap_fill_series(series[key], max_gap_years=max_gap_years)
        for key in ("ndvi", "ndmi", "evi", "savi")
    }
    times = [float(y) for y in year_list]
    filled = {key: gap[key]["filled"] for key in gap}

    trends = {
        key: _trend_dict(filled[key], times) for key in ("ndvi", "ndmi", "evi", "savi")
    }
    trends["sar_rvi"] = _trend_dict(series["sar_rvi"], times)
    breaks = {
        "ndvi": _break_dict(filled["ndvi"], times),
        "ndmi": _break_dict(filled["ndmi"], times),
    }

    n_observed_ndvi = gap["ndvi"]["n_observed"]
    status = "ok" if n_observed_ndvi >= 3 else "insufficient"
    sar_observed = [v for v in series["sar_rvi"] if v is not None and
                    _num(v) == _num(v)]
    sar_status = "ok" if len(sar_observed) >= 2 else (
        "insufficient" if sar_observed else "no_s1")

    return {
        "method": "annual_dry_season_multi_index",
        "status": status,
        "years": year_list,
        "window": {"months": list(SERIES_MONTHS),
                   "start": SERIES_WINDOW[0], "end": SERIES_WINDOW[1]},
        "series": {
            "years": year_list,
            **{key: series[key] for key in ("ndvi", "ndmi", "evi", "savi",
                                            "sar_rvi")},
            **{f"{key}_filled": filled[key] for key in filled},
            "source": gap["ndvi"]["source"],
            "ndmi_source": gap["ndmi"]["source"],
            "n_optical": series["n_optical"],
            "n_s1": series["n_s1"],
        },
        "gap_fill": {
            "method": "s2_then_landsat_then_linear_interpolation",
            "max_interpolated_years": int(max_gap_years),
            "n_years": n,
            "n_observed": int(n_observed_ndvi),
            "n_filled": int(gap["ndvi"]["n_filled"]),
            "n_missing": int(gap["ndvi"]["n_missing"]),
            "frac_filled": round(gap["ndvi"]["n_filled"] / max(n, 1), 4),
            "by_index": {
                key: {
                    "n_observed": int(gap[key]["n_observed"]),
                    "n_filled": int(gap[key]["n_filled"]),
                    "n_missing": int(gap[key]["n_missing"]),
                } for key in gap
            },
        },
        "trend": trends,
        "break": breaks,
        "moisture": {
            "ndmi_mean": _mean_finite(series["ndmi"]),
            "ndmi_first": next((v for v in series["ndmi"]
                                if v is not None and _num(v) == _num(v)), None),
            "ndmi_last": next((v for v in reversed(series["ndmi"])
                               if v is not None and _num(v) == _num(v)), None),
            "ndmi_delta": _delta_finite(series["ndmi"]),
            "n_years": len([v for v in series["ndmi"]
                            if v is not None and _num(v) == _num(v)]),
        },
        "sar": {
            "rvi_mean": _mean_finite(series["sar_rvi"]),
            "rvi_first": next((v for v in series["sar_rvi"]
                               if v is not None and _num(v) == _num(v)), None),
            "rvi_last": next((v for v in reversed(series["sar_rvi"])
                              if v is not None and _num(v) == _num(v)), None),
            "rvi_delta": _delta_finite(series["sar_rvi"]),
            "n_years": len(sar_observed),
            "status": sar_status,
        },
    }


# ---------------------------------------------------------------------------
# Ablação v5-geometria × v5-sinal


def _top_k_ids(ids: Sequence[str], scores: Sequence[float], k: int) -> List[str]:
    order = sorted(range(len(ids)), key=lambda i: (-float(scores[i]), str(ids[i])))
    return [str(ids[i]) for i in order[: max(0, min(k, len(ids)))]]


def signal_ablation_summary(
    pairs: Sequence[Mapping[str, Any]],
    *,
    top_k: int = 20,
    band_order: Sequence[str] = BAND_ORDER,
    confidence_order: Sequence[str] = CONFIDENCE_ORDER,
) -> Dict[str, Any]:
    """Resume a ablação pareada v5-geometria × v5-sinal.

    Cada par carrega os dois escores, bandas, confianças e componentes. O rank
    compara os mesmos ids; o top-k mede permanência no topo. O delta de escore
    mede sensibilidade às observações de sinal (mais cenas, Landsat e série),
    não acurácia — sem campo não há alegação de acerto.
    """
    from app.services.convergence import rank_agreement

    if not pairs:
        raise ValueError("ablação sem pares casados: nada a comparar")
    ids: List[str] = []
    ref_scores: List[float] = []
    cand_scores: List[float] = []
    deltas: List[float] = []
    band_migration: Counter = Counter()
    conf_migration: Counter = Counter()
    improved = worsened = same_band = 0
    component_deltas: Dict[str, List[float]] = {}
    ref_conf: Counter = Counter()
    cand_conf: Counter = Counter()

    for p in pairs:
        rid = str(p.get("id") or p.get("v5_sinal_id") or p.get("v5_geometria_id"))
        a = _num(p.get("v5_geometria_score"))
        b = _num(p.get("v5_sinal_score"))
        if not (math.isfinite(a) and math.isfinite(b)):
            raise ValueError(f"escore não finito no par {rid}")
        ids.append(rid)
        ref_scores.append(a)
        cand_scores.append(b)
        deltas.append(b - a)
        b_ref = str(p.get("v5_geometria_band"))
        b_cand = str(p.get("v5_sinal_band"))
        if b_ref not in band_order or b_cand not in band_order:
            raise ValueError(f"banda inválida no par {rid}: {b_ref!r}/{b_cand!r}")
        band_migration[f"{b_ref}->{b_cand}"] += 1
        if band_order.index(b_cand) > band_order.index(b_ref):
            improved += 1
        elif band_order.index(b_cand) < band_order.index(b_ref):
            worsened += 1
        else:
            same_band += 1
        c_ref = str(p.get("v5_geometria_confidence") or "low")
        c_cand = str(p.get("v5_sinal_confidence") or "low")
        if c_ref not in confidence_order or c_cand not in confidence_order:
            raise ValueError(
                f"confiança inválida no par {rid}: {c_ref!r}/{c_cand!r}")
        ref_conf[c_ref] += 1
        cand_conf[c_cand] += 1
        conf_migration[f"{c_ref}->{c_cand}"] += 1
        comp_ref = p.get("v5_geometria_components") or {}
        comp_cand = p.get("v5_sinal_components") or {}
        for key in set(comp_ref) & set(comp_cand):
            va = _num(comp_ref[key])
            vb = _num(comp_cand[key])
            if math.isfinite(va) and math.isfinite(vb):
                component_deltas.setdefault(key, []).append(vb - va)

    n = len(pairs)
    rank = rank_agreement(cand_scores, ref_scores, top_k=top_k)
    top_ref = _top_k_ids(ids, ref_scores, top_k)
    top_cand = _top_k_ids(ids, cand_scores, top_k)
    overlap = len(set(top_ref) & set(top_cand))
    score = {
        "mean_v5_geometria": round(sum(ref_scores) / n, 4),
        "mean_v5_sinal": round(sum(cand_scores) / n, 4),
        "mean_delta": round(sum(deltas) / n, 4),
        "median_delta": round(sorted(deltas)[n // 2], 4),
        "min_delta": round(min(deltas), 4),
        "max_delta": round(max(deltas), 4),
        "n_v5_sinal_higher": sum(1 for d in deltas if d > 1e-9),
        "n_v5_sinal_lower": sum(1 for d in deltas if d < -1e-9),
        "n_equal": sum(1 for d in deltas if abs(d) <= 1e-9),
    }
    low_ref = int(ref_conf.get("low", 0))
    low_cand = int(cand_conf.get("low", 0))
    confidence = {
        "n_low_geometria": low_ref,
        "n_low_sinal": low_cand,
        "n_low_reduced": max(0, low_ref - low_cand),
        "n_low_increased": max(0, low_cand - low_ref),
        "n_changed": sum(count for key, count in conf_migration.items()
                         if key.split("->")[0] != key.split("->")[1]),
        "counts_geometria": {key: int(ref_conf.get(key, 0))
                             for key in confidence_order},
        "counts_sinal": {key: int(cand_conf.get(key, 0))
                         for key in confidence_order},
        "migration": dict(sorted(conf_migration.items())),
    }
    return {
        "method": "paired_v5_geometria_v5_sinal",
        "n_pairs": n,
        "score": score,
        "components_delta": {
            key: round(sum(vals) / len(vals), 4)
            for key, vals in sorted(component_deltas.items()) if vals
        },
        "band_migration": dict(sorted(band_migration.items())),
        "band_counts": {
            "improved": improved, "worsened": worsened, "same": same_band,
        },
        "rank": {
            **rank,
            "spearman": round(float(rank["spearman"]), 6),
            "kendall_tau": round(float(rank["kendall_tau"]), 6),
        },
        "top_k": min(int(top_k), n),
        "top_k_overlap": overlap,
        "top_k_overlap_frac": round(overlap / max(min(int(top_k), n), 1), 4),
        "confidence": confidence,
        "note": (
            "mesmos trechos e janelas de escore; o sinal muda as observações "
            "(mais cenas S2, Landsat e série longa), não os pesos. Delta é "
            "sensibilidade, não acurácia."
        ),
    }


# ---------------------------------------------------------------------------
# Cobertura e metadados


def signal_coverage(
    reaches: Sequence[Mapping[str, Any]],
    *,
    years: Sequence[int],
    windows: Sequence[str],
) -> Dict[str, Any]:
    """Agrega a cobertura do sinal por trecho, janela e ano."""
    year_list = [int(y) for y in years]
    window_list = [str(w) for w in windows]
    n_reaches = len(reaches)
    if n_reaches == 0:
        raise ValueError("coverage sem trechos")

    window_rows: Dict[str, Dict[str, float]] = {
        w: {"n_reaches": 0, "n_s2": 0, "n_landsat": 0, "n_s1": 0,
            "n_valid": 0, "n_no_valid": 0, "frac_valid_sum": 0.0,
            "frac_landsat_fill_sum": 0.0} for w in window_list}
    series_rows = {y: {"n_reaches_observed": 0, "n_optical": 0,
                       "n_s1": 0} for y in year_list}
    no_valid_windows: List[Dict[str, Any]] = []
    n_series_observed = n_series_filled = n_series_missing = 0
    n_trend_ok = n_break = n_s1_series = 0
    reaches_with_s1 = 0
    low_conf = medium_conf = high_conf = 0

    for reach in reaches:
        signal = reach.get("signal_v5") or {}
        gap = signal.get("gap_fill") or {}
        n_series_observed += int(gap.get("n_observed") or 0)
        n_series_filled += int(gap.get("n_filled") or 0)
        n_series_missing += int(gap.get("n_missing") or 0)
        trend = signal.get("trend") or {}
        if (trend.get("ndvi") or {}).get("sufficient"):
            n_trend_ok += 1
        if (signal.get("break") or {}).get("ndvi"):
            n_break += 1
        series = signal.get("series") or {}
        has_s1 = any(int(v or 0) > 0 for v in (series.get("n_s1") or []))
        if has_s1:
            reaches_with_s1 += 1
        for idx, year in enumerate(series.get("years") or []):
            if year not in series_rows:
                continue
            n_opt = int((series.get("n_optical") or [0])[idx] or 0) \
                if idx < len(series.get("n_optical") or []) else 0
            n_s = int((series.get("n_s1") or [0])[idx] or 0) \
                if idx < len(series.get("n_s1") or []) else 0
            if n_opt > 0:
                series_rows[year]["n_reaches_observed"] += 1
            series_rows[year]["n_optical"] += n_opt
            series_rows[year]["n_s1"] += n_s
            n_s1_series += n_s
        win = signal.get("windows") or {}
        for w in window_list:
            row = win.get(w) or {}
            agg = window_rows[w]
            n_s2 = int(row.get("n_s2") or 0)
            n_ls = int(row.get("n_landsat") or 0)
            n_s1 = int(row.get("n_s1") or 0)
            n_valid = int(row.get("n_pixels_validos") or 0)
            n_buffer = int(row.get("n_pixels_restorable")
                           or row.get("n_pixels_buffer") or 0)
            agg["n_reaches"] += 1
            agg["n_s2"] += n_s2
            agg["n_landsat"] += n_ls
            agg["n_s1"] += n_s1
            agg["n_valid"] += n_valid
            if n_valid == 0:
                agg["n_no_valid"] += 1
                no_valid_windows.append({"reach_id": reach.get("id"),
                                         "window": w, "n_s2": n_s2,
                                         "n_landsat": n_ls})
            if n_buffer:
                agg["frac_valid_sum"] += n_valid / n_buffer
            agg["frac_landsat_fill_sum"] += float(
                row.get("frac_landsat_fill") or 0.0)
        conf = reach.get("confidence")
        if conf == "low":
            low_conf += 1
        elif conf == "medium":
            medium_conf += 1
        elif conf == "high":
            high_conf += 1

    for w in window_list:
        agg = window_rows[w]
        n = max(int(agg["n_reaches"]), 1)
        agg["frac_valid_mean"] = round(agg.pop("frac_valid_sum") / n, 4)
        agg["frac_landsat_fill_mean"] = round(
            agg.pop("frac_landsat_fill_sum") / n, 4)
        for key in ("n_reaches", "n_s2", "n_landsat", "n_s1", "n_valid",
                    "n_no_valid"):
            agg[key] = int(agg[key])

    n_windows_expected = n_reaches * len(window_list)
    n_windows_observed = sum(
        max(0, window_rows[w]["n_reaches"] - window_rows[w]["n_no_valid"])
        for w in window_list)
    total_series = n_reaches * len(year_list)
    frac_valid_mean = (
        sum(window_rows[w]["frac_valid_mean"] for w in window_list)
        / max(len(window_list), 1))
    frac_fill_mean = (
        sum(window_rows[w]["frac_landsat_fill_mean"] for w in window_list)
        / max(len(window_list), 1))
    summary = {
        "n_reaches": n_reaches,
        "n_windows_expected": int(n_windows_expected),
        "n_windows_observed": int(n_windows_observed),
        "frac_windows_observed": round(
            n_windows_observed / max(n_windows_expected, 1), 4),
        "frac_valid_mean": round(frac_valid_mean, 4),
        "frac_landsat_fill_mean": round(frac_fill_mean, 4),
        "n_series_observations": int(n_series_observed),
        "n_series_filled": int(n_series_filled),
        "n_series_missing": int(n_series_missing),
        "frac_series_filled": round(
            n_series_filled / max(total_series, 1), 4),
        "n_reaches_with_s1": int(reaches_with_s1),
        "frac_reaches_with_s1": round(reaches_with_s1 / n_reaches, 4),
        "n_trend_sufficient": int(n_trend_ok),
        "n_break_detected": int(n_break),
        "confidence_counts": {
            "low": int(low_conf), "medium": int(medium_conf),
            "high": int(high_conf),
        },
    }
    return {
        "method": "optical_multi_index_s1_annual",
        "n_reaches": n_reaches,
        "years": year_list,
        "windows": window_list,
        "summary": summary,
        "by_window": {w: window_rows[w] for w in window_list},
        "series": {
            "n_years": len(year_list),
            "n_reaches": n_reaches,
            "n_observed": int(n_series_observed),
            "n_filled": int(n_series_filled),
            "n_missing": int(n_series_missing),
            "frac_observed": round(n_series_observed / max(total_series, 1), 4),
            "by_year": {str(y): series_rows[y] for y in year_list},
            "n_s1_scenes": int(n_s1_series),
        },
        "sar": {
            "n_windows": int(sum(1 for row in window_rows.values()
                                 if row["n_s1"] > 0)),
            "n_series_windows": int(sum(
                1 for reach in reaches
                for value in ((reach.get("signal_v5") or {}).get("series")
                              or {}).get("n_s1") or []
                if int(value or 0) > 0)),
            "n_s1_scenes": int(sum(row["n_s1"] for row in window_rows.values())),
            "n_reaches_with_s1": int(reaches_with_s1),
        },
        "no_valid_windows": no_valid_windows,
        "limitations": [
            "piloto de 78 trechos do baixo Taquari + afluentes; não extrapolar "
            "para a bacia inteira",
            "Landsat C2 L2 (30 m) reamostrado para a grade de 10 m; não é uma "
            "segunda cena de 10 m e carrega incerteza de mistura de pixel",
            "interpolação linear só em lacunas internas curtas; não é "
            "observação e não entra na contagem de cenas",
            "Sentinel-1 RTC não publica ângulo de incidência no STAC; a "
            "normalização por ângulo do prefactor não é aplicada nesta build",
            "sem verdade de campo: cobertura, tendência e ablação não são "
            "acurácia",
        ],
    }


def assert_signal_coverage_consistent(coverage: Mapping[str, Any]) -> None:
    """Falha alto se a cobertura publicada for impossível."""
    summary = coverage.get("summary") or {}
    n = int(summary.get("n_reaches") or 0)
    if n <= 0:
        raise ValueError("coverage sem trechos")
    for key in ("frac_valid_mean", "frac_landsat_fill_mean",
                "frac_windows_observed", "frac_series_filled",
                "frac_reaches_with_s1"):
        value = summary.get(key)
        if value is None or not 0 <= float(value) <= 1:
            raise ValueError(f"{key} fora de [0,1]: {value!r}")
    for key in ("n_windows_observed", "n_series_observations",
                "n_series_filled", "n_series_missing", "n_reaches_with_s1",
                "n_trend_sufficient", "n_break_detected"):
        if float(summary.get(key) or 0) < 0:
            raise ValueError(f"{key} negativo: {summary.get(key)!r}")
    if int(summary.get("n_windows_observed") or 0) > int(
            summary.get("n_windows_expected") or 0):
        raise ValueError("n_windows_observed > n_windows_expected")
    series = coverage.get("series") or {}
    total = int(n) * int(series.get("n_years") or 0)
    if (int(series.get("n_observed") or 0)
            + int(series.get("n_filled") or 0)
            + int(series.get("n_missing") or 0) != total):
        raise ValueError("série observada+preenchida+ausente != trechos×anos")
    for window, row in (coverage.get("by_window") or {}).items():
        if int(row.get("n_s2") or 0) < 0 or int(row.get("n_landsat") or 0) < 0:
            raise ValueError(f"{window}: contagem de cenas negativa")
        if not 0 <= float(row.get("frac_valid_mean") or 0) <= 1:
            raise ValueError(f"{window}: frac_valid_mean fora de [0,1]")


def signal_metadata(
    *,
    top_n_s2: int = 5,
    top_n_landsat: int = 3,
    top_n_s1: int = 3,
    cloud_max_s2: int = 20,
    cloud_max_landsat: int = 40,
) -> Dict[str, Any]:
    """Bloco serializável publicado em methods.json/manifest.json."""
    return {
        "method": "optical_multi_index_s1_annual",
        "version": "v5-sinal-2026-11",
        "optical": {
            "indices": ["ndvi", "ndmi", "evi", "savi"],
            "scale": "reflectância de superfície 0..1",
            "s2": {
                "collection": "sentinel-2-l2a",
                "bands": {"blue": "B02", "red": "B04", "nir": "B08",
                          "swir1": "B11"},
                "valid_scl": [4, 5],
                "resolution_m": 10,
                "cloud_max": int(cloud_max_s2),
                "top_n": int(top_n_s2),
                "processing_baseline_offset": (
                    "baseline >= 04.00: subtrai 1000 DN antes de /10000; "
                    "baseline < 04.00: sem offset"
                ),
            },
            "landsat": {
                "collection": "landsat-c2-l2",
                "platforms": ["landsat-8", "landsat-9"],
                "bands": {"blue": "blue", "red": "red", "nir": "nir08",
                          "swir1": "swir16"},
                "qa": "qa_pixel",
                "resolution_m": 30,
                "resampled_to_m": 10,
                "cloud_max": int(cloud_max_landsat),
                "top_n": int(top_n_landsat),
            },
            "formulas": {
                "ndvi": "(NIR - RED) / (NIR + RED)",
                "ndmi": "(NIR - SWIR1) / (NIR + SWIR1)",
                "evi": "2.5*(NIR-RED)/(NIR+6*RED-7.5*BLUE+1)",
                "savi": "((NIR-RED)/(NIR+RED+0.5))*1.5",
            },
            "thresholds": {"ndvi_critical": NDVI_CRITICAL,
                           "ndvi_moderate": NDVI_MODERATE,
                           "ndmi_negative": NDMI_CRITICAL},
        },
        "sar": {
            "collection": "sentinel-1-rtc",
            "assets": ["vv", "vh"],
            "polarizations": ["VV", "VH"],
            "unit": "potência linear (gamma0 RTC)",
            "indices": ["rvi", "vh_vv_ratio", "vv_db", "vh_db"],
            "formula_rvi": "4*VH/(VV+VH)",
            "angle_normalization": "not_applied_rtc_terrain_corrected",
            "resolution_m": 10,
            "top_n": int(top_n_s1),
            "limitations": [
                "RTC é corrigido por terreno, mas o STAC não publica ângulo "
                "de incidência; não há normalização por ângulo nesta build",
                "C-band satura em dossel muito denso; SAR é complemento ao "
                "óptico, não substituto",
            ],
        },
        "series": {
            "years": list(SERIES_YEARS),
            "months": list(SERIES_MONTHS),
            "window": {"start": SERIES_WINDOW[0], "end": SERIES_WINDOW[1]},
            "trend": "theil_sen_slope_ols_r2",
            "break": "descriptive_step_median",
            "min_observations": 3,
            "min_segment": 2,
            "min_effect": 0.05,
        },
        "gap_fill": {
            "order": ["sentinel-2", "landsat-c2-l2",
                      "linear_interpolation"],
            "max_interpolated_years": MAX_GAP_YEARS,
            "interpolation": "linear_between_adjacent_observed_years",
            "counts_as_observation": ["sentinel-2", "landsat-c2-l2"],
            "does_not_count_as_observation": ["linear_interpolation"],
            "rule": "S2 quando completo; Landsat só onde S2 não tem "
                    "observação; interpolação só em lacuna interna curta. "
                    "Nunca zero.",
        },
        "confidence": {
            "n_cenas_semantics": "cenas ópticas (S2 + Landsat) com ao menos "
                                 "um pixel válido na máscara restaurável",
            "low": {"n_cenas_min_lt": 3, "valid_fraction_lt": 0.6,
                    "ci_width_gt": 0.1},
            "medium": {"valid_fraction_lt": 0.75, "ci_width_gt": 0.08},
            "high": "nenhum gatilho de low e fora da faixa limítrofe",
            "note": "a contagem inclui Landsat para reduzir a saturação de "
                    "confiança; a série longa não entra no n_cenas_min",
        },
        "score": {
            "formula": "v4_weights_unchanged",
            "weights": {"severity": 0.35, "no_regen": 0.25,
                        "connectivity": 0.2, "risk": 0.15, "cost": 0.05},
            "ndvi_calibration": "v4_compatible_uncorrected_s2_plus_landsat",
            "signal_ndvi_calibration": (
                "processing_baseline_offset_corrected"),
            "note": "o escore usa NDVI na calibração v4 (S2 sem offset + "
                    "gap-fill Landsat) e mantém a fórmula/limiares; as "
                    "camadas NDMI/EVI/SAVI, a série e o SAR usam "
                    "reflectância corrigida. Recalibrar o índice fica para "
                    "a Fase 4.",
        },
        "ablation": {
            "method": "paired_v5_geometria_v5_sinal",
            "rank_stable_spearman_min": 0.8,
            "top_k": 20,
            "top_k_overlap_min": 10,
        },
        "limitations": [
            "piloto de 78 trechos; não extrapolar para a bacia",
            "sem campo: validade convergente/robustez, não acurácia",
            "Landsat 30 m reamostrado para 10 m",
            "interpolação não é observação",
            "SAR sem normalização por ângulo nesta build",
        ],
    }


# ---------------------------------------------------------------------------
# JSON seguro


def json_safe(value: Any) -> Any:
    """Converte numpy/NaN/Inf para tipos JSON; NaN vira ``null`` explícito."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        out = float(value)
        return out if math.isfinite(out) else None
    if isinstance(value, np.ndarray):
        return [json_safe(v) for v in value.tolist()]
    if isinstance(value, Mapping):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value
