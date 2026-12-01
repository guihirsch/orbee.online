"""Helpers puros compartilhados pelos serviços v5.

Reúne o que estava duplicado em ``v5_geometry``/``v5_signal``/
``v5_connectivity``/``v5_portfolio``/``v5_freeze``: top-k determinístico,
percentil/estatísticas de resumo e conversão segura para JSON. Sem I/O e sem
import geo pesado no topo — ``numpy`` só é importado quando ``json_safe``
encontra um tipo que não seja nativo.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Sequence


def top_k_ids(
    ids: Sequence[str], scores: Sequence[float], k: int
) -> List[str]:
    """Ids do top-k por escore decrescente, com desempate estável por id."""
    order = sorted(
        range(len(ids)), key=lambda i: (-float(scores[i]), str(ids[i])))
    return [str(ids[i]) for i in order[: max(0, min(k, len(ids)))]]


def percentile(
    values: Sequence[Any], q: float, *, digits: int = 4
) -> Optional[float]:
    """Percentil linear (mesma convenção de ``numpy.percentile``).

    Ignora ``None``/NaN/Inf; devolve ``None`` sem valores finitos.
    """
    vals = [
        float(v) for v in values
        if v is not None and math.isfinite(float(v))
    ]
    if not vals:
        return None
    vals.sort()
    if len(vals) == 1:
        return round(vals[0], digits)
    pos = (len(vals) - 1) * (float(q) / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return round(vals[lo], digits)
    frac = pos - lo
    return round(vals[lo] * (1 - frac) + vals[hi] * frac, digits)


def summary_stats(
    values: Sequence[Any], *, digits: int = 4
) -> Dict[str, Optional[float]]:
    """n/média/mediana/min/max/p10/p90 com a mesma precisão publicada."""
    vals = [
        float(v) for v in values
        if v is not None and math.isfinite(float(v))
    ]
    if not vals:
        return {"n": 0, "mean": None, "median": None, "min": None,
                "max": None, "p10": None, "p90": None}
    return {
        "n": len(vals),
        "mean": round(sum(vals) / len(vals), digits),
        "median": percentile(vals, 50, digits=digits),
        "min": round(min(vals), digits),
        "max": round(max(vals), digits),
        "p10": percentile(vals, 10, digits=digits),
        "p90": percentile(vals, 90, digits=digits),
    }


def _numpy():
    try:
        import numpy as np
    except ImportError:  # pragma: no cover - ambiente web sem numpy
        return None
    return np


def json_safe(value: Any) -> Any:
    """Converte numpy/NaN/Inf para JSON; NaN/Inf viram ``null`` explícito."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(v) for v in value]
    np = _numpy()
    if np is None:
        return value
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        out = float(value)
        return out if math.isfinite(out) else None
    if isinstance(value, np.ndarray):
        return [json_safe(v) for v in value.tolist()]
    return value
