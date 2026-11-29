"""Harness de convergência da v5 (ticket #16, Fase 0).

Métricas puras para confrontar o ranking da v3/v4/v5 com mapas independentes
sem tocar no escore. O desenho segue o spec #15:

- blocos espaciais (trechos de 500 m se sobrepõem; o n efetivo é o bloco);
- IoU e matriz de confusão binária (ex.: banda Urgente/Alta × pastagem);
- precisão de alerta (apenas precisão: alerta é positivo, não verdade completa);
- concordância de rank (Spearman, tau-b de Kendall e sobreposição do top-k);
- bootstrap por bloco, semeado, para intervalos de confiança.

Nada aqui lê raster, rede ou artefato publicado. A entrada é uma lista de
trechos com ``id``, ``band``, ``score`` e ``centroid`` (ou ``geometry``), mais
referências por id. O relatório é JSON puro e determinístico para a mesma
entrada, seed e tamanho de bloco.

Convenções publicadas:

- ``band`` usa as bandas relativas da v4: ``Urgente``, ``Alta``, ``Média`` e
  ``Baixa``; ``POSITIVE_BANDS`` é o alvo operacional (Urgente + Alta).
- ``reference`` binária usa 1 = positivo (ex.: pastagem/desmatamento/alerta) e
  0 = negativo.
- IoU é ``tp / (tp + fp + fn)``; quando a união é vazia, IoU = 1 (os dois
  conjuntos concordam que não há positivo).
- Precisão é ``tp / (tp + fp)``; quando não há positivo previsto, é 0.0 e o
  denominador ``n_predicted`` fica explícito no relatório (não é "erro zero").
- Spearman/tau-b com uma série constante é 0.0 (sem informação), não 1.0.
- ``top_k`` usa ordenação estável por valor decrescente e depois pela ordem de
  entrada; empates não são resolvidos por sorteio.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

import numpy as np

HARNESS_VERSION = "v5-2026-11"
BAND_ORDER = ("Urgente", "Alta", "Média", "Baixa")
POSITIVE_BANDS = ("Urgente", "Alta")
DEFAULT_BLOCK_SIZE_M = 5000.0
DEFAULT_DRAWS = 1000
DEFAULT_SEED = 42
DEFAULT_TOP_K = 20
DEFAULT_CI_LEVEL = 0.95
EARTH_RADIUS_M = 6_371_008.8

Metric = Callable[[Sequence[Mapping[str, Any]]], float]


# --- validação de entrada -------------------------------------------------


def _as_binary(values: Iterable[Any], *, name: str = "valores") -> list[int]:
    out: list[int] = []
    for value in values:
        if value not in (0, 1, False, True):
            raise ValueError(f"{name} devem ser 0/1: {value!r}")
        out.append(1 if bool(value) else 0)
    return out


def _check_reaches(reaches: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(reaches, Sequence) or isinstance(reaches, (str, bytes)):
        raise ValueError("reaches deve ser uma lista de trechos")
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for reach in reaches:
        if not isinstance(reach, Mapping):
            raise ValueError(f"trecho inválido: {reach!r}")
        reach_id = str(reach.get("id") or "")
        if not reach_id:
            raise ValueError("trecho sem id")
        if reach_id in seen:
            raise ValueError(f"id de trecho duplicado: {reach_id!r}")
        seen.add(reach_id)
        band = reach.get("band")
        if band not in BAND_ORDER:
            raise ValueError(
                f"trecho {reach_id!r} com banda desconhecida: {band!r}; "
                f"esperado uma de {BAND_ORDER}"
            )
        cleaned.append(dict(reach, id=reach_id))
    if not cleaned:
        raise ValueError("lista de trechos vazia")
    return cleaned


def _reference_values(
    reaches: Sequence[Mapping[str, Any]],
    reference: Mapping[str, Any],
    *,
    name: str,
) -> list[float]:
    kind = reference.get("type")
    if kind not in ("binary", "continuous"):
        raise ValueError(
            f"tipo de referência desconhecido em {name!r}: {kind!r}"
        )
    field = "labels" if kind == "binary" else "values"
    mapping = reference.get(field)
    if not isinstance(mapping, Mapping):
        raise ValueError(f"referência {name!r} sem {field!r}")
    values: list[float] = []
    for reach in reaches:
        reach_id = str(reach["id"])
        if reach_id not in mapping:
            raise ValueError(
                f"trecho {reach_id!r} sem referência {name!r}"
            )
        raw = mapping[reach_id]
        if kind == "binary":
            if raw not in (0, 1, False, True):
                raise ValueError(
                    f"referência {name!r}/{reach_id!r} deve ser 0/1: {raw!r}"
                )
            values.append(float(bool(raw)))
        elif kind == "continuous":
            try:
                value = float(raw)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"referência {name!r}/{reach_id!r} não numérica: {raw!r}"
                ) from exc
            if not math.isfinite(value):
                raise ValueError(
                    f"referência {name!r}/{reach_id!r} não finita: {raw!r}"
                )
            values.append(value)
        else:
            raise ValueError(
                f"tipo de referência desconhecido em {name!r}: {kind!r}"
            )
    return values


# --- métricas puras -------------------------------------------------------


def confusion_matrix(
    y_true: Sequence[Any], y_pred: Sequence[Any]
) -> dict[str, int]:
    """Matriz de confusão binária (0/1) com tp/fp/tn/fn."""
    true = _as_binary(y_true, name="y_true")
    pred = _as_binary(y_pred, name="y_pred")
    if len(true) != len(pred):
        raise ValueError(
            f"tamanhos diferentes: y_true={len(true)} y_pred={len(pred)}"
        )
    tp = sum(1 for t, p in zip(true, pred) if t == 1 and p == 1)
    fp = sum(1 for t, p in zip(true, pred) if t == 0 and p == 1)
    tn = sum(1 for t, p in zip(true, pred) if t == 0 and p == 0)
    fn = sum(1 for t, p in zip(true, pred) if t == 1 and p == 0)
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "n": len(true)}


def iou(y_true: Sequence[Any], y_pred: Sequence[Any]) -> float:
    """Intersection-over-union binário; união vazia = 1.0."""
    cm = confusion_matrix(y_true, y_pred)
    union = cm["tp"] + cm["fp"] + cm["fn"]
    if union == 0:
        return 1.0
    return cm["tp"] / union


def _iou_from_cm(cm: Mapping[str, int]) -> float:
    union = cm["tp"] + cm["fp"] + cm["fn"]
    if union == 0:
        return 1.0
    return cm["tp"] / union


def _precision_from_cm(cm: Mapping[str, int]) -> float:
    predicted = cm["tp"] + cm["fp"]
    if predicted == 0:
        return 0.0
    return cm["tp"] / predicted


def alert_precision(
    reaches: Sequence[Mapping[str, Any]],
    labels: Mapping[str, Any],
    *,
    positive_bands: Sequence[str] = POSITIVE_BANDS,
) -> dict[str, Any]:
    """Precisão de Urgente/Alta contra uma referência binária (ex.: alerta).

    Retorna tp/fp e os dois denominadores. ``precision`` é 0.0 quando não há
    nenhum trecho previsto como positivo; leia junto com ``n_predicted``.
    """
    cleaned = _check_reaches(reaches)
    labels = dict(labels)
    positive = set(positive_bands)
    unknown = positive - set(BAND_ORDER)
    if unknown:
        raise ValueError(f"bandas positivas desconhecidas: {sorted(unknown)}")

    tp = fp = n_predicted = n_positive = 0
    for reach in cleaned:
        reach_id = reach["id"]
        if reach_id not in labels:
            raise ValueError(f"trecho {reach_id!r} sem referência de alerta")
        truth = labels[reach_id]
        if truth not in (0, 1, False, True):
            raise ValueError(
                f"referência de alerta {reach_id!r} deve ser 0/1: {truth!r}"
            )
        truth = 1 if bool(truth) else 0
        predicted = 1 if reach["band"] in positive else 0
        n_positive += truth
        n_predicted += predicted
        if predicted and truth:
            tp += 1
        elif predicted and not truth:
            fp += 1
    return {
        "tp": tp,
        "fp": fp,
        "n_predicted": n_predicted,
        "n_positive": n_positive,
        "precision": (tp / n_predicted) if n_predicted else 0.0,
    }


def _rankdata(values: Sequence[float]) -> list[float]:
    """Ranks 1..n com média nos empates (equivalente ao scipy average)."""
    order = sorted(range(len(values)), key=lambda i: (values[i], i))
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        average = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = average
        i = j + 1
    return ranks


def _pearson(x: Sequence[float], y: Sequence[float]) -> float:
    n = len(x)
    if n < 2:
        return 0.0
    mean_x = sum(x) / n
    mean_y = sum(y) / n
    dx = [value - mean_x for value in x]
    dy = [value - mean_y for value in y]
    denom = math.sqrt(sum(v * v for v in dx) * sum(v * v for v in dy))
    if denom == 0:
        return 0.0
    return sum(a * b for a, b in zip(dx, dy)) / denom


def _kendall_tau_b(x: Sequence[float], y: Sequence[float]) -> float:
    n = len(x)
    if n < 2:
        return 0.0
    concordant = discordant = ties_x = ties_y = 0
    for i in range(n - 1):
        for j in range(i + 1, n):
            dx = x[i] - x[j]
            dy = y[i] - y[j]
            if dx == 0 and dy == 0:
                continue
            if dx == 0:
                ties_x += 1
            elif dy == 0:
                ties_y += 1
            elif (dx > 0) == (dy > 0):
                concordant += 1
            else:
                discordant += 1
    denom = math.sqrt(
        (concordant + discordant + ties_x)
        * (concordant + discordant + ties_y)
    )
    if denom == 0:
        return 0.0
    return (concordant - discordant) / denom


def _top_indices(values: Sequence[float], top_k: int) -> set[int]:
    order = sorted(range(len(values)), key=lambda i: (-values[i], i))
    return set(order[: min(top_k, len(values))])


def rank_agreement(
    scores: Sequence[float],
    reference: Sequence[float],
    *,
    top_k: int = DEFAULT_TOP_K,
    direction: int = 1,
) -> dict[str, Any]:
    """Concordância de rank entre escore e referência.

    ``direction=1`` espera que maior referência acompanhe maior escore (perda
    florestal). ``direction=-1`` inverte a referência (ex.: ganho florestal).
    """
    if direction not in (1, -1):
        raise ValueError("direction deve ser 1 ou -1")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k deve ser inteiro >= 1")
    if len(scores) != len(reference):
        raise ValueError(
            f"tamanhos diferentes: scores={len(scores)} "
            f"reference={len(reference)}"
        )
    if not scores:
        raise ValueError("rank_agreement exige ao menos um trecho")
    score_values = [float(value) for value in scores]
    ref_values = [direction * float(value) for value in reference]
    if not all(math.isfinite(v) for v in score_values + ref_values):
        raise ValueError("scores/reference devem ser finitos")

    k_eff = min(top_k, len(score_values))
    overlap = len(
        _top_indices(score_values, k_eff) & _top_indices(ref_values, k_eff)
    ) / k_eff
    return {
        "n": len(score_values),
        "spearman": _pearson(
            _rankdata(score_values), _rankdata(ref_values)
        ),
        "kendall_tau": _kendall_tau_b(score_values, ref_values),
        "top_k": k_eff,
        "top_k_overlap": overlap,
    }


# --- blocos espaciais -----------------------------------------------------


def _centroid(reach: Mapping[str, Any]) -> tuple[float, float]:
    centroid = reach.get("centroid")
    if isinstance(centroid, (list, tuple)) and len(centroid) == 2:
        lon, lat = float(centroid[0]), float(centroid[1])
    else:
        geometry = reach.get("geometry")
        if not isinstance(geometry, Mapping):
            raise ValueError(
                f"trecho {reach.get('id')!r} sem centroide nem geometria"
            )
        kind = geometry.get("type")
        coords = geometry.get("coordinates")
        points: list[tuple[float, float]] = []
        try:
            if kind == "Point":
                points = [(float(coords[0]), float(coords[1]))]
            elif kind in ("LineString", "MultiPoint"):
                points = [(float(p[0]), float(p[1])) for p in coords]
            elif kind in ("Polygon", "MultiLineString"):
                for ring in coords:
                    points.extend((float(p[0]), float(p[1])) for p in ring)
            else:
                raise ValueError
        except (TypeError, ValueError, IndexError) as exc:
            raise ValueError(
                f"trecho {reach.get('id')!r} com geometria inválida: {kind!r}"
            ) from exc
        if not points:
            raise ValueError(
                f"trecho {reach.get('id')!r} sem centroide nem geometria"
            )
        lon = sum(p[0] for p in points) / len(points)
        lat = sum(p[1] for p in points) / len(points)
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError(f"centroide fora de faixa: {lon}, {lat}")
    return lon, lat


def _block_groups(
    reaches: Sequence[Mapping[str, Any]],
    block_size_m: float,
    reference_lat: float | None = None,
) -> list[dict[str, Any]]:
    if not math.isfinite(block_size_m) or block_size_m <= 0:
        raise ValueError("block_size_m deve ser > 0")
    cleaned = _check_reaches(reaches)
    centroids = [_centroid(reach) for reach in cleaned]
    if reference_lat is None:
        reference_lat = statistics.median(lat for _, lat in centroids)
    if not math.isfinite(reference_lat) or not (-90 <= reference_lat <= 90):
        raise ValueError("reference_lat inválida")
    cos_lat = math.cos(math.radians(reference_lat))

    grouped: dict[tuple[int, int], dict[str, Any]] = {}
    for reach, (lon, lat) in zip(cleaned, centroids):
        x = EARTH_RADIUS_M * math.radians(lon) * cos_lat
        y = EARTH_RADIUS_M * math.radians(lat)
        ix = math.floor(x / block_size_m)
        iy = math.floor(y / block_size_m)
        group = grouped.setdefault(
            (ix, iy),
            {
                "block_id": f"b{ix}:{iy}",
                "ix": ix,
                "iy": iy,
                "items": [],
                "lons": [],
                "lats": [],
            },
        )
        group["items"].append(reach)
        group["lons"].append(lon)
        group["lats"].append(lat)

    groups: list[dict[str, Any]] = []
    for (ix, iy), group in sorted(grouped.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        items = sorted(group["items"], key=lambda reach: reach["id"])
        groups.append(
            {
                "block_id": group["block_id"],
                "ix": ix,
                "iy": iy,
                "centroid": [
                    sum(group["lons"]) / len(group["lons"]),
                    sum(group["lats"]) / len(group["lats"]),
                ],
                "reach_ids": [reach["id"] for reach in items],
                "bands": _band_counts(items),
                "items": items,
            }
        )
    return groups


def _band_counts(reaches: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    return {
        band: sum(1 for reach in reaches if reach["band"] == band)
        for band in BAND_ORDER
    }


def spatial_blocks(
    reaches: Sequence[Mapping[str, Any]],
    block_size_m: float = DEFAULT_BLOCK_SIZE_M,
    *,
    reference_lat: float | None = None,
) -> list[dict[str, Any]]:
    """Agrupa trechos em blocos de grade aproximada de ``block_size_m``.

    A projeção é equiretangular local (lon escalada por ``cos(reference_lat)``,
    lat em metros), adequada para agrupar dezenas de km. O bloco é a unidade
    de reamostragem, não um limite administrativo. ``reference_lat`` fixa a
    escala; por padrão usa a mediana da própria entrada.
    """
    groups = _block_groups(reaches, block_size_m, reference_lat)
    return [
        {
            "block_id": group["block_id"],
            "ix": group["ix"],
            "iy": group["iy"],
            "n_reaches": len(group["reach_ids"]),
            "reach_ids": group["reach_ids"],
            "bands": group["bands"],
            "centroid": group["centroid"],
        }
        for group in groups
    ]


# --- bootstrap por bloco --------------------------------------------------


def block_bootstrap(
    reaches: Sequence[Mapping[str, Any]],
    metric: Metric,
    *,
    block_size_m: float = DEFAULT_BLOCK_SIZE_M,
    draws: int = DEFAULT_DRAWS,
    seed: int = DEFAULT_SEED,
    ci_level: float = DEFAULT_CI_LEVEL,
    reference_lat: float | None = None,
) -> dict[str, Any]:
    """Reamostra blocos (com reposição) e calcula a métrica em cada draw.

    O IC é percentílico (``ci_level``), com a mesma seed reproduzindo o mesmo
    resultado. A estimativa pontual usa todos os trechos, não a média dos
    draws.
    """
    if isinstance(draws, bool) or not isinstance(draws, int) or draws <= 0:
        raise ValueError("draws deve ser inteiro > 0")
    if not (0 < ci_level < 1):
        raise ValueError("ci_level deve estar entre 0 e 1")
    groups = _block_groups(reaches, block_size_m, reference_lat)
    cleaned = _check_reaches(reaches)
    estimate = float(metric(cleaned))
    if not math.isfinite(estimate):
        raise ValueError("métrica retornou valor não finito")

    rng = np.random.default_rng(int(seed))
    n_blocks = len(groups)
    values: list[float] = []
    for _ in range(draws):
        picks = rng.integers(0, n_blocks, size=n_blocks)
        sample = [
            item
            for index in picks
            for item in groups[int(index)]["items"]
        ]
        value = float(metric(sample))
        if not math.isfinite(value):
            raise ValueError("métrica retornou valor não finito no bootstrap")
        values.append(value)

    alpha = (1.0 - ci_level) / 2.0
    low, high = np.quantile(values, [alpha, 1.0 - alpha])
    return {
        "estimate": estimate,
        "mean": float(np.mean(values)),
        "ci": [float(low), float(high)],
        "ci_level": float(ci_level),
        "draws": draws,
        "seed": int(seed),
        "n_blocks": n_blocks,
        "n_units": len(cleaned),
    }


# --- relatório completo ---------------------------------------------------


def _positive(reach: Mapping[str, Any], positive_bands: Sequence[str]) -> int:
    return 1 if reach["band"] in positive_bands else 0


def _binary_metric(positive_bands: Sequence[str]):
    def metric(items: Sequence[Mapping[str, Any]]) -> float:
        return iou(
            [float(item["reference"]) for item in items],
            [_positive(item, positive_bands) for item in items],
        )

    return metric


def _precision_metric(positive_bands: Sequence[str]):
    def metric(items: Sequence[Mapping[str, Any]]) -> float:
        cm = confusion_matrix(
            [float(item["reference"]) for item in items],
            [_positive(item, positive_bands) for item in items],
        )
        return _precision_from_cm(cm)

    return metric


def _continuous_metric(key: str, top_k: int, direction: int):
    def metric(items: Sequence[Mapping[str, Any]]) -> float:
        return float(
            rank_agreement(
                [float(item["score"]) for item in items],
                [float(item["reference"]) for item in items],
                top_k=top_k,
                direction=direction,
            )[key]
        )

    return metric


def evaluate_convergence(
    reaches: Sequence[Mapping[str, Any]],
    references: Mapping[str, Any],
    *,
    block_size_m: float = DEFAULT_BLOCK_SIZE_M,
    draws: int = DEFAULT_DRAWS,
    seed: int = DEFAULT_SEED,
    top_k: int = DEFAULT_TOP_K,
    positive_bands: Sequence[str] = POSITIVE_BANDS,
    ci_level: float = DEFAULT_CI_LEVEL,
    reference_lat: float | None = None,
) -> dict[str, Any]:
    """Monta o relatório de convergência para as referências informadas.

    ``references`` é um mapa ``nome -> especificação``:

    - ``{"type": "binary", "labels": {reach_id: 0|1}}``: matriz de confusão,
      IoU e precisão de Urgente/Alta contra o positivo;
    - ``{"type": "continuous", "values": {reach_id: float}}``: Spearman,
      tau-b e sobreposição do top-k com a referência.

    Cada métrica vem com IC de bootstrap por bloco e a avaliação por bloco.
    Referência ausente para qualquer trecho é erro, nunca preenchida com zero.
    """
    cleaned = _check_reaches(reaches)
    if not isinstance(references, Mapping) or not references:
        raise ValueError("references deve ser um mapa não vazio")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k deve ser inteiro >= 1")
    positive = tuple(positive_bands)
    unknown = set(positive) - set(BAND_ORDER)
    if unknown:
        raise ValueError(f"bandas positivas desconhecidas: {sorted(unknown)}")

    groups = _block_groups(cleaned, block_size_m, reference_lat)
    blocks = [
        {
            "block_id": group["block_id"],
            "ix": group["ix"],
            "iy": group["iy"],
            "n_reaches": len(group["reach_ids"]),
            "reach_ids": group["reach_ids"],
            "bands": group["bands"],
            "centroid": group["centroid"],
        }
        for group in groups
    ]

    report: dict[str, Any] = {
        "method": "spatial_block_bootstrap",
        "harness_version": HARNESS_VERSION,
        "seed": int(seed),
        "draws": int(draws),
        "ci_level": float(ci_level),
        "block_size_m": float(block_size_m),
        "top_k": int(top_k),
        "positive_bands": list(positive),
        "n_reaches": len(cleaned),
        "band_counts": _band_counts(cleaned),
        "blocks": blocks,
        "references": {},
    }

    for name in sorted(references):
        reference = references[name]
        if not isinstance(reference, Mapping):
            raise ValueError(f"referência {name!r} inválida")
        kind = reference.get("type")
        values = _reference_values(cleaned, reference, name=name)
        rows = [
            dict(reach, reference=value)
            for reach, value in zip(cleaned, values)
        ]

        if kind == "binary":
            cm = confusion_matrix(
                [float(row["reference"]) for row in rows],
                [_positive(row, positive) for row in rows],
            )
            iou_metric = _binary_metric(positive)
            precision_metric = _precision_metric(positive)
            reference_by_id = {
                row["id"]: float(row["reference"]) for row in rows
            }
            by_block = []
            for group in groups:
                block_cm = confusion_matrix(
                    [reference_by_id[item["id"]] for item in group["items"]],
                    [_positive(item, positive) for item in group["items"]],
                )
                by_block.append(
                    {
                        "block_id": group["block_id"],
                        "n_reaches": len(group["items"]),
                        "confusion_matrix": block_cm,
                        "iou": _iou_from_cm(block_cm),
                        "precision": _precision_from_cm(block_cm),
                    }
                )
            report["references"][name] = {
                "type": "binary",
                "n": cm["n"],
                "confusion_matrix": cm,
                "iou": block_bootstrap(
                    rows,
                    iou_metric,
                    block_size_m=block_size_m,
                    draws=draws,
                    seed=seed,
                    ci_level=ci_level,
                    reference_lat=reference_lat,
                ),
                "precision": {
                    **block_bootstrap(
                        rows,
                        precision_metric,
                        block_size_m=block_size_m,
                        draws=draws,
                        seed=seed,
                        ci_level=ci_level,
                        reference_lat=reference_lat,
                    ),
                    "tp": cm["tp"],
                    "fp": cm["fp"],
                    "n_predicted": cm["tp"] + cm["fp"],
                    "n_positive": cm["tp"] + cm["fn"],
                },
                "by_block": by_block,
            }
        elif kind == "continuous":
            missing_score = [
                row["id"] for row in rows if "score" not in row
            ]
            if missing_score:
                raise ValueError(
                    f"referência contínua exige score; faltando em "
                    f"{missing_score[:5]}"
                )
            direction = reference.get("direction", 1)
            if direction not in (1, -1):
                raise ValueError(
                    f"direction da referência {name!r} deve ser 1 ou -1"
                )
            rank = rank_agreement(
                [float(row["score"]) for row in rows],
                [float(row["reference"]) for row in rows],
                top_k=top_k,
                direction=direction,
            )
            bootstrap = {
                key: block_bootstrap(
                    rows,
                    _continuous_metric(key, top_k, direction),
                    block_size_m=block_size_m,
                    draws=draws,
                    seed=seed,
                    ci_level=ci_level,
                    reference_lat=reference_lat,
                )
                for key in ("spearman", "kendall_tau", "top_k_overlap")
            }
            report["references"][name] = {
                "type": "continuous",
                "n": len(rows),
                "direction": direction,
                "rank": rank,
                "bootstrap": bootstrap,
            }
        else:
            raise ValueError(
                f"tipo de referência desconhecido em {name!r}: {kind!r}"
            )

    return report
