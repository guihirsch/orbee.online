"""Conectividade de paisagem da v5 (ticket #23, Fase 4).

Camada pura entre a máscara florestal MapBiomas e o escore publicado:

- manchas florestais 8-conectadas com área mínima (default 1 ha);
- % de floresta em raios de 1 km e 5 km ao redor do trecho;
- distância ao fragmento mais próximo e área do fragmento;
- grafo de manchas: arestas entre manchas cujo vão é <= 500 m, componentes,
  grau médio e fração de área na maior componente;
- normalização declarada para o componente ``connectivity`` (0 = conectado,
  1 = isolado), substituindo o vizinho-de-rio da v4/v5-sinal;
- ablação pareada v5-sinal × v5-conectividade, cobertura e metadados.

Sem rede e sem I/O: o job ``backend/jobs/build_v5_connectivity.py`` baixa a
imagem MapBiomas, rasteriza os trechos e publica. Imports geo (numpy/scipy)
são LAZY para o processo web continuar importável sem as dependências do job.

Convenções publicadas
---------------------
- **Floresta**: classes florestais da legenda MapBiomas (as mesmas cores do
  #17); a imagem pública é renderizada em PNG e a resolução efetiva é
  declarada no ``coverage.json``. Não é o COG de 30 m.
- **Fragmento**: mancha florestal 8-conectada com área >= 1 ha. Pixels
  isolados não são fonte de semente e não entram no grafo.
- **Grafo**: nós = fragmentos dentro de 5 km; aresta quando o vão mínimo
  entre manchas é <= 500 m (estimado na fronteira de Voronoi da distância ao
  fragmento, erro <= 1 pixel). Métrica principal: fração da área de floresta
  na maior componente conectada.
- **Normalização**: ``landscape = 0.40*min(1,f1/0.50) +
  0.30*min(1,f5/0.60) + 0.20*(1-min(1,d/500)) + 0.10*graph``; o componente
  publicado é ``connectivity = 1 - landscape``. As referências (50% em 1 km,
  60% em 5 km, 500 m, grafo 0..1) são heurísticas declaradas, não limiares
  legais ou ecológicos validados em campo.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

VERSION = "v5-conectividade"
METHODS_VERSION = "v5-conectividade-2026-11"
SOURCE_VERSION = "v5-sinal"
METHOD = "mapbiomas_landscape_patch_graph"

RADII_M: Tuple[int, int] = (1000, 5000)
SEARCH_RADIUS_M = max(RADII_M)
MIN_FRAGMENT_HA = 1.0
EDGE_DISTANCE_M = 500.0

# Mapeamento de cores da legenda MapBiomas usado também no #17
# (`coverage-bypu14`, Coleção 11). A imagem pública é renderizada por cor;
# não inferimos o código numérico da classe.
MAPBIOMAS_COLORS: Dict[str, str] = {
    "#1F8D49": "floresta",
    "#007785": "floresta",
    "#7DC975": "floresta",
    "#228C70": "floresta",
    "#04381D": "floresta",
    "#02D659": "floresta",
    "#D6BC74": "campo",
    "#86B074": "campo",
    "#519799": "campo",
    "#81DBBF": "campo",
    "#FFAA5F": "campo",
    "#FC8114": "campo",
    "#AD5100": "campo",
    "#FFEFC3": "agro",
    "#EDDE8E": "agro",
    "#E974ED": "agro",
    "#C27BA0": "agro",
    "#F5B3C8": "agro",
    "#DB7093": "agro",
    "#C71585": "agro",
    "#FF69B4": "agro",
    "#F54CA9": "agro",
    "#D082DE": "agro",
    "#D68FE2": "agro",
    "#9932CC": "agro",
    "#9065D0": "agro",
    "#E6CCFF": "agro",
    "#7A5900": "silvicultura",
    "#D4271E": "nao_vegetado",
    "#FFA07A": "nao_vegetado",
    "#9C0027": "nao_vegetado",
    "#757272": "nao_vegetado",
    "#403D3E": "nao_vegetado",
    "#DB4D4F": "nao_vegetado",
    "#2532E4": "agua",
    "#091077": "agua",
}
MAPBIOMAS_FOREST_COLORS: Tuple[str, ...] = tuple(
    color for color, group in MAPBIOMAS_COLORS.items() if group == "floresta"
)
MAPBIOMAS_COLLECTION = 11
MAPBIOMAS_YEAR = 2025
MAPBIOMAS_SUBTHEME = "coverage_coverage-30m-droufo"
MAPBIOMAS_LEGEND = "coverage-bypu14"

NORMALIZATION_WEIGHTS: Dict[str, float] = {
    "forest_1km": 0.40,
    "forest_5km": 0.30,
    "distance": 0.20,
    "graph": 0.10,
}
NORMALIZATION_REFERENCES: Dict[str, float] = {
    "forest_1km": 0.50,
    "forest_5km": 0.60,
    "distance_m": 500.0,
    "graph_max": 1.0,
}
assert abs(sum(NORMALIZATION_WEIGHTS.values()) - 1.0) < 1e-9


def _clamp01(value: Any) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(out):
        return 0.0
    return max(0.0, min(1.0, out))


def _pixel_sizes(pixel_size_m: Any) -> Tuple[float, float]:
    """Aceita um escalar (metros) ou ``(dy, dx)``; devolve ``(dy, dx)``."""
    if isinstance(pixel_size_m, (int, float)):
        value = float(pixel_size_m)
        if not value > 0:
            raise ValueError(f"pixel_size_m deve ser > 0: {pixel_size_m!r}")
        return value, value
    try:
        dy, dx = (float(v) for v in pixel_size_m)
    except (TypeError, ValueError):
        raise ValueError(f"pixel_size_m inválido: {pixel_size_m!r}")
    if not (dy > 0 and dx > 0):
        raise ValueError(f"pixel_size_m deve ser > 0: {pixel_size_m!r}")
    return dy, dx


def _as_forest_mask(forest: Any) -> Any:
    import numpy as np

    arr = np.asarray(forest)
    if arr.ndim != 2:
        raise ValueError(f"forest deve ser 2-D, veio shape {arr.shape}")
    return arr.astype(bool)


def _same_shape(*arrays: Any) -> Tuple[int, int]:
    shapes = {tuple(getattr(a, "shape", ())) for a in arrays}
    if len(shapes) != 1:
        raise ValueError(f"arrays com shapes diferentes: {sorted(shapes)}")
    shape = next(iter(shapes))
    if len(shape) != 2:
        raise ValueError(f"arrays devem ser 2-D: {shape}")
    return shape  # type: ignore[return-value]


def forest_fragments(
    forest: Any,
    *,
    pixel_area_m2: float,
    min_fragment_ha: float = MIN_FRAGMENT_HA,
) -> Dict[str, Any]:
    """Rotula manchas florestais 8-conectadas e filtra por área mínima.

    Devolve ``labels`` (int32, 0 = não-floresta), ``sizes_px`` (inclui o
    rótulo 0), ``keep`` (bool por rótulo) e ``fragment_mask``. Uma área
    mínima <= 0 é inválida: o conceito de fragmento exige uma mancha.
    """
    import numpy as np
    from scipy import ndimage

    arr = _as_forest_mask(forest)
    area = float(pixel_area_m2)
    min_ha = float(min_fragment_ha)
    if not (area > 0):
        raise ValueError(f"pixel_area_m2 deve ser > 0: {pixel_area_m2!r}")
    if not (min_ha > 0):
        raise ValueError(f"min_fragment_ha deve ser > 0: {min_fragment_ha!r}")
    min_px = max(1, int(math.ceil(min_ha * 10_000.0 / area)))
    labels, n = ndimage.label(arr, structure=np.ones((3, 3), dtype=np.int8))
    sizes = np.bincount(labels.ravel(), minlength=n + 1).astype(np.int64)
    keep = sizes >= min_px
    keep[0] = False
    fragment_mask = keep[labels] if n else np.zeros(arr.shape, dtype=bool)
    return {
        "labels": labels,
        "sizes_px": sizes,
        "keep": keep,
        "fragment_mask": fragment_mask,
        "n_fragments": int(keep.sum()),
        "min_fragment_ha": min_ha,
        "min_fragment_px": int(min_px),
        "pixel_area_m2": area,
    }


def fragment_edges(
    forest: Any,
    *,
    pixel_size_m: Any,
    fragments: Optional[Mapping[str, Any]] = None,
    max_gap_m: float = EDGE_DISTANCE_M,
) -> List[Dict[str, Any]]:
    """Arestas do grafo de manchas com vão mínimo <= ``max_gap_m``.

    O vão é estimado pela fronteira de Voronoi da distância ao fragmento:
    para pixels vizinhos cujos fragmentos mais próximos diferem, o vão é
    ``d(p) + d(q) + passo``. É uma estimativa raster com erro <= 1 pixel;
    não é uma distância geodésica exata entre polígonos.
    """
    import numpy as np
    from scipy import ndimage

    arr = _as_forest_mask(forest)
    dy, dx = _pixel_sizes(pixel_size_m)
    frag = fragments or forest_fragments(
        arr, pixel_area_m2=dy * dx, min_fragment_ha=MIN_FRAGMENT_HA
    )
    mask = np.asarray(frag["fragment_mask"], dtype=bool)
    labels = np.asarray(frag["labels"])
    if mask.shape != arr.shape or labels.shape != arr.shape:
        raise ValueError("fragmentos e floresta com shapes diferentes")
    if not mask.any():
        return []
    dist, inds = ndimage.distance_transform_edt(
        ~mask, sampling=(dy, dx), return_indices=True
    )
    nearest = labels[inds[0], inds[1]]
    edges: Dict[Tuple[int, int], float] = {}
    for axis, step in ((1, dx), (0, dy)):
        a = nearest
        b = np.roll(nearest, -1, axis=axis)
        da = dist
        db = np.roll(dist, -1, axis=axis)
        valid = (a > 0) & (b > 0) & (a != b)
        if axis == 1:
            valid[:, -1] = False
        else:
            valid[-1, :] = False
        gap = da[valid] + db[valid] + step
        ia = a[valid]
        ib = b[valid]
        for left, right, gap_m in zip(ia.tolist(), ib.tolist(), gap.tolist()):
            if left > right:
                left, right = right, left
            key = (int(left), int(right))
            current = edges.get(key)
            if current is None or gap_m < current:
                edges[key] = float(gap_m)
    out = [
        {"a": int(a), "b": int(b), "gap_m": round(float(gap), 2)}
        for (a, b), gap in sorted(edges.items())
        if float(gap) <= float(max_gap_m)
    ]
    return out


def patch_graph_summary(
    fragments: Mapping[str, Any],
    edges: Sequence[Mapping[str, Any]],
    *,
    pixel_area_m2: float,
    max_gap_m: float = EDGE_DISTANCE_M,
    top_n: int = 20,
) -> Dict[str, Any]:
    """Resumo global do grafo de manchas (nós, arestas e componentes)."""
    import numpy as np

    labels = np.asarray(fragments["labels"])
    sizes = np.asarray(fragments["sizes_px"])
    keep = np.asarray(fragments["keep"], dtype=bool)
    nodes = [int(label) for label in np.flatnonzero(keep) if label > 0]
    node_set = set(nodes)
    parent: Dict[int, int] = {node: node for node in nodes}

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    degrees: Counter = Counter()
    n_edges = 0
    for edge in edges:
        try:
            a = int(edge["a"])
            b = int(edge["b"])
            gap = float(edge["gap_m"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"aresta inválida: {edge!r}")
        if a not in node_set or b not in node_set or a == b:
            continue
        if gap > float(max_gap_m):
            continue
        n_edges += 1
        degrees[a] += 1
        degrees[b] += 1
        union(a, b)
    comps: Dict[int, List[int]] = {}
    for node in nodes:
        comps.setdefault(find(node), []).append(node)
    comp_rows = []
    for comp_nodes in comps.values():
        area_ha = sum(float(sizes[node]) for node in comp_nodes) * pixel_area_m2 / 10_000.0
        comp_rows.append({
            "n_fragments": len(comp_nodes),
            "area_ha": round(area_ha, 3),
        })
    comp_rows.sort(key=lambda row: (-row["area_ha"], -row["n_fragments"]))
    total_area = sum(row["area_ha"] for row in comp_rows)
    largest = comp_rows[0] if comp_rows else None
    return {
        "n_fragments": len(nodes),
        "forest_area_ha": round(total_area, 3),
        "n_edges": int(n_edges),
        "n_components": len(comp_rows),
        "largest_component": largest,
        "largest_component_share": (
            round(largest["area_ha"] / total_area, 4)
            if largest and total_area else 0.0
        ),
        "n_isolated_fragments": sum(
            1 for node in nodes if degrees.get(node, 0) == 0
        ),
        "mean_degree": round(
            (2.0 * n_edges / len(nodes)) if nodes else 0.0, 4
        ),
        "components_top": comp_rows[: max(1, int(top_n))],
    }


def _percentile(values: Sequence[float], q: float) -> Optional[float]:
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if not vals:
        return None
    vals.sort()
    if len(vals) == 1:
        return round(vals[0], 4)
    pos = (len(vals) - 1) * (float(q) / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return round(vals[lo], 4)
    frac = pos - lo
    return round(vals[lo] * (1 - frac) + vals[hi] * frac, 4)


def landscape_metrics(
    forest: Any,
    reach_mask: Any,
    *,
    pixel_size_m: Any,
    fragments: Optional[Mapping[str, Any]] = None,
    edges: Optional[Sequence[Mapping[str, Any]]] = None,
    radii_m: Sequence[int] = RADII_M,
    min_fragment_ha: float = MIN_FRAGMENT_HA,
    edge_distance_m: float = EDGE_DISTANCE_M,
) -> Dict[str, Any]:
    """Mede floresta, fragmento e grafo de manchas ao redor de um trecho.

    ``forest`` e ``reach_mask`` são a janela local do trecho; ``fragments``
    pode trazer rótulos globais (mesmo ids) para o grafo não ser cortado na
    borda. ``edges`` é a lista global de arestas; só as duas pontas dentro do
    raio de 5 km entram no grafo local.
    """
    import numpy as np
    from scipy import ndimage

    arr = _as_forest_mask(forest)
    reach = np.asarray(reach_mask).astype(bool)
    _same_shape(arr, reach)
    dy, dx = _pixel_sizes(pixel_size_m)
    pixel_area = dy * dx
    radii = [int(r) for r in radii_m]
    if not radii or any(r <= 0 for r in radii):
        raise ValueError(f"raios inválidos: {radii_m!r}")
    if max(radii) <= 0:
        raise ValueError("raio máximo deve ser > 0")
    if not reach.any():
        raise ValueError("reach_mask vazia: sem pixels de trecho")

    frag = fragments or forest_fragments(
        arr, pixel_area_m2=pixel_area, min_fragment_ha=min_fragment_ha
    )
    labels = np.asarray(frag["labels"])
    sizes = np.asarray(frag["sizes_px"])
    if labels.shape != arr.shape:
        raise ValueError("fragmentos e floresta com shapes diferentes")
    if not edges:
        edges = []
    dist_reach = ndimage.distance_transform_edt(
        ~reach, sampling=(dy, dx)
    )
    by_radius: Dict[str, Any] = {}
    for radius in radii:
        inside = dist_reach <= float(radius)
        n_pixels = int(inside.sum())
        n_forest = int((arr & inside).sum()) if n_pixels else 0
        by_radius[str(radius)] = {
            "radius_m": radius,
            "n_pixels": n_pixels,
            "n_forest_pixels": n_forest,
            "forest_fraction": round(n_forest / n_pixels, 4) if n_pixels else 0.0,
            "forest_area_ha": round(n_forest * pixel_area / 10_000.0, 3),
        }
    frac1 = by_radius[str(radii[0])]["forest_fraction"]
    frac5 = by_radius[str(radii[-1])]["forest_fraction"]

    present = np.unique(labels)
    present = present[present > 0]
    min_px = int(frag.get("min_fragment_px") or 1)
    present = np.array(
        [int(label) for label in present if int(sizes[label]) >= min_px],
        dtype=np.int64,
    )
    if present.size:
        dists = ndimage.minimum(dist_reach, labels, index=present)
        dists = np.asarray(dists, dtype=np.float64)
        order = np.argsort(dists, kind="stable")
        nearest_idx = None
        if order.size:
            nearest_idx = int(order[0])
        within5 = dists <= float(max(radii))
        within1 = dists <= float(min(radii))
        nearest = None
        if nearest_idx is not None and within5[nearest_idx]:
            nearest = {
                "label": int(present[nearest_idx]),
                "distance_m": round(float(dists[nearest_idx]), 2),
                "area_ha": round(
                    float(sizes[int(present[nearest_idx])]) * pixel_area / 10_000.0,
                    4,
                ),
            }
        largest = None
        candidates = [
            (int(label), float(dists[i]))
            for i, label in enumerate(present.tolist())
            if within5[i]
        ]
        if candidates:
            label, distance = max(
                candidates, key=lambda item: (int(sizes[item[0]]), -item[1])
            )
            largest = {
                "label": label,
                "distance_m": round(distance, 2),
                "area_ha": round(
                    float(sizes[label]) * pixel_area / 10_000.0, 4
                ),
            }
        nodes = {int(label) for label, _ in candidates}
        degrees: Counter = Counter()
        parent: Dict[int, int] = {node: node for node in nodes}

        def find(node: int) -> int:
            while parent[node] != node:
                parent[node] = parent[parent[node]]
                node = parent[node]
            return node

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        n_edges = 0
        for edge in edges:
            try:
                a = int(edge["a"])
                b = int(edge["b"])
                gap = float(edge["gap_m"])
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"aresta inválida: {edge!r}")
            if a == b or a not in nodes or b not in nodes:
                continue
            if gap > float(edge_distance_m):
                continue
            n_edges += 1
            degrees[a] += 1
            degrees[b] += 1
            union(a, b)
        comps: Dict[int, List[int]] = {}
        for node in nodes:
            comps.setdefault(find(node), []).append(node)
        n_components = len(comps)
        largest_comp = []
        largest_area = 0.0
        total_area = 0.0
        for comp_nodes in comps.values():
            area = sum(float(sizes[node]) for node in comp_nodes)
            total_area += area
            if area > largest_area:
                largest_area = area
                largest_comp = comp_nodes
        if not total_area:
            largest_share = 0.0
        else:
            largest_share = largest_area / total_area
        n_nodes = len(nodes)
        mean_degree = (2.0 * n_edges / n_nodes) if n_nodes else 0.0
        distance_to_fragment = (
            round(float(dists[nearest_idx]), 2)
            if nearest_idx is not None and within5[nearest_idx]
            else None
        )
    else:
        nearest = None
        largest = None
        within1 = np.zeros(0, dtype=bool)
        within5 = np.zeros(0, dtype=bool)
        nodes = set()
        n_edges = 0
        n_components = 0
        n_nodes = 0
        mean_degree = 0.0
        largest_share = 0.0
        largest_comp = []
        distance_to_fragment = None

    return {
        "method": METHOD,
        "forest_fraction_1km": frac1,
        "forest_fraction_5km": frac5,
        "by_radius": by_radius,
        "distance_to_fragment_m": distance_to_fragment,
        "distance_status": (
            "within_search_radius"
            if distance_to_fragment is not None
            else "beyond_search_radius"
        ),
        "nearest_fragment": nearest,
        "largest_fragment": largest,
        "n_fragments_1km": int(within1.sum()),
        "n_fragments_5km": int(within5.sum()),
        "n_edges_5km": int(n_edges),
        "n_components_5km": int(n_components),
        "mean_degree_5km": round(float(mean_degree), 4),
        "largest_component_share": round(float(largest_share), 4),
        "largest_component_fragments": int(len(largest_comp)),
        "n_pixels_reach": int(reach.sum()),
        "min_fragment_ha": float(min_fragment_ha),
        "edge_distance_m": float(edge_distance_m),
        "search_radius_m": float(max(radii)),
        "radii_m": radii,
        "pixel_size_m": [float(dy), float(dx)],
    }


def connectivity_score(metrics: Mapping[str, Any]) -> Dict[str, Any]:
    """Normaliza as métricas no componente ``connectivity`` (maior = pior)."""
    f1 = _clamp01(metrics.get("forest_fraction_1km"))
    f5 = _clamp01(metrics.get("forest_fraction_5km"))
    distance = metrics.get("distance_to_fragment_m")
    try:
        distance_value = None if distance is None else max(0.0, float(distance))
    except (TypeError, ValueError):
        distance_value = None
    if distance_value is None:
        distance_norm = 0.0
    else:
        distance_norm = 1.0 - _clamp01(
            distance_value / NORMALIZATION_REFERENCES["distance_m"]
        )
    graph = _clamp01(metrics.get("largest_component_share"))
    normalized = {
        "forest_1km": round(_clamp01(
            f1 / NORMALIZATION_REFERENCES["forest_1km"]), 4),
        "forest_5km": round(_clamp01(
            f5 / NORMALIZATION_REFERENCES["forest_5km"]), 4),
        "distance": round(float(distance_norm), 4),
        "graph": round(float(graph), 4),
    }
    landscape = sum(
        NORMALIZATION_WEIGHTS[key] * normalized[key]
        for key in NORMALIZATION_WEIGHTS
    )
    component = _clamp01(1.0 - landscape)
    return {
        "component": round(component, 4),
        "landscape_connectivity": round(_clamp01(landscape), 4),
        "normalized": normalized,
        "weights": dict(NORMALIZATION_WEIGHTS),
        "references": dict(NORMALIZATION_REFERENCES),
        "formula": (
            "connectivity = 1 - (0.40*min(1,f1/0.50) + "
            "0.30*min(1,f5/0.60) + 0.20*(1-min(1,d/500)) + "
            "0.10*graph)"
        ),
    }


def connectivity_ablation_summary(
    pairs: Sequence[Mapping[str, Any]],
    *,
    top_k: int = 20,
    band_order: Sequence[str] = ("Baixa", "Média", "Alta", "Urgente"),
    confidence_order: Sequence[str] = ("low", "medium", "high"),
) -> Dict[str, Any]:
    """Resume a ablação pareada v5-sinal × v5-conectividade.

    Compara os mesmos trechos e janelas de escore. O delta mede a
    sensibilidade à troca do vizinho-de-rio pela conectividade de paisagem;
    não é acurácia. O bloco ``connectivity`` compara os dois componentes.
    """
    from app.services.convergence import rank_agreement

    if not pairs:
        raise ValueError("ablação sem pares casados: nada a comparar")
    ids: List[str] = []
    ref_scores: List[float] = []
    cand_scores: List[float] = []
    deltas: List[float] = []
    ref_conn: List[float] = []
    cand_conn: List[float] = []
    conn_deltas: List[float] = []
    band_migration: Counter = Counter()
    conf_migration: Counter = Counter()
    improved = worsened = same_band = 0
    component_deltas: Dict[str, List[float]] = {}
    ref_conf: Counter = Counter()
    cand_conf: Counter = Counter()

    for p in pairs:
        rid = str(p.get("id") or p.get("v5_sinal_id")
                  or p.get("v5_conectividade_id"))
        a = float(p.get("v5_sinal_score"))
        b = float(p.get("v5_conectividade_score"))
        if not (math.isfinite(a) and math.isfinite(b)):
            raise ValueError(f"escore não finito no par {rid}")
        ca = p.get("v5_sinal_connectivity")
        cb = p.get("v5_conectividade_connectivity")
        if ca is None or cb is None:
            raise ValueError(f"componente de conectividade ausente no par {rid}")
        ca = float(ca)
        cb = float(cb)
        if not (math.isfinite(ca) and math.isfinite(cb)):
            raise ValueError(f"conectividade não finita no par {rid}")
        ids.append(rid)
        ref_scores.append(a)
        cand_scores.append(b)
        deltas.append(b - a)
        ref_conn.append(ca)
        cand_conn.append(cb)
        conn_deltas.append(cb - ca)
        b_ref = str(p.get("v5_sinal_band"))
        b_cand = str(p.get("v5_conectividade_band"))
        if b_ref not in band_order or b_cand not in band_order:
            raise ValueError(f"banda inválida no par {rid}: {b_ref!r}/{b_cand!r}")
        band_migration[f"{b_ref}->{b_cand}"] += 1
        if band_order.index(b_cand) > band_order.index(b_ref):
            improved += 1
        elif band_order.index(b_cand) < band_order.index(b_ref):
            worsened += 1
        else:
            same_band += 1
        c_ref = str(p.get("v5_sinal_confidence") or "low")
        c_cand = str(p.get("v5_conectividade_confidence") or "low")
        if c_ref not in confidence_order or c_cand not in confidence_order:
            raise ValueError(
                f"confiança inválida no par {rid}: {c_ref!r}/{c_cand!r}")
        ref_conf[c_ref] += 1
        cand_conf[c_cand] += 1
        conf_migration[f"{c_ref}->{c_cand}"] += 1
        comp_ref = p.get("v5_sinal_components") or {}
        comp_cand = p.get("v5_conectividade_components") or {}
        for key in set(comp_ref) & set(comp_cand):
            va = float(comp_ref[key])
            vb = float(comp_cand[key])
            if math.isfinite(va) and math.isfinite(vb):
                component_deltas.setdefault(key, []).append(vb - va)

    n = len(pairs)
    rank = rank_agreement(cand_scores, ref_scores, top_k=top_k)
    conn_rank = rank_agreement(cand_conn, ref_conn)
    top_ref = _top_k_ids(ids, ref_scores, top_k)
    top_cand = _top_k_ids(ids, cand_scores, top_k)
    overlap = len(set(top_ref) & set(top_cand))
    score = {
        "mean_v5_sinal": round(sum(ref_scores) / n, 4),
        "mean_v5_conectividade": round(sum(cand_scores) / n, 4),
        "mean_delta": round(sum(deltas) / n, 4),
        "median_delta": round(sorted(deltas)[n // 2], 4),
        "min_delta": round(min(deltas), 4),
        "max_delta": round(max(deltas), 4),
        "n_v5_conectividade_higher": sum(1 for d in deltas if d > 1e-9),
        "n_v5_conectividade_lower": sum(1 for d in deltas if d < -1e-9),
        "n_equal": sum(1 for d in deltas if abs(d) <= 1e-9),
    }
    connectivity = {
        "mean_v5_sinal": round(sum(ref_conn) / n, 4),
        "mean_v5_conectividade": round(sum(cand_conn) / n, 4),
        "mean_delta": round(sum(conn_deltas) / n, 4),
        "median_delta": round(sorted(conn_deltas)[n // 2], 4),
        "min_delta": round(min(conn_deltas), 4),
        "max_delta": round(max(conn_deltas), 4),
        "n_v5_conectividade_higher": sum(1 for d in conn_deltas if d > 1e-9),
        "n_v5_conectividade_lower": sum(1 for d in conn_deltas if d < -1e-9),
        "n_equal": sum(1 for d in conn_deltas if abs(d) <= 1e-9),
        "spearman": round(float(conn_rank["spearman"]), 6),
        "kendall_tau": round(float(conn_rank["kendall_tau"]), 6),
    }
    low_ref = int(ref_conf.get("low", 0))
    low_cand = int(cand_conf.get("low", 0))
    confidence = {
        "n_low_sinal": low_ref,
        "n_low_conectividade": low_cand,
        "n_low_reduced": max(0, low_ref - low_cand),
        "n_low_increased": max(0, low_cand - low_ref),
        "n_changed": sum(count for key, count in conf_migration.items()
                         if key.split("->")[0] != key.split("->")[1]),
        "counts_sinal": {key: int(ref_conf.get(key, 0))
                         for key in confidence_order},
        "counts_conectividade": {key: int(cand_conf.get(key, 0))
                                 for key in confidence_order},
        "migration": dict(sorted(conf_migration.items())),
    }
    return {
        "method": "paired_v5_sinal_v5_connectivity",
        "n_pairs": n,
        "score": score,
        "connectivity": connectivity,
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
            "mesmos trechos e janelas de escore; a v5-conectividade troca "
            "somente o componente connectivity (vizinho-de-rio → paisagem). "
            "Delta é sensibilidade, não acurácia."
        ),
    }


def _top_k_ids(ids: Sequence[str], scores: Sequence[float], k: int) -> List[str]:
    order = sorted(range(len(ids)), key=lambda i: (-float(scores[i]), str(ids[i])))
    return [str(ids[i]) for i in order[: max(0, min(k, len(ids)))]]


def _summary_stats(values: Sequence[Any]) -> Dict[str, Optional[float]]:
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if not vals:
        return {"n": 0, "mean": None, "median": None, "min": None,
                "max": None, "p10": None, "p90": None}
    return {
        "n": len(vals),
        "mean": round(sum(vals) / len(vals), 4),
        "median": _percentile(vals, 50),
        "min": round(min(vals), 4),
        "max": round(max(vals), 4),
        "p10": _percentile(vals, 10),
        "p90": _percentile(vals, 90),
    }


def connectivity_coverage(
    reaches: Sequence[Mapping[str, Any]],
    *,
    image_size: Sequence[int],
    pixel_size_m: Sequence[float],
    collection: int = MAPBIOMAS_COLLECTION,
    year: int = MAPBIOMAS_YEAR,
    legend: str = MAPBIOMAS_LEGEND,
    min_fragment_ha: float = MIN_FRAGMENT_HA,
    edge_distance_m: float = EDGE_DISTANCE_M,
    radii_m: Sequence[int] = RADII_M,
    unknown_color_pixels: int = 0,
    unknown_color_fraction: Optional[float] = None,
    source_status: str = "ok",
) -> Dict[str, Any]:
    """Agrega a cobertura de conectividade por trecho."""
    n_reaches = len(reaches)
    if n_reaches == 0:
        raise ValueError("coverage de conectividade sem trechos")
    rows = []
    for reach in reaches:
        cv = reach.get("connectivity_v5") or {}
        if not cv:
            raise ValueError(f"trecho {reach.get('id')!r} sem connectivity_v5")
        rows.append({
            "forest_1km": cv.get("forest_fraction_1km"),
            "forest_5km": cv.get("forest_fraction_5km"),
            "distance_m": cv.get("distance_to_fragment_m"),
            "n_fragments_1km": cv.get("n_fragments_1km"),
            "n_fragments_5km": cv.get("n_fragments_5km"),
            "n_edges_5km": cv.get("n_edges_5km"),
            "n_components_5km": cv.get("n_components_5km"),
            "mean_degree_5km": cv.get("mean_degree_5km"),
            "largest_component_share": cv.get("largest_component_share"),
            "component": cv.get("component"),
        })
    with_fragment = sum(1 for row in rows if row["distance_m"] is not None)
    summary = {
        "n_reaches": n_reaches,
        "n_reaches_with_fragment_5km": int(with_fragment),
        "frac_reaches_with_fragment_5km": round(with_fragment / n_reaches, 4),
        "n_reaches_beyond_5km": int(n_reaches - with_fragment),
        "forest_1km_mean": _summary_stats(
            [row["forest_1km"] for row in rows])["mean"],
        "forest_5km_mean": _summary_stats(
            [row["forest_5km"] for row in rows])["mean"],
        "distance_m_mean": _summary_stats(
            [row["distance_m"] for row in rows])["mean"],
        "n_fragments_1km_mean": _summary_stats(
            [row["n_fragments_1km"] for row in rows])["mean"],
        "n_fragments_5km_mean": _summary_stats(
            [row["n_fragments_5km"] for row in rows])["mean"],
        "n_edges_5km_mean": _summary_stats(
            [row["n_edges_5km"] for row in rows])["mean"],
        "n_components_5km_mean": _summary_stats(
            [row["n_components_5km"] for row in rows])["mean"],
        "largest_component_share_mean": _summary_stats(
            [row["largest_component_share"] for row in rows])["mean"],
        "component_mean": _summary_stats([row["component"] for row in rows])["mean"],
        "n_fragments_1km_total": int(sum(
            int(row["n_fragments_1km"] or 0) for row in rows)),
        "n_fragments_5km_total": int(sum(
            int(row["n_fragments_5km"] or 0) for row in rows)),
        "n_edges_5km_total": int(sum(
            int(row["n_edges_5km"] or 0) for row in rows)),
    }
    if unknown_color_fraction is None:
        unknown_color_fraction = None
    return {
        "method": METHOD,
        "source": {
            "collection": int(collection),
            "year": int(year),
            "legend": legend,
            "product": "MapBiomas (imagem pública renderizada)",
            "license": "CC BY 4.0",
            "image_size": [int(image_size[0]), int(image_size[1])],
            "pixel_size_m": [round(float(pixel_size_m[0]), 2),
                             round(float(pixel_size_m[1]), 2)],
            "source_status": source_status,
        },
        "radii_m": [int(r) for r in radii_m],
        "fragments": {
            "min_fragment_ha": float(min_fragment_ha),
            "connectivity": 8,
        },
        "graph": {
            "edge_distance_m": float(edge_distance_m),
            "metric": "area_weighted_largest_component_share",
        },
        "summary": summary,
        "distribution": {
            "forest_1km": _summary_stats([row["forest_1km"] for row in rows]),
            "forest_5km": _summary_stats([row["forest_5km"] for row in rows]),
            "distance_m": _summary_stats([row["distance_m"] for row in rows]),
            "n_fragments_5km": _summary_stats(
                [row["n_fragments_5km"] for row in rows]),
            "largest_component_share": _summary_stats(
                [row["largest_component_share"] for row in rows]),
        },
        "unknown_color_pixels": int(unknown_color_pixels),
        "unknown_color_fraction": unknown_color_fraction,
        "limitations": [
            "imagem pública do MapBiomas renderizada em PNG; a resolução "
            "efetiva é publicada e não é o COG de 30 m",
            "classe anual 2025, não a série completa; mudança de uso entre "
            "anos não é medida nesta camada",
            "fragmento = mancha 8-conectada >= 1 ha; pixels isolados e "
            "corredores estreitos podem ficar de fora",
            "grafo estimado na fronteira de Voronoi da distância ao "
            "fragmento; erro <= 1 pixel, não é distância geodésica exata",
            "sem campo: conectividade de paisagem é contexto e hipótese, "
            "não acurácia",
        ],
    }


def assert_connectivity_coverage_consistent(coverage: Mapping[str, Any]) -> None:
    """Falha alto se a cobertura de conectividade for impossível."""
    summary = coverage.get("summary") or {}
    n = int(summary.get("n_reaches") or 0)
    if n <= 0:
        raise ValueError("coverage de conectividade sem trechos")
    for key in ("frac_reaches_with_fragment_5km",):
        value = summary.get(key)
        if value is None or not 0 <= float(value) <= 1:
            raise ValueError(f"{key} fora de [0,1]: {value!r}")
    for key in ("forest_1km_mean", "forest_5km_mean",
                "largest_component_share_mean", "component_mean"):
        value = summary.get(key)
        if value is not None and not 0 <= float(value) <= 1:
            raise ValueError(f"{key} fora de [0,1]: {value!r}")
    distance = summary.get("distance_m_mean")
    if distance is not None and float(distance) < 0:
        raise ValueError(f"distance_m_mean negativo: {distance!r}")
    if int(summary.get("n_reaches_with_fragment_5km") or 0) > n:
        raise ValueError("n_reaches_with_fragment_5km > n_reaches")
    source = coverage.get("source") or {}
    try:
        h, w = (int(v) for v in source.get("image_size") or [])
        dy, dx = (float(v) for v in source.get("pixel_size_m") or [])
    except (TypeError, ValueError):
        raise ValueError("image_size/pixel_size_m inválidos")
    if h <= 0 or w <= 0 or dy <= 0 or dx <= 0:
        raise ValueError("image_size/pixel_size_m devem ser positivos")
    unknown = coverage.get("unknown_color_fraction")
    if unknown is not None and not 0 <= float(unknown) <= 1:
        raise ValueError(f"unknown_color_fraction fora de [0,1]: {unknown}")
    frags = coverage.get("fragments") or {}
    if float(frags.get("min_fragment_ha") or 0) <= 0:
        raise ValueError("min_fragment_ha ausente/<= 0")
    graph = coverage.get("graph") or {}
    if float(graph.get("edge_distance_m") or 0) <= 0:
        raise ValueError("edge_distance_m ausente/<= 0")


def connectivity_metadata(
    *,
    image_size: Sequence[int] = (0, 0),
    pixel_size_m: Sequence[float] = (0.0, 0.0),
    collection: int = MAPBIOMAS_COLLECTION,
    year: int = MAPBIOMAS_YEAR,
    min_fragment_ha: float = MIN_FRAGMENT_HA,
    edge_distance_m: float = EDGE_DISTANCE_M,
    radii_m: Sequence[int] = RADII_M,
    source_status: str = "ok",
) -> Dict[str, Any]:
    """Bloco serializável publicado em methods.json/manifest.json."""
    return {
        "method": METHOD,
        "version": METHODS_VERSION,
        "source": {
            "collection": int(collection),
            "year": int(year),
            "product": "MapBiomas Collection 11 (imagem pública renderizada)",
            "legend": MAPBIOMAS_LEGEND,
            "license": "CC BY 4.0",
            "forest_colors": list(MAPBIOMAS_FOREST_COLORS),
            "image_size": [int(image_size[0]), int(image_size[1])],
            "pixel_size_m": [round(float(pixel_size_m[0]), 2),
                             round(float(pixel_size_m[1]), 2)],
            "source_status": source_status,
            "note": "a imagem pública é renderizada; a resolução efetiva é "
                    "declarada no coverage.json",
        },
        "radii_m": [int(r) for r in radii_m],
        "fragments": {
            "min_fragment_ha": float(min_fragment_ha),
            "connectivity": 8,
            "rule": "mancha florestal 8-conectada >= área mínima; pixels "
                    "isolados não são fragmento",
        },
        "graph": {
            "edge_max_gap_m": float(edge_distance_m),
            "metric": "area_weighted_largest_component_share",
            "rule": "aresta quando o vão mínimo entre manchas é <= limite; "
                    "vão estimado na fronteira de Voronoi (erro <= 1 pixel)",
        },
        "normalization": {
            "component_semantics": "0 = conectado, 1 = isolado",
            "weights": dict(NORMALIZATION_WEIGHTS),
            "references": dict(NORMALIZATION_REFERENCES),
            "formula": (
                "connectivity = 1 - (0.40*min(1,f1/0.50) + "
                "0.30*min(1,f5/0.60) + 0.20*(1-min(1,d/500)) + "
                "0.10*graph)"
            ),
            "note": "referências heurísticas declaradas; não são limiares "
                    "legais ou ecológicos validados em campo",
        },
        "score": {
            "formula": "v4_weights_connectivity_replaced",
            "weights": {"severity": 0.35, "no_regen": 0.25,
                        "connectivity": 0.2, "risk": 0.15, "cost": 0.05},
            "connectivity_weight": 0.2,
            "ndvi_calibration": "v5_sinal_score_unchanged",
            "ci": "v5_sinal_ci_shifted_by_connectivity_delta",
            "note": "todos os pesos e os outros componentes v4 são "
                    "preservados; só o valor de connectivity é substituído. "
                    "O CI herdado da v5-sinal é deslocado pelo delta "
                    "determinístico do componente; a conectividade de "
                    "paisagem não tem incerteza de pixel no bootstrap.",
        },
        "ablation": {
            "method": "paired_v5_sinal_v5_connectivity",
            "rank_stable_spearman_min": 0.8,
            "top_k": 20,
            "top_k_overlap_min": 10,
        },
        "limitations": [
            "piloto de 78 trechos; não extrapolar para a bacia",
            "sem campo: validade de contexto, não acurácia",
            "MapBiomas renderizado, não COG 30 m",
            "grafo de manchas com vão estimado no raster",
            "CI herdado da v5-sinal e deslocado; a incerteza da "
            "conectividade não é propagada pelo bootstrap",
        ],
    }


def json_safe(value: Any) -> Any:
    """Converte numpy/NaN/Inf para JSON; NaN vira ``null`` explícito."""
    from app.services.v5_signal import json_safe as _json_safe

    return _json_safe(value)
