"""Custo/acesso e portfólio da v5 (ticket #24, Fase 4).

Camada pura entre os trechos publicados da v5-conectividade, o ``field.json``
do modo campo (OSM + DEM) e o portfólio top-20:

- acesso por trecho: distância à via OSM mais próxima (track, unclassified,
  service e residential) e declive do trecho e do caminho de acesso (DEM);
- custo relativo transparente: ``restore_ha * access_factor * slope_factor``,
  em unidades de esforço (não é R$, não é tabela real);
- substituição do componente ``cost`` da v4 (heurística ``1 - área/25``) pelo
  custo transparente, mantendo os demais componentes e os pesos;
- portfólio top-20 sob orçamento: maximiza área restaurada ponderada por
  conectividade e adjacência de rio; o orçamento é o custo do top-20
  individual, para comparação justa;
- comparação com o top-20 individual, ablação pareada e cobertura.

Sem rede e sem I/O: o job ``backend/jobs/build_v5_portfolio.py`` lê o
``field.json`` (OSM/DEM), calcula e publica. Imports geo pesados ficam fora
deste módulo para o processo web continuar importável.

Convenções publicadas
---------------------
- **Acesso**: ``distance_m`` é a menor distância entre a linha do trecho e a
  linha da via; ``slope`` do acesso é o declive do caminho reto até a via e
  ``reach_slope`` é o declive do trecho. OSM é ODbL 1.0; DEM é ~30 m.
- **Custo**: 1 unidade = esforço relativo de restaurar 1 ha em acesso
  imediato e declive plano. Não há tabela de custo real no repositório; a
  moeda não é publicada e o proxy é declarado. A referência do componente é o
  p90 de ``cost_units`` da própria versão (heurística, como as bandas).
- **Portfólio**: benefício = área restaurável + área ponderada por
  conectividade e proximidade de fragmento; bônus de 10% para trechos
  adjacentes no mesmo rio. A otimização é gulosa + busca local determinística,
  não um ótimo global; o resultado é comparado ao top-20 por escore.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

VERSION = "v5-portfolio"
METHODS_VERSION = "v5-portfolio-2026-11"
SOURCE_VERSION = "v5-conectividade"
METHOD = "osm_dem_access_cost_portfolio"
COST_METHOD = "relative_effort_units"
PORTFOLIO_METHOD = "greedy_connectivity_area_per_budget"

ACCESS_HIGHWAYS: Tuple[str, ...] = (
    "track",
    "unclassified",
    "service",
    "residential",
)
PRIMARY_ACCESS_HIGHWAYS: Tuple[str, ...] = (
    "track",
    "unclassified",
    "service",
)
ACCESS_LABELS: Dict[str, str] = {
    "track": "trilha/estrada vicinal",
    "unclassified": "estrada não classificada",
    "service": "via de serviço",
    "residential": "rua residencial",
}
ACCESS_SEARCH_M = 20000.0
ACCESS_DISTANCE_REF_M = 5000.0
ACCESS_FACTOR_MAX = 0.75
SLOPE_REF_PCT = 30.0
SLOPE_FACTOR_MAX = 0.50
COST_REFERENCE_PERCENTILE = 90.0
MAX_ITEMS = 20
ADJACENCY_BONUS = 0.10
CONNECTIVITY_BENEFIT_WEIGHT = 1.0
NEAR_FRAGMENT_M = 500.0
MAX_FRAGMENT_DISTANCE_M = 5000.0
EPS = 1e-9

OSM_ATTRIBUTION = "© OpenStreetMap contributors (ODbL 1.0)"
DEM_ATTRIBUTION = (
    "Mapzen Terrain Tiles / SRTM (~30 m) — CC-BY 4.0"
)
FORMULA = (
    "cost_units = restore_ha * (1 + 0.75*min(d,5000)/5000) * "
    "(1 + 0.50*min(slope,30)/30); cost = 1 - min(1, cost_units/reference)"
)
BENEFIT_FORMULA = (
    "benefit_ha = restore_ha + connectivity_component * proximity * restore_ha; "
    "proximity = 1 até 500 m e decai até 0 em 5 km; value = sum(benefit_ha) + "
    "0.10 * sum(benefit_ha de trechos adjacentes no mesmo rio)"
)


def _clamp01(value: Any) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(out):
        return 0.0
    return max(0.0, min(1.0, out))


def _num(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _opt_num(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _percentile(values: Sequence[Any], q: float) -> Optional[float]:
    vals = [
        float(v) for v in values
        if v is not None and math.isfinite(float(v))
    ]
    if not vals:
        return None
    vals.sort()
    if len(vals) == 1:
        return round(vals[0], 6)
    pos = (len(vals) - 1) * (float(q) / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return round(vals[lo], 6)
    frac = pos - lo
    return round(vals[lo] * (1 - frac) + vals[hi] * frac, 6)


def _summary_stats(values: Sequence[Any]) -> Dict[str, Optional[float]]:
    vals = [
        float(v) for v in values
        if v is not None and math.isfinite(float(v))
    ]
    if not vals:
        return {"n": 0, "mean": None, "median": None, "min": None,
                "max": None, "p10": None, "p90": None}
    return {
        "n": len(vals),
        "mean": round(sum(vals) / len(vals), 6),
        "median": _percentile(vals, 50),
        "min": round(min(vals), 6),
        "max": round(max(vals), 6),
        "p10": _percentile(vals, 10),
        "p90": _percentile(vals, 90),
    }


def _properties(reach: Mapping[str, Any]) -> Mapping[str, Any]:
    """Aceita um dict de build ou uma Feature GeoJSON."""
    props = reach.get("properties")
    return props if isinstance(props, Mapping) else reach


def _access_from_field(
    field_reach: Optional[Mapping[str, Any]],
    *,
    max_search_m: float = ACCESS_SEARCH_M,
) -> Dict[str, Any]:
    """Normaliza o acesso/slope do ``field.json`` para o contrato v5."""
    field_reach = field_reach or {}
    access = field_reach.get("access") or {}
    reach_slope = field_reach.get("slope") or {}
    access_slope = access.get("slope") or {}
    distance = _opt_num(access.get("distance_m"))
    st = "ok" if distance is not None else "beyond_search_radius"
    highway = access.get("highway")
    return {
        "method": "osm_nearest_access_dem_slope",
        "status": st,
        "distance_m": distance,
        "max_search_m": float(max_search_m),
        "highway": highway,
        "highway_label": (
            access.get("highway_label")
            or ACCESS_LABELS.get(str(highway), highway)
            if highway else None
        ),
        "name": access.get("name"),
        "osm_id": access.get("osm_id"),
        "min_distance_m": _opt_num(access.get("min_distance_m")),
        "centroid_distance_m": _opt_num(access.get("centroid_distance_m")),
        "point": access.get("point"),
        "snap": access.get("snap"),
        "walk_geometry": access.get("walk_geometry"),
        "slope": {
            "status": access_slope.get("status"),
            "median_pct": _opt_num(access_slope.get("median_pct")),
            "class": access_slope.get("class"),
            "length_m": _opt_num(access_slope.get("length_m")),
            "source": "dem_30m",
        },
        "reach_slope": {
            "status": reach_slope.get("status"),
            "median_pct": _opt_num(reach_slope.get("median_pct")),
            "class": reach_slope.get("class"),
            "source": "dem_30m",
        },
        "source": {
            "osm": OSM_ATTRIBUTION,
            "dem": DEM_ATTRIBUTION,
        },
    }


def _slope_pct(access: Mapping[str, Any]) -> Optional[float]:
    values = []
    for block in (access.get("reach_slope"), access.get("slope")):
        value = _opt_num((block or {}).get("median_pct"))
        if value is not None and value >= 0:
            values.append(value)
    return max(values) if values else None


def cost_factors(
    access: Mapping[str, Any],
    *,
    severity: Any,
    area_ha: Any,
) -> Dict[str, Any]:
    """Custo relativo em unidades de esforço, sem moeda e sem tabela real."""
    restore_ha = round(
        _clamp01(severity) * max(_num(area_ha), 0.0), 6)
    distance = _opt_num(access.get("distance_m"))
    access_missing = distance is None
    distance_eff = (
        ACCESS_DISTANCE_REF_M if access_missing
        else max(0.0, min(distance, ACCESS_DISTANCE_REF_M))
    )
    access_factor = round(
        1.0 + ACCESS_FACTOR_MAX * distance_eff / ACCESS_DISTANCE_REF_M, 4)
    slope = _slope_pct(access)
    slope_missing = slope is None
    slope_eff = 0.0 if slope_missing else max(
        0.0, min(slope, SLOPE_REF_PCT))
    slope_factor = round(
        1.0 + SLOPE_FACTOR_MAX * slope_eff / SLOPE_REF_PCT, 4)
    cost_units = round(restore_ha * access_factor * slope_factor, 6)
    return {
        "restore_ha": restore_ha,
        "access": {
            "distance_m": distance,
            "distance_used_m": round(distance_eff, 3),
            "factor": access_factor,
            "missing": access_missing,
            "max_factor": round(1.0 + ACCESS_FACTOR_MAX, 4),
        },
        "slope": {
            "pct": None if slope_missing else round(slope, 3),
            "factor": slope_factor,
            "missing": slope_missing,
            "max_factor": round(1.0 + SLOPE_FACTOR_MAX, 4),
        },
        "cost_units": cost_units,
    }


def cost_from_published(
    access: Mapping[str, Any],
    *,
    severity: Any,
    area_ha: Any,
    reference_units: float,
) -> Dict[str, Any]:
    """Reconstrói o custo a partir do acesso publicado (usado pelo gate)."""
    ref = _num(reference_units)
    if not ref > 0:
        raise ValueError(f"reference_units deve ser > 0: {reference_units!r}")
    factors = cost_factors(access, severity=severity, area_ha=area_ha)
    component = round(
        _clamp01(1.0 - factors["cost_units"] / ref), 4)
    return {
        **factors,
        "reference_units": round(ref, 6),
        "component": component,
        "formula": FORMULA,
    }


def _proximity(distance: Optional[float]) -> float:
    if distance is None:
        return 0.0
    d = max(0.0, float(distance))
    if d <= NEAR_FRAGMENT_M:
        return 1.0
    span = MAX_FRAGMENT_DISTANCE_M - NEAR_FRAGMENT_M
    return round(_clamp01(1.0 - (d - NEAR_FRAGMENT_M) / span), 4)


def _adjacency_ids(rows: Sequence[Mapping[str, Any]]) -> Dict[str, set]:
    """Adjacência de rio: mesma linha e ordem vizinha (diferença 1)."""
    by_river: Dict[str, List[Mapping[str, Any]]] = {}
    for row in rows:
        by_river.setdefault(str(row.get("river") or "?"), []).append(row)
    out: Dict[str, set] = {str(r["id"]): set() for r in rows}
    for group in by_river.values():
        for a in group:
            oa = a.get("order")
            if oa is None:
                continue
            for b in group:
                if a is b or b.get("order") is None:
                    continue
                if abs(int(oa) - int(b.get("order"))) == 1:
                    out[str(a["id"])].add(str(b["id"]))
    return out


def build_access_cost_rows(
    reaches: Sequence[Mapping[str, Any]],
    field_doc: Optional[Mapping[str, Any]],
    *,
    reference_units: Optional[float] = None,
    reference_percentile: float = COST_REFERENCE_PERCENTILE,
    access_search_m: float = ACCESS_SEARCH_M,
) -> List[Dict[str, Any]]:
    """Calcula acesso, custo e benefício por trecho (duas passadas)."""
    field_reaches = (field_doc or {}).get("reaches") or {}
    rows: List[Dict[str, Any]] = []
    for reach in reaches:
        p = _properties(reach)
        rid = p.get("id")
        if not rid:
            raise ValueError("trecho sem id no build do portfólio")
        access = _access_from_field(
            field_reaches.get(str(rid)), max_search_m=access_search_m)
        components = p.get("components") or {}
        cv = p.get("connectivity_v5") or {}
        factors = cost_factors(
            access,
            severity=components.get("severity"),
            area_ha=p.get("area_ha"),
        )
        distance = _opt_num(
            cv.get("distance_to_fragment_m")
            if isinstance(cv, Mapping) else None
        )
        nearest = cv.get("nearest_fragment") if isinstance(cv, Mapping) else None
        nearest_area = _opt_num(
            (nearest or {}).get("area_ha") if isinstance(nearest, Mapping)
            else None
        )
        connectivity = _clamp01(components.get("connectivity"))
        proximity = _proximity(distance)
        connectivity_benefit = round(
            factors["restore_ha"] * connectivity * proximity, 6)
        benefit = round(
            factors["restore_ha"]
            + CONNECTIVITY_BENEFIT_WEIGHT * connectivity_benefit, 6)
        rows.append({
            "id": str(rid),
            "river": p.get("river"),
            "order": p.get("order"),
            "score": round(_num(p.get("score")), 4),
            "band": p.get("band"),
            "confidence": p.get("confidence"),
            "area_ha": round(_num(p.get("area_ha")), 4),
            "severity": round(_clamp01(components.get("severity")), 4),
            "connectivity_component": round(connectivity, 4),
            "distance_to_fragment_m": distance,
            "nearest_fragment_area_ha": nearest_area,
            "restore_ha": factors["restore_ha"],
            "access": access,
            "cost": {
                **factors,
                "method": COST_METHOD,
                "formula": FORMULA,
                "currency": None,
                "real_table": False,
                "reference_units": None,
                "component": None,
            },
            "proximity": proximity,
            "connectivity_benefit_ha": connectivity_benefit,
            "benefit_ha": benefit,
        })
    if not rows:
        raise ValueError("build do portfólio sem trechos")
    if reference_units is None:
        values = [r["cost"]["cost_units"] for r in rows
                  if float(r["restore_ha"]) > 0]
        ref = _percentile(values, reference_percentile)
        if ref is None or ref <= 0:
            ref = 1.0
    else:
        ref = float(reference_units)
    if not ref > 0:
        raise ValueError(f"referência de custo inválida: {reference_units!r}")
    ref = round(ref, 6)
    for row in rows:
        row["cost"]["reference_units"] = ref
        row["cost"]["component"] = round(
            _clamp01(1.0 - row["cost"]["cost_units"] / ref), 4)
    return rows


def portfolio_value(
    ids: Iterable[str],
    rows_by_id: Mapping[str, Mapping[str, Any]],
    adjacency: Mapping[str, set],
    *,
    adjacency_bonus: float = ADJACENCY_BONUS,
) -> float:
    selected = {str(i) for i in ids}
    if not selected:
        return 0.0
    benefit = sum(
        _num(rows_by_id[i].get("benefit_ha")) for i in selected)
    adjacent = sum(
        _num(rows_by_id[i].get("benefit_ha"))
        for i in selected if adjacency.get(i, set()) & selected
    )
    return round(benefit + float(adjacency_bonus) * adjacent, 6)


def _selection_metrics(
    ids: Sequence[str],
    rows_by_id: Mapping[str, Mapping[str, Any]],
    adjacency: Mapping[str, set],
    *,
    adjacency_bonus: float = ADJACENCY_BONUS,
) -> Dict[str, Any]:
    selected = [str(i) for i in ids]
    rows = [rows_by_id[i] for i in selected]
    benefit = sum(_num(r.get("benefit_ha")) for r in rows)
    conn_benefit = sum(
        _num(r.get("connectivity_benefit_ha")) for r in rows)
    adjacent_rows = [
        r for r in rows if adjacency.get(str(r["id"]), set())
        & set(selected)
    ]
    adjacent_pairs = 0
    selected_set = set(selected)
    for rid in selected:
        for other in adjacency.get(rid, set()):
            if other in selected_set and rid < other:
                adjacent_pairs += 1
    bonus = round(float(adjacency_bonus) * sum(
        _num(r.get("benefit_ha")) for r in adjacent_rows), 6)
    cost = round(sum(_num(r["cost"].get("cost_units")) for r in rows), 6)
    value = round(benefit + bonus, 6)
    distances = [
        _opt_num(r.get("distance_to_fragment_m")) for r in rows]
    with_fragment = [d for d in distances if d is not None]
    bands = Counter(str(r.get("band")) for r in rows)
    return {
        "ids": selected,
        "n": len(selected),
        "cost_units": cost,
        "restore_ha": round(sum(_num(r.get("restore_ha")) for r in rows), 6),
        "benefit_ha": round(benefit, 6),
        "adjacency_bonus_ha": bonus,
        "value": value,
        "benefit_per_cost": (
            round(value / cost, 6) if cost > 0 else None),
        "connectivity_benefit_ha": round(conn_benefit, 6),
        "n_with_fragment": len(with_fragment),
        "n_with_fragment_500m": sum(
            1 for d in with_fragment if d <= NEAR_FRAGMENT_M),
        "nearest_fragment_area_ha_sum": round(sum(
            _num(r.get("nearest_fragment_area_ha")) for r in rows), 4),
        "mean_connectivity_component": round(
            sum(_num(r.get("connectivity_component")) for r in rows)
            / max(len(rows), 1), 4),
        "n_adjacent_pairs": adjacent_pairs,
        "n_adjacent_reaches": len(adjacent_rows),
        "bands": {
            key: int(bands.get(key, 0))
            for key in ("Urgente", "Alta", "Média", "Baixa")
        },
    }


def _top_by_score(rows: Sequence[Mapping[str, Any]], k: int) -> List[str]:
    ordered = sorted(
        rows, key=lambda r: (-_num(r.get("score")), str(r.get("id"))))
    return [str(r["id"]) for r in ordered[: max(0, min(int(k), len(rows)))]]


def _local_search(
    ids: Sequence[str],
    *,
    rows: Sequence[Mapping[str, Any]],
    rows_by_id: Mapping[str, Mapping[str, Any]],
    adjacency: Mapping[str, set],
    budget_units: float,
    max_items: int,
    adjacency_bonus: float,
) -> List[str]:
    selected = list(dict.fromkeys(str(i) for i in ids))
    best = portfolio_value(
        selected, rows_by_id, adjacency, adjacency_bonus=adjacency_bonus)
    all_ids = [str(r["id"]) for r in rows]
    for _ in range(200):
        best_candidate = None
        best_value = best
        selected_set = set(selected)
        spent = sum(_num(rows_by_id[i]["cost"].get("cost_units"))
                    for i in selected)
        # Adiciona um trecho, se couber no orçamento e no limite.
        if len(selected) < max_items:
            for rid in all_ids:
                if rid in selected_set:
                    continue
                c = _num(rows_by_id[rid]["cost"].get("cost_units"))
                if spent + c > budget_units + EPS:
                    continue
                cand = selected + [rid]
                value = portfolio_value(
                    cand, rows_by_id, adjacency,
                    adjacency_bonus=adjacency_bonus)
                if value > best_value + EPS:
                    best_candidate = cand
                    best_value = value
        # Troca um selecionado por um não selecionado.
        for removed in selected:
            rest = [i for i in selected if i != removed]
            rest_cost = sum(_num(rows_by_id[i]["cost"].get("cost_units"))
                            for i in rest)
            for rid in all_ids:
                if rid in selected_set:
                    continue
                c = _num(rows_by_id[rid]["cost"].get("cost_units"))
                if rest_cost + c > budget_units + EPS:
                    continue
                cand = rest + [rid]
                value = portfolio_value(
                    cand, rows_by_id, adjacency,
                    adjacency_bonus=adjacency_bonus)
                if value > best_value + EPS:
                    best_candidate = cand
                    best_value = value
        if best_candidate is None:
            break
        selected = best_candidate
        best = best_value
    return selected


def _gain(portfolio: Mapping[str, Any],
          individual: Mapping[str, Any]) -> Dict[str, Any]:
    def diff(key: str) -> Optional[float]:
        a = _opt_num(portfolio.get(key))
        b = _opt_num(individual.get(key))
        if a is None or b is None:
            return None
        return round(a - b, 6)

    def frac(key: str) -> Optional[float]:
        a = _opt_num(portfolio.get(key))
        b = _opt_num(individual.get(key))
        if a is None or b is None or abs(b) <= EPS:
            return None
        return round((a - b) / abs(b), 6)

    p_ids = set(portfolio.get("ids") or [])
    i_ids = set(individual.get("ids") or [])
    return {
        "value_abs": diff("value"),
        "value_frac": frac("value"),
        "benefit_abs": diff("benefit_ha"),
        "benefit_frac": frac("benefit_ha"),
        "restore_ha_abs": diff("restore_ha"),
        "restore_ha_frac": frac("restore_ha"),
        "cost_abs": diff("cost_units"),
        "cost_frac": frac("cost_units"),
        "connectivity_benefit_abs": diff("connectivity_benefit_ha"),
        "connectivity_benefit_frac": frac("connectivity_benefit_ha"),
        "benefit_per_cost_abs": diff("benefit_per_cost"),
        "benefit_per_cost_frac": frac("benefit_per_cost"),
        "n_adjacent_pairs_abs": (
            int(portfolio.get("n_adjacent_pairs") or 0)
            - int(individual.get("n_adjacent_pairs") or 0)
        ),
        "n_with_fragment_500m_abs": (
            int(portfolio.get("n_with_fragment_500m") or 0)
            - int(individual.get("n_with_fragment_500m") or 0)
        ),
        "top20_overlap": len(p_ids & i_ids),
        "n_common": len(p_ids & i_ids),
    }


def optimize_portfolio(
    rows: Sequence[Mapping[str, Any]],
    *,
    budget_units: Optional[float] = None,
    max_items: int = MAX_ITEMS,
    adjacency_bonus: float = ADJACENCY_BONUS,
) -> Dict[str, Any]:
    """Portfólio top-N sob orçamento, comparado ao top-N por escore."""
    if not rows:
        raise ValueError("portfólio sem trechos")
    max_items = max(1, int(max_items))
    rows_by_id = {str(r["id"]): r for r in rows}
    if len(rows_by_id) != len(rows):
        raise ValueError("ids duplicados no portfólio")
    adjacency = _adjacency_ids(rows)
    individual_ids = _top_by_score(rows, max_items)
    individual = _selection_metrics(
        individual_ids, rows_by_id, adjacency,
        adjacency_bonus=adjacency_bonus)
    budget = (
        float(individual["cost_units"])
        if budget_units is None else float(budget_units)
    )
    if budget < -EPS:
        raise ValueError(f"orçamento negativo: {budget!r}")

    # Guloso: maior valor marginal por unidade de custo; empate pelo id.
    greedy: List[str] = []
    spent = 0.0
    while len(greedy) < max_items:
        chosen = None
        chosen_key = None
        for row in sorted(rows, key=lambda r: str(r["id"])):
            rid = str(row["id"])
            if rid in greedy:
                continue
            c = _num(row["cost"].get("cost_units"))
            if spent + c > budget + EPS:
                continue
            cand = greedy + [rid]
            marginal = portfolio_value(
                cand, rows_by_id, adjacency,
                adjacency_bonus=adjacency_bonus) - portfolio_value(
                    greedy, rows_by_id, adjacency,
                    adjacency_bonus=adjacency_bonus)
            if marginal <= EPS:
                continue
            ratio = marginal / max(c, EPS)
            key = (ratio, marginal, -c)
            if chosen_key is None or key > chosen_key:
                chosen = rid
                chosen_key = key
        if chosen is None:
            break
        greedy.append(chosen)
        spent += _num(rows_by_id[chosen]["cost"].get("cost_units"))

    candidates = [greedy, individual_ids]
    best_ids = max(
        candidates,
        key=lambda ids: (
            portfolio_value(
                ids, rows_by_id, adjacency,
                adjacency_bonus=adjacency_bonus),
            -sum(_num(rows_by_id[i]["cost"].get("cost_units"))
                 for i in ids),
            ids,
        ),
    )
    best_ids = _local_search(
        best_ids,
        rows=rows,
        rows_by_id=rows_by_id,
        adjacency=adjacency,
        budget_units=budget,
        max_items=max_items,
        adjacency_bonus=adjacency_bonus,
    )
    portfolio = _selection_metrics(
        best_ids, rows_by_id, adjacency, adjacency_bonus=adjacency_bonus)
    if portfolio["cost_units"] > budget + 1e-6:
        raise ValueError(
            f"portfólio estourou o orçamento: {portfolio['cost_units']} "
            f"> {budget}")
    gain = _gain(portfolio, individual)
    selected = []
    for i, rid in enumerate(sorted(
            portfolio["ids"],
            key=lambda x: (
                -_num(rows_by_id[x].get("benefit_ha")),
                -_num(rows_by_id[x].get("score")),
                x)), start=1):
        row = rows_by_id[rid]
        selected.append({
            "id": rid,
            "rank": i,
            **row["cost"],
            "benefit_ha": row["benefit_ha"],
            "connectivity_benefit_ha": row["connectivity_benefit_ha"],
            "restore_ha": row["restore_ha"],
            "score": row["score"],
            "band": row["band"],
            "distance_to_fragment_m": row["distance_to_fragment_m"],
        })
    return {
        "method": PORTFOLIO_METHOD,
        "max_items": max_items,
        "budget": {
            "units": round(budget, 6),
            "unit": COST_METHOD,
            "rule": "cost_of_individual_top20",
            "max_items": max_items,
        },
        "benefit_formula": BENEFIT_FORMULA,
        "adjacency_bonus": float(adjacency_bonus),
        "individual_top20": individual,
        "portfolio": portfolio,
        "gain": gain,
        "selected": selected,
        "note": (
            "otimização gulosa + busca local determinística, não ótimo "
            "global; o orçamento é o custo do top-20 individual, para "
            "comparação justa. Custo em unidades relativas de esforço, "
            "sem moeda e sem tabela real."
        ),
    }


def portfolio_ablation_summary(
    pairs: Sequence[Mapping[str, Any]],
    *,
    top_k: int = 20,
    band_order: Sequence[str] = ("Baixa", "Média", "Alta", "Urgente"),
    confidence_order: Sequence[str] = ("low", "medium", "high"),
) -> Dict[str, Any]:
    """Ablação pareada v5-conectividade × v5-portfolio (só o cost muda)."""
    from app.services.convergence import rank_agreement

    if not pairs:
        raise ValueError("ablação sem pares casados: nada a comparar")
    ids: List[str] = []
    ref_scores: List[float] = []
    cand_scores: List[float] = []
    deltas: List[float] = []
    component_deltas: Dict[str, List[float]] = {}
    band_migration: Counter = Counter()
    conf_migration: Counter = Counter()
    ref_conf: Counter = Counter()
    cand_conf: Counter = Counter()
    improved = worsened = same_band = 0

    for p in pairs:
        rid = str(p.get("id") or p.get("v5_conectividade_id")
                  or p.get("v5_portfolio_id"))
        a = float(p.get("v5_conectividade_score"))
        b = float(p.get("v5_portfolio_score"))
        if not (math.isfinite(a) and math.isfinite(b)):
            raise ValueError(f"escore não finito no par {rid}")
        ids.append(rid)
        ref_scores.append(a)
        cand_scores.append(b)
        deltas.append(b - a)
        b_ref = str(p.get("v5_conectividade_band"))
        b_cand = str(p.get("v5_portfolio_band"))
        if b_ref not in band_order or b_cand not in band_order:
            raise ValueError(f"banda inválida no par {rid}: {b_ref!r}/{b_cand!r}")
        band_migration[f"{b_ref}->{b_cand}"] += 1
        if band_order.index(b_cand) > band_order.index(b_ref):
            improved += 1
        elif band_order.index(b_cand) < band_order.index(b_ref):
            worsened += 1
        else:
            same_band += 1
        c_ref = str(p.get("v5_conectividade_confidence") or "low")
        c_cand = str(p.get("v5_portfolio_confidence") or "low")
        if c_ref not in confidence_order or c_cand not in confidence_order:
            raise ValueError(
                f"confiança inválida no par {rid}: {c_ref!r}/{c_cand!r}")
        ref_conf[c_ref] += 1
        cand_conf[c_cand] += 1
        conf_migration[f"{c_ref}->{c_cand}"] += 1
        comp_ref = p.get("v5_conectividade_components") or {}
        comp_cand = p.get("v5_portfolio_components") or {}
        for key in set(comp_ref) & set(comp_cand):
            va = float(comp_ref[key])
            vb = float(comp_cand[key])
            if math.isfinite(va) and math.isfinite(vb):
                component_deltas.setdefault(key, []).append(vb - va)

    n = len(pairs)
    rank = rank_agreement(cand_scores, ref_scores, top_k=top_k)
    order_ref = sorted(range(n), key=lambda i: (-ref_scores[i], ids[i]))
    order_cand = sorted(range(n), key=lambda i: (-cand_scores[i], ids[i]))
    top_ref = [ids[i] for i in order_ref[: min(top_k, n)]]
    top_cand = [ids[i] for i in order_cand[: min(top_k, n)]]
    overlap = len(set(top_ref) & set(top_cand))
    deltas_sorted = sorted(deltas)
    return {
        "method": "paired_v5_conectividade_v5_portfolio",
        "n_pairs": n,
        "score": {
            "mean_v5_conectividade": round(sum(ref_scores) / n, 4),
            "mean_v5_portfolio": round(sum(cand_scores) / n, 4),
            "mean_delta": round(sum(deltas) / n, 4),
            "median_delta": round(deltas_sorted[n // 2], 4),
            "min_delta": round(min(deltas), 4),
            "max_delta": round(max(deltas), 4),
            "n_portfolio_higher": sum(1 for d in deltas if d > 1e-9),
            "n_portfolio_lower": sum(1 for d in deltas if d < -1e-9),
            "n_equal": sum(1 for d in deltas if abs(d) <= 1e-9),
        },
        "components_delta": {
            key: round(sum(vals) / len(vals), 6)
            for key, vals in sorted(component_deltas.items()) if vals
        },
        "band_migration": dict(sorted(band_migration.items())),
        "band_counts": {
            "improved": improved, "worsened": worsened, "same": same_band,
        },
        "rank": {
            "spearman": round(float(rank["spearman"]), 6),
            "kendall_tau": round(float(rank["kendall_tau"]), 6),
        },
        "top_k": min(int(top_k), n),
        "top_k_overlap": overlap,
        "top_k_overlap_frac": round(overlap / max(min(int(top_k), n), 1), 4),
        "confidence": {
            "counts_conectividade": {
                key: int(ref_conf.get(key, 0)) for key in confidence_order},
            "counts_portfolio": {
                key: int(cand_conf.get(key, 0)) for key in confidence_order},
            "n_changed": sum(
                count for key, count in conf_migration.items()
                if key.split("->")[0] != key.split("->")[1]),
            "migration": dict(sorted(conf_migration.items())),
        },
        "note": (
            "mesmos trechos e janelas; a v5-portfolio troca somente o "
            "componente cost (heurística de área → custo de acesso/declive). "
            "Delta é sensibilidade, não acurácia."
        ),
    }


def portfolio_coverage(
    rows: Sequence[Mapping[str, Any]],
    result: Mapping[str, Any],
    *,
    field_doc: Optional[Mapping[str, Any]] = None,
    source_version: str = SOURCE_VERSION,
) -> Dict[str, Any]:
    """Cobertura de acesso, custo e portfólio, reconciliável pelo gate."""
    n = len(rows)
    if n == 0:
        raise ValueError("coverage do portfólio sem trechos")
    with_access = sum(
        1 for r in rows if r["access"].get("status") == "ok")
    with_slope = sum(
        1 for r in rows
        if (r["access"].get("reach_slope") or {}).get("status") == "ok")
    distances = [
        r["access"].get("distance_m") for r in rows
        if r["access"].get("distance_m") is not None
    ]
    costs = [r["cost"].get("cost_units") for r in rows]
    restore = [r.get("restore_ha") for r in rows]
    portfolio = result.get("portfolio") or {}
    individual = result.get("individual_top20") or {}
    field_sources = (field_doc or {}).get("sources") or {}
    osm = field_sources.get("osm") or {}
    dem = field_sources.get("dem") or {}
    return {
        "method": METHOD,
        "source_version": source_version,
        "sources": {
            "osm": {
                "url": osm.get("url", "https://www.openstreetmap.org"),
                "queried_at": osm.get("queried_at"),
                "timestamp_osm_base": osm.get("timestamp_osm_base"),
                "license": "ODbL 1.0",
                "attribution": OSM_ATTRIBUTION,
                "classes": list(ACCESS_HIGHWAYS),
                "primary_classes": list(PRIMARY_ACCESS_HIGHWAYS),
                "max_search_m": ACCESS_SEARCH_M,
            },
            "dem": {
                "name": dem.get("name", "Mapzen Terrain Tiles (Terrarium)"),
                "url": dem.get(
                    "url", "https://registry.opendata.aws/terrain-tiles/"),
                "license": dem.get("license", "CC-BY 4.0"),
                "attribution": DEM_ATTRIBUTION,
                "resolution_m": 30.0,
                "status": dem.get("status", "ok"),
            },
        },
        "summary": {
            "n_reaches": n,
            "n_with_access": int(with_access),
            "n_without_access": int(n - with_access),
            "frac_with_access": round(with_access / n, 4),
            "n_with_slope": int(with_slope),
            "n_without_slope": int(n - with_slope),
            "frac_with_slope": round(with_slope / n, 4),
            "access_distance_m_mean": _summary_stats(distances)["mean"],
            "access_distance_m_median": _summary_stats(distances)["median"],
            "access_distance_m_p90": _summary_stats(distances)["p90"],
            "cost_units_mean": _summary_stats(costs)["mean"],
            "cost_units_median": _summary_stats(costs)["median"],
            "cost_units_sum": round(sum(_num(c) for c in costs), 6),
            "restore_ha_sum": round(sum(_num(a) for a in restore), 6),
            "budget_units": (result.get("budget") or {}).get("units"),
            "n_selected": int(portfolio.get("n") or 0),
            "selected_cost_units": portfolio.get("cost_units"),
            "selected_restore_ha": portfolio.get("restore_ha"),
            "selected_value": portfolio.get("value"),
            "individual_cost_units": individual.get("cost_units"),
            "individual_restore_ha": individual.get("restore_ha"),
            "individual_value": individual.get("value"),
            "value_gain_abs": (result.get("gain") or {}).get("value_abs"),
            "value_gain_frac": (result.get("gain") or {}).get("value_frac"),
            "restore_ha_gain_frac": (result.get("gain") or {}).get(
                "restore_ha_frac"),
            "top20_overlap": (result.get("gain") or {}).get("top20_overlap"),
        },
        "distribution": {
            "access_distance_m": _summary_stats(distances),
            "cost_units": _summary_stats(costs),
            "restore_ha": _summary_stats(restore),
        },
        "limitations": [
            "OSM é esparso no rural e pode estar desatualizado; distância à "
            "via é uma aproximação, não um levantamento de acesso",
            "DEM ~30 m (SRTM/Terrarium) inclui dossel/edificações; declive é "
            "indicativo, não topografia de projeto",
            "custo em unidades relativas de esforço, sem tabela de custo real "
            "e sem moeda; não é orçamento executável",
            "orçamento do portfólio é o custo do top-20 individual, uma "
            "referência interna para comparação — não um edital",
            "otimização gulosa + busca local: não garante ótimo global",
            "piloto de trechos da v5-conectividade; não extrapolar para a "
            "bacia inteira",
            "sem campo: conectividade, custo e portfólio são hipóteses de "
            "planejamento, não acurácia",
        ],
    }


def assert_portfolio_coverage_consistent(coverage: Mapping[str, Any]) -> None:
    """Falha alto se a cobertura do portfólio for impossível."""
    summary = coverage.get("summary") or {}
    n = int(summary.get("n_reaches") or 0)
    if n <= 0:
        raise ValueError("coverage do portfólio sem trechos")
    if int(summary.get("n_with_access") or 0) + int(
            summary.get("n_without_access") or 0) != n:
        raise ValueError("acesso com/sem via não reconcilia n_reaches")
    if int(summary.get("n_with_slope") or 0) + int(
            summary.get("n_without_slope") or 0) != n:
        raise ValueError("declive com/sem DEM não reconcilia n_reaches")
    for key in ("frac_with_access", "frac_with_slope"):
        value = summary.get(key)
        if value is None or not 0 <= float(value) <= 1:
            raise ValueError(f"{key} fora de [0,1]: {value!r}")
    for key in ("access_distance_m_mean", "cost_units_mean",
                "cost_units_median", "restore_ha_sum", "budget_units",
                "selected_cost_units", "selected_value"):
        value = summary.get(key)
        if value is not None and float(value) < 0:
            raise ValueError(f"{key} negativo: {value!r}")
    budget = summary.get("budget_units")
    selected_cost = summary.get("selected_cost_units")
    if budget is None or float(budget) <= 0:
        raise ValueError(f"budget_units ausente/<= 0: {budget!r}")
    if selected_cost is not None and float(selected_cost) > float(budget) + 1e-6:
        raise ValueError("selected_cost_units > budget_units")
    if int(summary.get("n_selected") or 0) > MAX_ITEMS:
        raise ValueError("n_selected > max_items")
    if (coverage.get("sources") or {}).get("osm", {}).get("license") != "ODbL 1.0":
        raise ValueError("licença OSM ausente")
    if float((coverage.get("sources") or {}).get(
            "dem", {}).get("resolution_m") or 0) <= 0:
        raise ValueError("resolução do DEM ausente")


def portfolio_metadata(
    *,
    reference_units: Optional[float],
    access_search_m: float = ACCESS_SEARCH_M,
    max_items: int = MAX_ITEMS,
    adjacency_bonus: float = ADJACENCY_BONUS,
    source_version: str = SOURCE_VERSION,
) -> Dict[str, Any]:
    """Bloco serializável publicado em methods.json/manifest.json."""
    return {
        "method": METHOD,
        "version": METHODS_VERSION,
        "source_version": source_version,
        "cost": {
            "method": COST_METHOD,
            "formula": FORMULA,
            "restore_ha": "severity * area_ha (buffer restaurável)",
            "access": {
                "highway_classes": list(ACCESS_HIGHWAYS),
                "primary_classes": list(PRIMARY_ACCESS_HIGHWAYS),
                "max_search_m": float(access_search_m),
                "distance_definition": (
                    "menor distância entre a linha do trecho e a linha da "
                    "via OSM; ponto de acesso = par mais próximo"
                ),
                "missing_rule": "sem via no raio: distance_m=null e fator de "
                                "acesso no pior caso (1.75)",
            },
            "slope": {
                "source": "DEM ~30 m (Mapzen Terrarium/SRTM)",
                "definition": "maior declive mediano entre o trecho e o "
                              "caminho de acesso",
                "reference_pct": SLOPE_REF_PCT,
                "missing_rule": "sem DEM: fator de declive neutro (1.0) e "
                                "flag no custo",
            },
            "reference_units": (
                None if reference_units is None
                else round(float(reference_units), 6)
            ),
            "reference_rule": (
                f"p{COST_REFERENCE_PERCENTILE:g} de cost_units entre os "
                "trechos com área restaurável > 0; heurística declarada"
            ),
            "component_formula": (
                "cost = 1 - min(1, cost_units / reference_units); maior = "
                "mais barato (mesma semântica do componente v4)"
            ),
            "currency": None,
            "real_table": False,
            "note": (
                "não há tabela de custo real no repositório; o proxy de "
                "acesso/declive/área é transparente e declarado. Não é R$ "
                "nem orçamento executável."
            ),
        },
        "portfolio": {
            "method": PORTFOLIO_METHOD,
            "top_n": int(max_items),
            "max_items": int(max_items),
            "budget_rule": "cost_units of the individual top-N by score",
            "benefit_formula": BENEFIT_FORMULA,
            "adjacency_bonus": float(adjacency_bonus),
            "optimizer": "deterministic greedy with local swap/add search",
            "not_global_optimum": True,
        },
        "score": {
            "formula": "v4_weights_cost_replaced",
            "weights": {"severity": 0.35, "no_regen": 0.25,
                        "connectivity": 0.2, "risk": 0.15, "cost": 0.05},
            "cost_weight": 0.05,
            "ci": "v5_conectividade_ci_shifted_by_cost_delta",
            "note": (
                "todos os pesos e os outros componentes da v5-conectividade "
                "são preservados; só o componente cost é substituído. O CI "
                "herdado é deslocado pelo delta determinístico de 0.05 × "
                "(novo − antigo); a incerteza do custo não é propagada."
            ),
        },
        "sources": {
            "osm": {
                "product": "OpenStreetMap (Overpass, out geom)",
                "license": "ODbL 1.0",
                "attribution": OSM_ATTRIBUTION,
                "classes": list(ACCESS_HIGHWAYS),
            },
            "dem": {
                "product": "Mapzen Terrain Tiles (Terrarium) / SRTM",
                "license": "CC-BY 4.0",
                "attribution": DEM_ATTRIBUTION,
                "resolution_m": 30.0,
            },
        },
        "ablation": {
            "method": "paired_v5_conectividade_v5_portfolio",
            "rank_stable_spearman_min": 0.8,
            "top_k": int(max_items),
            "top_k_overlap_min": 10,
        },
        "limitations": [
            "piloto da v5-conectividade; não extrapolar para a bacia",
            "OSM esparso/desatualizado no rural; acesso é aproximação",
            "DEM ~30 m inclui dossel/edificações; declive é indicativo",
            "custo em unidades relativas, sem tabela real nem moeda",
            "orçamento = custo do top-20 individual, referência interna",
            "portfólio heurístico; não é ótimo global",
            "CI herdado e deslocado; incerteza de custo não propagada",
            "sem campo: planejamento, não acurácia",
        ],
    }


def json_safe(value: Any) -> Any:
    """Converte numpy/NaN/Inf para JSON; NaN vira ``null`` explícito."""
    from app.services.v5_signal import json_safe as _json_safe

    return _json_safe(value)
