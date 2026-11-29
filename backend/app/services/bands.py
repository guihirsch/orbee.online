"""Bandas de prioridade relativas por percentil (ticket #8).

A v4 troca os cortes absolutos da v1–v3 (0,66/0,40/0,20) por bandas
relativas à distribuição da própria versão:

- top 10% → Urgente;
- próximos 25% → Alta;
- próximos 40% → Média;
- 25% restantes → Baixa.

Os cortes são os percentis p90/p65/p25 do escore pontual e ficam publicados
no `methods.json` (`band_cutoffs`). Os cortes absolutos antigos continuam
publicados em `bands.absolute`/`band_cutoffs_absolute` para comparação e
reversão.

Rebaixamento por confiança (ticket #7): a banda é atribuída pelo escore
pontual, mas um trecho em Alta/Urgente cujo `score_ci` tem o p05 abaixo do
corte de Alta é rebaixado para Média com
`band_reason="ci_crosses_alta_cutoff"`. O CI não promove ninguém; ele só
impede que um trecho instável fique no topo do ranking.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, Mapping, MutableMapping, Optional, Sequence, Tuple

import numpy as np

from app.core.priority_weights import BANDS as ABSOLUTE_BANDS

BAND_METHOD = "percentile"
BAND_METHOD_ABSOLUTE = "absolute"
BAND_ORDER = ("Urgente", "Alta", "Média", "Baixa")

# Fatias da distribuição, da maior para a menor prioridade.
BAND_SHARES: Dict[str, float] = {
    "Urgente": 0.10,
    "Alta": 0.25,
    "Média": 0.40,
    "Baixa": 0.25,
}

# Percentil inferior de cada banda (a Baixa começa em 0).
BAND_PERCENTILES: Dict[str, float] = {
    "Urgente": 90.0,
    "Alta": 65.0,
    "Média": 25.0,
    "Baixa": 0.0,
}

ABSOLUTE_CUTOFFS: Dict[str, float] = {
    label: cutoff for cutoff, label in ABSOLUTE_BANDS
}

CI_DOWNGRADE_REASON = "ci_crosses_alta_cutoff"
CI_DOWNGRADE_TO = "Média"


def _finite_scores(scores: Iterable[Any]) -> np.ndarray:
    vals = []
    for value in scores:
        try:
            v = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(v):
            vals.append(v)
    return np.asarray(vals, dtype=np.float64)


def percentile_cutoffs(scores: Iterable[float]) -> Dict[str, float]:
    """Cortes p25/p65/p90 do escore; a Baixa começa em 0.

    Arredonda a 4 casas (a mesma precisão do escore publicado) para o corte
    ser reproduzível a partir do artefato.
    """
    vals = _finite_scores(scores)
    if vals.size == 0:
        raise ValueError("sem escores para calcular os cortes percentílicos")
    media, alta, urgente = np.percentile(
        vals, [BAND_PERCENTILES["Média"], BAND_PERCENTILES["Alta"],
               BAND_PERCENTILES["Urgente"]]
    )
    return {
        "Urgente": round(float(urgente), 4),
        "Alta": round(float(alta), 4),
        "Média": round(float(media), 4),
        "Baixa": 0.0,
    }


def band_for_score(score: float, cutoffs: Mapping[str, float]) -> str:
    """Banda pontual relativa (sem considerar o intervalo de confiança)."""
    try:
        s = float(score)
    except (TypeError, ValueError):
        return "Baixa"
    if not math.isfinite(s):
        return "Baixa"
    for label in BAND_ORDER:
        if s >= float(cutoffs.get(label, 0.0)):
            return label
    return "Baixa"


def apply_ci_downgrade(
    band: str,
    score_ci: Optional[Sequence[float]],
    cutoffs: Mapping[str, float],
) -> Tuple[str, Optional[str]]:
    """Rebaixa Alta/Urgente para Média quando o CI cruza o corte de Alta.

    Retorna `(banda, motivo)`; o motivo só existe quando houve rebaixamento.
    Um CI inválido/ausente não rebaixa (payloads antigos continuam legíveis).
    """
    if band not in ("Urgente", "Alta"):
        return band, None
    if not score_ci or len(score_ci) < 2:
        return band, None
    try:
        p05 = float(score_ci[0])
    except (TypeError, ValueError):
        return band, None
    if not math.isfinite(p05):
        return band, None
    if p05 < float(cutoffs.get("Alta", 0.0)):
        return CI_DOWNGRADE_TO, CI_DOWNGRADE_REASON
    return band, None


def assign_bands(
    scored: Sequence[MutableMapping[str, Any]],
    cutoffs: Optional[Mapping[str, float]] = None,
) -> Dict[str, float]:
    """Atribui `band`/`band_method`/`band_reason` em lote (mutável).

    Sem `cutoffs`, calcula os percentis da distribuição de `score` da própria
    lista (caso do build). Os trechos sem CI (ou com CI que não cruza o
    corte de Alta) não recebem `band_reason`.
    """
    if cutoffs is None:
        cutoffs = percentile_cutoffs(r.get("score") for r in scored)
    cutoffs = {label: float(cutoffs.get(label, 0.0)) for label in BAND_ORDER}
    for reach in scored:
        band = band_for_score(reach.get("score"), cutoffs)
        band, reason = apply_ci_downgrade(band, reach.get("score_ci"), cutoffs)
        reach["band"] = band
        reach["band_method"] = BAND_METHOD
        if reason:
            reach["band_reason"] = reason
        else:
            reach.pop("band_reason", None)
    return dict(cutoffs)


def band_counts(scored: Iterable[Mapping[str, Any]]) -> Dict[str, int]:
    counts = {label: 0 for label in BAND_ORDER}
    for reach in scored:
        band = reach.get("band")
        if band in counts:
            counts[band] += 1
    return counts


def band_metadata(cutoffs: Mapping[str, float]) -> Dict[str, Any]:
    """Bloco `bands` publicado no `methods.json` (método + cortes)."""
    return {
        "method": BAND_METHOD,
        "relative": True,
        "shares": dict(BAND_SHARES),
        "percentiles": dict(BAND_PERCENTILES),
        "cutoffs": {label: float(cutoffs.get(label, 0.0))
                    for label in BAND_ORDER},
        "absolute": {
            "method": BAND_METHOD_ABSOLUTE,
            "cutoffs": dict(ABSOLUTE_CUTOFFS),
        },
        "downgrade": {
            "rule": "banda Alta/Urgente com score_ci[0] abaixo do corte de Alta",
            "to": CI_DOWNGRADE_TO,
            "reason": CI_DOWNGRADE_REASON,
        },
    }
