"""Convergência da v4 (ticket #17) — agregação de referências e contrato.

Este módulo é a camada entre a aquisição de dados (jobs) e o harness puro do
ticket #16 (:mod:`app.services.convergence`). Ele não lê rede nem raster: recebe
contagens/valores por trecho já agregados e monta o artefato publicado
``convergencia_v4.json``.

Regras de ouro:

- a unidade primária é o trecho da v4; o buffer é o mesmo de 200 m do build;
- referência ausente é **não avaliável**, nunca zero (o trecho sai do
  subconjunto e o ``n`` é declarado);
- MapBiomas é classe/transição anual, não verdade de campo; alerta é positivo
  enviesado; CAR é agregado por bloco com ``k`` mínimo; OSM é contexto;
- nada aqui altera score, banda ou dado da v4.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.services.convergence import (
    DEFAULT_BLOCK_SIZE_M,
    DEFAULT_CI_LEVEL,
    DEFAULT_DRAWS,
    DEFAULT_SEED,
    DEFAULT_TOP_K,
    POSITIVE_BANDS,
    alert_precision,
    block_bootstrap,
    evaluate_convergence,
    iou,
    rank_agreement,
    spatial_blocks,
)

SCHEMA = "convergencia_v4/v1"
MB_LAND_GROUPS = (
    "floresta",
    "campo",
    "agro",
    "silvicultura",
    "nao_vegetado",
)
MB_WATER = "agua"
MB_NODATA = "nodata"
MB_ALL_GROUPS = MB_LAND_GROUPS + (MB_WATER, MB_NODATA)

# Limiares declarados antes de olhar o resultado (documentados no relatório).
AGRO_INTENSO_THRESHOLD = 0.85
TRANSITION_THRESHOLD = 0.02
HANSEN_LOSS_THRESHOLD = 0.01
CAR_K_MIN = 5
ALERT_RADII_M = (200, 500, 1000, 2000)
BLOCK_SIZES_M = (2500.0, 5000.0, 10000.0)

# Chaves que jamais podem aparecer no artefato publicado (privacidade CAR e
# geometria de imóvel). A checagem é feita em :func:`validate_artifact`.
FORBIDDEN_KEYS = (
    "cod_imovel",
    "cod_municipio_ibge",
    "geo_area_imovel",
    "m_fiscal",
    "proprietario",
    "titular",
    "cpf",
    "cnpj",
    "geometry_wkt",
    "geometrywkt",
)


def _as_int(value: Any, *, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} deve ser inteiro, não booleano")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} deve ser inteiro: {value!r}") from exc
    if number < 0:
        raise ValueError(f"{name} não pode ser negativo: {value!r}")
    return number


def land_fractions(
    counts: Mapping[str, Any],
    *,
    groups: Sequence[str] = MB_LAND_GROUPS,
    water: str = MB_WATER,
    nodata: str = MB_NODATA,
) -> dict[str, float]:
    """Frações de classe do MapBiomas entre pixels de **terra**.

    Água e ``nodata`` ficam fora do denominador: o buffer ripário da v4 inclui
    o canal, e contar água como "não-floresta" inflaria a degradação. Retorna
    também ``n_land`` (pixels de terra) e ``n_total`` (todos os pixels com
    classe). Soma das frações = 1 quando há terra.
    """
    clean: dict[str, int] = {}
    for group, value in counts.items():
        if group in (water, nodata):
            continue
        if group not in groups:
            raise ValueError(f"grupo MapBiomas desconhecido: {group!r}")
        clean[group] = _as_int(value, name=f"counts[{group!r}]")
    total = sum(clean.values())
    out: dict[str, Any] = {
        group: (clean.get(group, 0) / total if total else 0.0)
        for group in groups
    }
    n_water = _as_int(counts.get(water, 0), name=f"counts[{water!r}]")
    n_total = (
        total
        + n_water
        + _as_int(counts.get(nodata, 0), name=f"counts[{nodata!r}]")
    )
    out["n_land"] = total
    out["n_water"] = n_water
    out["n_total"] = n_total
    classified = total + n_water
    out["water_share"] = (n_water / classified) if classified else 0.0
    return out


def mapbiomas_binary(
    fractions: Mapping[str, Any],
    *,
    agro_threshold: float = AGRO_INTENSO_THRESHOLD,
) -> int:
    """Classe MapBiomas como binário: 1 = agro/silvicultura intensiva.

    O limiar alto evita o caso degenerado "todo trecho é não-floresta" numa
    bacia já convertida; a fração contínua de floresta também é publicada.
    """
    if not 0 <= agro_threshold <= 1:
        raise ValueError("agro_threshold deve estar entre 0 e 1")
    agro = float(fractions.get("agro", 0.0))
    silvi = float(fractions.get("silvicultura", 0.0))
    return 1 if (agro + silvi) >= agro_threshold else 0


def transition_binary(
    loss_fraction: float,
    *,
    threshold: float = TRANSITION_THRESHOLD,
) -> int:
    """Transição florestal aparente (floresta -> não-floresta) como binário."""
    if not 0 <= threshold <= 1:
        raise ValueError("transition threshold deve estar entre 0 e 1")
    if not math.isfinite(float(loss_fraction)) or not 0 <= loss_fraction <= 1:
        raise ValueError(f"fração de transição inválida: {loss_fraction!r}")
    return 1 if float(loss_fraction) >= threshold else 0


def hansen_binary(
    loss_fraction: float,
    *,
    threshold: float = HANSEN_LOSS_THRESHOLD,
) -> int:
    """Perda Hansen/GFW recente como binário."""
    if not 0 <= threshold <= 1:
        raise ValueError("hansen threshold deve estar entre 0 e 1")
    if not math.isfinite(float(loss_fraction)) or not 0 <= loss_fraction <= 1:
        raise ValueError(f"fração de perda inválida: {loss_fraction!r}")
    return 1 if float(loss_fraction) >= threshold else 0


def alert_binary(n_alerts: int) -> int:
    """Alerta como positivo binário (1 = ao menos um alerta no recorte)."""
    return 1 if _as_int(n_alerts, name="n_alerts") > 0 else 0


def block_car_reference(
    blocks: Sequence[Mapping[str, Any]],
    car_blocks: Mapping[str, Mapping[str, Any]],
    *,
    k_min: int = CAR_K_MIN,
) -> dict[str, Any]:
    """Referência CAR por bloco, com supressão de células pequenas.

    ``car_blocks`` traz por ``block_id`` apenas agregados: ``n_properties``,
    ``coverage_frac`` e ``car_area_ha``. Blocos com menos de ``k_min`` imóveis
    ficam ``suppressed`` e seus trechos saem do subconjunto avaliável.
    """
    if k_min < 1:
        raise ValueError("k_min deve ser >= 1")
    by_block: dict[str, dict[str, Any]] = {}
    suppressed: list[str] = []
    for block in blocks:
        block_id = str(block["block_id"])
        raw = car_blocks.get(block_id)
        if raw is None:
            suppressed.append(block_id)
            by_block[block_id] = {
                "status": "missing",
                "n_properties": 0,
                "k_min": k_min,
                "coverage_frac": None,
            }
            continue
        n_properties = _as_int(
            raw.get("n_properties", 0), name=f"car[{block_id}].n_properties"
        )
        coverage = raw.get("coverage_frac")
        coverage = None if coverage is None else float(coverage)
        if coverage is not None and not 0 <= coverage <= 1:
            raise ValueError(
                f"cobertura CAR inválida em {block_id!r}: {coverage!r}"
            )
        ok = n_properties >= k_min and coverage is not None
        if not ok:
            suppressed.append(block_id)
        by_block[block_id] = {
            "status": "ok" if ok else "suppressed_k_lt_min",
            "n_properties": n_properties,
            "k_min": k_min,
            "coverage_frac": coverage,
            "car_area_ha": raw.get("car_area_ha"),
            "block_area_ha": raw.get("block_area_ha"),
        }
    status_counts = Counter(
        value["status"] for value in by_block.values()
    )
    return {
        "k_min": k_min,
        "by_block": by_block,
        "suppressed_blocks": suppressed,
        "status_counts": dict(status_counts),
    }


def _positive_band(reach: Mapping[str, Any], bands: Sequence[str]) -> int:
    return 1 if reach.get("band") in bands else 0


def _rows_for(
    reaches: Sequence[Mapping[str, Any]],
    labels: Mapping[str, Any],
    *,
    kind: str,
    name: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for reach in reaches:
        reach_id = str(reach["id"])
        if reach_id not in labels:
            raise ValueError(f"trecho {reach_id!r} sem referência {name!r}")
        raw = labels[reach_id]
        if kind == "binary":
            if raw not in (0, 1, False, True):
                raise ValueError(
                    f"referência {name!r}/{reach_id!r} deve ser 0/1: {raw!r}"
                )
            value: Any = 1 if bool(raw) else 0
        elif kind == "continuous":
            value = float(raw)
            if not math.isfinite(value):
                raise ValueError(
                    f"referência {name!r}/{reach_id!r} não finita: {raw!r}"
                )
        else:
            raise ValueError(f"tipo desconhecido: {kind!r}")
        rows.append(dict(reach, reference=value))
    return rows


def _metric_for(
    name: str,
    kind: str,
    *,
    positive_bands: Sequence[str],
    direction: int = 1,
    top_k: int = DEFAULT_TOP_K,
):
    if kind == "binary":
        if name == "alertas_mapbiomas":
            def metric(items: Sequence[Mapping[str, Any]]) -> float:
                predicted = sum(
                    1 for item in items if item["band"] in positive_bands
                )
                true_positive = sum(
                    1
                    for item in items
                    if item["band"] in positive_bands
                    and int(item["reference"]) == 1
                )
                return true_positive / predicted if predicted else 0.0

            return metric

        def metric(items: Sequence[Mapping[str, Any]]) -> float:
            return iou(
                [float(item["reference"]) for item in items],
                [_positive_band(item, positive_bands) for item in items],
            )

        return metric

    def metric(items: Sequence[Mapping[str, Any]]) -> float:
        return float(
            rank_agreement(
                [float(item["score"]) for item in items],
                [float(item["reference"]) for item in items],
                top_k=min(top_k, len(items)),
                direction=direction,
            )["spearman"]
        )

    return metric


def build_references(
    reaches: Sequence[Mapping[str, Any]],
    *,
    mapbiomas_counts: Mapping[str, Mapping[str, int]],
    mapbiomas_transition: Mapping[str, float],
    alerts_by_radius: Mapping[int, Mapping[str, int]],
    hansen: Mapping[str, Mapping[str, float]],
    car: Mapping[str, Any],
    block_of: Mapping[str, str],
    osm_context: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Monta as referências por trecho e os subconjuntos avaliáveis.

    ``mapbiomas_counts[reach_id]`` é o dicionário de contagens de grupo
    (``floresta``, ``agro``, ``agua`` etc.) do ano mais recente.
    ``alerts_by_radius[raio][reach_id]`` é o número de alertas no buffer.
    ``hansen[reach_id]`` traz ``loss_2023_24``, ``loss_2024`` e
    ``treecover2000_mean``. ``car`` é a saída de :func:`block_car_reference`.
    """
    by_id = {str(reach["id"]): reach for reach in reaches}
    fractions: dict[str, dict[str, float]] = {}
    refs: dict[str, dict[str, Any]] = {}
    subsets: dict[str, list[str]] = {}
    rows: dict[str, list[dict[str, Any]]] = {}
    descriptions: dict[str, str] = {}

    labels_agro: dict[str, int] = {}
    labels_transition: dict[str, int] = {}
    labels_hansen: dict[str, int] = {}
    labels_alert: dict[str, int] = {}
    values_forest: dict[str, float] = {}
    values_loss: dict[str, float] = {}
    values_hansen: dict[str, float] = {}
    values_car: dict[str, float] = {}
    labels_car: dict[str, int] = {}

    for reach_id in by_id:
        if reach_id not in mapbiomas_counts:
            raise ValueError(f"trecho {reach_id!r} sem MapBiomas")
        if reach_id not in mapbiomas_transition:
            raise ValueError(f"trecho {reach_id!r} sem transição MapBiomas")
        if reach_id not in hansen:
            raise ValueError(f"trecho {reach_id!r} sem Hansen")
        fractions[reach_id] = land_fractions(mapbiomas_counts[reach_id])
        labels_agro[reach_id] = mapbiomas_binary(fractions[reach_id])
        labels_transition[reach_id] = transition_binary(
            mapbiomas_transition[reach_id]
        )
        values_forest[reach_id] = float(fractions[reach_id]["floresta"])
        values_loss[reach_id] = float(mapbiomas_transition[reach_id])
        labels_hansen[reach_id] = hansen_binary(
            float(hansen[reach_id]["loss_2023_24"])
        )
        values_hansen[reach_id] = float(hansen[reach_id]["loss_2023_24"])

    # Alertas: raio primário de 200 m (mesmo buffer da v4).
    primary_radius = 200
    if primary_radius not in alerts_by_radius:
        raise ValueError(f"alertas sem raio primário {primary_radius} m")
    for reach_id in by_id:
        labels_alert[reach_id] = alert_binary(
            alerts_by_radius[primary_radius].get(reach_id, 0)
        )

    # CAR: valor do bloco; trechos em blocos suprimidos ficam fora.
    car_ok_ids: list[str] = []
    for reach_id, block_id in block_of.items():
        block = car["by_block"].get(block_id)
        if not block or block["status"] != "ok":
            continue
        car_ok_ids.append(reach_id)
        values_car[reach_id] = float(block["coverage_frac"])
    if car_ok_ids:
        ordered = [values_car[rid] for rid in car_ok_ids]
        median = sorted(ordered)[len(ordered) // 2]
        for rid in car_ok_ids:
            labels_car[rid] = 1 if values_car[rid] >= median else 0

    def add_binary(name: str, labels: Mapping[str, int], description: str) -> None:
        refs[name] = {"type": "binary", "labels": dict(labels)}
        subsets[name] = [reach_id for reach_id in by_id if reach_id in labels]
        rows[name] = _rows_for(
            [by_id[rid] for rid in subsets[name]], labels, kind="binary", name=name
        )
        descriptions[name] = description

    def add_continuous(
        name: str,
        values: Mapping[str, float],
        description: str,
        *,
        direction: int = 1,
    ) -> None:
        refs[name] = {
            "type": "continuous",
            "values": dict(values),
            "direction": direction,
        }
        subsets[name] = [reach_id for reach_id in by_id if reach_id in values]
        rows[name] = _rows_for(
            [by_id[rid] for rid in subsets[name]],
            values,
            kind="continuous",
            name=name,
        )
        descriptions[name] = description

    add_binary(
        "mapbiomas_agro_intenso",
        labels_agro,
        "MapBiomas 2025: agro/silvicultura >= "
        f"{AGRO_INTENSO_THRESHOLD:.0%} dos pixels de terra do buffer.",
    )
    add_binary(
        "mapbiomas_transicao",
        labels_transition,
        "MapBiomas 2023->2025: floresta -> nao-floresta em >= "
        f"{TRANSITION_THRESHOLD:.0%} dos pixels de terra (nucleo 3x3).",
    )
    add_binary(
        "alertas_mapbiomas",
        labels_alert,
        "MapBiomas Alerta 2023-06..2026-08: ao menos um alerta intersecta "
        "o buffer de 200 m.",
    )
    add_binary(
        "hansen_perda_bin",
        labels_hansen,
        "Hansen/GFW GFC-2024-v1.12: perda 2023/2024 em >= "
        f"{HANSEN_LOSS_THRESHOLD:.0%} do buffer.",
    )
    add_continuous(
        "mapbiomas_floresta",
        values_forest,
        "Fracao de floresta MapBiomas 2025 entre pixels de terra; "
        "direction=-1 (mais floresta, menor prioridade esperada).",
        direction=-1,
    )
    add_continuous(
        "mapbiomas_perda",
        values_loss,
        "Fracao de pixels de terra com transicao floresta->nao-floresta "
        "2023->2025 (nucleo 3x3).",
        direction=1,
    )
    add_continuous(
        "hansen_perda",
        values_hansen,
        "Fracao do buffer com perda Hansen/GFW 2023/2024.",
        direction=1,
    )
    if car_ok_ids:
        add_continuous(
            "car_cobertura_bloco",
            values_car,
            "Cobertura de imoveis CAR no bloco de 5 km (agregado, "
            f"k>={CAR_K_MIN}); exploratorio, sem hipotese direcional.",
            direction=1,
        )
        add_binary(
            "car_cobertura_alta",
            labels_car,
            "Bloco com cobertura CAR acima da mediana dos blocos com "
            f"k>={CAR_K_MIN}.",
        )

    return {
        "references": refs,
        "subsets": subsets,
        "rows": rows,
        "descriptions": descriptions,
        "fractions": fractions,
    }


def _per_block_source_summary(
    blocks: Sequence[Mapping[str, Any]],
    *,
    mapbiomas_fractions: Mapping[str, Mapping[str, float]],
    mapbiomas_transition: Mapping[str, float],
    alerts_by_radius: Mapping[int, Mapping[str, int]],
    hansen: Mapping[str, Mapping[str, float]],
    car: Mapping[str, Any],
    osm_context: Mapping[str, Mapping[str, Any]] | None,
    osm_blocks: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for block in blocks:
        ids = list(block["reach_ids"])
        block_id = str(block["block_id"])
        mb = [mapbiomas_fractions[rid] for rid in ids if rid in mapbiomas_fractions]
        hansen_rows = [hansen[rid] for rid in ids if rid in hansen]
        alert_rows = [
            alerts_by_radius.get(200, {}).get(rid, 0) for rid in ids
        ]
        car_block = car["by_block"].get(block_id, {})
        osm_rows = [
            osm_context[rid] for rid in ids if osm_context and rid in osm_context
        ]
        osm_block = (osm_blocks or {}).get(block_id, {})
        out.append(
            {
                "block_id": block_id,
                "ix": block["ix"],
                "iy": block["iy"],
                "n_reaches": len(ids),
                "bands": block["bands"],
                "centroid": block["centroid"],
                "mapbiomas": {
                    "n": len(mb),
                    "forest_land_mean": (
                        sum(row["floresta"] for row in mb) / len(mb)
                        if mb
                        else None
                    ),
                    "agro_land_mean": (
                        sum(
                            row["agro"] + row["silvicultura"] for row in mb
                        )
                        / len(mb)
                        if mb
                        else None
                    ),
                    "water_share_mean": (
                        sum(row.get("water_share", 0.0) for row in mb) / len(mb)
                        if mb
                        else None
                    ),
                    "transition_mean": (
                        sum(mapbiomas_transition[rid] for rid in ids
                            if rid in mapbiomas_transition)
                        / len(ids)
                        if ids
                        else None
                    ),
                },
                "alertas": {
                    "n_reaches_with_alert": sum(1 for value in alert_rows if value),
                    "n_alerts": sum(alert_rows),
                },
                "hansen": {
                    "n": len(hansen_rows),
                    "loss_2023_24_mean": (
                        sum(row["loss_2023_24"] for row in hansen_rows)
                        / len(hansen_rows)
                        if hansen_rows
                        else None
                    ),
                    "treecover2000_mean": (
                        sum(row["treecover2000_mean"] for row in hansen_rows)
                        / len(hansen_rows)
                        if hansen_rows
                        else None
                    ),
                },
                "car": {
                    "status": car_block.get("status"),
                    "n_properties": car_block.get("n_properties"),
                    "k_min": car_block.get("k_min"),
                    "coverage_frac": car_block.get("coverage_frac"),
                    "car_area_ha": car_block.get("car_area_ha"),
                },
                "osm": {
                    "n_reaches_with_landuse": sum(
                        1 for row in osm_rows if row.get("n_landuse")
                    ),
                    "n_landuse": osm_block.get(
                        "n_landuse",
                        sum(row.get("n_landuse", 0) for row in osm_rows),
                    ),
                    "landuse_types": osm_block.get(
                        "landuse_types",
                        dict(
                            Counter(
                                type_name
                                for row in osm_rows
                                for type_name in row.get("landuse_types", [])
                            ).most_common(8)
                        ),
                    ),
                },
            }
        )
    return out


def _block_sensitivity(
    rows_by_ref: Mapping[str, list[dict[str, Any]]],
    references: Mapping[str, Mapping[str, Any]],
    *,
    block_sizes: Sequence[float],
    draws: int,
    seed: int,
    ci_level: float,
    reference_lat: float | None,
    positive_bands: Sequence[str],
    top_k: int,
) -> dict[str, Any]:
    out: dict[str, list[dict[str, Any]]] = {}
    for name, rows in rows_by_ref.items():
        if not rows:
            continue
        reference = references[name]
        kind = str(reference["type"])
        direction = int(reference.get("direction", 1))
        metric = _metric_for(
            name,
            kind,
            positive_bands=positive_bands,
            direction=direction,
            top_k=top_k,
        )
        values: list[dict[str, Any]] = []
        for size in block_sizes:
            result = block_bootstrap(
                rows,
                metric,
                block_size_m=float(size),
                draws=draws,
                seed=seed,
                ci_level=ci_level,
                reference_lat=reference_lat,
            )
            values.append(
                {
                    "block_size_m": float(size),
                    "estimate": result["estimate"],
                    "ci": result["ci"],
                    "n_blocks": result["n_blocks"],
                    "n_units": result["n_units"],
                }
            )
        out[name] = values
    return out


def _alert_scale_sensitivity(
    reaches: Sequence[Mapping[str, Any]],
    alerts_by_radius: Mapping[int, Mapping[str, int]],
    *,
    positive_bands: Sequence[str],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for radius in sorted(alerts_by_radius):
        labels = {
            str(reach["id"]): alert_binary(
                alerts_by_radius[radius].get(str(reach["id"]), 0)
            )
            for reach in reaches
        }
        stats = alert_precision(reaches, labels, positive_bands=positive_bands)
        out.append(
            {
                "radius_m": int(radius),
                "n_positive": stats["n_positive"],
                "n_predicted": stats["n_predicted"],
                "tp": stats["tp"],
                "fp": stats["fp"],
                "precision": stats["precision"],
            }
        )
    return out


def build_artifact(
    reaches: Sequence[Mapping[str, Any]],
    *,
    mapbiomas_counts: Mapping[str, Mapping[str, int]],
    mapbiomas_transition: Mapping[str, float],
    alerts_by_radius: Mapping[int, Mapping[str, int]],
    hansen: Mapping[str, Mapping[str, float]],
    car_blocks: Sequence[Mapping[str, Any]],
    osm_context: Mapping[str, Mapping[str, Any]] | None,
    sources: Sequence[Mapping[str, Any]],
    osm_blocks: Mapping[str, Mapping[str, Any]] | None = None,
    v4_meta: Mapping[str, Any],
    analysis_date: str,
    limitations: Sequence[str],
    design: Mapping[str, Any] | None = None,
    draws: int = DEFAULT_DRAWS,
    seed: int = DEFAULT_SEED,
    block_size_m: float = DEFAULT_BLOCK_SIZE_M,
    ci_level: float = DEFAULT_CI_LEVEL,
    top_k: int = DEFAULT_TOP_K,
    positive_bands: Sequence[str] = POSITIVE_BANDS,
    reference_lat: float | None = None,
    block_sizes: Sequence[float] = BLOCK_SIZES_M,
) -> dict[str, Any]:
    """Monta o artefato de convergência completo (JSON puro)."""
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for reach in reaches:
        reach_id = str(reach.get("id") or "")
        if not reach_id:
            raise ValueError("trecho sem id")
        if reach_id in seen:
            raise ValueError(f"id duplicado: {reach_id!r}")
        seen.add(reach_id)
        if "band" not in reach or "score" not in reach:
            raise ValueError(f"trecho {reach_id!r} sem band/score")
        cleaned.append(dict(reach, id=reach_id))
    if not cleaned:
        raise ValueError("lista de trechos vazia")

    blocks = spatial_blocks(
        cleaned, float(block_size_m), reference_lat=reference_lat
    )
    block_of = {
        str(reach_id): block["block_id"]
        for block in blocks
        for reach_id in block["reach_ids"]
    }
    car = block_car_reference(blocks, {
        str(item["block_id"]): item for item in car_blocks
    })
    prepared = build_references(
        cleaned,
        mapbiomas_counts=mapbiomas_counts,
        mapbiomas_transition=mapbiomas_transition,
        alerts_by_radius=alerts_by_radius,
        hansen=hansen,
        car=car,
        block_of=block_of,
        osm_context=osm_context,
    )

    reports: dict[str, Any] = {}
    for name, reference in prepared["references"].items():
        ids = prepared["subsets"][name]
        subset = [reach for reach in cleaned if str(reach["id"]) in set(ids)]
        report = evaluate_convergence(
            subset,
            {name: reference},
            block_size_m=float(block_size_m),
            draws=draws,
            seed=seed,
            top_k=top_k,
            positive_bands=positive_bands,
            ci_level=ci_level,
            reference_lat=reference_lat,
        )["references"][name]
        report = dict(report)
        report["source"] = _source_for(name)
        report["description"] = prepared["descriptions"][name]
        report["n_excluded"] = len(cleaned) - len(subset)
        report["excluded_ids"] = sorted(set(seen) - set(ids))
        reports[name] = report

    per_block = _per_block_source_summary(
        blocks,
        mapbiomas_fractions=prepared["fractions"],
        mapbiomas_transition=mapbiomas_transition,
        alerts_by_radius=alerts_by_radius,
        hansen=hansen,
        car=car,
        osm_context=osm_context,
        osm_blocks=osm_blocks,
    )
    # Métricas por bloco das referências binárias (matriz/IoU/precisão).
    for name, report in reports.items():
        if report["type"] != "binary":
            continue
        by_id = {
            row["block_id"]: row for row in report.get("by_block", [])
        }
        for row in per_block:
            metric = by_id.get(row["block_id"])
            if metric is not None:
                row.setdefault("metrics", {})[name] = {
                    "confusion_matrix": metric["confusion_matrix"],
                    "iou": metric["iou"],
                    "precision": metric["precision"],
                }

    band_summary: dict[str, Any] = {}
    for band in ("Urgente", "Alta", "Média", "Baixa"):
        subset = [reach for reach in cleaned if reach["band"] == band]
        ids = [str(reach["id"]) for reach in subset]
        if not subset:
            continue
        band_summary[band] = {
            "n": len(subset),
            "mapbiomas_forest_land_mean": (
                sum(prepared["fractions"][rid]["floresta"] for rid in ids)
                / len(ids)
            ),
            "mapbiomas_agro_land_mean": (
                sum(
                    prepared["fractions"][rid]["agro"]
                    + prepared["fractions"][rid]["silvicultura"]
                    for rid in ids
                )
                / len(ids)
            ),
            "mapbiomas_transition_mean": (
                sum(mapbiomas_transition[rid] for rid in ids) / len(ids)
            ),
            "hansen_loss_2023_24_mean": (
                sum(hansen[rid]["loss_2023_24"] for rid in ids) / len(ids)
            ),
            "alerts_per_reach_mean": (
                sum(alerts_by_radius[200].get(rid, 0) for rid in ids)
                / len(ids)
            ),
        }

    alert_by_band: dict[str, Any] = {}
    labels_alert = prepared["references"]["alertas_mapbiomas"]["labels"]
    for band in ("Urgente", "Alta"):
        subset = [
            reach for reach in cleaned
            if reach["band"] == band
        ]
        alert_by_band[band] = alert_precision(
            subset,
            {str(reach["id"]): labels_alert[str(reach["id"])]
             for reach in subset},
            positive_bands=(band,),
        )
    alert_by_band["Urgente+Alta"] = alert_precision(
        cleaned, labels_alert, positive_bands=positive_bands
    )

    sensitivity = _block_sensitivity(
        prepared["rows"],
        prepared["references"],
        block_sizes=block_sizes,
        draws=draws,
        seed=seed,
        ci_level=ci_level,
        reference_lat=reference_lat,
        positive_bands=positive_bands,
        top_k=top_k,
    )
    alert_scale = _alert_scale_sensitivity(
        cleaned, alerts_by_radius, positive_bands=positive_bands
    )

    artifact = {
        "schema": SCHEMA,
        "ticket": 17,
        "spec": 15,
        "analysis_date": analysis_date,
        "score_unchanged": True,
        "v4": {
            **dict(v4_meta),
            "n_reaches": int(dict(v4_meta).get("n_reaches", len(cleaned))),
        },
        "design": {
            "unit": "reach",
            "buffer_m": 200.0,
            "block_size_m": float(block_size_m),
            "reference_lat": reference_lat,
            "seed": int(seed),
            "draws": int(draws),
            "ci_level": float(ci_level),
            "top_k": int(top_k),
            "positive_bands": list(positive_bands),
            "n_reaches": len(cleaned),
            "n_blocks": len(blocks),
            "block_sizes": [{"block_id": b["block_id"],
                             "n_reaches": b["n_reaches"]}
                            for b in blocks],
            **(dict(design) if design else {}),
        },
        "sources": [dict(source) for source in sources],
        "references": reports,
        "band_summary": band_summary,
        "alert_precision_by_band": alert_by_band,
        "alert_scale_sensitivity": alert_scale,
        "car": {
            "k_min": car["k_min"],
            "status_counts": car["status_counts"],
            "suppressed_blocks": car["suppressed_blocks"],
            "by_block": car["by_block"],
        },
        "per_block": per_block,
        "block_sensitivity": sensitivity,
        "limitations": list(limitations),
        "not_accuracy": (
            "Validade convergente nao e acuracia: as referencias sao mapas "
            "independentes, nao verdade de campo. A frase permitida e "
            "'concorda com X em Y'; acuracia so depois do protocolo de campo."
        ),
        "reproduction": {
            "job": "backend/jobs/convergence_v4.py",
            "harness": "backend/app/services/convergence.py",
            "command": (
                "python backend/jobs/convergence_v4.py "
                "--reaches backend/data/basins/taquari/v4/reaches.geojson "
                "--out v2_validation/convergencia_v4.json --offline"
            ),
        },
    }
    validate_artifact(artifact)
    return artifact


def _source_for(name: str) -> str:
    if name.startswith("mapbiomas"):
        return "mapbiomas"
    if name.startswith("alertas"):
        return "mapbiomas_alerta"
    if name.startswith("hansen"):
        return "hansen_gfw"
    if name.startswith("car"):
        return "car_sicar"
    return "unknown"


def validate_artifact(
    artifact: Mapping[str, Any], *, v4_dir: Path | str | None = None
) -> None:
    """Contrato mínimo, contagens, fontes, limitações e privacidade.

    Quando ``v4_dir`` é fornecida (build real), os SHA-256 declarados em
    ``v4.files_sha256`` precisam conferir com os artefatos congelados da v4.
    """
    if artifact.get("schema") != SCHEMA:
        raise ValueError(f"schema inesperado: {artifact.get('schema')!r}")
    if artifact.get("score_unchanged") is not True:
        raise ValueError("artefato deve declarar score_unchanged=true")
    for key in ("v4", "design", "sources", "references", "per_block",
                "limitations", "not_accuracy", "reproduction"):
        if key not in artifact:
            raise ValueError(f"artefato sem {key!r}")
    v4 = artifact.get("v4") or {}
    design = artifact.get("design") or {}
    try:
        n_v4 = int(v4.get("n_reaches"))
        n_design = int(design.get("n_reaches"))
    except (TypeError, ValueError):
        raise ValueError("artefato sem n_reaches em v4/design")
    if n_v4 <= 0 or n_v4 != n_design:
        raise ValueError(
            f"n_reaches inconsistente: v4={n_v4}, design={n_design}")
    if not isinstance(artifact["sources"], (list, tuple)) or not artifact[
            "sources"]:
        raise ValueError("artefato sem fontes")
    allowed_status = {
        "used", "used_aggregated", "context_only", "refused", "unavailable",
    }
    for source in artifact["sources"]:
        for key in ("name", "status", "n", "limitations"):
            if key not in source:
                raise ValueError(f"fonte {source.get('name')!r} sem {key!r}")
        if source["status"] not in allowed_status:
            raise ValueError(
                f"fonte {source.get('name')!r} com status inválido: "
                f"{source['status']!r}")
        try:
            if int(source["n"]) < 0:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError(
                f"fonte {source.get('name')!r} com n inválido: "
                f"{source['n']!r}")
        if not source["limitations"]:
            raise ValueError(
                f"fonte {source.get('name')!r} sem limitações")
    if not artifact["limitations"]:
        raise ValueError("artefato sem limitações")
    if not str(artifact.get("not_accuracy") or "").strip():
        raise ValueError("artefato sem a nota de não-acurácia")
    hashes = v4.get("files_sha256")
    if v4_dir is not None and not hashes:
        raise ValueError("v4 sem files_sha256 para conferir")
    if hashes is not None:
        if not isinstance(hashes, Mapping) or not hashes:
            raise ValueError("v4.files_sha256 inválido")
        if v4_dir is not None:
            base = Path(v4_dir)
            for name, expected in hashes.items():
                path = base / str(name)
                if not path.is_file():
                    raise ValueError(f"v4 hash: arquivo ausente {name}")
                actual = hashlib.sha256(path.read_bytes()).hexdigest()
                if actual != str(expected):
                    raise ValueError(
                        f"v4 hash divergente em {name}: {actual} != {expected}")
    for name, report in artifact["references"].items():
        if "n" not in report:
            raise ValueError(f"referencia {name!r} sem n")
        if report["type"] == "binary" and "confusion_matrix" not in report:
            raise ValueError(f"referencia {name!r} sem matriz de confusao")
        if report["type"] == "continuous" and "rank" not in report:
            raise ValueError(f"referencia {name!r} sem rank")
    for block in artifact["per_block"]:
        if "block_id" not in block or "n_reaches" not in block:
            raise ValueError("bloco sem id/n_reaches")
    _reject_forbidden_keys(artifact)


def _reject_forbidden_keys(value: Any, *, path: str = "") -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            lowered = str(key).lower()
            if lowered in FORBIDDEN_KEYS:
                raise ValueError(
                    f"chave proibida no artefato: {path}.{key}"
                )
            _reject_forbidden_keys(child, path=f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _reject_forbidden_keys(child, path=f"{path}[{index}]")
